"""The lead's review of reader A's anchor labels (g0b design Decision 6; gate.md D; task 6.1).

- **What is reviewed:** reader A's memoryless U2 labels on the anchor (`anchor.grids.json`),
  one comment per screen, every grid sentence in order. Under each sentence: reader A's
  propositions, each with its kind and statement, or "none".
- **Marks:** Agree or Disagree on each proposition, with an optional reason from the frozen
  list after Disagree; "+ Missing claim" and "+ Missing recommendation" on every sentence,
  each press one Missing mark, removable. "Next comment", and → in the header, mark a comment
  done and move on; both are refused until every proposition on it has a mark. "Previous"
  moves freely, and the header links every comment not yet done. Opening a comment focuses
  its first unmarked proposition. A done comment can be reopened and changed (g1r-qwen-review
  design Decision 3 fixed the header's →, which used to move on without marking done).
- **Where it goes:** `data/work/g0b/anchor/review.json` (gitignored), saved on every click.
  It is bound to the anchor grids file's hash and to the labels file behind each comment's
  read (`reads.json`): if reader A's labels change, the old review is refused.
- **Time:** seconds each comment is shown while the tab is visible.
- **No reader or model name** is shown.

The page reuses the review server (`annotate/review.py`): 127.0.0.1, a session token, escaped
text and a strict CSP (SP-02). Messages hold IDs and counts only (SP-01).
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Callable, Mapping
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
from evidence_mapper.evaluation.g0 import reads as r
from evidence_mapper.evaluation.g0.grid import CommentGrid
from evidence_mapper.evaluation.g0.tasks import Unit, header_line, one_line
from evidence_mapper.evaluation.g0b.constants import DEFINITIONS, Mark, Reason

MAX_TICK_SECONDS = 60.0  # the page reports every 15 s; a longer tick is capped
MAX_REREAD_FAILURES = 1  # gate.md stop criterion 2: more than 1 anchor comment: D not measured


class ReviewError(AnnotateError):
    """A refused review action. Nothing was saved."""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


# --- reader A's anchor labels ---


@dataclass(frozen=True)
class ReaderLabels:
    """Reader A's valid anchor reads: per comment, its propositions by sentence, and the
    labels file each came from. `failed` holds comments that failed after their re-read."""

    propositions: dict[str, dict[str, list[r.Proposition]]]  # comment -> unit ID -> list
    files: dict[str, str]  # comment -> labels file SHA-256
    failed: list[str]

    def binding(self) -> str:
        """One hash over every (comment, labels file) pair the review is bound to."""
        body = json.dumps(sorted(self.files.items()), separators=(",", ":"))
        return hashlib.sha256(body.encode()).hexdigest()


def reader_labels(
    data_dir: Path, reads: r.ReadsFile, set_id: str, comment_ids: list[str]
) -> ReaderLabels:
    """Reader A's anchor labels from the kept copies. Raises `ReviewError` unless every
    anchor comment has a valid read or failed after its one re-read, and at most one did
    (stop criterion 2)."""
    cov = r.coverage(reads, set_id, Unit.u2, r.Reader.a, comment_ids)
    failed = cov.failed_after_reread()
    waiting = [c for c in comment_ids if c not in cov.valid and c not in failed]
    if waiting:
        raise ReviewError(
            f"Refused: reader A's anchor reads aren't all imported ({len(waiting)} comments "
            f"without a valid read or a failed re-read, first {waiting[0]})"
        )
    if len(failed) > MAX_REREAD_FAILURES:
        raise ReviewError(
            f"Refused: {len(failed)} anchor comments failed after a re-read (stop criterion 2: "
            'more than 1, so D is "not measured")'
        )
    stored = {
        i.labels_sha256: i.stored
        for i in reads.imports
        if (i.set_id, i.unit, i.reader) == (set_id, Unit.u2, r.Reader.a)
    }
    parsed: dict[str, r.Parsed] = {}
    props: dict[str, dict[str, list[r.Proposition]]] = {}
    for cid, sha in cov.valid.items():
        if sha not in parsed:
            path = data_dir / stored[sha]
            body = path.read_text(encoding="utf-8")
            if hashlib.sha256(body.encode("utf-8")).hexdigest() != sha:
                raise ReviewError(f"Refused: the kept labels file {stored[sha]} has changed")
            parsed[sha] = r.parse(body, Unit.u2, set_id)
        read = parsed[sha].comments[cid]
        assert isinstance(read, r.U2Comment)
        props[cid] = {u: list(ps) for u, ps in read.units.items() if ps}
    return ReaderLabels(props, dict(cov.valid), failed)


# --- review.json ---


class PropMark(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mark: Mark
    reason: Reason | None = None
    at: str


class MissingMark(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str  # "m<n>", unique within its comment
    sentence: str
    kind: Kind
    at: str


class CommentReview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    marks: dict[str, PropMark] = Field(default_factory=dict)  # "<unit-id>/<index>" -> mark
    missing: list[MissingMark] = Field(default_factory=list)
    done: bool = False
    seconds_open: float = 0.0
    next_id: int = 1
    updated_at: str | None = None


class ReviewFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    set_id: str
    grids_sha256: str  # anchor.grids.json
    labels_binding: str  # ReaderLabels.binding()
    labels_files: dict[str, str]  # comment -> labels file SHA-256
    started_at: str
    comments: dict[str, CommentReview] = Field(default_factory=dict)

    def comment(self, comment_id: str) -> CommentReview:
        return self.comments.setdefault(comment_id, CommentReview())


def prop_key(unit_id: str, index: int) -> str:
    return f"{unit_id}/{index}"


G0B_REVIEW_FILE = Path("work") / "g0b" / "anchor" / "review.json"  # relative to the data dir


def review_path(data_dir: Path, review_file: Path = G0B_REVIEW_FILE) -> Path:
    """Where the review is saved: `review_file` under the data directory (G0b's by default;
    G1r passes its own)."""
    return data_dir / review_file


def load_review(
    data_dir: Path,
    set_id: str,
    grids_sha256: str,
    labels: ReaderLabels,
    *,
    review_file: Path = G0B_REVIEW_FILE,
) -> ReviewFile:
    """The saved review, or a fresh one (not yet written). Refused if it was made against a
    different grids file or different labels."""
    path = review_path(data_dir, review_file)
    if not path.is_file():
        return ReviewFile(
            set_id=set_id,
            grids_sha256=grids_sha256,
            labels_binding=labels.binding(),
            labels_files=dict(labels.files),
            started_at=_now(),
        )
    rv = ReviewFile.model_validate_json(path.read_text(encoding="utf-8"))
    problems = []
    if rv.set_id != set_id:
        problems.append(f"set {rv.set_id}, not {set_id}")
    if rv.grids_sha256 != grids_sha256:
        problems.append("a different anchor grids file (hash)")
    if rv.labels_binding != labels.binding():
        changed = sorted(
            c
            for c in set(rv.labels_files) | set(labels.files)
            if rv.labels_files.get(c) != labels.files.get(c)
        )
        problems.append("different reader A labels (changed for: " + ", ".join(changed[:5]) + ")")
    if problems:
        raise ReviewError(f"Refused: {path} was made against " + "; ".join(problems))
    return rv


def save_review(data_dir: Path, rv: ReviewFile, *, review_file: Path = G0B_REVIEW_FILE) -> Path:
    path = review_path(data_dir, review_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(rv.model_dump_json(indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return path


# --- state ---


def keys(labels: ReaderLabels, comment_id: str) -> list[str]:
    """Every proposition key of one comment, in sentence order then list order."""
    return [
        prop_key(u, i)
        for u, ps in sorted(labels.propositions.get(comment_id, {}).items())
        for i in range(len(ps))
    ]


def unmarked(rv: ReviewFile, labels: ReaderLabels, comment_id: str) -> list[str]:
    marks = rv.comments.get(comment_id, CommentReview()).marks
    return [k for k in keys(labels, comment_id) if k not in marks]


def reviewed(labels: ReaderLabels, comment_ids: list[str]) -> list[str]:
    """The comments under review: the anchor less any that failed after a re-read."""
    return [c for c in comment_ids if c in labels.files]


def complete(rv: ReviewFile, labels: ReaderLabels, comment_ids: list[str]) -> bool:
    """Every reviewed comment is done and every proposition has a mark."""
    return all(
        rv.comments.get(c, CommentReview()).done and not unmarked(rv, labels, c)
        for c in reviewed(labels, comment_ids)
    )


@dataclass(frozen=True)
class Progress:
    done: int
    total: int
    propositions: int
    marked: int
    missing: int
    seconds_open: float


def progress(rv: ReviewFile, labels: ReaderLabels, comment_ids: list[str]) -> Progress:
    ids = reviewed(labels, comment_ids)
    got = [rv.comments.get(c, CommentReview()) for c in ids]
    n = sum(len(keys(labels, c)) for c in ids)
    return Progress(
        done=sum(1 for c in got if c.done),
        total=len(ids),
        propositions=n,
        marked=n - sum(len(unmarked(rv, labels, c)) for c in ids),
        missing=sum(len(c.missing) for c in got),
        seconds_open=sum(c.seconds_open for c in rv.comments.values()),
    )


# --- the page ---

STYLE = """
body{font:16px/1.5 system-ui,sans-serif;margin:0;color:#222;background:#fafafa}
header{position:sticky;top:0;background:#fff;border-bottom:1px solid #ccc;padding:.5em 1em;
 z-index:2}
header .bar{display:flex;gap:1em;align-items:center}
header .grow{flex:1}
dl.defs{margin:.4em 0 0;font-size:.85em;color:#333;display:grid;
 grid-template-columns:6.5em 1fr;gap:.1em .6em}
dl.defs dt{font-weight:700}dl.defs dd{margin:0}
.help{margin:.6em 1em;color:#444;font-size:.9em}
section{padding:0 1em 2em}
h2{font-size:1.1em;margin:.8em 0}
h2 .done{color:#2e7d32;font-size:.85em;margin-left:.6em}
.seg{font-weight:700;color:#555;margin:1.2em 0 .4em}
.row{display:grid;grid-template-columns:4.5em 1fr 30em;gap:.8em;background:#fff;
 border:1px solid #ddd;border-radius:6px;padding:.5em .7em;margin-bottom:.4em}
.sid{color:#888;font-size:.85em;padding-top:.15em}
.txt{white-space:pre-wrap}
.prop{border:1px solid #ccc;border-radius:4px;padding:.3em .4em;margin-bottom:.3em}
.prop:focus{outline:3px solid #4a78b5}
.prop[data-mark=agree]{background:#e3f2e1}.prop[data-mark=disagree]{background:#fbe3e3}
.prop .k{font-size:.75em;font-weight:700;text-transform:uppercase;padding:.1em .4em;
 border-radius:3px;margin-right:.4em}
.k.claim{background:#cfe0f5}.k.recommendation{background:#fbd9b5}
.prop .st{font-size:.92em}
.prop .acts{margin-top:.2em}
.none{color:#888;font-style:italic;margin-bottom:.3em}
.miss{display:flex;gap:.4em;align-items:center;font-size:.85em;margin-bottom:.2em}
button{font-size:.9em;padding:.2em .6em;margin:.1em .3em .1em 0;border-radius:4px;
 border:1px solid #888;background:#fff;cursor:pointer}
button[disabled]{opacity:.45;cursor:not-allowed}
button.on{font-weight:700;border-width:2px}
select{font-size:.85em}
.nav{margin-top:1em}
#status{color:#666;font-size:.9em}#status.err{color:#c62828}
.todo{font-size:.85em;color:#555;margin-top:.2em}.todo a{margin-left:.1em}
"""

SCRIPT = """
(function(){
const state=JSON.parse(document.getElementById('state').textContent);
const sections=[...document.querySelectorAll('section[data-cid]')];
let cur=sections.findIndex(s=>s.dataset.done!=='1');if(cur<0)cur=0;
let shownAt=null;let focusIdx=0;
function vis(){return document.visibilityState==='visible';}
function status(msg,err){const s=document.getElementById('status');s.textContent=msg;
 s.classList.toggle('err',!!err);}
function post(path,body,keep){return fetch(path,{method:'POST',keepalive:!!keep,headers:{
 'Content-Type':'application/json','X-Review-Token':state.token},body:JSON.stringify(body)})
 .then(r=>r.json().then(j=>{if(!r.ok)throw new Error(j.error||'not saved');return j;}));}
function progress(j){if(j&&j.total!==undefined)document.getElementById('progress')
 .textContent=j.done+' of '+j.total+' comments done; '+j.marked+' of '+j.propositions+
 ' propositions marked';}
function flush(){if(shownAt===null||!sections.length)return;const now=Date.now();
 const secs=(now-shownAt)/1000;shownAt=now;if(secs<0.5)return;
 post('/time',{comment_id:sections[cur].dataset.cid,seconds:secs},true).catch(()=>{});}
function props(){return sections.length?[...sections[cur].querySelectorAll('.prop')]:[];}
function canNext(sec){return [...sec.querySelectorAll('.prop')].every(p=>p.dataset.mark);}
function refresh(sec){sec.querySelector('.next').disabled=!canNext(sec);
 if(sections[cur]===sec)document.getElementById('next').disabled=!canNext(sec);}
function todo(){const t=document.getElementById('todo');t.textContent='';
 const left=sections.map((s,i)=>i).filter(i=>sections[i].dataset.done!=='1');
 if(!left.length){t.textContent='all comments done';return;}
 t.append('not done:');left.forEach(i=>{const a=document.createElement('a');a.href='#';
  a.dataset.goto=String(i);a.textContent=String(i+1);
  a.addEventListener('click',e=>{e.preventDefault();show(i);});t.append(' ',a);});}
function focusProp(i){const ps=props();if(!ps.length)return;
 focusIdx=Math.max(0,Math.min(ps.length-1,i));ps[focusIdx].focus();}
function show(i){flush();cur=Math.max(0,Math.min(sections.length-1,i));
 sections.forEach((s,j)=>{s.hidden=j!==cur;});
 document.getElementById('where').textContent=sections.length?
  ('comment '+(cur+1)+' of '+sections.length):'no comments';
 document.getElementById('next').disabled=!sections.length||!canNext(sections[cur]);
 shownAt=vis()?Date.now():null;window.scrollTo(0,0);focusIdx=0;
 const ps=props();const f=ps.findIndex(p=>!p.dataset.mark);if(f>=0)focusProp(f);}
function markDone(sec){status('saving…');
 post('/done',{comment_id:sec.dataset.cid}).then(j=>{sec.dataset.done='1';
  sec.querySelector('h2 .done').hidden=false;progress(j);todo();
  status(j.done===j.total?'All comments done. Press Ctrl+C in the terminal.':'saved');
  if(cur<sections.length-1)show(cur+1);}).catch(e=>status(e.message,true));}
document.addEventListener('visibilitychange',()=>{if(vis())shownAt=Date.now();
 else{flush();shownAt=null;}});
window.addEventListener('pagehide',flush);
setInterval(()=>{if(vis())flush();},15000);
function setMark(sec,p,mark){const cid=sec.dataset.cid;status('saving…');
 post('/mark',{comment_id:cid,key:p.dataset.key,mark:mark}).then(j=>{p.dataset.mark=mark;
  p.querySelector('.agree').classList.toggle('on',mark==='agree');
  p.querySelector('.disagree').classList.toggle('on',mark==='disagree');
  const sel=p.querySelector('select');sel.hidden=mark!=='disagree';
  if(mark!=='disagree')sel.value='';refresh(sec);status('saved');progress(j);})
 .catch(e=>status(e.message,true));}
function missRow(sec,row,m){const d=document.createElement('div');d.className='miss';
 const k=document.createElement('span');k.className='k '+m.kind;
 k.textContent='missing '+m.kind;
 const rm=document.createElement('button');rm.textContent='remove';
 rm.addEventListener('click',()=>{status('saving…');post('/unmissing',{comment_id:
  sec.dataset.cid,id:m.id}).then(j=>{d.remove();status('saved');progress(j);})
  .catch(e=>status(e.message,true));});
 d.append(k,rm);row.querySelector('.missing').append(d);}
sections.forEach(sec=>{const cid=sec.dataset.cid;
 sec.querySelectorAll('.prop').forEach(p=>{
  p.querySelector('.agree').addEventListener('click',()=>setMark(sec,p,'agree'));
  p.querySelector('.disagree').addEventListener('click',()=>setMark(sec,p,'disagree'));
  const sel=p.querySelector('select');
  sel.addEventListener('change',()=>{status('saving…');post('/reason',{comment_id:cid,
   key:p.dataset.key,reason:sel.value||null}).then(j=>{status('saved');progress(j);})
   .catch(e=>status(e.message,true));});});
 sec.querySelectorAll('.row').forEach(row=>{
  JSON.parse(row.dataset.missing).forEach(m=>missRow(sec,row,m));
  row.querySelectorAll('button[data-kind]').forEach(b=>b.addEventListener('click',()=>{
   status('saving…');post('/missing',{comment_id:cid,sentence:row.dataset.sid,
    kind:b.dataset.kind}).then(j=>{missRow(sec,row,j.missing);status('saved');progress(j);})
    .catch(e=>status(e.message,true));}));});
 sec.querySelector('.next').addEventListener('click',()=>markDone(sec));
 const prev=sec.querySelector('.prev');if(prev)prev.addEventListener('click',()=>show(cur-1));
 refresh(sec);
});
document.addEventListener('keydown',e=>{
 if(e.target.tagName==='SELECT'||e.ctrlKey||e.metaKey||e.altKey)return;
 const ps=props();const k=e.key.toLowerCase();
 if(k==='j'){focusProp(focusIdx+1);e.preventDefault();}
 else if(k==='k'){focusProp(focusIdx-1);e.preventDefault();}
 else if((k==='a'||k==='d')&&ps.length){const p=document.activeElement&&
  document.activeElement.classList.contains('prop')?document.activeElement:ps[focusIdx];
  focusIdx=ps.indexOf(p);setMark(sections[cur],p,k==='a'?'agree':'disagree');
  e.preventDefault();}});
document.getElementById('prev').addEventListener('click',()=>show(cur-1));
document.getElementById('next').addEventListener('click',()=>{
 if(sections.length)markDone(sections[cur]);});
show(cur);progress(state.progress);todo();
})();
"""


@dataclass(frozen=True)
class PageText:
    """What the page says that isn't data: its title, the help line (naming the instructions
    file) and the definitions. G0b's by default; G1r passes its own, from its constants."""

    title: str
    help: str  # trusted HTML
    definitions: Mapping[str, str]


HELP = (
    "Mark every proposition <b>Agree</b> or <b>Disagree</b> (keys A and D; J and K move). "
    "After Disagree you may pick a reason. Press <b>+ Missing claim</b> or <b>+ Missing "
    "recommendation</b> once for each proposition a sentence states that isn't listed. "
    "<b>Next comment</b> works once every proposition on the screen has a mark. Every click "
    "is saved. Instructions: <code>docs/g0b/lead-review.md</code>."
)
G0B_PAGE = PageText(title="G0b review (memoryless U2)", help=HELP, definitions=DEFINITIONS)


def _short_id(unit_id: str) -> str:
    return unit_id.rsplit("#", 1)[-1]


def _definitions(definitions: Mapping[str, str]) -> str:
    return (
        "<dl class='defs'>"
        + "".join(f"<dt>{esc(k)}</dt><dd>{esc(v)}</dd>" for k, v in definitions.items())
        + "</dl>"
    )


def _prop(key: str, p: r.Proposition, m: PropMark | None) -> str:
    mark = m.mark.value if m else ""
    reason = m.reason.value if m and m.reason else ""
    options = "<option value=''>reason (optional)</option>" + "".join(
        f"<option value='{esc(x.value)}'{' selected' if x.value == reason else ''}>"
        f"{esc(x.value)}</option>"
        for x in Reason
    )
    return (
        f"<div class='prop' tabindex='0' data-key='{esc(key)}' data-mark='{esc(mark)}'>"
        f"<span class='k {esc(p.kind.value)}'>{esc(p.kind.value)}</span>"
        f"<span class='st'>{esc(one_line(p.statement))}</span><div class='acts'>"
        f"<button class='agree{' on' if mark == 'agree' else ''}'>Agree</button>"
        f"<button class='disagree{' on' if mark == 'disagree' else ''}'>Disagree</button>"
        f"<select{'' if mark == 'disagree' else ' hidden'}>{options}</select></div></div>"
    )


def _section(
    n: int,
    total: int,
    task: BuiltTask,
    grid: CommentGrid,
    props: dict[str, list[r.Proposition]],
    cr: CommentReview,
) -> str:
    cid = task.record.comment_id
    missing: dict[str, list[dict[str, str]]] = {}
    for m in cr.missing:
        missing.setdefault(m.sentence, []).append({"id": m.id, "kind": m.kind.value})
    parts = [
        f"<section data-cid='{esc(cid)}' data-done='{1 if cr.done else 0}' hidden>",
        f"<h2>Comment {n} of {total}: {esc(cid)}"
        f"<span class='done'{'' if cr.done else ' hidden'}>✓ done</span></h2>",
    ]
    last = max((s.segment for s in grid.sentences), default=-1)
    for i, seg in enumerate(task.record.segments):
        if i > last:
            break  # a cut comment: nothing after its last kept sentence
        parts.append(f"<div class='seg'>{esc(header_line(task.text, seg.task_start))}</div>")
        for s in grid.sentences:
            if s.segment != i:
                continue
            listed = props.get(s.unit_id, [])
            body = "".join(
                _prop(prop_key(s.unit_id, j), p, cr.marks.get(prop_key(s.unit_id, j)))
                for j, p in enumerate(listed)
            )
            parts.append(
                f"<div class='row' data-sid='{esc(s.unit_id)}' "
                f"data-missing='{esc(json.dumps(missing.get(s.unit_id, [])))}'>"
                f"<div class='sid'>{esc(_short_id(s.unit_id))}</div>"
                f"<div class='txt'>{esc(one_line(task.text[s.start : s.end]))}</div><div>"
                + (body or "<div class='none'>none</div>")
                + "<div class='missing'></div>"
                "<button data-kind='claim'>+ Missing claim</button>"
                "<button data-kind='recommendation'>+ Missing recommendation</button>"
                "</div></div>"
            )
    parts.append(
        "<div class='nav'>"
        + ("<button class='prev'>← Previous comment</button>" if n > 1 else "")
        + "<button class='next'>Next comment →</button></div></section>"
    )
    return "".join(parts)


def render_page(
    rv: ReviewFile,
    labels: ReaderLabels,
    comment_ids: list[str],
    tasks: dict[str, BuiltTask],
    grids: dict[str, CommentGrid],
    token: str,
    nonce: str,
    *,
    page: PageText = G0B_PAGE,
) -> str:
    ids = reviewed(labels, comment_ids)
    sections = [
        _section(
            n,
            len(ids),
            tasks[cid],
            grids[cid],
            labels.propositions.get(cid, {}),
            rv.comments.get(cid, CommentReview()),
        )
        for n, cid in enumerate(ids, start=1)
    ]
    state = json.dumps({"token": token, "progress": _reply(rv, labels, comment_ids)}).replace(
        "<", "\\u003c"
    )
    title = esc(page.title)
    first = next((c for c in ids if not rv.comments.get(c, CommentReview()).done), None)
    first = first if first is not None else (ids[0] if ids else None)
    disabled = " disabled" if first is None or unmarked(rv, labels, first) else ""
    return (
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
        f"<title>{title}</title><style nonce='{nonce}'>{STYLE}</style></head><body>"
        f"<header><div class='bar'><strong>{title}</strong><span id='progress'></span>"
        "<span class='grow'></span><span id='status'></span>"
        "<button id='prev'>←</button><span id='where'></span>"
        f"<button id='next' title='Mark this comment done and go to the next'{disabled}>→</button>"
        f"</div><div class='todo' id='todo'>{_todo(rv, ids)}</div>"
        f"{_definitions(page.definitions)}</header><p class='help'>{page.help}</p>"
        + "".join(sections)
        + f"<script type='application/json' id='state' nonce='{nonce}'>{state}</script>"
        f"<script nonce='{nonce}'>{SCRIPT}</script></body></html>"
    )


def _todo(rv: ReviewFile, ids: list[str]) -> str:
    """The comments not yet done, each a link to it (by its number on the page)."""
    left = [i for i, c in enumerate(ids) if not rv.comments.get(c, CommentReview()).done]
    if not left:
        return "all comments done"
    return "not done:" + "".join(f" <a href='#' data-goto='{i}'>{i + 1}</a>" for i in left)


def _reply(rv: ReviewFile, labels: ReaderLabels, comment_ids: list[str]) -> dict[str, Any]:
    p = progress(rv, labels, comment_ids)
    return {
        "done": p.done,
        "total": p.total,
        "propositions": p.propositions,
        "marked": p.marked,
    }


# --- the server's routes ---


def make_routes(
    data_dir: Path,
    load: Callable[[], ReviewFile],
    labels: ReaderLabels,
    comment_ids: list[str],
    grids: dict[str, CommentGrid],
    *,
    review_file: Path = G0B_REVIEW_FILE,
) -> dict[str, Callable[[dict[str, Any]], dict[str, Any]]]:
    """The POST handlers. Each reloads review.json, checks the request against the anchor,
    the grid and reader A's labels, changes one thing and saves. A handler raises
    `ReviewError` to refuse."""
    ids = set(reviewed(labels, comment_ids))

    def open_comment(body: dict[str, Any]) -> tuple[ReviewFile, str, CommentReview]:
        rv = load()
        cid = body.get("comment_id")
        if not isinstance(cid, str) or cid not in ids:
            raise ReviewError("unknown comment")
        return rv, cid, rv.comment(cid)

    def save(rv: ReviewFile, cr: CommentReview, **extra: Any) -> dict[str, Any]:
        cr.updated_at = _now()
        save_review(data_dir, rv, review_file=review_file)
        return {**_reply(rv, labels, comment_ids), **extra}

    def key_of(cid: str, body: dict[str, Any]) -> str:
        key = body.get("key")
        if not isinstance(key, str) or key not in set(keys(labels, cid)):
            raise ReviewError("unknown proposition")
        return key

    def mark(body: dict[str, Any]) -> dict[str, Any]:
        rv, cid, cr = open_comment(body)
        key = key_of(cid, body)
        try:
            m = Mark(body.get("mark"))
        except ValueError:
            raise ReviewError("mark must be agree or disagree") from None
        old = cr.marks.get(key)
        reason = old.reason if old and m == Mark.disagree else None
        cr.marks[key] = PropMark(mark=m, reason=reason, at=_now())
        return save(rv, cr)

    def reason(body: dict[str, Any]) -> dict[str, Any]:
        rv, cid, cr = open_comment(body)
        key = key_of(cid, body)
        old = cr.marks.get(key)
        if old is None or old.mark != Mark.disagree:
            raise ReviewError("a reason goes only with Disagree")
        raw = body.get("reason")
        try:
            new = None if raw is None else Reason(raw)
        except ValueError:
            raise ReviewError("unknown reason") from None
        cr.marks[key] = PropMark(mark=old.mark, reason=new, at=_now())
        return save(rv, cr)

    def missing(body: dict[str, Any]) -> dict[str, Any]:
        rv, cid, cr = open_comment(body)
        sid, kind = body.get("sentence"), body.get("kind")
        if sid not in {s.unit_id for s in grids[cid].sentences}:
            raise ReviewError("unknown sentence")
        if kind not in (Kind.claim.value, Kind.recommendation.value):
            raise ReviewError("kind must be claim or recommendation")
        m = MissingMark(id=f"m{cr.next_id}", sentence=str(sid), kind=Kind(kind), at=_now())
        cr.next_id += 1
        cr.missing.append(m)
        return save(rv, cr, missing={"id": m.id, "kind": m.kind.value})

    def unmissing(body: dict[str, Any]) -> dict[str, Any]:
        rv, _, cr = open_comment(body)
        mid = body.get("id")
        if mid not in {m.id for m in cr.missing}:
            raise ReviewError("unknown Missing mark")
        cr.missing = [m for m in cr.missing if m.id != mid]
        return save(rv, cr)

    def done(body: dict[str, Any]) -> dict[str, Any]:
        rv, cid, cr = open_comment(body)
        left = unmarked(rv, labels, cid)
        if left:
            raise ReviewError(f"{len(left)} propositions on this comment have no mark yet")
        cr.done = True
        return save(rv, cr)

    def tick(body: dict[str, Any]) -> dict[str, Any]:
        rv, _, cr = open_comment(body)
        try:
            secs = float(body.get("seconds", 0))
        except (TypeError, ValueError):
            raise ReviewError("seconds must be a number") from None
        if not 0 <= secs < float("inf"):
            raise ReviewError("seconds must be a number")
        cr.seconds_open = round(cr.seconds_open + min(secs, MAX_TICK_SECONDS), 1)
        save_review(data_dir, rv, review_file=review_file)
        return _reply(rv, labels, comment_ids)

    return {
        "/mark": mark,
        "/reason": reason,
        "/missing": missing,
        "/unmissing": unmissing,
        "/done": done,
        "/time": tick,
    }


def review_server(
    data_dir: Path,
    load: Callable[[], ReviewFile],
    labels: ReaderLabels,
    comment_ids: list[str],
    tasks: dict[str, BuiltTask],
    grids: dict[str, CommentGrid],
    port: int = 0,
    *,
    review_file: Path = G0B_REVIEW_FILE,
    page: PageText = G0B_PAGE,
) -> ReviewServer:
    """The review page's server. review.json is written as soon as the page is served, so
    the start is on record."""
    rv = load()
    missing = [c for c in reviewed(labels, comment_ids) if c not in tasks or c not in grids]
    if missing:
        raise ReviewError(f"no text or grid for {', '.join(missing)}")
    save_review(data_dir, rv, review_file=review_file)

    def render(token: str, nonce: str) -> str:
        return render_page(load(), labels, comment_ids, tasks, grids, token, nonce, page=page)

    routes = make_routes(data_dir, load, labels, comment_ids, grids, review_file=review_file)
    return ReviewServer(render, routes, port)
