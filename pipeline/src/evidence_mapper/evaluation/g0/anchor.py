"""The lead's anchor page, U2 only (g0-unit design Decision 4; gate.md metric G and stop
criterion 3; task 6.1).

- **What is labeled:** the anchor comments in `data/manifests/g0/anchor.json`, one at a time,
  split into their grid sentences. On each sentence the lead adds propositions ("+ claim",
  "+ recommendation"), each with an optional statement, and can remove them. "Next comment"
  marks a comment done.
- **Where it goes:** `data/work/g0/anchor/lead.json` (gitignored: statements are free text),
  saved on every click. It is bound to the anchor order's and the grids file's hashes.
- **Time:** the page reports the seconds each comment is shown while the tab is visible, and
  the command prints the total.
- **Replacements (stop criterion 3):** `replace` swaps a seen comment for the next unused one
  in the anchor order and logs it. A third replacement, or one that would take the anchor
  above 360 grid sentences, is not made: the anchor stops instead, and the stop is recorded.
- **Blindness:** the page shows only the comment text. The command refuses to start once any
  G0 scorecard exists, and `g0 score` refuses until `complete` is true.

The page reuses the review server (`annotate/review.py`): 127.0.0.1, a session token, escaped
text and a strict CSP (SP-02). Messages hold IDs and counts only (SP-01).
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from evidence_mapper.annotate.inputs import AnnotateError
from evidence_mapper.annotate.models import Kind
from evidence_mapper.annotate.review import ReviewServer
from evidence_mapper.annotate.review import _e as esc
from evidence_mapper.annotate.tasks import BuiltTask
from evidence_mapper.evaluation.g0.grid import AnchorFile, CommentGrid
from evidence_mapper.evaluation.g0.tasks import header_line, one_line

MAX_REPLACEMENTS = 2  # gate.md stop criterion 3: a third replacement stops the anchor
MAX_ANCHOR_SENTENCES = 360  # stop criterion 3's time cap (60 min at 10 s per sentence)
MAX_STATEMENT = 300  # characters
MAX_TICK_SECONDS = 60.0  # the page reports every 15 s; a longer tick is capped


class AnchorError(AnnotateError):
    """A refused anchor action. Nothing was saved."""


class AnchorStopped(AnchorError):
    """The anchor has stopped (stop criterion 3): G is "not measured"."""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


# --- lead.json ---


class Proposition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str  # "q<n>", unique within its comment
    sentence: str  # a grid unit ID, `<comment-id>#s<nnnn>`
    kind: Kind
    statement: str | None = None
    added_at: str


class CommentLabels(BaseModel):
    model_config = ConfigDict(extra="forbid")

    propositions: list[Proposition] = Field(default_factory=list)
    done: bool = False
    seconds_open: float = 0.0
    next_id: int = 1
    updated_at: str | None = None


class Replacement(BaseModel):
    model_config = ConfigDict(extra="forbid")

    replaced: str
    by: str
    at: str
    anchor_sentences: int  # the anchor's grid sentences after the replacement


class Stop(BaseModel):
    model_config = ConfigDict(extra="forbid")

    at: str
    reason: str  # IDs and counts only


class LeadFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    set_id: str
    anchor_sha256: str  # anchor.json
    grids_sha256: str  # the set's grids file
    started_at: str
    anchor: list[str]  # the current anchor: anchor.json's, after replacements
    replacements: list[Replacement] = Field(default_factory=list)
    stopped: Stop | None = None
    comments: dict[str, CommentLabels] = Field(default_factory=dict)

    def labels(self, comment_id: str) -> CommentLabels:
        return self.comments.setdefault(comment_id, CommentLabels())


def lead_path(data_dir: Path) -> Path:
    return data_dir / "work" / "g0" / "anchor" / "lead.json"


def scorecards(g0_manifests: Path) -> list[Path]:
    """Any G0 scorecard, draft or final (`g0 score` writes `scorecard*.json`)."""
    return sorted(g0_manifests.glob("scorecard*.json"))


def new_lead(anchor: AnchorFile, anchor_sha256: str, grids_sha256: str) -> LeadFile:
    return LeadFile(
        set_id=anchor.set_id,
        anchor_sha256=anchor_sha256,
        grids_sha256=grids_sha256,
        started_at=_now(),
        anchor=list(anchor.anchor),
    )


def load_lead(
    data_dir: Path, anchor: AnchorFile, anchor_sha256: str, grids_sha256: str
) -> LeadFile:
    """The saved labels, or a fresh file (not yet written). Refused if they were made against
    a different anchor order or grids file."""
    path = lead_path(data_dir)
    if not path.is_file():
        return new_lead(anchor, anchor_sha256, grids_sha256)
    lead = LeadFile.model_validate_json(path.read_text(encoding="utf-8"))
    problems = []
    if lead.set_id != anchor.set_id:
        problems.append(f"set {lead.set_id}, not {anchor.set_id}")
    if lead.anchor_sha256 != anchor_sha256:
        problems.append("a different anchor order (anchor.json hash)")
    if lead.grids_sha256 != grids_sha256:
        problems.append("a different grids file (hash)")
    if problems:
        raise AnchorError(f"Refused: {path} was made against " + "; ".join(problems))
    return lead


def save_lead(data_dir: Path, lead: LeadFile) -> Path:
    """Atomic write: a reader never sees half a file."""
    path = lead_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(lead.model_dump_json(indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return path


# --- state ---


def sentence_counts(anchor: AnchorFile) -> dict[str, int]:
    return {r.comment_id: r.sentences for r in anchor.order}


def anchor_sentences(lead: LeadFile, anchor: AnchorFile) -> int:
    counts = sentence_counts(anchor)
    return sum(counts[c] for c in lead.anchor)


def complete(lead: LeadFile) -> bool:
    """Every current anchor comment is done and the anchor hasn't stopped."""
    return lead.stopped is None and all(
        c in lead.comments and lead.comments[c].done for c in lead.anchor
    )


