import io
import re
from xml.sax.saxutils import escape

from reportlab.graphics.shapes import Drawing, Line, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import (
    KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)


METRICS = (
    ("ppr", "Positive prediction rate"),
    ("tpr", "True-positive rate"),
    ("fpr", "False-positive rate"),
)

INK = colors.HexColor("#18314B")
MUTED = colors.HexColor("#52677F")
TEAL = colors.HexColor("#087F73")
VIOLET = colors.HexColor("#6354C7")
TRACK = colors.HexColor("#EDF1FA")
FONT = "Helvetica"


def one_line(value):
    return " ".join(str(value).split())


def fit_label(value, max_width):
    text = one_line(value)
    if stringWidth(text, FONT, 9) <= max_width:
        return text
    while text and stringWidth(text + "...", FONT, 9) > max_width:
        text = text[:-1]
    return text + "..."


def make_chart(groups, key):
    width = 704
    height = 37 + 22 * len(groups)
    left = 177
    plot_width = 445
    drawing = Drawing(width, height)

    for tick in (0, 25, 50, 75, 100):
        x = left + plot_width * tick / 100
        drawing.add(Line(x, 20, x, height - 8, strokeColor=TRACK))
        drawing.add(String(
            x, 5, f"{tick}%", fontName=FONT, fontSize=8,
            fillColor=MUTED, textAnchor="middle",
        ))

    for index, group in enumerate(groups):
        y = height - 23 - index * 22
        label = group["name"] + (" (ref)" if group["reference"] else "")
        drawing.add(String(
            0, y + 1, fit_label(label, left - 12),
            fontName=FONT, fontSize=9, fillColor=INK,
        ))
        drawing.add(Rect(left, y, plot_width, 10, fillColor=TRACK, strokeColor=None))

        value = group[key]
        if value is not None and value > 0:
            drawing.add(Rect(
                left, y, plot_width * value, 10,
                fillColor=VIOLET if group["reference"] else TEAL,
                strokeColor=None,
            ))

        drawing.add(String(
            left + plot_width + 12, y + 1,
            "N/A" if value is None else f"{value:.1%}",
            fontName=FONT, fontSize=9, fillColor=MUTED,
        ))

    return drawing


def make_pdf(audit):
    buffer = io.BytesIO()
    styles = getSampleStyleSheet()
    styles["Title"].textColor = INK
    styles["Heading2"].textColor = TEAL
    story = []

    def paragraph(text, style="BodyText"):
        clean = re.sub(r"[\x00-\x08\x0b-\x1f]", "", str(text))
        return Paragraph(escape(clean).replace("\n", "<br/>"), styles[style])

    def add(text, style="BodyText"):
        story.append(paragraph(text, style))
        story.append(Spacer(1, 6))

    def fmt(value):
        return "N/A" if value is None else f"{value:.3f}"

    add("FairLens | Model Fairness Report", "Title")
    add(f"Audit created: {audit['created_at']} UTC")
    add(f"Evaluation: {audit['model']['mode']}")
    add(
        f"Records: {audit['data']['rows']} | "
        f"Reference: {' / '.join(audit['settings']['reference'])} | "
        f"Positive label: {audit['settings']['positive']}"
    )

    add("Model performance", "Heading2")
    add(" | ".join(
        f"{name}: {fmt(value)}"
        for name, value in audit["model"]["metrics"].items()
    ))

    add("Group outcome charts", "Heading2")
    add("Violet = reference group. Teal = comparison group. N/A = undefined rate.")

    groups = audit["groups"]
    for key, title in METRICS:
        for start in range(0, len(groups), 14):
            chunk = groups[start:start + 14]
            suffix = (
                f" | groups {start + 1}-{start + len(chunk)}"
                if len(groups) > 14 else ""
            )
            story.append(KeepTogether([
                paragraph(title + suffix, "Heading2"),
                make_chart(chunk, key),
                Spacer(1, 9),
            ]))

    add("Detailed group metrics", "Heading2")
    add("Signed gaps are group minus reference. A gap of -0.10 is -10 percentage points.")

    rate_keys = ("ppr", "tpr", "fpr", "dpd", "eod", "fprd", "ratio")
    count_keys = ("tp", "fp", "fn", "tn")
    rows = [[
        "Group", "N", "PPR", "TPR", "FPR", "DPD", "EOD",
        "FPRD", "Ratio", "TP", "FP", "FN", "TN",
    ]]

    for group in groups:
        rows.append([
            paragraph(group["name"] + (" (ref)" if group["reference"] else "")),
            group["n"],
            *[fmt(group[key]) for key in rate_keys],
            *[group[key] for key in count_keys],
        ])

    table = Table(rows, colWidths=[170] + [44] * 12, repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), TEAL),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, TRACK]),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(table)

    for title, key in (
        ("Explanations", "explanations"),
        ("Recommendations", "recommendations"),
        ("Limitations", "limitations"),
    ):
        add(title, "Heading2")
        for item in audit[key]:
            add(item)

    add("Human review", "Heading2")
    add("Status: " + audit["review"]["status"])
    add(audit["review"]["notes"] or "No reviewer notes saved.")
    add("Data provenance", "Heading2")
    add("CSV SHA-256: " + audit["data"]["sha256"])

    SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=34,
        rightMargin=34,
        topMargin=36,
        bottomMargin=36,
        title="FairLens Model Fairness Report",
    ).build(story)

    buffer.seek(0)
    return buffer