import math


def pass_at_k(n: int, c: int, k: int) -> float:
    """Несмещённая оценка из урока: 1 - C(n-c, k) / C(n, k), если k <= n-c, иначе 1."""
    if n <= 0 or k <= 0 or c < 0 or c > n:
        return 0.0
    if k > n - c:
        return 1.0
    return 1.0 - math.comb(n - c, k) / math.comb(n, k)


def confusion(pairs: list[tuple[bool, bool]]) -> dict[str, float]:
    tp = fp = tn = fn = 0
    for gold, predicted in pairs:
        if predicted and gold:
            tp += 1
        elif predicted and not gold:
            fp += 1
        elif not predicted and not gold:
            tn += 1
        else:
            fn += 1
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if precision + recall else 0.0
    total = tp + tn + fp + fn
    accuracy = (tp + tn) / total if total else 0.0
    return {
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "accuracy": accuracy,
        "precision": precision,
        "recall": recall,
        "f1": f1,
    }


def phrases_present(text: str, phrases: list[str]) -> bool:
    folded = text.casefold()
    return all(phrase.casefold() in folded for phrase in phrases)


def mean_pass_at_1(successes: list[bool]) -> float:
    if not successes:
        return 0.0
    scores = [pass_at_k(1, 1 if ok else 0, 1) for ok in successes]
    return sum(scores) / len(scores)
