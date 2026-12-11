"""Reviewer judgments for step 9 (spec 009 FR-11, AC-11; plan 009 §5; ADR 0027).

Two kinds of task, for C run 1 (the gate run) only, mixed and shuffled with a recorded seed:

- **semantic** (design §6.1): 50 seeded matched (gold, prediction) pairs. Do the two readings
  make the same assertion or request? The two sides are shown in a seeded random order, so
  the agent can't tell which is the reference.
- **attribution** (design §6.2, AM-09): every prediction whose quote verified exactly (or
  ambiguously) at its locator. Does the passage express the statement? Fuzzy and rejected
  quotes are incorrect for the gate by rule and get no task.

A fresh Claude Code agent judges the tasks (`docs/gate-judging-agent.md`). A task holds an ID
with no meaning, its kind, passages and statements: no variant, run, stratum, score or
predicted label (AC-11). The map from task IDs to occurrence IDs is a separate file.

The lead reviews every "no" (ADR 0027): Agree (stays no), Disagree (becomes yes), Not sure
(stays no, flagged). `adopt` refuses while a "no" is unreviewed or was answered on other
content. Text stays in the gitignored `data/work/gate/judge/`; the committed record
(`data/manifests/gate/judge.json`) holds seeds, counts and hashes.
"""

from __future__ import annotations

import hashlib
import json
import random
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from evidence_mapper.annotate import review as review_mod
from evidence_mapper.annotate.inputs import AnnotateError
from evidence_mapper.config import REPO_ROOT
from evidence_mapper.evaluation import gate_scores as gs
from evidence_mapper.evaluation.gate_engineering import e1_predictions
from evidence_mapper.evaluation.gate_inputs import GATE_RUN, GateInputs
from evidence_mapper.split.text import sha256_file

SEMANTIC_N = 50
VERIFIED = ("exact", "ambiguous")
INSTRUCTIONS = "docs/gate-judging-agent.md"
SPAN_JOIN = " … "


class JudgeError(AnnotateError):
    """A judgment file or review is refused. Nothing was written."""


def work_dir(data_dir: Path) -> Path:
    return data_dir / "work" / "gate" / "judge"


def record_path(data_dir: Path) -> Path:
    return data_dir / "manifests" / "gate" / "judge.json"


class Side(BaseModel):
    model_config = ConfigDict(extra="forbid")
    passage: str
    statement: str


