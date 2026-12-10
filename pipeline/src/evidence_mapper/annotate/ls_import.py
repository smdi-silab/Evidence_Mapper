"""Import Label Studio JSON exports into rubric §6 records (spec 006, FR-3; AC-4, AC-5).

For each exported task:
- the task text must hash to the task manifest's SHA-256 (the text annotators labeled is the
  text the pipeline built);
- exactly one annotation that isn't cancelled;
- every span's offsets are Python code points (measured on Label Studio 1.23.2's own export
  in the setup check, T1b: spans after a character outside the BMP match only as code
  points), must start and end inside page text (never in a header line or separator), and
  are cut into one locator per page (rubric §2.4);
- the offsets are the source of truth. The exported `text` must equal the task-text slice
  after `span_text_key`, because Label Studio adds an escaped `\\n` (a backslash and an n)
  where a selection touches a line end. Each locator's slice of the frozen page must equal
  its piece: exact match, never fuzzy (AM-09).

Relations are resolved by the labels of their two regions, not by drawing direction:
`evidence_for` joins EVIDENCE and an occurrence, `justified_by` a RECOMMENDATION and a CLAIM,
`cue` a CUE and a CLAIM, `restates` a RESTATEMENT and an occurrence, `scope:<field>` a
SCOPE_SPAN and an occurrence.

Every problem is collected and named by task and region (Label Studio's region ID); if there
is any, nothing is written. Messages hold IDs only, never text.
"""

import hashlib
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from pydantic import BaseModel, SerializerFunctionWrapHandler, ValidationError, model_serializer

from evidence_mapper.annotate import config as c
from evidence_mapper.annotate.inputs import (
    AnnotateError,
    IssueList,
    annotations_dir,
    is_holdout,
    load_issue_list,
    manifests_dir,
)
from evidence_mapper.annotate.models import (
    EvidenceLink,
    Kind,
    Locator,
    Occurrence,
    PremiseLink,
    RecField,
    ScopeField,
    ScopeStatus,
    SourceType,
)
from evidence_mapper.annotate.tasks import TaskManifest, TaskRecord, page_texts
from evidence_mapper.split.text import Freeze, sha256_bytes, sha256_file, sha256_text

ANNOTATOR_PATTERN = r"^[a-z][a-z0-9-]*$"
OCCURRENCE_LABELS = {c.RegionLabel.CLAIM, c.RegionLabel.RECOMMENDATION}


class ImportProblem(Exception):
    pass


def span_text_key(text: str) -> str:
    """Label Studio 1.23.2's exported span `text` writes a line break as a literal backslash and
    `n`, and adds one where a selection touches a line end (setup check, T1b). Compare the
    exported text with the task-text slice by this key: escaped line breaks read as line
    breaks, and whitespace at either end ignored. Any other difference is refused."""
    return text.replace("\\n", "\n").strip()


def locators_for(record: TaskRecord, start: int, end: int) -> list[Locator]:
    """Cut the task-text span [start, end) into page locators. Raises ImportProblem when it
    starts or ends outside page text (in a header line or separator)."""
    segs = record.segments
    if not any(s.task_start <= start < s.task_end for s in segs):
        raise ImportProblem("span starts in a header line or separator")
    if not any(s.task_start < end <= s.task_end for s in segs):
        raise ImportProblem("span ends in a header line or separator")
    out = []
    for s in segs:
        lo, hi = max(start, s.task_start), min(end, s.task_end)
        if lo < hi:
            out.append(
                Locator(
                    doc_id=s.doc_id, page=s.page, start=lo - s.task_start, end=hi - s.task_start
                )
            )
    return out


def occurrence_id(comment_id: str, locators: list[Locator], suffix_from: str | None = None) -> str:
    """TX-06: a hash of the source ID and the span offsets. `suffix_from` (the normalized
    statement) separates two occurrences one annotator put on the same span (plan 006)."""
    key = (
        comment_id
        + "|"
        + ";".join(
            f"{loc.doc_id}:{loc.page}:{loc.start}-{loc.end}"
            for loc in sorted(locators, key=lambda x: (x.doc_id, x.page, x.start))
        )
    )
    oid = "occ_" + hashlib.sha256(key.encode()).hexdigest()[:16]
    if suffix_from is not None:
        oid += "-" + sha256_text(suffix_from)[:6]
    return oid


