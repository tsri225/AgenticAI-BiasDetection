import csv
import io
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from flask import (
    Flask, abort, redirect, render_template, request, send_file, url_for,
)
from werkzeug.exceptions import HTTPException

from orchestrator import AuditOrchestrator


app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024

INSTANCE_DIR = Path(app.instance_path)
INSTANCE_DIR.mkdir(parents=True, exist_ok=True)
DATABASE = INSTANCE_DIR / "fairlens.sqlite3"

orchestrator = AuditOrchestrator()

AGENTS = {
    "data": "Data",
    "model": "Model",
    "fairness": "Fairness",
    "explanation": "Explanation",
    "recommendation": "Recommendation",
    "report": "Report",
}

TITLES = {
    "data": "Understand your dataset",
    "model": "Evaluate model performance",
    "fairness": "Compare group outcomes",
    "explanation": "Make sense of the gaps",
    "recommendation": "Decide what to investigate",
    "report": "Review and export",
}

FIELDS = [
    ("target", "Ground-truth column", True),
    ("positive", "Positive label", True),
    ("protected", "Protected columns, comma-separated", True),
    ("reference", "Reference values, in the same order", True),
    ("prediction", "Prediction column", False),
    ("score", "Positive-class score column", False),
    ("exclude", "Extra baseline exclusions, comma-separated", False),
]

DEFAULTS = {
    "target": "actual",
    "positive": "1",
    "protected": "gender,region",
    "reference": "Man,Urban",
    "prediction": "prediction",
    "score": "score",
    "exclude": "prediction,score",
    "model": "logistic",
}

REVIEW_STATUSES = ("Pending", "Reviewed", "Needs investigation")


@contextmanager
def database():
    connection = sqlite3.connect(DATABASE, timeout=5)
    connection.row_factory = sqlite3.Row
    try:
        with connection:
            yield connection
    finally:
        connection.close()


with database() as connection:
    connection.execute("""
        CREATE TABLE IF NOT EXISTS audits (
            id TEXT PRIMARY KEY,
            result_json TEXT NOT NULL,
            review_status TEXT NOT NULL DEFAULT 'Pending',
            review_notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)


def create_audit(result):
    audit_id = uuid4().hex
    payload = json.dumps(result, ensure_ascii=False, allow_nan=False)
    with database() as connection:
        connection.execute(
            "INSERT INTO audits (id, result_json) VALUES (?, ?)",
            (audit_id, payload),
        )
    return audit_id


def get_audit(audit_id):
    with database() as connection:
        row = connection.execute(
            """SELECT result_json, review_status, review_notes, created_at
               FROM audits WHERE id = ?""",
            (audit_id,),
        ).fetchone()

    if row is None:
        abort(404, description="That audit was not found. Open a saved audit or start a new one.")

    result = json.loads(row["result_json"])
    result["review"] = {
        "status": row["review_status"],
        "notes": row["review_notes"],
    }
    result["created_at"] = row["created_at"]
    return result


def recent_audits():
    with database() as connection:
        rows = connection.execute(
            """SELECT id, created_at, review_status
               FROM audits ORDER BY rowid DESC LIMIT 8"""
        ).fetchall()
    return rows


def render_home(form=None, error=None):
    return render_template(
        "index.html",
        agents=AGENTS,
        fields=FIELDS,
        form=DEFAULTS if form is None else form,
        recent=recent_audits(),
        error=error,
        direction="forward",
    )


def render_agent(audit_id, agent, audit, error=None, saved=False):
    keys = list(AGENTS)
    index = keys.index(agent)
    direction = request.args.get("direction", "forward")
    return render_template(
        "index.html",
        agents=AGENTS,
        titles=TITLES,
        audit=audit,
        audit_id=audit_id,
        agent=agent,
        position=index + 1,
        previous_agent=keys[index - 1] if index > 0 else None,
        next_agent=keys[index + 1] if index + 1 < len(keys) else None,
        direction="back" if direction == "back" else "forward",
        review_statuses=REVIEW_STATUSES,
        error=error,
        saved=saved,
    )


@app.template_filter("num")
def format_number(value):
    return "N/A" if value is None else f"{value:.3f}"


@app.after_request
def response_headers(response):
    if request.endpoint != "static":
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
    return response


@app.route("/", methods=["GET", "POST"])
def index():
    if request.method == "GET":
        return render_home()

    form = {key: request.form.get(key, "") for key in DEFAULTS}
    upload = request.files.get("dataset")

    if upload is None or not upload.filename:
        return render_home(form, "Choose a CSV file first."), 400

    try:
        result = orchestrator.run(upload.read(), form)
        audit_id = create_audit(result)
    except (ValueError, csv.Error) as exc:
        return render_home(form, str(exc)), 400

    return redirect(
        url_for("agent_page", audit_id=audit_id, agent="data"),
        code=303,
    )


@app.get("/audit/<audit_id>/<agent>")
def agent_page(audit_id, agent):
    if agent not in AGENTS:
        abort(404, description="That agent page does not exist.")

    return render_agent(
        audit_id,
        agent,
        get_audit(audit_id),
        saved=request.args.get("saved") == "1",
    )


@app.post("/audit/<audit_id>/review")
def save_review(audit_id):
    audit = get_audit(audit_id)
    status = request.form.get("status", "Pending")
    notes = request.form.get("notes", "").strip()

    if status not in REVIEW_STATUSES:
        return render_agent(
            audit_id, "report", audit, error="Choose a valid review status."
        ), 400

    if len(notes) > 2000:
        audit["review"] = {"status": status, "notes": notes}
        return render_agent(
            audit_id, "report", audit, error="Keep notes under 2,001 characters."
        ), 400

    with database() as connection:
        connection.execute(
            "UPDATE audits SET review_status = ?, review_notes = ? WHERE id = ?",
            (status, notes, audit_id),
        )

    return redirect(
        url_for("agent_page", audit_id=audit_id, agent="report", saved=1),
        code=303,
    )


@app.get("/audit/<audit_id>/download/<kind>")
def download(audit_id, kind):
    if kind not in {"pdf", "json"}:
        abort(404, description="Choose PDF or JSON.")

    audit = get_audit(audit_id)

    if kind == "pdf":
        return send_file(
            orchestrator.report.pdf(audit),
            mimetype="application/pdf",
            as_attachment=True,
            download_name="fairlens-audit.pdf",
        )

    body = json.dumps(audit, indent=2, ensure_ascii=False, allow_nan=False)
    return send_file(
        io.BytesIO(body.encode("utf-8")),
        mimetype="application/json",
        as_attachment=True,
        download_name="fairlens-audit.json",
    )


@app.get("/demo")
def demo():
    path = Path(app.root_path) / "demo.csv"
    if not path.is_file():
        abort(404, description="Run python make_demo.py to create the demo CSV.")
    return send_file(path, as_attachment=True, download_name="demo.csv")


@app.errorhandler(HTTPException)
def handle_http_error(error):
    message = (
        "The upload exceeded the 5 MB request limit."
        if error.code == 413
        else error.description
    )
    return render_home(error=message), error.code