@dataclass(frozen=True)
class Progress:
    done: int
    total: int
    propositions: int
    seconds_open: float


def progress(lead: LeadFile) -> Progress:
    got = [lead.comments.get(c, CommentLabels()) for c in lead.anchor]
    return Progress(
        done=sum(1 for c in got if c.done),
        total=len(lead.anchor),
        propositions=sum(len(c.propositions) for c in got),
        seconds_open=sum(c.seconds_open for c in lead.comments.values()),
    )


def _stop(lead: LeadFile, reason: str) -> AnchorStopped:
    lead.stopped = Stop(at=_now(), reason=reason)
    return AnchorStopped(
        f'The anchor stops (gate.md stop criterion 3): {reason}. G is "not measured" and '
        "fallback 3 applies."
    )


def replace(lead: LeadFile, anchor: AnchorFile, comment_id: str) -> Replacement:
    """Swap a seen anchor comment for the next unused one in the anchor order, in place.

    Raises `AnchorError` (nothing changed) for a comment not in the anchor or a stopped
    anchor. Raises `AnchorStopped` after recording the stop in `lead` (the caller saves it)
    for a third replacement, a replacement over the sentence cap, or no comment left."""
    if lead.stopped is not None:
        raise AnchorStopped(f"Refused: the anchor stopped at {lead.stopped.at}")
    if comment_id not in lead.anchor:
        raise AnchorError(f"Refused: {comment_id} is not in the current anchor; nothing changed")
    if len(lead.replacements) >= MAX_REPLACEMENTS:
        raise _stop(
            lead,
            f"a replacement for {comment_id} would be number "
            f"{len(lead.replacements) + 1}; at most {MAX_REPLACEMENTS} are allowed",
        )
    used = set(lead.anchor) | {r.replaced for r in lead.replacements}
    nxt = next((r for r in anchor.order if r.comment_id not in used), None)
    if nxt is None:
        raise _stop(lead, f"no comment is left in the anchor order to replace {comment_id}")
    counts = sentence_counts(anchor)
    after = anchor_sentences(lead, anchor) - counts[comment_id] + nxt.sentences
    if after > MAX_ANCHOR_SENTENCES:
        raise _stop(
            lead,
            f"replacing {comment_id} with {nxt.comment_id} would bring the anchor to {after} "
            f"grid sentences, above {MAX_ANCHOR_SENTENCES}",
        )
    lead.anchor = [nxt.comment_id if c == comment_id else c for c in lead.anchor]
    rep = Replacement(replaced=comment_id, by=nxt.comment_id, at=_now(), anchor_sentences=after)
    lead.replacements.append(rep)
    return rep


# --- the page ---

