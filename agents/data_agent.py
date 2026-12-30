import csv
import hashlib
import io

import pandas as pd


class DataAgent:
    def run(self, raw, config):
        if not raw:
            raise ValueError("Upload a nonempty CSV file.")

        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError("Save the CSV as UTF-8 and upload it again.") from exc

        reader = csv.reader(io.StringIO(text), strict=True)
        headers = [header.strip() for header in next(reader, [])]

        if not headers or any(not header for header in headers):
            raise ValueError("The CSV must have a nonempty name for every column.")
        if len(set(headers)) != len(headers):
            raise ValueError("CSV column names must be unique.")
        if len(headers) > 100:
            raise ValueError("This prototype accepts at most 100 columns.")

        rows = []
        for row in reader:
            if not row:
                continue
            if len(row) != len(headers):
                raise ValueError(f"CSV line {reader.line_num} has the wrong number of fields.")
            rows.append([value.strip() or None for value in row])
            if len(rows) > 10000:
                raise ValueError("This prototype accepts at most 10,000 rows.")

        if len(rows) < 2:
            raise ValueError("The CSV must have at least two data rows.")

        frame = pd.DataFrame(rows, columns=headers)
        roles = [config["target"], *config["protected"]]
        roles += [config[key] for key in ("prediction", "score") if config[key]]

        if len(set(roles)) != len(roles):
            raise ValueError("Each selected audit role must use a different column.")

        missing_columns = [column for column in roles if column not in frame.columns]
        if missing_columns:
            raise ValueError("Columns not found: " + ", ".join(missing_columns))

        if frame[roles].isna().any().any():
            raise ValueError("The selected target, protected, prediction, and score columns cannot contain blanks.")

        labels = set(frame[config["target"]])
        positive = config["positive"]

        if len(labels) != 2 or positive not in labels:
            raise ValueError("The target must have exactly two labels, one matching the positive label.")

        if config["prediction"] and not set(frame[config["prediction"]]).issubset(labels):
            raise ValueError("Prediction values must use the same labels as the target.")

        y = frame[config["target"]].eq(positive).to_numpy(dtype=int)

        profile = {
            "rows": len(frame),
            "columns": len(headers),
            "positive_rows": int(y.sum()),
            "negative_rows": int(len(y) - y.sum()),
            "missing_by_column": {
                str(column): int(count) for column, count in frame.isna().sum().items()
            },
            "sha256": hashlib.sha256(raw).hexdigest(),
        }

        return frame, y, profile