class Region(BaseModel):
    region_id: str
    label: c.RegionLabel
    start: int
    end: int
    locators: list[Locator]
    text: str
    fields: dict[str, Any] = {}

    @property
    def text_key(self) -> tuple[int, int]:
        return (self.start, self.end)


class Relation(BaseModel):
    label: str
    ends: tuple[str, str]


class ImportResult(BaseModel):
    occurrences: list[Occurrence] = []
    evidence_links: list[EvidenceLink] = []
    premise_links: list[PremiseLink] = []
    timing: list[dict[str, Any]] = []


def _field_value(result: dict[str, Any]) -> Any:
    value = result.get("value", {})
    if result.get("type") == "choices":
        return list(value.get("choices", []))
    if result.get("type") == "textarea":
        texts = [t for t in value.get("text", []) if t is not None]
        joined = "\n".join(texts).strip()
        return joined or None
    raise ImportProblem(f"unexpected result type {result.get('type')!r}")


def _one_choice(fields: dict[str, Any], name: str) -> str | None:
    v = fields.get(name)
    if not v:
        return None
    if len(v) != 1:
        raise ImportProblem(f"{name} has {len(v)} choices; choose one")
    return str(v[0])


def _parse_task(
    task: dict[str, Any], record: TaskRecord, page_text: dict[tuple[str, int], str]
) -> tuple[dict[str, Region], list[Relation], dict[str, Any]]:
    text: str = task["data"]["text"]
    anns = [a for a in task.get("annotations", []) if not a.get("was_cancelled")]
    if len(anns) != 1:
        raise ImportProblem(f"has {len(anns)} submitted annotations; expected exactly 1")
    ann = anns[0]
    regions: dict[str, Region] = {}
    fields: dict[str, dict[str, Any]] = defaultdict(dict)
    relations: list[Relation] = []
    problems: list[str] = []
    known_controls = set(
        c.OCCURRENCE_CONTROLS + c.RECOMMENDATION_CONTROLS + c.EVIDENCE_CONTROLS
    ) | {c.scope_value(ScopeField.modality)}
    for res in ann.get("result", []):
        rtype = res.get("type")
        if rtype == "relation":
            labels = res.get("labels") or []
            if len(labels) != 1:
                problems.append(
                    f"relation {res.get('from_id')}->{res.get('to_id')} has {len(labels)} "
                    "labels; expected exactly 1"
                )
                continue
            relations.append(Relation(label=labels[0], ends=(res["from_id"], res["to_id"])))
            continue
        rid = str(res.get("id"))
        name = res.get("from_name")
        try:
            if rtype == "labels" and name == c.REGION:
                value = res["value"]
                labels = value.get("labels") or []
                if len(labels) != 1:
                    raise ImportProblem(f"has {len(labels)} labels; expected exactly 1")
                start, end = value["start"], value["end"]
                if not (isinstance(start, int) and isinstance(end, int)):
                    raise ImportProblem("offsets are not integers")
                if not 0 <= start < end <= len(text):
                    raise ImportProblem("offsets fall outside the task text")
                if "text" in value and span_text_key(value["text"]) != span_text_key(
                    text[start:end]
                ):
                    raise ImportProblem("span text differs from the task text at its offsets")
                locs = locators_for(record, start, end)
                for loc in locs:
                    seg = next(
                        s for s in record.segments if (s.doc_id, s.page) == (loc.doc_id, loc.page)
                    )
                    piece = text[seg.task_start + loc.start : seg.task_start + loc.end]
                    if page_text.get((loc.doc_id, loc.page), "")[loc.start : loc.end] != piece:
                        raise ImportProblem(
                            f"span differs from the frozen text at {loc.doc_id} p{loc.page}"
                        )
                regions[rid] = Region(
                    region_id=rid,
                    label=c.RegionLabel(labels[0]),
                    start=start,
                    end=end,
                    locators=locs,
                    text=text[start:end],
                )
            elif name in known_controls:
                fields[rid][name] = _field_value(res)
            else:
                raise ImportProblem(f"unknown control {name!r}")
        except (ImportProblem, ValueError, KeyError) as err:
            problems.append(f"region {rid}: {err}")
    for rid, f in fields.items():
        if rid not in regions:
            problems.append(f"region {rid}: fields without a region")
        else:
            regions[rid].fields = f
    if problems:
        raise ImportProblem("; ".join(problems))
    timing = {
        "comment_id": record.comment_id,
        "annotation_id": ann.get("id"),
        "lead_time": ann.get("lead_time"),
        "page_chars": record.page_chars,
        "created_at": ann.get("created_at"),
        "updated_at": ann.get("updated_at"),
    }
    return regions, relations, timing


