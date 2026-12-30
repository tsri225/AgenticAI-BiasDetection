from collections import defaultdict


def rate(numerator, denominator):
    return float(numerator / denominator) if denominator else None


class FairnessAgent:
    def run(self, frame, y, predicted, config):
        positions = defaultdict(list)

        for index, key in enumerate(
            frame[config["protected"]].itertuples(index=False, name=None)
        ):
            positions[key].append(index)

        reference = tuple(config["reference"])

        if reference not in positions:
            examples = [" / ".join(key) for key in sorted(positions)[:6]]
            raise ValueError(
                "The reference group was not found. Observed examples: "
                + "; ".join(examples)
            )
        if len(positions) > 50:
            raise ValueError("Choose protected columns with at most 50 observed combinations.")

        groups = []

        for key, indexes in sorted(positions.items()):
            actual = y[indexes]
            guess = predicted[indexes]
            tp = int(((actual == 1) & (guess == 1)).sum())
            tn = int(((actual == 0) & (guess == 0)).sum())
            fp = int(((actual == 0) & (guess == 1)).sum())
            fn = int(((actual == 1) & (guess == 0)).sum())

            groups.append({
                "values": list(key),
                "name": " / ".join(key),
                "reference": key == reference,
                "n": len(indexes),
                "tp": tp,
                "tn": tn,
                "fp": fp,
                "fn": fn,
                "ppr": rate(tp + fp, len(indexes)),
                "tpr": rate(tp, tp + fn),
                "fpr": rate(fp, fp + tn),
            })

        ref = next(group for group in groups if group["reference"])

        for group in groups:
            for difference, metric in (("dpd", "ppr"), ("eod", "tpr"), ("fprd", "fpr")):
                value = group[metric]
                baseline = ref[metric]
                group[difference] = (
                    value - baseline if value is not None and baseline is not None else None
                )

            group["ratio"] = rate(group["ppr"], ref["ppr"])

        return groups