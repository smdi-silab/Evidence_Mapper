"""G0b's frozen constants (g0b design Decisions 6 to 8): the review page's wording, the
Disagree reasons, the scoring seeds, the thresholds and minimum counts from `gate.md`.

This file is hashed into `data/manifests/g0b/frozen.json`. Changing anything here after the
freeze makes every scored command refuse (a change after the first scored run needs an ADR).
"""

from __future__ import annotations

from enum import StrEnum

# --- the review (gate.md Metrics, Definitions; quoted word for word) ---

DEFINITIONS: dict[str, str] = {
    "Agree": "this is a proposition of this kind, stated in this sentence.",
    "Disagree": (
        "it isn't a proposition (rubric §2.1), it's the wrong kind (§2.2), it isn't stated in "
        "this sentence, or it repeats another proposition listed on the same sentence."
    ),
    "Missing": (
        "a proposition stated in this sentence isn't listed. The lead marks once per missing "
        "proposition, with a kind."
    ),
    "Splitting": (
        "One listed proposition that should be two (§2.3) is Agree on the listed one and "
        "Missing for the other. Two listed propositions that should be one is Agree on one "
        "and Disagree on the extra."
    ),
}


class Mark(StrEnum):
    agree = "agree"
    disagree = "disagree"


class Reason(StrEnum):
    """Optional, one per Disagree mark (gate.md, Disagree reasons). Reported, not scored."""

    not_a_proposition = "not a proposition"
    wrong_kind = "wrong kind"
    wrong_sentence = "wrong sentence"
    repeat = "repeat on this sentence"
    other = "other"


D_DEFINITION = (
    "v1: (Disagree marks + Missing marks) / (reader A's anchor propositions + Missing marks), "
    "pooled over the anchor"
)

# --- readers (ADR 0020; exact model IDs are recorded per read) ---

READERS = {"a": "opus", "b": "sonnet"}
REVIEWED_READER = "a"

# --- scoring (gate.md Intervals; fixed before any scored run) ---

U2_MATCHING = "sum over (sentence, kind) of min(count_A, count_B); statements not compared"
BOOTSTRAP_B = 10_000
BOOTSTRAP_SEED_A = 20261219
BOOTSTRAP_SEED_D = 20261220
SHUFFLE_PERMUTATIONS = 1_000
SHUFFLE_SEED = 20261221

# --- thresholds and minimums (gate.md Pass threshold; Minimum counts) ---

A_LOWER_MIN = 0.70  # lower bound of the 95% interval
V_MIN = 0.99  # observed, pooled over the scored runs
D_MAX = 0.10  # point estimate
A_MIN_POSITIVES = 100  # reader A + reader B
A_COMMENTS = 30  # every dev30 comment read validly by both readers
V_MIN_CALLS = 150
D_MIN_PROPOSITIONS = 150  # D's denominator
D_MIN_COMMENTS = 10  # with both strata present
LONG_COMMENTS = ("EPA-HQ-OW-2023-0222-0313", "EPA-HQ-OW-2023-0222-0338")  # reported apart (A)
