import csv
import io
import json
from collections import OrderedDict
from pathlib import Path
from threading import Lock
from time import monotonic
from uuid import uuid4

from flask import (
    Flask, abort, redirect, render_template, request, send_file, url_for,
)

from orchestrator import AuditOrchestrator


app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024
orchestrator = AuditOrchestrator()

AGENTS = {
    "data": "Data",
    "model": "Model",
    "fairness": "Fairness",
    "explanation": "Explanation",
    "recommendation": "Recommendation",
    "report": "Report",
}

DEFAULTS = {
    "target": "actual",
    "positive": "1",
    "protected": "gender,region",
    "reference": "Man,Urban",
    "prediction": "prediction",
    "score": "score",
    "model": "logistic",
    "exclude": "prediction,score",
    "review_status": "Pending",
    "review_notes": "",
}

CACHE = OrderedDict()
CACHE_LOCK = Lock()
CACHE_LIMIT = 12
CACHE_SECONDS = 30 * 60


def purge_expired(now):
    expired = [
        audit_id for audit_id, (expires_at, _) in CACHE.items()
        if expires_at <= now
    ]
    for audit_id in expired:
        del CACHE[audit_id]


def save_audit(result):
    audit_id = uuid4().hex
    with CACHE_LOCK:
        now = monotonic()
        purge_expired(now)
        CACHE[audit_id] = (now + CACHE_SECONDS, result)
        while len(CACHE) > CACHE_LIMIT:
            CACHE.popitem(last=False)
    return audit_id


def load_audit(audit_id):
    with CACHE_LOCK:
        purge_expired(monotonic())
        entry = CACHE.get(audit_id)
    return entry[1] if entry else None


@app.template_filter("num")
def number_filter(value):
    return "N/A" if value is None else f"{value:.3f}"


def home(form=None, error=None):
    return render_template(
        "index.html",
        agents=AGENTS.values(),
        form=DEFAULTS if form is None else form,
        result=None,
        error=error,
    )


def show_agent(audit_id, agent, audit, error=None, review=None):
    keys = list(AGENTS)
    position = keys.index(agent)
    return render_template(
        "agent.html",
        audit_id=audit_id,
        agent=agent,
        agents=AGENTS,
        audit=audit,
        position=position + 1,
        previous_agent=keys[position - 1] if position else None,
        next_agent=keys[position + 1] if position + 1 < len(keys) else None,
        error=error,
        review=review if review is not None else audit["review"],
    )


@app.after_request
def prevent_audit_caching(response):
    if request.endpoint in {"agent_page", "export_audit"}:
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
    return response


@app.route("/", methods=["GET", "POST"])
def index():
    if request.method == "GET":
        return home()

    form = {key: request.form.get(key, value) for key, value in DEFAULTS.items()}
    upload = request.files.get("dataset")

    if upload is None or not upload.filename:
        return home(form=form, error="Choose a CSV file first."), 400

    try:
        audit = orchestrator.run(upload.read(), form)
    except (ValueError, csv.Error) as exc:
        return home(form=form, error=str(exc)), 400

    audit_id = save_audit(audit)
    return redirect(
        url_for("agent_page", audit_id=audit_id, agent="data"), code=303
    )


@app.get("/audit/<audit_id>/<agent>")
def agent_page(audit_id, agent):
    if agent not in AGENTS:
        abort(404)

    audit = load_audit(audit_id)
    if audit is None:
        return home(error="This audit expired. Upload your CSV to start again."), 404

    return show_agent(audit_id, agent, audit)


@app.post("/audit/<audit_id>/export")
def export_audit(audit_id):
    audit = load_audit(audit_id)
    if audit is None:
        return home(error="This audit expired. Upload your CSV to start again."), 404

    status = request.form.get("review_status", "Pending")
    notes = request.form.get("review_notes", "").strip()
    output = request.form.get("format")
    review = {"status": status, "notes": notes}

    if status not in {"Pending", "Reviewed", "Needs investigation"}:
        return show_agent(
            audit_id, "report", audit, "Choose a valid review status.", review
        ), 400

    if len(notes) > 2000:
        return show_agent(
            audit_id, "report", audit, "Notes must be 2,000 characters or fewer.", review
        ), 400

    if output not in {"pdf", "json"}:
        return show_agent(
            audit_id, "report", audit, "Choose PDF or JSON.", review
        ), 400

    report = orchestrator.report.run(audit, status, notes)

    if output == "pdf":
        return send_file(
            orchestrator.report.pdf(report),
            mimetype="application/pdf",
            as_attachment=True,
            download_name="fairlens-audit.pdf",
        )

    payload = json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False)
    return send_file(
        io.BytesIO(payload.encode("utf-8")),
        mimetype="application/json",
        as_attachment=True,
        download_name="fairlens-audit.json",
    )


@app.get("/demo")
def demo():
    path = Path(app.root_path) / "demo.csv"
    if not path.is_file():
        return "Run python make_demo.py in the project folder first.", 404
    return send_file(path, as_attachment=True, download_name="demo.csv")


@app.errorhandler(413)
def too_large(_error):
    return home(error="The upload exceeded the 5 MB request limit."), 413