"""Agreement between two annotators (spec 006, FR-4 and FR-8; rubric §5; AM-03).

Every figure keeps its numerator and denominator. Outputs hold IDs and numbers only.

Pass 1 (FR-4): occurrences matched per comment with the AM-02 rule (match.py).
- Span F1 = 2·matched / (|A| + |B|), overall and per kind (per-kind F1 matches within that
  kind only).
- On matched pairs: kind agreement, evidence-status agreement (raw and four-way κ), primary
  issue agreement.
- Errors, with A as the reference: occurrences only A or only B marked; a *merge* is one B
  occurrence that is a candidate for two or more A occurrences; a *split* is one A occurrence
  with two or more B candidates (design §6.1).

Cohen's κ = (p_o − p_e)/(1 − p_e), with the large-sample standard error of Fleiss, Cohen and
Everitt (1969). The interval treats items as independent, which pairs sharing groups are not
(AM-11), so it is too narrow; the report says so.
"""

import math
from collections import Counter, defaultdict
from collections.abc import Sequence

from pydantic import BaseModel

from evidence_mapper.annotate.match import assign, candidate, candidates, page_tokens, span_tokens
from evidence_mapper.annotate.models import (
    EvidenceStatus,
    Kind,
    Occurrence,
    PairLabel,
    PairLabelRecord,
)

Z95 = 1.959963984540054


class Ratio(BaseModel):
    x: int
    n: int

    @property
    def value(self) -> float | None:
        return self.x / self.n if self.n else None


class Kappa(BaseModel):
    n: int
    categories: list[str]
    observed: Ratio
    expected: float | None
    kappa: float | None
    se: float | None
    ci_low: float | None
    ci_high: float | None
    confusion: list[list[int]]  # rows: annotator A, columns: annotator B, in `categories` order
    method: str = (
        "Cohen's kappa; 95% interval from the large-sample SE of Fleiss, Cohen and "
        "Everitt (1969), kappa ± 1.96·SE, clipped to [−1, 1]"
    )


def cohen_kappa(pairs: Sequence[tuple[str, str]], categories: Sequence[str]) -> Kappa:
    cats = list(categories)
    idx = {c: i for i, c in enumerate(cats)}
    k = len(cats)
    table = [[0] * k for _ in range(k)]
    for a, b in pairs:
        table[idx[a]][idx[b]] += 1
    n = len(pairs)
    agree = sum(table[i][i] for i in range(k))
    if n == 0:
        return Kappa(
            n=0,
            categories=cats,
            observed=Ratio(x=0, n=0),
            expected=None,
            kappa=None,
            se=None,
            ci_low=None,
            ci_high=None,
            confusion=table,
        )
    p = [[table[i][j] / n for j in range(k)] for i in range(k)]
    row = [sum(p[i]) for i in range(k)]
    col = [sum(p[i][j] for i in range(k)) for j in range(k)]
    po = agree / n
    pe = sum(row[i] * col[i] for i in range(k))
    if math.isclose(pe, 1.0):
        kappa = se = lo = hi = None
    else:
        kappa = (po - pe) / (1 - pe)
        first = sum(p[i][i] * (1 - (row[i] + col[i]) * (1 - kappa)) ** 2 for i in range(k))
        second = (1 - kappa) ** 2 * sum(
            p[i][j] * (col[i] + row[j]) ** 2 for i in range(k) for j in range(k) if i != j
        )
        third = (kappa - pe * (1 - kappa)) ** 2
        var = max(0.0, (first + second - third) / (n * (1 - pe) ** 2))
        se = math.sqrt(var)
        lo, hi = max(-1.0, kappa - Z95 * se), min(1.0, kappa + Z95 * se)
    return Kappa(
        n=n,
        categories=cats,
        observed=Ratio(x=agree, n=n),
        expected=pe,
        kappa=kappa,
        se=se,
        ci_low=lo,
        ci_high=hi,
        confusion=table,
    )


