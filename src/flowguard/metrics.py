"""Small honest metrics for the offline evaluation."""

from __future__ import annotations


def precision_recall_f1(
    y_true: list[bool], y_pred: list[bool]
) -> dict[str, float | int]:
    if len(y_true) != len(y_pred):
        raise ValueError("y_true and y_pred must have the same length")
    tp = sum(1 for t, p in zip(y_true, y_pred) if t and p)
    fp = sum(1 for t, p in zip(y_true, y_pred) if not t and p)
    fn = sum(1 for t, p in zip(y_true, y_pred) if t and not p)
    tn = sum(1 for t, p in zip(y_true, y_pred) if not t and not p)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision + recall
        else 0.0
    )
    return {
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
    }


def mape(actual: list[float], predicted: list[float]) -> float:
    """Mean absolute percentage error, as a percentage (e.g. 9.4 = 9.4%)."""
    if len(actual) != len(predicted) or not actual:
        raise ValueError("actual and predicted must be non-empty and aligned")
    terms = [
        abs(a - p) / a for a, p in zip(actual, predicted) if a != 0
    ]
    if not terms:
        raise ValueError("all actual values are zero")
    return round(100.0 * sum(terms) / len(terms), 2)


def mae(actual: list[float], predicted: list[float]) -> float:
    if len(actual) != len(predicted) or not actual:
        raise ValueError("actual and predicted must be non-empty and aligned")
    return round(
        sum(abs(a - p) for a, p in zip(actual, predicted)) / len(actual), 2
    )
