"""G1r's frozen constants (g1r-qwen-review design Decision 1): the review page's wording, the
Disagree reasons, the inputs and their hashes, the D definition, the bootstrap, the run-agreement
formula, the threshold and the minimum counts from `gate.md`.

This file is hashed into `data/manifests/g1r/frozen.json`. Changing anything here after the
freeze makes `g1r review` and `g1r score` refuse (a change after the review starts needs an ADR).

The page wording is copied from G0b's constants, not imported, so that G1r's freeze covers
exactly what the lead sees.
"""

from __future__ import annotations

# --- the review (gate.md Metrics, Definitions; G0b's wording, copied) ---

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

# Optional, one per Disagree mark (gate.md, Disagree reasons). The page validates against
# G0b's `Reason` enum, which holds the same values (checked by a test).
REASONS: tuple[str, ...] = (
    "not a proposition",
    "wrong kind",
    "wrong sentence",
    "repeat on this sentence",
    "other",
)

PAGE_TITLE = "Review (memoryless U2)"  # no model or reader name (stop criterion 3)
INSTRUCTIONS = "docs/g1r/lead-review.md"
HELP = (
    "Mark every proposition <b>Agree</b> or <b>Disagree</b> (keys A and D; J and K move). "
    "After Disagree you may pick a reason. Press <b>+ Missing claim</b> or <b>+ Missing "
    "recommendation</b> once for each proposition a sentence states that isn't listed. "
    "<b>Next comment</b> (and →) works once every proposition on the screen has a mark, and "
    "marks the comment done. Every click is saved. Instructions: "
    f"<code>{INSTRUCTIONS}</code>."
)

# --- inputs (gate.md Stage and inputs) ---

SPLIT_ID = "EPA-HQ-OW-2023-0222.v1.split1"
DEV30_SET = "dev30"
EXCLUDED = ("EPA-HQ-OW-2023-0222-0313", "EPA-HQ-OW-2023-0222-0338")  # the long reports
N_COMMENTS = 28

RUN_ID = "run-20261219T030906Z-g0b-qwen3-32b-u2m-run1"  # the run reviewed
COMPARISON_RUN_IDS = (
    "run-20261219T031242Z-g0b-qwen3-32b-u2m-run2",
    "run-20261219T031633Z-g0b-qwen3-32b-u2m-run3",
)  # run agreement only
MANIFEST_SHA256 = "079727f2ddd6c3a4d8d0bd07d0ce458bfaf6472adbaf91f842009ae3213e5d00"
OUTPUTS_SHA256 = "46899e1271453f9bfeccd7fcb584eb17677e0c6918299498e2862ccb1956d96b"
GRIDS_SHA256 = "a34775eb960338b119207cda3f638082b6aff8682b205485270b44ff3aa677b0"
G0B_FROZEN_SHA256 = "744ea94e08e32643443d44a238ac4704f41f5bf86b10665aa89837c57d17732b"

# --- scoring (gate.md Definitions) ---

D_DEFINITION = (
    "v1: (Disagree marks + Missing marks) / (the model's propositions on the 28 comments + "
    "Missing marks), pooled"
)
BOOTSTRAP_B = 10_000
BOOTSTRAP_SEED = 20261224
RUN_AGREEMENT = (
    "2 * sum over (sentence, kind) of min(count_run1, count_runN) / (run 1's + run N's "
    "propositions), on the 28 comments; statements not compared"
)

# --- threshold and minimums (gate.md Pass threshold; Minimum counts) ---

D_MAX = 0.10  # point estimate
D_MIN_PROPOSITIONS = 150  # D's denominator
D_MIN_COMMENTS_REVIEWED = 28  # every comment opened and marked done
D_MIN_COMMENTS_WITH = 20  # with at least one proposition or Missing mark
TIMEBOX = "2027-01-31"  # stop criterion 5