# Pass 1


class Match(BaseModel):
    comment_id: str
    a: str
    b: str
    jaccard: float
    containment: bool


class OneToMany(BaseModel):
    comment_id: str
    one: str
    many: list[str]


class KindF1(BaseModel):
    n_a: int
    n_b: int
    matched: int

    @property
    def f1(self) -> Ratio:
        return Ratio(x=2 * self.matched, n=self.n_a + self.n_b)


class Pass1Agreement(BaseModel):
    annotator_a: str
    annotator_b: str
    comments: list[str]
    overall: KindF1
    per_kind: dict[Kind, KindF1]
    matches: list[Match]
    kind_agreement: Ratio
    evidence_status: Kappa
    issue_agreement: Ratio
    only_a: list[tuple[str, str]]
    only_b: list[tuple[str, str]]
    merges: list[OneToMany]  # one B occurrence over two or more A occurrences
    splits: list[OneToMany]  # one A occurrence with two or more B candidates


def _match_comment(
    occ_a: list[Occurrence],
    occ_b: list[Occurrence],
    tokens: dict[tuple[str, int], list[int]],
) -> list[Match]:
    ta = [span_tokens(o.spans, tokens) for o in occ_a]
    tb = [span_tokens(o.spans, tokens) for o in occ_b]
    chosen = assign(candidates(ta, tb), len(ta), len(tb))
    return [
        Match(
            comment_id=occ_a[c.i].comment_id,
            a=occ_a[c.i].occurrence_id,
            b=occ_b[c.j].occurrence_id,
            jaccard=round(c.jaccard, 6),
            containment=c.containment,
        )
        for c in chosen
    ]


def pass1_agreement(
    a: list[Occurrence],
    b: list[Occurrence],
    pages: dict[str, dict[tuple[str, int], str]],
    *,
    annotator_a: str,
    annotator_b: str,
) -> Pass1Agreement:
    """`pages` holds each comment's frozen page texts (in memory only; never written)."""
    by_a: dict[str, list[Occurrence]] = defaultdict(list)
    by_b: dict[str, list[Occurrence]] = defaultdict(list)
    for o in sorted(a, key=lambda o: o.occurrence_id):
        by_a[o.comment_id].append(o)
    for o in sorted(b, key=lambda o: o.occurrence_id):
        by_b[o.comment_id].append(o)
    comments = sorted(set(by_a) | set(by_b) | set(pages))
    tokens = {cid: page_tokens(pages.get(cid, {})) for cid in comments}

    matches: list[Match] = []
    per_kind = {k: KindF1(n_a=0, n_b=0, matched=0) for k in Kind}
    merges: list[OneToMany] = []
    splits: list[OneToMany] = []
    for cid in comments:
        oa, ob = by_a.get(cid, []), by_b.get(cid, [])
        matches.extend(_match_comment(oa, ob, tokens[cid]))
        for k in Kind:
            ka = [o for o in oa if o.kind == k]
            kb = [o for o in ob if o.kind == k]
            per_kind[k] = KindF1(
                n_a=per_kind[k].n_a + len(ka),
                n_b=per_kind[k].n_b + len(kb),
                matched=per_kind[k].matched + len(_match_comment(ka, kb, tokens[cid])),
            )
        ta = [span_tokens(o.spans, tokens[cid]) for o in oa]
        tb = [span_tokens(o.spans, tokens[cid]) for o in ob]
        for j, t in enumerate(tb):
            hits = [oa[i].occurrence_id for i, s in enumerate(ta) if candidate(s, t)]
            if len(hits) >= 2:
                merges.append(OneToMany(comment_id=cid, one=ob[j].occurrence_id, many=hits))
        for i, s in enumerate(ta):
            hits = [ob[j].occurrence_id for j, t in enumerate(tb) if candidate(s, t)]
            if len(hits) >= 2:
                splits.append(OneToMany(comment_id=cid, one=oa[i].occurrence_id, many=hits))

    occ_a = {o.occurrence_id: o for o in a}
    occ_b = {o.occurrence_id: o for o in b}
    matched_a = {m.a for m in matches}
    matched_b = {m.b for m in matches}
    pairs = [(occ_a[m.a], occ_b[m.b]) for m in matches]
    return Pass1Agreement(
        annotator_a=annotator_a,
        annotator_b=annotator_b,
        comments=comments,
        overall=KindF1(n_a=len(a), n_b=len(b), matched=len(matches)),
        per_kind=per_kind,
        matches=matches,
        kind_agreement=Ratio(x=sum(x.kind == y.kind for x, y in pairs), n=len(pairs)),
        evidence_status=cohen_kappa(
            [(x.evidence_status.value, y.evidence_status.value) for x, y in pairs],
            [s.value for s in EvidenceStatus],
        ),
        issue_agreement=Ratio(
            x=sum(x.issue_primary == y.issue_primary for x, y in pairs), n=len(pairs)
        ),
        only_a=sorted(
            (o.comment_id, o.occurrence_id) for o in a if o.occurrence_id not in matched_a
        ),
        only_b=sorted(
            (o.comment_id, o.occurrence_id) for o in b if o.occurrence_id not in matched_b
        ),
        merges=merges,
        splits=splits,
    )


