# FairLens — Agentic AI for Bias Detection

FairLens is a Flask web application for auditing fairness in tabular binary classification. Upload a CSV, compare predictions across protected groups, and review the findings before exporting a report.

The application uses six specialized, deterministic Python agents coordinated by an orchestrator. It does not require an LLM or an external AI API key.

## Features

- Account registration and sign-in, with a separate audit history for each user.
- CSV validation and data profiling.
- Evaluation of uploaded predictions or a temporary Logistic Regression or Random Forest baseline.
- Intersectional comparisons across up to three protected columns.
- Separate agent pages with animated Previous and Next navigation.
- Interactive charts for positive prediction rate, true-positive rate, and false-positive rate.
- Saved reviewer notes and downloadable PDF reports with charts, plus JSON exports.

## Six-agent workflow

| Agent | Role |
|---|---|
| Data | Validates the CSV, profiles missing values and label balance, and records the file fingerprint. |
| Model | Evaluates supplied predictions or trains a temporary baseline using out-of-fold predictions. |
| Fairness | Calculates group rates, disparities relative to a selected reference group, and confusion-matrix counts. |
| Explanation | Summarizes the largest observed gaps and explains when a comparison is unavailable. |
| Recommendation | Flags findings that need human review, such as small groups or low selection ratios. |
| Report | Presents the audit, charts, and saved reviewer notes for export. |

## Run locally

Use Python 3.12. Open the project folder in VS Code, then run these commands in the PowerShell terminal:

```powershell
py -3.12 -m venv .venv312
.\.venv312\Scripts\python.exe -m pip install -r requirements.txt
.\.venv312\Scripts\python.exe make_demo.py
.\.venv312\Scripts\python.exe -m flask --app app run
```

If `.venv312` already exists, skip the first command. If the synthetic `demo.csv` is already present, you can skip `make_demo.py`.

Open `http://127.0.0.1:5000` in your browser. To stop the server, press `Ctrl + C` in the terminal.

## Try a demo audit

1. Create a local account and sign in.
2. Upload `demo.csv` and keep the default settings: target `actual`, positive label `1`, protected columns `gender,region`, and reference values `Man,Urban`.
3. Click **Run audit**. Use **Previous**, **Next**, or the sidebar to move between agents without uploading the file again.
4. On the Fairness page, switch between the three rate charts. In the metrics table, a gap of `-0.10` means the group’s rate was 10 percentage points below the reference.
5. On the Report page, save your review before downloading the PDF or JSON. Exports use the last saved review.

To try baseline mode, clear the Prediction and Score fields and keep `prediction,score` in Extra baseline exclusions when using the demo CSV. This prevents those columns from being used as baseline features.

## Project structure

```text
app.py                 Flask routes, authentication, and SQLite storage
orchestrator.py         Coordinates the six audit agents
agents/                 Data, Model, Fairness, Explanation, Recommendation, Report
report_charts.py        PDF report and chart generation
templates/              Login, registration, upload, and agent pages
static/                 Styles, animations, and chart controls
make_demo.py            Synthetic dataset generator
demo.csv                Synthetic example dataset
requirements.txt        Python dependencies
.gitignore              Files and folders excluded from Git
```

## Data and privacy

FairLens stores account records, audit results, and saved reviewer notes in a local SQLite database. FairLens processes the uploaded CSV to run the audit. It does not retain the original CSV in its database, but it does retain derived results, including group labels and metrics, plus any saved reviewer notes. Use synthetic or non-sensitive data when demonstrating the app. The app creates `instance/fairlens.sqlite3` and `instance/session.key` locally; keep `instance/` in `.gitignore`. Do not commit real datasets, account databases, session keys, or private audit exports.

This is a local research prototype. Observed disparities do not establish their causes or prove discrimination, and the app does not apply mitigation automatically. The local login is not intended for public production deployment.