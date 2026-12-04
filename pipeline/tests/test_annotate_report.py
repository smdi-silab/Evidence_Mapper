"""Spec 006 T10: the agreement report (FR-10), end to end."""

from pathlib import Path

from annotate_flow import cli, full_flow
from fake_annotation import AnnEnv

from evidence_mapper.annotate.inputs import manifests_dir
from evidence_mapper.annotate.report import ReportSummary


def test_report_end_to_end_and_byte_identical(ann_env: AnnEnv, tmp_path: Path) -> None:
    sid = full_flow(ann_env, tmp_path)
    result = cli("agreement", sid)
    assert result.exit_code == 0, result.output
    path = manifests_dir(ann_env.data_dir, sid) / "agreement.md"
    first = path.read_bytes()
    assert cli("agreement", sid).exit_code == 0
    assert path.read_bytes() == first
    text = first.decode()
    assert "It never counts toward the gate" in text
    assert "| Span F1, all | 12/12 = 1.000 | ≥ 0.70 | at or above |" in text
    assert "check, not a verdict" in text  # 5 pairs < 50
    assert "| κ, six labels |" in text and "check only" in text
    assert "Projection (an estimate, not a measurement)" in text
    assert "Fleiss, Cohen and Everitt (1969)" in text
    assert "Reviewed groups: 6" in text


def test_report_summary_has_no_text_models() -> None:
    """The report's input holds no model that carries comment text."""
    banned = {
        "Occurrence",
        "EvidenceLink",
        "PremiseLink",
        "PairLabelRecord",
        "AdjudicationRecord",
        "AdjudicationFile",
        "Region",
        "GroupsFile",
    }
    defs = ReportSummary.model_json_schema().get("$defs", {})
    assert not banned & set(defs)
    text_fields = {"normalized_statement", "notes", "citation_text", "text", "reason"}
    for name, d in defs.items():
        assert not text_fields & set(d.get("properties", {})), name
