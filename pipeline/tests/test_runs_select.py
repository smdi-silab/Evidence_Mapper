"""Spec 007 T9: the FR-13 selection rules R0 to R7 and the budget-limited rule, on hand-built
scores (margins, ties, "not data-driven", the long-letter check)."""

import json
from decimal import Decimal
from pathlib import Path

import pytest
from fake_annotation import AnnEnv
from test_runs_manifest import build_manifest
from typer.testing import CliRunner

from evidence_mapper.cli import app
from evidence_mapper.runs import select as S
from evidence_mapper.runs.manifest import write_manifest
from evidence_mapper.runs.report import attach_reports, write_report

runner = CliRunner()


def units(n: int, comments: int) -> dict[str, int]:
    """n items spread as evenly as possible over `comments` units."""
    base, extra = divmod(n, comments)
    return {f"c{i:02d}": base + (1 if i < extra else 0) for i in range(comments)}


def opt(
    name: str,
    value: float | None,
    n: int = 362,
    *,
    spread: int = 30,
    unit_kind: S.UnitKind = "comment",
    guards: dict[str, S.Guard] | None = None,
    floors: dict[str, tuple[float, float]] | None = None,
    wo: float | None = None,
    cost: str | None = None,
    validity: float | None = None,
    format_only: bool = False,
    unit_map: dict[str, int] | None = None,
) -> S.OptionScores:
    return S.OptionScores(
        name=name,
        deciding=S.Metric(
            value=value, n=n, units=unit_map or units(n, spread), unit_kind=unit_kind
        ),
        guards=guards or {},
        floors=floors or {},
        without_long_letters=wo if wo is not None else value,
        cost_usd=Decimal(cost) if cost else None,
        schema_validity=validity,
        format_only=format_only,
    )


# R0


def test_margin_by_denominator() -> None:
    assert S.margin(200) == 0.03 and S.margin(199) == 0.05 and S.margin(30) == 0.05


def test_evidence_test_counts_units_and_concentration() -> None:
    assert S.evidence(S.Metric(value=0.5, n=362, units=units(362, 30))).enough
    thin = S.evidence(S.Metric(value=0.5, n=29, units=units(29, 29)))
    assert not thin.enough and "29 < 30" in (thin.reason or "")
    few = S.evidence(S.Metric(value=0.5, n=40, units=units(40, 9)))
    assert not few.enough
    # dev30's 41 gold equivalent pairs: 36 in one group
    groups = {"g0": 36, "g1": 1, "g2": 1, "g3": 1, "g4": 1, "g5": 1}
    conc = S.evidence(S.Metric(value=0.5, n=41, units=groups, unit_kind="group"))
    assert not conc.enough and "88%" in (conc.reason or "")
    ok_groups = S.Metric(value=0.5, n=40, units=units(40, 5), unit_kind="group")
    assert S.evidence(ok_groups).enough


def test_compare_margin_tie_and_guards() -> None:
    inc = opt("a", 0.60, guards={"precision": S.Guard(value=0.80, n=300)})
    assert S.compare(opt("b", 0.63, guards={"precision": S.Guard(value=0.80, n=300)}), inc).beats
    tie = S.compare(opt("b", 0.62, guards={"precision": S.Guard(value=0.80, n=300)}), inc)
    assert not tie.beats and "gain below margin" in tie.reasons[0]
    worse = S.compare(opt("b", 0.70, guards={"precision": S.Guard(value=0.769, n=300)}), inc)
    assert not worse.beats and "guard precision" in worse.reasons[0]
    within = S.compare(opt("b", 0.70, guards={"precision": S.Guard(value=0.771, n=300)}), inc)
    assert within.beats
    small = S.compare(opt("b", 0.64, n=100), opt("a", 0.60, n=100))
    assert not small.beats  # n < 200: 5 points needed