class Task(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_id: str
    kind: Literal["semantic", "attribution"]
    first: Side
    second: Side | None = None  # semantic only


class KeyEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["semantic", "attribution"]
    prediction: str
    gold: str | None = None
    gold_first: bool | None = None


class Judgment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_id: str
    verdict: Literal["yes", "no"]
    note: str | None = None


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answer: Literal["agree", "disagree", "not_sure"]
    note: str | None = None
    content_sha256: str
    at: str


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run: str
    seed: int
    semantic_tasks: int
    attribution_tasks: int
    fuzzy_predictions: int
    rejected_quotes: int
    tasks_sha256: str
    keymap_sha256: str
    instructions_sha256: str
    judgments_sha256: str | None = None
    judgments: dict[str, int] = {}
    review: dict[str, int] = {}
    review_sha256: str | None = None
    reference_sha256: str | None = None
    review_hours: float | None = None
    adopted_at: str | None = None


def _write(path: Path, data: Any) -> str:
    review_mod._write_json(path, data)
    return sha256_file(path)


def load_record(data_dir: Path) -> Record | None:
    p = record_path(data_dir)
    return Record.model_validate_json(p.read_text(encoding="utf-8")) if p.is_file() else None


def save_record(data_dir: Path, rec: Record) -> Path:
    p = record_path(data_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(rec.model_dump(mode="json"), indent=1, sort_keys=True) + "\n", "utf-8")
    return p


# Tasks


def build_tasks(inp: GateInputs, seed: int) -> tuple[list[Task], dict[str, KeyEntry], Record]:
    c = inp.chains[GATE_RUN]
    v = inp.variants[GATE_RUN]
    preds = {p.occurrence_id: p for p in e1_predictions(inp, c)}
    texts = {t.record.comment_id: t.text for t in inp.ctx.tasks}
    gold = {o.occurrence_id: o for o in inp.occurrences}
    ex = gs.extract(inp, v)
    rng = random.Random(seed)

    def pred_side(pid: str) -> Side:
        p = preds[pid]
        return Side(
            passage=texts[p.comment_id][p.task_start : p.task_end],
            statement=str(p.output["normalized_statement"]),
        )

    def gold_side(gid: str) -> Side:
        o = gold[gid]
        passage = SPAN_JOIN.join(inp.pages[(s.doc_id, s.page)][s.start : s.end] for s in o.spans)
        return Side(passage=passage, statement=o.normalized_statement)

    raw: list[tuple[Task, KeyEntry]] = []
    matched = sorted(ex.pred_gold.items())
    for pid, gid in rng.sample(matched, min(SEMANTIC_N, len(matched))):
        gold_first = rng.random() < 0.5
        a, b = (gold_side(gid), pred_side(pid)) if gold_first else (pred_side(pid), gold_side(gid))
        raw.append(
            (
                Task(task_id="", kind="semantic", first=a, second=b),
                KeyEntry(kind="semantic", prediction=pid, gold=gid, gold_first=gold_first),
            )
        )
    for pid in sorted(preds):
        if preds[pid].span_status in VERIFIED:
            raw.append(
                (
                    Task(task_id="", kind="attribution", first=pred_side(pid)),
                    KeyEntry(kind="attribution", prediction=pid),
                )
            )
    rng.shuffle(raw)
    used: set[str] = set()
    tasks: list[Task] = []
    keymap: dict[str, KeyEntry] = {}
    for t, k in raw:
        while True:
            tid = f"j-{rng.getrandbits(32):08x}"
            if tid not in used:
                used.add(tid)
                break
        tasks.append(t.model_copy(update={"task_id": tid}))
        keymap[tid] = k
    rejected = int(inp.manifests[c.run_ids["e1"]].counts.get("spans_rejected", 0))
    rec = Record(
        run=GATE_RUN,
        seed=seed,
        semantic_tasks=sum(1 for k in keymap.values() if k.kind == "semantic"),
        attribution_tasks=sum(1 for k in keymap.values() if k.kind == "attribution"),
        fuzzy_predictions=sum(1 for p in preds.values() if p.span_status == "fuzzy"),
        rejected_quotes=rejected,
        tasks_sha256="",
        keymap_sha256="",
        instructions_sha256=sha256_file(REPO_ROOT / INSTRUCTIONS),
    )
    return tasks, keymap, rec


def write_tasks(inp: GateInputs, seed: int) -> tuple[Path, Record]:
    if load_record(inp.data_dir) is not None:
        raise JudgeError(f"{record_path(inp.data_dir)} exists: the tasks are built once")
    tasks, keymap, rec = build_tasks(inp, seed)
    wd = work_dir(inp.data_dir)
    rec.tasks_sha256 = _write(wd / "tasks.json", [t.model_dump(mode="json") for t in tasks])
    rec.keymap_sha256 = _write(
        wd / "keymap.json", {k: e.model_dump(mode="json") for k, e in keymap.items()}
    )
    save_record(inp.data_dir, rec)
    return wd / "tasks.json", rec


def load_tasks(data_dir: Path) -> dict[str, Task]:
    rec = _need(data_dir)
    p = work_dir(data_dir) / "tasks.json"
    if sha256_file(p) != rec.tasks_sha256:
        raise JudgeError(f"{p} differs from its recorded hash")
    return {t["task_id"]: Task.model_validate(t) for t in json.loads(p.read_text("utf-8"))}


def load_keymap(data_dir: Path) -> dict[str, KeyEntry]:
    rec = _need(data_dir)
    p = work_dir(data_dir) / "keymap.json"
    if sha256_file(p) != rec.keymap_sha256:
        raise JudgeError(f"{p} differs from its recorded hash")
    return {k: KeyEntry.model_validate(v) for k, v in json.loads(p.read_text("utf-8")).items()}


def _need(data_dir: Path) -> Record:
    rec = load_record(data_dir)
    if rec is None:
        raise JudgeError("No judgment tasks yet (`gate judge-tasks`)")
    return rec


# Import


def import_judgments(data_dir: Path, path: Path) -> Record:
    rec = _need(data_dir)
    if rec.adopted_at:
        raise JudgeError("The judgments are already adopted")
    tasks = load_tasks(data_dir)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        rows = [Judgment.model_validate(x) for x in data]
    except (ValueError, TypeError) as err:
        raise JudgeError(f"{path}: not a valid judgments file: {err}") from None
    ids = [r.task_id for r in rows]
    problems = []
    if dup := sorted({i for i in ids if ids.count(i) > 1}):
        problems.append(f"repeated: {', '.join(dup)}")
    if unknown := sorted(set(ids) - set(tasks)):
        problems.append(f"unknown: {', '.join(unknown)}")
    if missing := sorted(set(tasks) - set(ids)):
        problems.append(f"missing {len(missing)}: {', '.join(missing[:10])}")
    if problems:
        raise JudgeError("Refused; nothing written. " + "; ".join(problems))
    rec.judgments_sha256 = _write(
        work_dir(data_dir) / "judgments.json", [r.model_dump(mode="json") for r in rows]
    )
    keymap = load_keymap(data_dir)
    rec.judgments = {
        f"{kind}_{v}": sum(1 for r in rows if keymap[r.task_id].kind == kind and r.verdict == v)
        for kind in ("semantic", "attribution")
        for v in ("yes", "no")
    }
    save_record(data_dir, rec)
    return rec


def load_judgments(data_dir: Path) -> dict[str, Judgment]:
    rec = _need(data_dir)
    p = work_dir(data_dir) / "judgments.json"
    if not p.is_file() or sha256_file(p) != rec.judgments_sha256:
        raise JudgeError("No imported judgments, or they differ from the recorded hash")
    return {r["task_id"]: Judgment.model_validate(r) for r in json.loads(p.read_text("utf-8"))}


# Review of the "no" judgments


def review_path(data_dir: Path) -> Path:
    return work_dir(data_dir) / "review.json"


def load_review(data_dir: Path) -> dict[str, Answer]:
    p = review_path(data_dir)
    if not p.is_file():
        return {}
    return {k: Answer.model_validate(v) for k, v in json.loads(p.read_text("utf-8")).items()}


def content_sha256(t: Task, j: Judgment) -> str:
    key = {"task": t.model_dump(mode="json"), "verdict": j.verdict}
    return hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()


def negatives(data_dir: Path) -> list[tuple[Task, Judgment]]:
    tasks = load_tasks(data_dir)
    js = load_judgments(data_dir)
    return [(tasks[i], js[i]) for i in sorted(js) if js[i].verdict == "no"]


QUESTION = {
    "semantic": "The judge said these two readings do <strong>not</strong> make the same "
    "assertion or request.",
    "attribution": "The judge said this passage does <strong>not</strong> express the statement.",
}


def render_page(data_dir: Path, token: str, nonce: str) -> tuple[str, dict[str, str]]:
    e = review_mod._e
    review = load_review(data_dir)
    hashes: dict[str, str] = {}
    sections = []
    for t, j in negatives(data_dir):
        sha = content_sha256(t, j)
        hashes[t.task_id] = sha
        prior = review.get(t.task_id)
        val = prior.answer if prior and prior.content_sha256 == sha else ""
        sides = [t.first] + ([t.second] if t.second else [])
        body = "".join(
            f"<p><strong>{'Reading ' + str(i + 1) if t.second else 'Passage'}</strong></p>"
            f"<div class='quote'>{e(s.passage)}</div>"
            f"<div class='statement'>{e(s.statement)}</div>"
            for i, s in enumerate(sides)
        )
        sections.append(
            f"<section data-unit='{e(t.task_id)}' hidden><main><div class='cards'>"
            f"<div class='card' id='card-{e(t.task_id)}' data-id='{e(t.task_id)}' "
            f"data-route='/answer' data-val='{e(val)}'>"
            f"<div class='kind'>{QUESTION[t.kind]}</div>{body}"
            "<div><button data-answer='agree'>Agree (it doesn't)</button>"
            "<button data-answer='disagree'>Disagree (it does)</button>"
            "<button data-answer='not_sure'>Not sure</button></div>"
            f"<textarea placeholder='Note (optional)'>{e((prior.note or '') if prior else '')}"
            "</textarea><div class='status'></div></div></div></main></section>"
        )
    answered = sum(1 for k, s in hashes.items() if k in review and review[k].content_sha256 == s)
    page = review_mod._page(
        "Gate review: the judge's “no” answers",
        token,
        nonce,
        sections,
        {"answered": answered, "total": len(hashes)},
        "Each card is a check the judge answered “no”. Agree if that's right; Disagree if "
        "the passage does express the statement (or the two readings do say the same thing); "
        "Not sure keeps the “no”, flagged. Every click is saved.",
    )
    return page, hashes


def record_answer(data_dir: Path, hashes: dict[str, str], body: dict[str, Any]) -> dict[str, Any]:
    tid = body.get("id")
    if tid not in hashes:
        raise AnnotateError("unknown task")
    ans = body.get("answer")
    if ans not in ("agree", "disagree", "not_sure"):
        raise AnnotateError("answer must be agree, disagree or not_sure")
    review = load_review(data_dir)
    review[str(tid)] = Answer(
        answer=ans,
        note=str(body.get("note") or "").strip() or None,
        content_sha256=hashes[str(tid)],
        at=datetime.now(UTC).isoformat(timespec="seconds"),
    )
    review_mod._write_json(review_path(data_dir), {k: a.model_dump() for k, a in review.items()})
    done = sum(1 for k, s in hashes.items() if k in review and review[k].content_sha256 == s)
    return {"answered": done, "total": len(hashes)}


def server(data_dir: Path, port: int = 0) -> review_mod.ReviewServer:
    state: dict[str, dict[str, str]] = {}

    def render(token: str, nonce: str) -> str:
        page, hashes = render_page(data_dir, token, nonce)
        state["hashes"] = hashes
        return page

    render("", "")
    return review_mod.ReviewServer(
        render, {"/answer": lambda body: record_answer(data_dir, state["hashes"], body)}, port
    )


# Adopt


class Final(BaseModel):
    model_config = ConfigDict(extra="forbid")
    verdict: Literal["yes", "no"]
    reviewed: bool
    uncertain: bool = False


def adopt(data_dir: Path) -> Record:
    rec = _need(data_dir)
    review = load_review(data_dir)
    js = load_judgments(data_dir)
    neg = negatives(data_dir)
    open_ = [t.task_id for t, j in neg if t.task_id not in review]
    stale = [
        t.task_id
        for t, j in neg
        if t.task_id in review and review[t.task_id].content_sha256 != content_sha256(t, j)
    ]
    if open_ or stale:
        raise JudgeError(
            "Refused; nothing written. "
            + (f"Unreviewed: {', '.join(open_)}. " if open_ else "")
            + (f"Answered on other content: {', '.join(stale)}." if stale else "")
        )
    final: dict[str, Final] = {}
    counts = {"agree": 0, "disagree": 0, "not_sure": 0}
    for tid, j in js.items():
        if j.verdict == "yes":
            final[tid] = Final(verdict="yes", reviewed=False)
            continue
        a = review[tid]
        counts[a.answer] += 1
        final[tid] = Final(
            verdict="yes" if a.answer == "disagree" else "no",
            reviewed=True,
            uncertain=a.answer == "not_sure",
        )
    rec.reference_sha256 = _write(
        work_dir(data_dir) / "reference.json", {k: f.model_dump() for k, f in final.items()}
    )
    rec.review = counts
    rec.review_sha256 = (
        sha256_file(review_path(data_dir)) if review_path(data_dir).is_file() else None
    )
    rec.adopted_at = datetime.now(UTC).isoformat(timespec="seconds")
    save_record(data_dir, rec)
    return rec


def load_reference(
    data_dir: Path, *, provisional: bool = False
) -> tuple[dict[str, Final], dict[str, KeyEntry], Record]:
    """The adopted judgments. `provisional` (draft scorecards only) takes the judge's
    answers unreviewed when nothing is adopted yet."""
    rec = _need(data_dir)
    if provisional and not rec.adopted_at:
        ref = {
            k: Final(verdict=j.verdict, reviewed=False) for k, j in load_judgments(data_dir).items()
        }
        return ref, load_keymap(data_dir), rec
    p = work_dir(data_dir) / "reference.json"
    if not rec.adopted_at or not p.is_file() or sha256_file(p) != rec.reference_sha256:
        raise JudgeError("No adopted judgments (`gate judge-adopt`), or they changed")
    ref = {k: Final.model_validate(v) for k, v in json.loads(p.read_text("utf-8")).items()}
    return ref, load_keymap(data_dir), rec


def log_hours(data_dir: Path, hours: float) -> Record:
    rec = _need(data_dir)
    if hours <= 0:
        raise JudgeError("hours must be positive")
    rec.review_hours = hours
    save_record(data_dir, rec)
    return rec
