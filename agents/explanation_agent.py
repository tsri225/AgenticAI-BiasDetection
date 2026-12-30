class ExplanationAgent:
    def run(self, groups):
        reference = next(group for group in groups if group["reference"])
        comparisons = [group for group in groups if not group["reference"]]

        if not comparisons:
            return ["Only the reference group is present. No between-group gap can be calculated."]

        labels = {
            "dpd": "positive prediction rate",
            "eod": "true-positive rate",
            "fprd": "false-positive rate",
        }
        findings = []

        for key, label in labels.items():
            comparable = [group for group in comparisons if group[key] is not None]
            unavailable = len(comparisons) - len(comparable)

            if comparable:
                group = max(comparable, key=lambda row: abs(row[key]))
                gap = group[key] * 100
                findings.append(
                    f"Largest observed {label} gap: {group['name']} "
                    f"(n={group['n']}) vs {reference['name']} (n={reference['n']}): "
                    f"{gap:+.1f} percentage points."
                )

            if unavailable:
                findings.append(
                    f"{label.capitalize()} could not be compared for {unavailable} "
                    f"group(s) because a required denominator was zero."
                )

        return findings