def test_compare_no_rise_no_drop_and_floors() -> None:
    def o(name: str, v: float, false_dc: int, challenge: int, validity: float) -> S.OptionScores:
        return opt(
            name,
            v,
            n=400,
            guards={
                "false_dc": S.Guard(value=false_dc, kind="no_rise"),
                "challenge": S.Guard(value=challenge, kind="no_drop"),
            },
            floors={"schema_validity": (validity, 0.99)},
        )

    inc = o("v1", 0.50, 2, 20, 1.0)
    assert S.compare(o("v2", 0.60, 2, 20, 1.0), inc).beats
    assert not S.compare(o("v2", 0.60, 3, 20, 1.0), inc).beats
    assert not S.compare(o("v2", 0.60, 2, 19, 1.0), inc).beats
    assert not S.compare(o("v2", 0.60, 2, 20, 0.98), inc).beats


def test_long_letter_check() -> None:
    inc = opt("a", 0.60, wo=0.55)
    assert S.compare(opt("b", 0.65, wo=0.55), inc, long_letter_check=True).beats
    failed = S.compare(opt("b", 0.65, wo=0.54), inc, long_letter_check=True)
    assert not failed.beats and "long-letter" in failed.reasons[0]


# R1


def model(
    name: str,
    recall: float,
    cost: str,
    validity: float = 1.0,
    exact: float = 1.0,
    precision: float = 0.7,
    wo: float | None = None,
) -> S.OptionScores:
    return opt(
        name,
        recall,
        cost=cost,
        validity=validity,
        wo=wo,
        floors={"schema_validity": (validity, 0.99), "exact_spans": (exact, 0.95)},
        guards={"precision": S.Guard(value=precision, n=300)},
    )


def test_r1_cheapest_eligible_is_incumbent_and_challengers_in_cost_order() -> None:
    d = S.r1_model(
        [
            model("big", 0.75, "3.00"),
            model("small", 0.60, "0.50"),
            model("mid", 0.62, "1.00"),  # +2 points: not enough
            model("broken", 0.99, "0.10", exact=0.90),  # not eligible
        ]
    )
    assert (d.incumbent, d.choice, d.outcome, d.data_driven) == (
        "small",
        "big",
        "challenger_won",
        True,
    )
    assert [s["challenger"] for s in d.steps] == ["mid", "big"]


def test_r1_tie_goes_to_the_cheaper_and_long_letters_can_block() -> None:
    d = S.r1_model([model("small", 0.60, "0.5"), model("big", 0.63, "3", wo=0.50)])
    assert (d.choice, d.outcome) == ("small", "incumbent_kept")
    d2 = S.r1_model([model("small", 0.60, "0.5"), model("big", 0.62, "3")])
    assert d2.choice == "small"


def test_r1_none_eligible_takes_highest_validity() -> None:
    d = S.r1_model([model("a", 0.9, "1", validity=0.95), model("b", 0.5, "2", validity=0.97)])
    assert (d.choice, d.outcome, d.data_driven) == ("b", "eligibility_not_met", False)


# R2


def test_r2_keep_and_thin_evidence_format_only() -> None:
    inc = opt("e1@v1", 0.60, validity=0.97)
    assert (
        S.r2_keep("e1", inc, opt("e1@v2", 0.64, validity=0.97), extraction=True).choice == "e1@v2"
    )
    assert S.r2_keep("e1", inc, opt("e1@v2", 0.62), extraction=True).outcome == "incumbent_kept"
    thin_inc = opt("q@v1", 0.9, n=20, validity=0.97)
    plain = S.r2_keep("q", thin_inc, opt("q@v2", 0.99, n=20, validity=0.99), extraction=False)
    assert (plain.choice, plain.outcome) == ("q@v1", "not_data_driven")
    fmt = S.r2_keep(
        "q", thin_inc, opt("q@v2", 0.5, n=20, validity=0.98, format_only=True), extraction=False
    )
    assert (fmt.choice, fmt.outcome) == ("q@v2", "challenger_won")
    too_little = S.r2_keep(
        "q", thin_inc, opt("q@v2", 0.5, n=20, validity=0.975, format_only=True), extraction=False
    )
    assert too_little.choice == "q@v1"


def test_r2_revision_budget_and_stop_rule() -> None:
    assert S.r2_may_revise(2, []) == (True, "allowed")
    assert S.r2_may_revise(3, [False])[0]
    assert S.r2_may_revise(4, [True, False])[0]
    assert not S.r2_may_revise(4, [False, False])[0]
    assert not S.r2_may_revise(5, [True, True, True])[0]


