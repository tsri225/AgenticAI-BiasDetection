import csv
import random
from pathlib import Path


rng = random.Random(42)
destination = Path(__file__).with_name("demo.csv")

with destination.open("w", newline="", encoding="utf-8") as file:
    writer = csv.writer(file)
    writer.writerow([
        "experience", "assessment", "gender", "region",
        "actual", "prediction", "score",
    ])

    for gender in ("Man", "Woman"):
        for region in ("Urban", "Rural"):
            for _ in range(60):
                experience = rng.randint(1, 15)
                assessment = rng.randint(32, 99)
                signal = assessment + 2 * experience
                actual = int(signal + rng.gauss(0, 10) > 78)

                score = (signal - 35) / 86
                if gender == "Woman":
                    score -= 0.16
                if region == "Rural":
                    score -= 0.07

                score = round(max(0, min(1, score)), 4)
                prediction = int(score >= 0.50)

                writer.writerow([
                    experience, assessment, gender, region,
                    actual, prediction, score,
                ])

print(f"Created {destination.name}")