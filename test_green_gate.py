"""Unit tests for the strict green gate (green_pair_is_high).

Business rule: an item stays green (VERIFIED) only if BOTH models that agreed
on the FINAL code have confidence == "high". The losing model's confidence is
ignored. Anything else (medium / low / empty) → yellow.
"""

from pipeline_runner import green_pair_is_high


# ── "Classifier + Verifier" / fallback pair = (classify, verify) ──

def test_classifier_verifier_high_high_true():
    assert green_pair_is_high("Match: Classifier + Verifier: 6302310009", "high", "high", None) is True


def test_classifier_verifier_high_medium_false():
    assert green_pair_is_high("Match: Classifier + Verifier: X", "high", "medium", None) is False


def test_classifier_verifier_medium_medium_false():
    assert green_pair_is_high("Match: Classifier + Verifier: X", "medium", "medium", None) is False


def test_classifier_verifier_medium_high_false():
    assert green_pair_is_high("Match: Classifier + Verifier: X", "medium", "high", None) is False


def test_classifier_verifier_empty_false():
    assert green_pair_is_high("Match: Classifier + Verifier: X", "", "", None) is False


def test_classifier_verifier_low_high_false():
    assert green_pair_is_high("Match: Classifier + Verifier: X", "low", "high", None) is False


def test_fallback_no_keyword_uses_classify_verify():
    assert green_pair_is_high("some other comment", "high", "high", "medium") is True
    assert green_pair_is_high("some other comment", "high", "medium", "high") is False


# ── "Classifier + Decider" pair = (classify, arbiter), verify ignored ──

def test_classifier_decider_high_high_true():
    # losing verify is "low" but must NOT matter
    assert green_pair_is_high("Match: Classifier + Decider: X (Verifier: Y)", "high", "low", "high") is True


def test_classifier_decider_medium_classify_false():
    # classify=medium → false even though losing verify=high
    assert green_pair_is_high("Match: Classifier + Decider: X (Verifier: Y)", "medium", "high", "high") is False


def test_classifier_decider_medium_arbiter_false():
    assert green_pair_is_high("Match: Classifier + Decider: X", "high", "high", "medium") is False


# ── "Verifier + Decider" pair = (verify, arbiter), classify ignored ──

def test_verifier_decider_high_high_true():
    # losing classify is "low" but must NOT matter
    assert green_pair_is_high("Match: Verifier + Decider: X (Classifier: Y)", "low", "high", "high") is True


def test_verifier_decider_medium_verify_false():
    assert green_pair_is_high("Match: Verifier + Decider: X", "high", "medium", "high") is False


def test_verifier_decider_arbiter_none_false():
    assert green_pair_is_high("Match: Verifier + Decider: X", "high", "high", None) is False


# ── case / whitespace normalization ──

def test_case_insensitive_and_strip():
    assert green_pair_is_high("Match: Classifier + Verifier: X", " HIGH ", "High", None) is True