# R3


def test_r3_lexicon_round() -> None:
    stats = {
        "propose": S.CueStats(rec_spans=6, sentences=10, precision=0.7),  # added
        "think": S.CueStats(rec_spans=5, sentences=20, precision=0.59),  # precision too low
        "allow": S.CueStats(rec_spans=4, sentences=8, precision=0.9),  # too few spans
        "support": S.CueStats(rec_spans=3, sentences=12, precision=0.2),  # removed
        "ask": S.CueStats(rec_spans=1, sentences=9, precision=0.1),  # too few sentences
    }
    assert S.r3_lexicon_v2(S.R3_V1, stats) == (["propose"], ["support"])
    v1 = opt("v1", 0.80, n=250, guards={"recall": S.Guard(value=0.5, n=362)})
    v2 = opt("v2", 0.84, n=250, guards={"recall": S.Guard(value=0.46, n=362)})
    assert S.r3_keep(v1, v2).choice == "v1"  # recall guard fails (> 3 points worse)


# R4, R5


def grid(values: dict[float, float], n: int = 41, spread: int = 6) -> list[S.OptionScores]:
    return [opt(f"{t:.2f}", f1, n=n, spread=spread, unit_kind="group") for t, f1 in values.items()]


def test_r4_not_data_driven_keeps_default() -> None:
    concentrated = {"g0": 36, "g1": 1, "g2": 1, "g3": 1, "g4": 1, "g5": 1}
    options = [
        opt(f"{t:.2f}", f1, n=41, unit_kind="group", unit_map=concentrated)
        for t, f1 in {0.70: 0.9, 0.75: 0.5, 0.80: 0.5, 0.85: 0.5, 0.90: 0.5, 0.95: 0.5}.items()
    ]
    d = S.r4_tau_eq(options)
    assert (d.choice, d.outcome, d.data_driven) == ("0.85", "not_data_driven", False)


def test_r4_best_beats_default_by_margin_ties_to_higher_tau() -> None:
    d = S.r4_tau_eq(grid({0.70: 0.5, 0.75: 0.62, 0.80: 0.62, 0.85: 0.55, 0.90: 0.5, 0.95: 0.4}))
    assert (d.choice, d.outcome) == ("0.80", "challenger_won")  # tie 0.75/0.80 -> 0.80
    d2 = S.r4_tau_eq(grid({0.70: 0.5, 0.75: 0.59, 0.80: 0.5, 0.85: 0.55, 0.90: 0.5, 0.95: 0.4}))
    assert (d2.choice, d2.outcome) == ("0.85", "incumbent_kept")  # +4 points < 5
    with pytest.raises(S.SelectionError):
        S.r4_tau_eq(grid({0.70: 0.5, 0.85: 0.5}))


def test_r5_grid_and_choice() -> None:
    assert S.r5_grid(0.85) == (0.5, 0.55, 0.6, 0.65, 0.7, 0.75, 0.8)
    values = dict.fromkeys(S.r5_grid(0.85), 0.4) | {0.75: 0.5}
    d = S.r5_tau_r(grid(values, n=31, spread=12), 0.85)
    assert (d.choice, d.outcome) == ("0.75", "challenger_won")
    with pytest.raises(S.SelectionError, match="default"):
        S.r5_tau_r(grid(dict.fromkeys(S.r5_grid(0.70), 0.4)), 0.70)


# R6, R7


def test_r6_smallest_within_five_points_or_default() -> None:
    thin = [
        opt(str(m), v, n=41, unit_kind="group", unit_map={"g0": 36, "g1": 5})
        for m, v in {5: 0.5, 10: 0.8, 20: 0.9}.items()
    ]
    assert S.r6_m(thin).choice == "10" and not S.r6_m(thin).data_driven
    ok = [
        opt(str(m), v, n=60, spread=8, unit_kind="group")
        for m, v in {5: 0.84, 10: 0.86, 20: 0.90}.items()
    ]
    d = S.r6_m(ok)
    assert (d.choice, d.outcome) == ("10", "smallest_within_margin")