def _rec_value(fields: dict[str, Any], f: RecField) -> dict[str, Any]:
    value = fields.get(c.rec_value(f))
    status = _one_choice(fields, c.rec_status(f))
    if status is None:
        if value:
            raise ImportProblem(f"{f} has a value but no status")
        status = ScopeStatus.unknown
    return {"value": value, "status": status}


def _scope(fields: dict[str, Any]) -> dict[ScopeField, dict[str, Any]]:
    out = {}
    for f in ScopeField:
        if f == ScopeField.modality:
            value = _one_choice(fields, c.scope_value(f))
        else:
            value = fields.get(c.scope_value(f))
        status = _one_choice(fields, c.scope_status(f))
        if status is None:
            if value:
                raise ImportProblem(f"scope {f} has a value but no status")
            status = ScopeStatus.unknown
        out[f] = {"value": value, "status": status, "span": None}
    return out


def build_records(
    comment_id: str,
    regions: dict[str, Region],
    relations: list[Relation],
    *,
    annotator: str,
    rubric_version: str,
    issues: IssueList,
) -> ImportResult:
    problems: list[str] = []
    allowed_issues = set(issues.choices())
    occ_fields = set(c.OCCURRENCE_CONTROLS) | {c.scope_value(ScopeField.modality)}
    rec_fields = set(c.RECOMMENDATION_CONTROLS)
    ev_fields = set(c.EVIDENCE_CONTROLS)

    occ_data: dict[str, dict[str, Any]] = {}
    for rid, r in sorted(regions.items(), key=lambda kv: (kv[1].start, kv[1].end, kv[0])):
        filled = {k for k, v in r.fields.items() if v}
        try:
            if r.label in OCCURRENCE_LABELS:
                stray = filled & ev_fields
                if r.label == c.RegionLabel.CLAIM:
                    stray |= filled & rec_fields
                if stray:
                    raise ImportProblem(f"fields that don't belong: {', '.join(sorted(stray))}")
                f = r.fields
                kind = c.KIND_OF_LABEL[r.label]
                primary = _one_choice(f, c.ISSUE_PRIMARY)
                secondary = _one_choice(f, c.ISSUE_SECONDARY)
                for issue in (primary, secondary):
                    if issue is not None and issue not in allowed_issues:
                        raise ImportProblem(f"issue {issue} isn't in the issue list")
                data: dict[str, Any] = {
                    "comment_id": comment_id,
                    "annotator": annotator,
                    "kind": kind,
                    "spans": r.locators,
                    "normalized_statement": f.get(c.STATEMENT) or "",
                    "scope": _scope(f),
                    "issue_primary": primary,
                    "issue_secondary": secondary,
                    "evidence_status": _one_choice(f, c.EVIDENCE_STATUS),
                    "uncertain": c.UNCERTAIN_VALUE in (f.get(c.UNCERTAIN) or []),
                    "flagged": c.FLAG_VALUE in (f.get(c.FLAG) or []),
                    "notes": f.get(c.NOTES),
                    "rubric_version": rubric_version,
                    "restatement_spans": [],
                }
                if kind == Kind.recommendation:
                    for rf in RecField:
                        data[rf.value] = _rec_value(f, rf)
                if not data["normalized_statement"]:
                    raise ImportProblem("no normalized statement")
                if primary is None:
                    raise ImportProblem("no primary issue")
                if data["evidence_status"] is None:
                    raise ImportProblem("no evidence status")
                occ_data[rid] = data
            else:
                stray = filled & (occ_fields | rec_fields)
                if r.label != c.RegionLabel.EVIDENCE:
                    stray |= filled & ev_fields
                if stray:
                    raise ImportProblem(
                        f"{r.label} region has fields that don't belong: {', '.join(sorted(stray))}"
                    )
        except ImportProblem as err:
            problems.append(f"region {rid}: {err}")

    # Occurrence IDs (TX-06), with the same-span suffix only when one annotator needs it.
    by_base: dict[str, list[str]] = defaultdict(list)
    for rid in occ_data:
        by_base[occurrence_id(comment_id, regions[rid].locators)].append(rid)
    occ_id: dict[str, str] = {}
    for base, rids in by_base.items():
        for rid in rids:
            occ_id[rid] = (
                base
                if len(rids) == 1
                else occurrence_id(
                    comment_id, regions[rid].locators, occ_data[rid]["normalized_statement"]
                )
            )
        if len({occ_id[r] for r in rids}) != len(rids):
            problems.append(f"regions {', '.join(rids)}: same span and same statement")

    def ends(rel: Relation, want: set[c.RegionLabel], other: set[c.RegionLabel]) -> tuple[str, str]:
        a, b = rel.ends
        if a not in regions or b not in regions:
            raise ImportProblem("joins a region that doesn't exist")
        la, lb = regions[a].label, regions[b].label
        if la in want and lb in other:
            return a, b
        if lb in want and la in other:
            return b, a
        raise ImportProblem(f"joins {la} and {lb}")

    evidence_links: list[EvidenceLink] = []
    premises: list[tuple[str, str]] = []
    cues: dict[str, list[str]] = defaultdict(list)
    linked: set[str] = set()
    scope_spans: dict[tuple[str, ScopeField], str] = {}
    for rel in relations:
        tag = f"relation {rel.label} {rel.ends[0]}->{rel.ends[1]}"
        try:
            if rel.label == c.EVIDENCE_FOR:
                ev, occ = ends(rel, {c.RegionLabel.EVIDENCE}, OCCURRENCE_LABELS)
                f = regions[ev].fields
                source = _one_choice(f, c.SOURCE_TYPE)
                included = _one_choice(f, c.INCLUDED)
                basis = _one_choice(f, c.LINK_BASIS)
                if source is None or included is None or basis is None:
                    raise ImportProblem(
                        f"evidence region {ev} needs source type, included and link basis"
                    )
                if occ in occ_id:
                    evidence_links.append(
                        EvidenceLink(
                            occurrence_id=occ_id[occ],
                            comment_id=comment_id,
                            annotator=annotator,
                            source_type=source,
                            locator=regions[ev].locators,
                            citation_text=(
                                regions[ev].text if source == SourceType.external_citation else None
                            ),
                            included=included == c.INCLUDED_YES,
                            link_basis=basis,
                            rubric_version=rubric_version,
                        )
                    )
                linked.add(ev)
            elif rel.label == c.JUSTIFIED_BY:
                rec, claim = ends(rel, {c.RegionLabel.RECOMMENDATION}, {c.RegionLabel.CLAIM})
                premises.append((rec, claim))
            elif rel.label == c.CUE:
                cue, claim = ends(rel, {c.RegionLabel.CUE}, {c.RegionLabel.CLAIM})
                cues[claim].append(cue)
                linked.add(cue)
            elif rel.label == c.RESTATES:
                rst, occ = ends(rel, {c.RegionLabel.RESTATEMENT}, OCCURRENCE_LABELS)
                if occ in occ_data:
                    occ_data[occ]["restatement_spans"].append(regions[rst].locators)
                linked.add(rst)
            elif rel.label.startswith(c.SCOPE_PREFIX):
                field = ScopeField(rel.label.removeprefix(c.SCOPE_PREFIX))
                sc, occ = ends(rel, {c.RegionLabel.SCOPE_SPAN}, OCCURRENCE_LABELS)
                if (occ, field) in scope_spans:
                    raise ImportProblem(f"a second {field} scope span for region {occ}")
                scope_spans[(occ, field)] = sc
                if occ in occ_data:
                    occ_data[occ]["scope"][field]["span"] = regions[sc].locators
                linked.add(sc)
            else:
                raise ImportProblem("unknown relation label")
        except (ImportProblem, ValueError) as err:
            problems.append(f"{tag}: {err}")

    for rid, r in regions.items():
        if r.label not in OCCURRENCE_LABELS and rid not in linked:
            problems.append(f"region {rid}: {r.label} region is linked to nothing")

    premise_links = []
    for rec, claim in premises:
        if rec not in occ_id or claim not in occ_id:
            continue
        cue_regions = sorted(cues.get(claim, []), key=lambda r: regions[r].text_key)
        premise_links.append(
            PremiseLink(
                recommendation_id=occ_id[rec],
                claim_id=occ_id[claim],
                comment_id=comment_id,
                annotator=annotator,
                cue_span=regions[cue_regions[0]].locators if cue_regions else None,
                rubric_version=rubric_version,
            )
        )

    occurrences = []
    for rid, data in occ_data.items():
        try:
            occurrences.append(Occurrence.model_validate(data | {"occurrence_id": occ_id[rid]}))
        except ValidationError as err:
            fields = ", ".join(".".join(str(x) for x in e["loc"]) for e in err.errors())
            problems.append(f"region {rid}: invalid record ({fields})")
    if problems:
        raise ImportProblem("; ".join(problems))
    occurrences.sort(key=lambda o: o.occurrence_id)
    evidence_links.sort(key=lambda e: (e.occurrence_id, json.dumps(e.model_dump(mode="json"))))
    premise_links.sort(key=lambda p: (p.recommendation_id, p.claim_id))
    return ImportResult(
        occurrences=occurrences, evidence_links=evidence_links, premise_links=premise_links
    )


