import csv

from agents.data_agent import DataAgent
from agents.explanation_agent import ExplanationAgent
from agents.fairness_agent import FairnessAgent
from agents.model_agent import ModelAgent
from agents.recommendation_agent import RecommendationAgent
from agents.report_agent import ReportAgent


def split_fields(value):
    if not value.strip():
        return []
    return [part.strip() for part in next(csv.reader([value], strict=True))]


class AuditOrchestrator:
    def __init__(self):
        self.data = DataAgent()
        self.model = ModelAgent()
        self.fairness = FairnessAgent()
        self.explanation = ExplanationAgent()
        self.recommendation = RecommendationAgent()
        self.report = ReportAgent()

    def run(self, raw, form):
        config = {
            "target": form.get("target", "").strip(),
            "positive": form.get("positive", "").strip(),
            "protected": split_fields(form.get("protected", "")),
            "reference": split_fields(form.get("reference", "")),
            "prediction": form.get("prediction", "").strip(),
            "score": form.get("score", "").strip(),
            "model": form.get("model", "logistic"),
            "exclude": split_fields(form.get("exclude", "")),
        }

        if not config["target"] or not config["positive"]:
            raise ValueError("Enter both the target column and the positive label.")
        if not 1 <= len(config["protected"]) <= 3 or not all(config["protected"]):
            raise ValueError("Select one to three nonempty protected columns.")
        if len(config["reference"]) != len(config["protected"]) or not all(config["reference"]):
            raise ValueError("Enter one reference value for each protected column, in the same order.")
        if config["score"] and not config["prediction"]:
            raise ValueError("Clear the score field or provide an uploaded prediction column.")
        if config["model"] not in ("logistic", "forest"):
            raise ValueError("Choose a supported baseline model.")

        review_status = form.get("review_status", "Pending")
        review_notes = form.get("review_notes", "").strip()
        if review_status not in ("Pending", "Reviewed", "Needs investigation"):
            raise ValueError("Select a valid review status.")
        if len(review_notes) > 2000:
            raise ValueError("Reviewer notes must be 2,000 characters or fewer.")

        trace = []

        frame, actual, profile = self.data.run(raw, config)
        trace.append(f"Data Agent: validated {profile['rows']} rows.")

        fingerprint = form.get("fingerprint", "")
        if fingerprint and fingerprint != profile["sha256"]:
            raise ValueError("Export requires the same CSV used in the displayed audit.")

        predicted, model = self.model.run(frame, actual, config)
        trace.append("Model Agent: " + model["mode"])

        groups = self.fairness.run(frame, actual, predicted, config)
        trace.append(f"Fairness Agent: calculated metrics for {len(groups)} observed group(s).")

        explanations = self.explanation.run(groups)
        trace.append("Explanation Agent: summarized the largest comparable gaps.")

        recommendations = self.recommendation.run(groups, model)
        trace.append("Recommendation Agent: generated review actions without applying changes.")

        trace.append("Report Agent: assembled the audit and attached the review record.")
        return self.report.run({
            "settings": config,
            "data": profile,
            "model": model,
            "groups": groups,
            "explanations": explanations,
            "recommendations": recommendations,
            "trace": trace,
        }, review_status, review_notes)