def counts_by_comment(items: Sequence[tuple[str, str]]) -> dict[str, int]:
    return dict(sorted(Counter(cid for cid, _ in items).items()))


# Pass 3 (FR-8)

KAPPA_TARGET = 0.6
SPAN_F1_TARGET = 0.70
MIN_PAIRS_FOR_VERDICT = 50

COLLAPSE = {
    PairLabel.DIRECT_CONFLICT: "conflict",
    PairLabel.PARTIAL_OR_QUALIFIED_CONFLICT: "conflict",
    PairLabel.EQUIVALENT: "compatible",
    PairLabel.RELATED_COMPATIBLE: "compatible",
    PairLabel.UNRELATED: "other",
    PairLabel.INDETERMINATE: "other",
}
COLLAPSED = ["conflict", "compatible", "other"]


class Pass3Agreement(BaseModel):
    annotator_a: str
    annotator_b: str
    pairs: int
    only_one: int  # pairs labeled by one annotator only (not scored)
    distinct_groups: int
    six: Kappa
    collapsed: Kappa
    by_source: dict[str, int]


def pass3_agreement(
    a: list[PairLabelRecord], b: list[PairLabelRecord], *, annotator_a: str, annotator_b: str
) -> Pass3Agreement:
    la = {r.pair_id: r for r in a}
    lb = {r.pair_id: r for r in b}
    both = sorted(set(la) & set(lb))
    six = [(la[p].label.value, lb[p].label.value) for p in both]
    groups = {g for p in both for g in (la[p].a, la[p].b)}
    return Pass3Agreement(
        annotator_a=annotator_a,
        annotator_b=annotator_b,
        pairs=len(both),
        only_one=len(set(la) ^ set(lb)),
        distinct_groups=len(groups),
        six=cohen_kappa(six, [x.value for x in PairLabel]),
        collapsed=cohen_kappa(
            [(COLLAPSE[PairLabel(x)], COLLAPSE[PairLabel(y)]) for x, y in six], COLLAPSED
        ),
        by_source=dict(sorted(Counter(la[p].pair_source.value for p in both).items())),
    )


def kappa_status(k: Kappa) -> str:
    """At or above / below the κ target, or check only below 50 pairs (design §7)."""
    if k.n < MIN_PAIRS_FOR_VERDICT or k.kappa is None:
        return "check only"
    return "at or above" if k.kappa >= KAPPA_TARGET else "below"


def f1_status(r: Ratio) -> str:
    if r.value is None:
        return "check only"
    return "at or above" if r.value >= SPAN_F1_TARGET else "below"
