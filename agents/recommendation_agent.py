class RecommendationAgent:
    def run(self, groups, model_result):
        recommendations = [
            "Review how labels were collected and whether the audit data represents the intended population."
        ]

        if len(groups) == 1:
            recommendations.append(
                "Add records from at least one other relevant group before making between-group comparisons."
            )

        if any(group["n"] < 30 for group in groups):
            recommendations.append(
                "At least one group has fewer than 30 records. Collect more evidence and "
                "estimate uncertainty before relying on its observed rates."
            )

        if any(
            min(group["tp"] + group["fn"], group["fp"] + group["tn"]) < 10
            for group in groups
        ):
            recommendations.append(
                "At least one group has fewer than 10 actual positives or negatives. "
                "Inspect those class counts before interpreting error-rate gaps."
            )

        low_ratios = [
            group["name"] for group in groups
            if not group["reference"] and group["ratio"] is not None and group["ratio"] < 0.80
        ]
        if low_ratios:
            recommendations.append(
                "Selection ratio below the 0.80 screening threshold: "
                + ", ".join(low_ratios)
                + ". Investigate the context; this flag does not establish discrimination."
            )

        if any(
            not group["reference"] and group["eod"] is not None and abs(group["eod"]) >= 0.10
            for group in groups
        ):
            recommendations.append(
                "An observed true-positive-rate gap is at least 10 percentage points. "
                "Review false-negative examples and whether labels are comparable across groups."
            )

        if model_result["features"]:
            recommendations.append(
                "Review baseline features for proxy variables and data leakage. "
                "Before proposing a change, compare alternatives on independent evaluation data."
            )
        else:
            recommendations.append(
                "Verify that uploaded predictions come from held-out or out-of-fold evaluation. "
                "If you need to explain feature influence, obtain access to the underlying model."
            )

        return recommendations