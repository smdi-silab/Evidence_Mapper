"""Spec 006 T4: labeling configurations (FR-2; AC-6) and the setup-check files."""

import xml.etree.ElementTree as ET
from enum import StrEnum

import pytest
import setup_check
from fake_annotation import ISSUES, AnnEnv
from typer.testing import CliRunner

from evidence_mapper.annotate import config as c
from evidence_mapper.annotate.inputs import configs_dir, load_issue_list, rubric_info
from evidence_mapper.annotate.models import (
    UNMAPPED,
    Dimension,
    EvidenceStatus,
    IndeterminateReason,
    LinkBasis,
    Modality,
    PairLabel,
    RecField,
    ScopeField,
    ScopeStatus,
    SourceType,
    Subtype,
)
from evidence_mapper.cli import app
from evidence_mapper.config import REPO_ROOT

runner = CliRunner()


def _choices(xml: str) -> dict[str, list[str]]:
    root = ET.fromstring(xml)
    return {
        el.attrib["name"]: [ch.attrib["value"] for ch in el.iter("Choice")]
        for el in root.iter("Choices")
    }


def _accepted(issues: list[str]) -> dict[str, set[str]]:
    def vals(e: type[StrEnum]) -> set[str]:
        return {m.value for m in e}

    out = {
        c.ISSUE_PRIMARY: set(issues),
        c.ISSUE_SECONDARY: set(issues),
        c.EVIDENCE_STATUS: vals(EvidenceStatus),
        c.UNCERTAIN: {c.UNCERTAIN_VALUE},
        c.FLAG: {c.FLAG_VALUE},
        c.SOURCE_TYPE: vals(SourceType),
        c.INCLUDED: {c.INCLUDED_YES, c.INCLUDED_NO},
        c.LINK_BASIS: vals(LinkBasis),
        c.scope_value(ScopeField.modality): vals(Modality),
        c.LABEL: vals(PairLabel),
        c.SUBTYPE: vals(Subtype),
        c.DIMENSION: vals(Dimension),
        c.INDETERMINATE_REASON: vals(IndeterminateReason),
    }
    out.update({c.scope_status(f): vals(ScopeStatus) for f in ScopeField})
    out.update({c.rec_status(f): vals(ScopeStatus) for f in RecField})
    return out


@pytest.fixture
def configs(ann_env: AnnEnv) -> tuple[str, str]:
    result = runner.invoke(app, ["annotate", "config", "--issues", str(ann_env.issues_path)])
    assert result.exit_code == 0, result.output
    out = configs_dir(ann_env.data_dir)
    return (out / "pass1.issues-v0.xml").read_text(), (out / "pass3.xml").read_text()


def test_ac6_every_choice_accepted_by_enums(configs: tuple[str, str]) -> None:
    issues = [i["id"] for i in ISSUES["issues"]] + [UNMAPPED]
    accepted = _accepted(issues)
    for xml in configs:
        for name, values in _choices(xml).items():
            assert name in accepted, f"no model check for control {name}"
            assert values, name
            assert set(values) <= accepted[name], name
            assert len(values) == len(set(values)), name


def test_ac6_every_issue_and_unmapped_offered(configs: tuple[str, str]) -> None:
    pass1 = _choices(configs[0])
    expected = [i["id"] for i in ISSUES["issues"]] + [UNMAPPED]
    assert pass1[c.ISSUE_PRIMARY] == expected
    assert pass1[c.ISSUE_SECONDARY] == expected


def test_configs_use_escaping_text_tag_and_known_names(configs: tuple[str, str]) -> None:
    for xml in configs:
        root = ET.fromstring(xml)
        assert not list(root.iter("HyperText"))
        assert all(t.attrib["valueType"] == "text" for t in root.iter("Text"))
    root = ET.fromstring(configs[0])
    labels = [lab.attrib["value"] for lab in root.iter("Label")]
    assert labels == [x.value for x in c.RegionLabel]
    assert [r.attrib["value"] for r in root.iter("Relation")] == c.RELATION_LABELS
    per_region = {el.attrib["name"] for el in root.iter() if el.attrib.get("perRegion") == "true"}
    assert per_region == set(
        c.OCCURRENCE_CONTROLS + c.RECOMMENDATION_CONTROLS + c.EVIDENCE_CONTROLS
    ) | {c.scope_value(ScopeField.modality)}


def test_committed_configs_match_generated() -> None:
    rubric = rubric_info()
    out = REPO_ROOT / "data" / "manifests" / "annotation" / "configs"
    assert (out / c.PASS3_NAME).read_text() == c.pass3_config(rubric.version)
    issues_dir = REPO_ROOT / "data" / "manifests" / "issues"
    for path in out.glob("pass1.issues-*.xml"):
        version = path.stem.removeprefix("pass1.issues-")
        il = load_issue_list(issues_dir / f"issues.{version}.json")
        assert path.read_text() == c.pass1_config(il, rubric.version)


def test_committed_setup_check_files_match_generated() -> None:
    for name, content in setup_check.generate().items():
        assert (setup_check.CHECK_DIR / name).read_text(encoding="utf-8") == content, name