def issue_list_for(data_dir: Path, manifest: TaskManifest) -> IssueList:
    path = data_dir / "manifests" / "issues" / f"issues.{manifest.issue_list_version}.json"
    issues = load_issue_list(path)
    if issues.sha256 != manifest.issue_list_sha256:
        raise AnnotateError(
            f"Issue list {manifest.issue_list_version} changed since set {manifest.set_id} "
            "was built"
        )
    return issues


def import_pass1(
    export_path: Path,
    manifest: TaskManifest,
    freeze: Freeze,
    issues: IssueList,
    *,
    annotator: str,
) -> ImportResult:
    if freeze.manifest_sha256 != manifest.freeze_manifest_sha256:
        raise AnnotateError(f"Freeze {freeze.freeze_id} changed since the set was built")
    try:
        export = json.loads(export_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        raise AnnotateError(f"Can't read export {export_path.name}: {type(err).__name__}") from None
    if not isinstance(export, list):
        raise AnnotateError("Not a Label Studio JSON export (expected a list of tasks)")
    problems: list[str] = []
    result = ImportResult()
    seen: set[str] = set()
    for i, task in enumerate(export):
        data = task.get("data", {}) if isinstance(task, dict) else {}
        cid = data.get("comment_id")
        name = f"task {cid or f'#{i}'}"
        if cid is None or cid in seen:
            problems.append(f"{name}: missing or repeated comment_id")
            continue
        seen.add(cid)
        try:
            record = manifest.task(cid)
        except AnnotateError:
            problems.append(f"{name}: not a task in set {manifest.set_id}")
            continue
        if sha256_text(str(data.get("text", ""))) != record.text_sha256:
            problems.append(f"{name}: task text differs from the task manifest hash")
            continue
        try:
            regions, relations, timing = _parse_task(task, record, page_texts(freeze, cid))
            part = build_records(
                cid,
                regions,
                relations,
                annotator=annotator,
                rubric_version=manifest.rubric_version,
                issues=issues,
            )
        except ImportProblem as err:
            problems.append(f"{name}: {err}")
            continue
        result.occurrences.extend(part.occurrences)
        result.evidence_links.extend(part.evidence_links)
        result.premise_links.extend(part.premise_links)
        result.timing.append(timing)
    missing = sorted({t.comment_id for t in manifest.tasks} - seen)
    if missing:
        problems.append(f"tasks not in the export: {', '.join(missing)}")
    if problems:
        raise AnnotateError("Import refused, nothing written:\n  " + "\n  ".join(problems))
    result.timing.sort(key=lambda t: t["comment_id"])
    if is_holdout(manifest.set_id):
        # FR-13: every holdout record carries the locked rubric's hash.
        stamp = {"rubric_sha256": manifest.rubric_sha256}
        result.occurrences = [o.model_copy(update=stamp) for o in result.occurrences]
        result.evidence_links = [e.model_copy(update=stamp) for e in result.evidence_links]
        result.premise_links = [p.model_copy(update=stamp) for p in result.premise_links]
    return result


# Writing

RECORD_FILES = ("occurrences", "evidence_links", "premise_links")


def raw_dir(data_dir: Path, set_id: str) -> Path:
    return annotations_dir(data_dir, set_id) / "raw"


def raw_path(data_dir: Path, set_id: str, annotator: str, pass_no: int, kind: str) -> Path:
    return raw_dir(data_dir, set_id) / f"{annotator}.pass{pass_no}.{kind}.jsonl"


def jsonl(records: list[BaseModel]) -> str:
    return "".join(
        json.dumps(r.model_dump(mode="json"), sort_keys=True, ensure_ascii=False) + "\n"
        for r in records
    )


class ImportEntry(BaseModel):
    annotator: str
    pass_no: int
    export_sha256: str
    files: dict[str, str]
    counts: dict[str, int]
    timing: list[dict[str, Any]]


class RetiredImport(ImportEntry):
    """An import taken out of use (FR-19): its hashes and counts stay in the committed log."""

    retired_at: str
    reason: str


class ImportManifest(BaseModel):
    set_id: str
    imports: dict[str, ImportEntry] = {}
    retired: list[RetiredImport] = []

    @model_serializer(mode="wrap")
    def _omit_empty_retired(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if not data.get("retired"):
            data.pop("retired", None)  # dev manifests keep their bytes
        return data


def import_manifest_path(data_dir: Path, set_id: str) -> Path:
    return manifests_dir(data_dir, set_id) / "annotations.json"


def load_import_manifest(data_dir: Path, set_id: str) -> ImportManifest:
    path = import_manifest_path(data_dir, set_id)
    if not path.is_file():
        return ImportManifest(set_id=set_id)
    return ImportManifest.model_validate_json(path.read_text(encoding="utf-8"))


def write_import(
    data_dir: Path,
    set_id: str,
    *,
    annotator: str,
    pass_no: int,
    export_path: Path,
    files: dict[str, str],
    counts: dict[str, int],
    timing: list[dict[str, Any]],
    replace: bool,
    locked: bool,
) -> list[Path]:
    """Write record files and the committed manifest entry. A raw import is never changed
    once adjudication has started (`locked`); before that, `replace` allows a corrected
    export to replace it."""
    paths = {k: raw_path(data_dir, set_id, annotator, pass_no, k) for k in files}
    existing = [p for p in paths.values() if p.exists()]
    changed = [p for k, p in paths.items() if p.exists() and p.read_text() != files[k]]
    if changed and locked:
        raise AnnotateError(
            f"Raw pass {pass_no} records for {annotator} are locked: adjudication (dev) or "
            "pass 2 (holdout) has started"
        )
    if changed and not replace:
        raise AnnotateError(
            f"Raw pass {pass_no} records for {annotator} already exist and differ; "
            "use --replace to import a corrected export (only before adjudication)"
        )
    for p in existing:
        p.unlink()
    for k, p in paths.items():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(files[k], encoding="utf-8")
    manifest = load_import_manifest(data_dir, set_id)
    manifest.imports[f"{annotator}.pass{pass_no}"] = ImportEntry(
        annotator=annotator,
        pass_no=pass_no,
        export_sha256=sha256_file(export_path),
        files={p.name: sha256_bytes(files[k].encode("utf-8")) for k, p in paths.items()},
        counts=counts,
        timing=timing,
    )
    mpath = import_manifest_path(data_dir, set_id)
    mpath.parent.mkdir(parents=True, exist_ok=True)
    mpath.write_text(
        json.dumps(manifest.model_dump(mode="json"), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return [*paths.values(), mpath]


def retire_import(
    data_dir: Path, set_id: str, annotator: str, reason: str, *, locked: bool, now: str
) -> Path:
    """Holdout (FR-19): take one annotator's pass 1 import out of use. Its local raw files are
    removed; its manifest entry moves to `retired`, so its hashes and counts stay committed.
    Refused once pass 2 has started (`locked`)."""
    if not is_holdout(set_id):
        raise AnnotateError(f"`annotate retire-import` is for the holdout set only; {set_id} isn't")
    if locked:
        raise AnnotateError(f"Pass 2 has started for {set_id}: imports are locked")
    manifest = load_import_manifest(data_dir, set_id)
    key = f"{annotator}.pass1"
    entry = manifest.imports.pop(key, None)
    if entry is None:
        raise AnnotateError(f"Set {set_id} has no pass 1 import from {annotator}")
    for kind in RECORD_FILES:
        raw_path(data_dir, set_id, annotator, 1, kind).unlink(missing_ok=True)
    manifest.retired.append(RetiredImport(**entry.model_dump(), retired_at=now, reason=reason))
    mpath = import_manifest_path(data_dir, set_id)
    mpath.write_text(
        json.dumps(manifest.model_dump(mode="json"), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return mpath
