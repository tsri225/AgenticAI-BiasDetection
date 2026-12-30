import csv
import io
import json
import os
import secrets
import sqlite3

from contextlib import contextmanager
from datetime import timedelta
from functools import wraps
from pathlib import Path
from uuid import uuid4

from flask import (
    Flask, abort, flash, g, redirect, render_template,
    request, send_file, session, url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from orchestrator import AuditOrchestrator
from report_charts import make_pdf


app = Flask(__name__)
INSTANCE = Path(app.instance_path)
INSTANCE.mkdir(parents=True, exist_ok=True)
DATABASE = INSTANCE / "fairlens.sqlite3"


def session_secret():
    configured = os.environ.get("FAIRLENS_SECRET_KEY")
    if configured:
        return configured

    key_file = INSTANCE / "session.key"
    try:
        with key_file.open("x", encoding="ascii") as file:
            file.write(secrets.token_hex(32))
    except FileExistsError:
        pass

    key = key_file.read_text(encoding="ascii").strip()
    if not key:
        raise RuntimeError("The session.key file is empty. Restart FairLens.")
    return key


app.config.update(
    SECRET_KEY=session_secret(),
    MAX_CONTENT_LENGTH=5 * 1024 * 1024,
    SESSION_COOKIE_NAME="fairlens_session",
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("FAIRLENS_HTTPS") == "1",
    PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
)

orchestrator = AuditOrchestrator()

AGENTS = {
    "data": ("Data", "01", "Understand your dataset"),
    "model": ("Model", "02", "Evaluate the model"),
    "fairness": ("Fairness", "03", "Compare group outcomes"),
    "explanation": ("Explanation", "04", "Understand the gaps"),
    "recommendation": ("Recommendation", "05", "Plan your next review"),
    "report": ("Report", "06", "Review and export"),
}

FIELDS = [
    ("target", "Ground-truth column", "actual", True),
    ("positive", "Positive label", "1", True),
    ("protected", "Protected columns", "gender,region", True),
    ("reference", "Reference values, in the same order", "Man,Urban", True),
    ("prediction", "Prediction column", "prediction", False),
    ("score", "Positive-class score column", "score", False),
    ("exclude", "Extra baseline exclusions", "prediction,score", False),
]

DEFAULTS = {key: value for key, _, value, _ in FIELDS}
DEFAULTS["model"] = "logistic"
STATUSES = ("Pending", "Reviewed", "Needs investigation")


@contextmanager
def db():
    connection = sqlite3.connect(DATABASE, timeout=5)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def initialize_database():
    with db() as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS audits (
                id TEXT PRIMARY KEY,
                owner_id INTEGER REFERENCES users(id),
                result_json TEXT NOT NULL,
                review_status TEXT NOT NULL DEFAULT 'Pending',
                review_notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(audits)")
        }
        if "owner_id" not in columns:
            connection.execute(
                "ALTER TABLE audits ADD COLUMN owner_id INTEGER REFERENCES users(id)"
            )
        connection.execute("""
            CREATE INDEX IF NOT EXISTS audits_owner_idx ON audits(owner_id)
        """)


initialize_database()


def csrf_token():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_urlsafe(32)
    return session["_csrf"]


@app.context_processor
def template_globals():
    return {"csrf_token": csrf_token, "agents": AGENTS}


@app.before_request
def load_user_and_check_post():
    g.user = None

    if request.endpoint == "static":
        return

    user_id = session.get("user_id")
    if user_id is not None:
        with db() as connection:
            g.user = connection.execute(
                "SELECT id, name, email FROM users WHERE id = ?", (user_id,)
            ).fetchone()

    if request.method == "POST":
        expected = session.get("_csrf")
        submitted = request.form.get("_csrf", "")
        if not expected or not secrets.compare_digest(
            expected.encode("utf-8"), submitted.encode("utf-8")
        ):
            abort(400, description="This form expired. Reload the page and try again.")


@app.after_request
def response_headers(response):
    if request.endpoint != "static":
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    return response


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            return redirect(url_for("login"), code=303)
        return view(*args, **kwargs)
    return wrapped


@app.template_filter("num")
def num(value):
    return "N/A" if value is None else f"{value:.3f}"


def begin_session(user_id):
    session.clear()
    session["user_id"] = user_id
    session.permanent = True


@app.route("/register", methods=["GET", "POST"])
def register():
    if g.user is not None:
        return redirect(url_for("index"))

    name, email, error = "", "", None
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not 1 <= len(name) <= 80:
            error = "Enter a name between 1 and 80 characters."
        elif (
            len(email) > 254 or email.count("@") != 1
            or any(character.isspace() for character in email)
            or not all(email.split("@"))
        ):
            error = "Enter a valid email address."
        elif not 12 <= len(password) <= 128:
            error = "Use a password between 12 and 128 characters."
        else:
            password_hash = generate_password_hash(password)
            try:
                with db() as connection:
                    cursor = connection.execute(
                        "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                        (name, email, password_hash),
                    )
                    user_id = cursor.lastrowid
            except sqlite3.IntegrityError:
                error = "An account already uses that email. Try signing in."
            else:
                begin_session(user_id)
                return redirect(url_for("index"), code=303)

    return render_template(
        "auth.html", mode="register", name=name, email=email, error=error
    ), (400 if error else 200)


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user is not None:
        return redirect(url_for("index"))

    email, error = "", None
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        with db() as connection:
            user = connection.execute(
                "SELECT id, password_hash FROM users WHERE email = ?", (email,)
            ).fetchone()

        if user and len(password) <= 128 and check_password_hash(
            user["password_hash"], password
        ):
            begin_session(user["id"])
            return redirect(url_for("index"), code=303)

        error = "The email or password is incorrect."

    return render_template(
        "auth.html", mode="login", email=email, error=error
    ), (400 if error else 200)


@app.post("/logout")
@login_required
def logout():
    session.clear()
    return redirect(url_for("login"), code=303)


def render_dashboard(form=None, error=None):
    with db() as connection:
        recent = connection.execute("""
            SELECT id, created_at, review_status
            FROM audits WHERE owner_id = ?
            ORDER BY rowid DESC LIMIT 10
        """, (g.user["id"],)).fetchall()

    return render_template(
        "index.html",
        fields=FIELDS,
        form=DEFAULTS if form is None else form,
        recent=recent,
        error=error,
        direction="forward",
    )


@app.route("/", methods=["GET", "POST"])
@login_required
def index():
    if request.method == "GET":
        return render_dashboard()

    form = {key: request.form.get(key, "") for key in DEFAULTS}
    upload = request.files.get("dataset")

    if upload is None or not upload.filename:
        return render_dashboard(form, "Choose a CSV file first."), 400

    try:
        result = orchestrator.run(upload.read(), form)
        payload = json.dumps(result, ensure_ascii=False, allow_nan=False)
    except (ValueError, csv.Error) as exc:
        return render_dashboard(form, str(exc)), 400

    audit_id = uuid4().hex
    with db() as connection:
        connection.execute(
            "INSERT INTO audits (id, owner_id, result_json) VALUES (?, ?, ?)",
            (audit_id, g.user["id"], payload),
        )

    return redirect(
        url_for("agent_page", audit_id=audit_id, agent="data"), code=303
    )


def get_owned_audit(audit_id):
    with db() as connection:
        row = connection.execute("""
            SELECT result_json, review_status, review_notes, created_at
            FROM audits WHERE id = ? AND owner_id = ?
        """, (audit_id, g.user["id"])).fetchone()

    if row is None:
        abort(404, description="This audit is not available in your account.")

    audit = json.loads(row["result_json"])
    audit["review"] = {"status": row["review_status"], "notes": row["review_notes"]}
    audit["created_at"] = row["created_at"]
    return audit


def render_agent(audit_id, agent, audit, error=None):
    order = list(AGENTS)
    index = order.index(agent)
    return render_template(
        "index.html",
        audit_id=audit_id,
        audit=audit,
        agent=agent,
        position=index + 1,
        previous_agent=order[index - 1] if index else None,
        next_agent=order[index + 1] if index + 1 < len(order) else None,
        direction="back" if request.args.get("direction") == "back" else "forward",
        statuses=STATUSES,
        error=error,
    )


@app.get("/audit/<audit_id>/<agent>")
@login_required
def agent_page(audit_id, agent):
    if agent not in AGENTS:
        abort(404)
    return render_agent(audit_id, agent, get_owned_audit(audit_id))


@app.post("/audit/<audit_id>/review")
@login_required
def save_review(audit_id):
    audit = get_owned_audit(audit_id)
    status = request.form.get("status", "Pending")
    notes = request.form.get("notes", "").strip()

    if status not in STATUSES or len(notes) > 2000:
        audit["review"]["notes"] = notes[:2000]
        if status in STATUSES:
            audit["review"]["status"] = status
        return render_agent(
            audit_id, "report", audit,
            "Choose a valid status and use at most 2,000 characters for notes.",
        ), 400

    with db() as connection:
        connection.execute("""
            UPDATE audits SET review_status = ?, review_notes = ?
            WHERE id = ? AND owner_id = ?
        """, (status, notes, audit_id, g.user["id"]))

    flash("Review saved. Downloads will include your saved notes.", "success")
    return redirect(
        url_for("agent_page", audit_id=audit_id, agent="report"), code=303
    )


@app.get("/audit/<audit_id>/download/<kind>")
@login_required
def download(audit_id, kind):
    if kind not in {"pdf", "json"}:
        abort(404)

    audit = get_owned_audit(audit_id)

    if kind == "pdf":
        return send_file(
            make_pdf(audit),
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


@app.errorhandler(400)
@app.errorhandler(404)
@app.errorhandler(413)
def handle_error(error):
    message = (
        "The upload exceeded the 5 MB request limit."
        if error.code == 413 else error.description
    )
    return render_template(
        "base.html", standalone_error=message, direction="forward"
    ), error.code