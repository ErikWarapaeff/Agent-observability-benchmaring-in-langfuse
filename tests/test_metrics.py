from catalog import SENTIMENT_ROWS, STUB_SENTIMENT
from metrics import confusion, mean_pass_at_1, pass_at_k


def test_pass_at_k_matches_the_lesson_formula():
    assert pass_at_k(10, 6, 1) == 0.6
    assert pass_at_k(1, 1, 1) == 1.0
    assert pass_at_k(1, 0, 1) == 0.0
    assert pass_at_k(5, 5, 2) == 1.0


def test_sentiment_stub_matches_notebook_f1():
    pairs = [(gold, STUB_SENTIMENT[text]) for text, gold in SENTIMENT_ROWS]
    stats = confusion(pairs)
    assert round(stats["accuracy"], 2) == 0.84
    assert round(stats["precision"], 2) == 0.89
    assert round(stats["recall"], 2) == 0.80
    assert round(stats["f1"], 2) == 0.84
    assert stats["tp"] == 8
    assert stats["fp"] == 1
    assert stats["fn"] == 2
    assert stats["tn"] == 8


def test_mean_pass_at_1_counts_failures():
    assert mean_pass_at_1([True, False]) == 0.5