STYLE = """
body{font:16px/1.5 system-ui,sans-serif;margin:0;color:#222;background:#fafafa}
header{position:sticky;top:0;background:#fff;border-bottom:1px solid #ccc;padding:.6em 1em;
 display:flex;gap:1em;align-items:center;z-index:2}
header .grow{flex:1}
.help{margin:.6em 1em;color:#444}
section{padding:0 1em 2em}
h2{font-size:1.1em;margin:.8em 0}
h2 .done{color:#2e7d32;font-size:.85em;margin-left:.6em}
.seg{font-weight:700;color:#555;margin:1.2em 0 .4em}
.row{display:grid;grid-template-columns:4.5em 1fr 22em;gap:.8em;background:#fff;
 border:1px solid #ddd;border-radius:6px;padding:.5em .7em;margin-bottom:.4em}
.row.has{border-color:#888}
.sid{color:#888;font-size:.85em;padding-top:.15em}
.txt{white-space:pre-wrap}
.props{display:flex;flex-direction:column;gap:.3em}
.prop{display:flex;gap:.4em;align-items:center}
.prop .k{font-size:.75em;font-weight:700;text-transform:uppercase;padding:.15em .4em;
 border-radius:3px;min-width:7.5em;text-align:center}
.prop .k.claim{background:#cfe0f5}.prop .k.recommendation{background:#fbd9b5}
.prop input{flex:1;font:inherit;font-size:.9em;padding:.15em .3em;min-width:0}
button{font-size:.95em;padding:.3em .7em;margin:.1em .3em .1em 0;border-radius:4px;
 border:1px solid #888;background:#fff;cursor:pointer}
button.add-claim{border-color:#4a78b5}button.add-recommendation{border-color:#c97a2a}
button.rm{padding:.1em .5em}
.nav{margin-top:1em}
#status{color:#666;font-size:.9em}#status.err{color:#c62828}
"""

SCRIPT = """
(function(){
const state=JSON.parse(document.getElementById('state').textContent);
const sections=[...document.querySelectorAll('section[data-cid]')];
let cur=sections.findIndex(s=>s.dataset.done!=='1');if(cur<0)cur=0;
let shownAt=null;
function vis(){return document.visibilityState==='visible';}
function status(msg,err){const s=document.getElementById('status');s.textContent=msg;
 s.classList.toggle('err',!!err);}
function post(path,body,keep){return fetch(path,{method:'POST',keepalive:!!keep,headers:{
 'Content-Type':'application/json','X-Review-Token':state.token},body:JSON.stringify(body)})
 .then(r=>r.json().then(j=>{if(!r.ok)throw new Error(j.error||'not saved');return j;}));}
function progress(j){if(j&&j.total!==undefined)document.getElementById('progress')
 .textContent=j.done+' of '+j.total+' comments done';}
function flush(){if(shownAt===null||!sections.length)return;const now=Date.now();
 const secs=(now-shownAt)/1000;shownAt=now;if(secs<0.5)return;
 post('/time',{comment_id:sections[cur].dataset.cid,seconds:secs},true).catch(()=>{});}
function show(i){flush();cur=Math.max(0,Math.min(sections.length-1,i));
 sections.forEach((s,j)=>{s.hidden=j!==cur;});
 document.getElementById('where').textContent=sections.length?
  ('comment '+(cur+1)+' of '+sections.length):'no comments';
 shownAt=vis()?Date.now():null;window.scrollTo(0,0);}
document.addEventListener('visibilitychange',()=>{if(vis())shownAt=Date.now();
 else{flush();shownAt=null;}});
window.addEventListener('pagehide',flush);
setInterval(()=>{if(vis())flush();},15000);
function propRow(cid,row,p){const d=document.createElement('div');d.className='prop';
 const k=document.createElement('span');k.className='k '+p.kind;k.textContent=p.kind;
 const inp=document.createElement('input');inp.type='text';inp.maxLength=state.max_statement;
 inp.placeholder='statement (optional)';inp.value=p.statement||'';
 inp.addEventListener('change',()=>{status('saving…');post('/statement',{comment_id:cid,
  id:p.id,statement:inp.value}).then(j=>{status('saved');progress(j);})
  .catch(e=>status(e.message,true));});
 const rm=document.createElement('button');rm.className='rm';rm.textContent='×';
 rm.title='remove';rm.addEventListener('click',()=>{status('saving…');
  post('/remove',{comment_id:cid,id:p.id}).then(j=>{d.remove();mark(row);status('saved');
  progress(j);}).catch(e=>status(e.message,true));});
 d.append(k,inp,rm);row.querySelector('.props').append(d);mark(row);return inp;}
function mark(row){row.classList.toggle('has',!!row.querySelector('.prop'));}
sections.forEach(sec=>{const cid=sec.dataset.cid;
 sec.querySelectorAll('.row').forEach(row=>{
  JSON.parse(row.dataset.props).forEach(p=>propRow(cid,row,p));
  row.querySelectorAll('button[data-kind]').forEach(b=>b.addEventListener('click',()=>{
   status('saving…');post('/add',{comment_id:cid,sentence:row.dataset.sid,
    kind:b.dataset.kind}).then(j=>{propRow(cid,row,j.proposition);status('saved');
    progress(j);}).catch(e=>status(e.message,true));}));});
 sec.querySelector('.next').addEventListener('click',()=>{status('saving…');
  post('/done',{comment_id:cid}).then(j=>{sec.dataset.done='1';
   sec.querySelector('h2 .done').hidden=false;progress(j);
   status(j.done===j.total?'All comments done. Press Ctrl+C in the terminal.':'saved');
   if(cur<sections.length-1)show(cur+1);}).catch(e=>status(e.message,true));});
 const prev=sec.querySelector('.prev');if(prev)prev.addEventListener('click',()=>show(cur-1));
});
document.getElementById('prev').addEventListener('click',()=>show(cur-1));
document.getElementById('next').addEventListener('click',()=>show(cur+1));
show(cur);progress(state.progress);
})();
"""