def test_r7_smallest_k() -> None:
    opts = [
        opt(str(k), v, n=120, spread=20) for k, v in {5: 0.70, 10: 0.85, 20: 0.88, 50: 0.90}.items()
    ]
    assert S.r7_k(opts).choice == "10"
    exact = [
        opt(str(k), v, n=120, spread=20) for k, v in {5: 0.85, 10: 0.85, 20: 0.88, 50: 0.90}.items()
    ]
    assert S.r7_k(exact).choice == "5"  # exactly 5 points below counts
    thin = [opt(str(k), v, n=20, spread=20) for k, v in {5: 0.1, 10: 0.2, 20: 0.3, 50: 0.9}.items()]
    assert (S.r7_k(thin).choice, S.r7_k(thin).outcome) == ("20", "not_data_driven")


# Budget-limited and recording


def test_budget_limited_keeps_incumbent(tmp_path: Path) -> None:
    d = S.budget_limited("R2", "q", "q@v2", "estimate $3.10 exceeds phase5's $2.00 left")
    sel = S.record(tmp_path, d)
    assert (sel.choice, sel.outcome, sel.data_driven) == ("q@v2", "budget_limited", False)


def test_record_appends_without_scores(tmp_path: Path) -> None:
    S.record(tmp_path, S.r1_model([model("small", 0.613579, "0.5"), model("big", 0.9, "3")]))
    S.record(tmp_path, S.r7_k([opt(str(k), 0.9, n=120, spread=20) for k in (5, 10, 20, 50)]))
    committed = S.selections_path(tmp_path).read_text()
    rows = json.loads(committed)
    assert [r["selection_id"] for r in rows] == ["sel-001-r1", "sel-002-r7"]
    assert rows[0]["choice"] == "big" and rows[0]["options"][0]["name"] == "small"
    assert "0.613579" not in committed
    report = S.selection_report_path(tmp_path, "sel-001-r1").read_text()
    assert "0.613579" in report and "Development only" in report


# CLI


def test_cli_select_reads_reports_and_prints_no_scores(ann_env: AnnEnv) -> None:
    run_ids = []
    for i, (name, recall, cost) in enumerate([("small", 0.611111, "0.5"), ("big", 0.722222, "3")]):
        m = build_manifest(ann_env).model_copy(
            update={"run_id": f"run-2099010{i}T000000Z-e1-{name}"}
        )
        write_manifest(ann_env.data_dir, m)
        option = model(name, recall, cost)
        hashes = write_report(
            ann_env.data_dir,
            m.run_id,
            "e1-score",
            {"selection": {"R1": [option.model_dump(mode="json")]}},
        )
        attach_reports(ann_env.data_dir, m.run_id, hashes)
        run_ids.append(m.run_id)
    result = runner.invoke(app, ["run", "select", "R1", "--run", run_ids[0], "--run", run_ids[1]])
    assert result.exit_code == 0, result.output
    assert "choice big (challenger_won; data-driven)" in result.output
    assert "0.61" not in result.output and "0.72" not in result.output
    rows = json.loads(S.selections_path(ann_env.data_dir).read_text())
    assert rows[0]["options"][1]["run_ids"] == [run_ids[1]]


def test_cli_select_refuses_tampered_report(ann_env: AnnEnv) -> None:
    m = build_manifest(ann_env)
    write_manifest(ann_env.data_dir, m)
    hashes = write_report(ann_env.data_dir, m.run_id, "e1-score", {"selection": {"R1": []}})
    attach_reports(ann_env.data_dir, m.run_id, hashes)
    path = ann_env.data_dir / "work" / "runs" / m.run_id / "e1-score.json"
    path.write_text(path.read_text().replace("R1", "R7"))
    result = runner.invoke(app, ["run", "select", "R1", "--run", m.run_id])
    assert result.exit_code == 1 and "doesn't match its hash" in result.output


def test_r4_no_values_keeps_default_not_data_driven() -> None:
    from evidence_mapper.runs.select import R4_GRID, Metric, OptionScores, r4_tau_eq

    options = [
        OptionScores(name=f"{t:.2f}", deciding=Metric(value=None, n=0, unit_kind="group"))
        for t in R4_GRID
    ]
    d = r4_tau_eq(options)
    assert d.choice == "0.85" and d.outcome == "not_data_driven" and not d.data_driven
