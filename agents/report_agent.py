import io
import re
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


class ReportAgent:
    def run(self, audit, review_status, review_notes):
        return {
            **audit,
            "review": {
                "status": review_status,
                "notes": review_notes,
            },
            "limitations": [
                "Observed disparities do not establish cause or legal compliance.",
                "No confidence intervals, SHAP, or causal counterfactual analysis are included.",
                "Recommendations are not applied automatically.",
            ],
        }

    def pdf(self, report):
        stream = io.BytesIO()
        document = SimpleDocTemplate(
            stream, pagesize=landscape(A4), leftMargin=30, rightMargin=30
        )
        styles = getSampleStyleSheet()
        story = []

        def para(text, style="BodyText"):
            clean = re.sub(r"[\x00-\x08\x0b-\x1f]", "", str(text))
            return Paragraph(escape(clean), styles[style])

        def add(text, style="BodyText"):
            story.extend([para(text, style), Spacer(1, 5)])

        def fmt(value):
            return "N/A" if value is None else f"{value:.3f}"

        add("FairLens | Model Fairness Audit", "Title")
        add(report["model"]["mode"])
        add(
            f"Records: {report['data']['rows']} | "
            f"Positive label: {report['settings']['positive']} | "
            f"Reference: {' / '.join(report['settings']['reference'])}"
        )
        add("CSV SHA-256: " + report["data"]["sha256"])

        add("Model performance", "Heading2")
        add(" | ".join(
            f"{key}: {fmt(value)}" for key, value in report["model"]["metrics"].items()
        ))

        add("Group results", "Heading2")
        columns = ["Group", "N", "PPR", "TPR", "FPR", "DPD", "EOD", "FPRD", "Ratio", "TP", "FP", "FN", "TN"]
        rows = [columns]
        for group in report["groups"]:
            label = group["name"] + (" (ref)" if group["reference"] else "")
            rows.append([
                para(label), group["n"],
                *[fmt(group[key]) for key in ("ppr", "tpr", "fpr", "dpd", "eod", "fprd", "ratio")],
                *[group[key] for key in ("tp", "fp", "fn", "tn")],
            ])

        table = Table(rows, colWidths=[180] + [44] * 12, repeatRows=1, hAlign="LEFT")
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dceeea")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f4f7fb")]),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]))
        story.append(table)

        for title, items in [
            ("Explanations", report["explanations"]),
            ("Recommended actions", report["recommendations"]),
            ("Limitations", report["limitations"]),
        ]:
            add(title, "Heading2")
            for item in items:
                add(item)

        add("Human review", "Heading2")
        add("Status: " + report["review"]["status"])
        add("Notes: " + (report["review"]["notes"] or "None supplied."))

        document.build(story)
        stream.seek(0)
        return stream