HELP = (
    "Press <b>+ claim</b> or <b>+ recommendation</b> once for each proposition a sentence "
    "states (none, one or several). Statements are optional. Press <b>Next comment</b> when a "
    "comment is done. Every click is saved. Instructions: <code>docs/g0/lead-u2.md</code>."
)


def _short_id(unit_id: str) -> str:
    return unit_id.rsplit("#", 1)[-1]


def _section(n: int, total: int, task: BuiltTask, grid: CommentGrid, labels: CommentLabels) -> str:
    cid = task.record.comment_id
    by_sentence: dict[str, list[dict[str, Any]]] = {}
    for p in labels.propositions:
        by_sentence.setdefault(p.sentence, []).append(
            {"id": p.id, "kind": p.kind.value, "statement": p.statement}
        )
    parts = [
        f"<section data-cid='{esc(cid)}' data-done='{1 if labels.done else 0}' hidden>",
        f"<h2>Comment {n} of {total}: {esc(cid)}"
        f"<span class='done'{'' if labels.done else ' hidden'}>✓ done</span></h2>",
    ]
    for i, seg in enumerate(task.record.segments):
        parts.append(f"<div class='seg'>{esc(header_line(task.text, seg.task_start))}</div>")
        for s in grid.sentences:
            if s.segment != i:
                continue
            props = json.dumps(by_sentence.get(s.unit_id, []))
            parts.append(
                f"<div class='row' data-sid='{esc(s.unit_id)}' data-props='{esc(props)}'>"
                f"<div class='sid'>{esc(_short_id(s.unit_id))}</div>"
                f"<div class='txt'>{esc(one_line(task.text[s.start : s.end]))}</div>"
                "<div><button class='add-claim' data-kind='claim'>+ claim</button>"
                "<button class='add-recommendation' data-kind='recommendation'>"
                "+ recommendation</button><div class='props'></div></div></div>"
            )
    parts.append(
        "<div class='nav'>"
        + ("<button class='prev'>← Previous comment</button>" if n > 1 else "")
        + "<button class='next'>Next comment →</button></div></section>"
    )
    return "".join(parts)


def render_page(
    lead: LeadFile,
    tasks: dict[str, BuiltTask],
    grids: dict[str, CommentGrid],
    token: str,
    nonce: str,
) -> str:
    total = len(lead.anchor)
    sections = [
        _section(n, total, tasks[cid], grids[cid], lead.comments.get(cid, CommentLabels()))
        for n, cid in enumerate(lead.anchor, start=1)
    ]
    p = progress(lead)
    state = json.dumps(
        {
            "token": token,
            "max_statement": MAX_STATEMENT,
            "progress": {"done": p.done, "total": p.total},
        }
    ).replace("<", "\\u003c")
    title = "G0 anchor (U2)"
    return (
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
        f"<title>{title}</title><style nonce='{nonce}'>{STYLE}</style></head><body>"
        f"<header><strong>{title}</strong><span id='progress'></span>"
        "<span class='grow'></span><span id='status'></span>"
        "<button id='prev'>←</button><span id='where'></span><button id='next'>→</button>"
        f"</header><p class='help'>{HELP}</p>"
        + "".join(sections)
        + f"<script type='application/json' id='state' nonce='{nonce}'>{state}</script>"
        f"<script nonce='{nonce}'>{SCRIPT}</script></body></html>"
    )


