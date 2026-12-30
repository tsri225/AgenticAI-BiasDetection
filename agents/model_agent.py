import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler


class ModelAgent:
    def run(self, frame, y, config):
        if config["prediction"]:
            predicted = frame[config["prediction"]].eq(config["positive"]).to_numpy(dtype=int)
            scores = None

            if config["score"]:
                scores = pd.to_numeric(
                    frame[config["score"]], errors="coerce"
                ).to_numpy(dtype=float)

                if not (np.isfinite(scores).all() and ((scores >= 0) & (scores <= 1)).all()):
                    raise ValueError("Scores must be finite numbers from 0 to 1.")

            mode = "Uploaded predictions"
            features = []
        else:
            predicted, scores, mode, features = self._baseline(frame, y, config)

        metrics = {
            "Accuracy": float(accuracy_score(y, predicted)),
            "Precision": float(precision_score(y, predicted)) if predicted.any() else None,
            "Recall": float(recall_score(y, predicted)),
            "F1": float(f1_score(y, predicted)),
            "ROC AUC": float(roc_auc_score(y, scores)) if scores is not None else None,
        }

        return predicted, {
            "mode": mode,
            "metrics": metrics,
            "features": features,
        }

    def _baseline(self, frame, y, config):
        excluded = [config["target"], *config["protected"], *config["exclude"]]
        features = frame.drop(
            columns=list(dict.fromkeys(excluded)), errors="ignore"
        ).dropna(axis=1, how="all").copy()

        if features.empty:
            raise ValueError("No baseline features remain after exclusions.")

        numeric = []
        categorical = []

        for column in features.columns:
            parsed = pd.to_numeric(features[column], errors="coerce")
            if parsed.notna().sum() == features[column].notna().sum():
                if not np.isfinite(parsed.dropna().to_numpy(dtype=float)).all():
                    raise ValueError(f"Numeric feature '{column}' contains an infinite value.")
                features[column] = parsed
                numeric.append(column)
            else:
                features[column] = features[column].fillna("(missing)")
                categorical.append(column)

        folds = min(5, int(np.bincount(y).min()))
        if folds < 2:
            raise ValueError("A baseline needs at least two rows in each target class.")

        transformations = []
        if numeric:
            transformations.append((
                "numeric",
                make_pipeline(SimpleImputer(strategy="median"), StandardScaler()),
                numeric,
            ))
        if categorical:
            transformations.append((
                "categorical",
                OneHotEncoder(handle_unknown="ignore", max_categories=50),
                categorical,
            ))

        estimators = {
            "logistic": ("Logistic regression", LogisticRegression(max_iter=1000)),
            "forest": (
                "Random forest",
                RandomForestClassifier(n_estimators=100, random_state=42, min_samples_leaf=2),
            ),
        }
        name, estimator = estimators[config["model"]]
        pipeline = make_pipeline(ColumnTransformer(transformations), estimator)
        cv = StratifiedKFold(n_splits=folds, shuffle=True, random_state=42)
        scores = cross_val_predict(pipeline, features, y, cv=cv, method="predict_proba")[:, 1]
        predicted = (scores >= 0.50).astype(int)

        return (
            predicted,
            scores,
            f"{name} · {folds}-fold out-of-fold predictions · threshold 0.50",
            list(features.columns),
        )