# --- the server's routes ---


def _clean_statement(raw: object) -> str | None:
    if raw is None:
        return None
    text = " ".join(str(raw).split())[:MAX_STATEMENT]
    return text or None


def make_routes(
    data_dir: Path,
    load: Callable[[], LeadFile],
    grids: dict[str, CommentGrid],
) -> dict[str, Callable[[dict[str, Any]], dict[str, Any]]]:
    """The POST handlers. Each reloads lead.json, checks the request against the current
    anchor and the grid, changes one thing and saves. A handler raises `AnchorError` to
    refuse."""

    def open_comment(body: dict[str, Any]) -> tuple[LeadFile, str, CommentLabels]:
        lead = load()
        if lead.stopped is not None:
            raise AnchorError("the anchor has stopped; nothing is saved")
        cid = body.get("comment_id")
        if not isinstance(cid, str) or cid not in lead.anchor:
            raise AnchorError("unknown comment")
        return lead, cid, lead.labels(cid)

    def reply(lead: LeadFile, **extra: Any) -> dict[str, Any]:
        p = progress(lead)
        return {"done": p.done, "total": p.total, **extra}

    def find(labels: CommentLabels, body: dict[str, Any]) -> Proposition:
        pid = body.get("id")
        for p in labels.propositions:
            if p.id == pid:
                return p
        raise AnchorError("unknown proposition")

    def touch(data: CommentLabels) -> None:
        data.updated_at = _now()

    def add(body: dict[str, Any]) -> dict[str, Any]:
        lead, cid, labels = open_comment(body)
        sid, kind = body.get("sentence"), body.get("kind")
        if sid not in {s.unit_id for s in grids[cid].sentences}:
            raise AnchorError("unknown sentence")
        if kind not in (Kind.claim.value, Kind.recommendation.value):
            raise AnchorError("kind must be claim or recommendation")
        p = Proposition(
            id=f"q{labels.next_id}", sentence=str(sid), kind=Kind(kind), added_at=_now()
        )
        labels.next_id += 1
        labels.propositions.append(p)
        touch(labels)
        save_lead(data_dir, lead)
        return reply(lead, proposition={"id": p.id, "kind": p.kind.value, "statement": p.statement})

    def statement(body: dict[str, Any]) -> dict[str, Any]:
        lead, _, labels = open_comment(body)
        find(labels, body).statement = _clean_statement(body.get("statement"))
        touch(labels)
        save_lead(data_dir, lead)
        return reply(lead)

    def remove(body: dict[str, Any]) -> dict[str, Any]:
        lead, _, labels = open_comment(body)
        p = find(labels, body)
        labels.propositions = [x for x in labels.propositions if x.id != p.id]
        touch(labels)
        save_lead(data_dir, lead)
        return reply(lead)

    def done(body: dict[str, Any]) -> dict[str, Any]:
        lead, _, labels = open_comment(body)
        labels.done = True
        touch(labels)
        save_lead(data_dir, lead)
        return reply(lead)

    def tick(body: dict[str, Any]) -> dict[str, Any]:
        lead, _, labels = open_comment(body)
        try:
            secs = float(body.get("seconds", 0))
        except (TypeError, ValueError):
            raise AnchorError("seconds must be a number") from None
        if not 0 <= secs < float("inf"):
            raise AnchorError("seconds must be a number")
        labels.seconds_open = round(labels.seconds_open + min(secs, MAX_TICK_SECONDS), 1)
        save_lead(data_dir, lead)
        return reply(lead)

    return {"/add": add, "/statement": statement, "/remove": remove, "/done": done, "/time": tick}


def anchor_server(
    data_dir: Path,
    load: Callable[[], LeadFile],
    tasks: dict[str, BuiltTask],
    grids: dict[str, CommentGrid],
    port: int = 0,
) -> ReviewServer:
    """The anchor page's server. `tasks` and `grids` must cover every comment the anchor can
    hold (the whole set), so a replacement made while the page is open still renders.
    lead.json is written as soon as the page is served, so the start is on record."""
    lead = load()
    missing = [c for c in lead.anchor if c not in tasks or c not in grids]
    if missing:
        raise AnchorError(f"no text or grid for {', '.join(missing)}")
    save_lead(data_dir, lead)

    def render(token: str, nonce: str) -> str:
        return render_page(load(), tasks, grids, token, nonce)

    return ReviewServer(render, make_routes(data_dir, load, grids), port)
