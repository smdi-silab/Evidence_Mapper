"""g1r-qwen-review task 2.2: the review page's navigation (design Decision 3).

- the header's → marks the current comment done (through `/done`, like "Next comment"), and
  is disabled until every proposition on the screen has a mark;
- "Previous" still moves freely;
- the header lists the comments not yet done, each a link;
- opening a comment focuses its first unmarked proposition.

The page's script runs only in a browser, so the script is checked for the wiring and the
server-rendered header and the routes for the behavior.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
from fake_annotation import AnnEnv
from g1r_helper import built_tasks, default_props, grids, labels_for, setup
from test_annotate_review import http, running

from evidence_mapper.evaluation.g0b import review as rv

REVIEW = Path("work") / "g1r" / "review.json"


@pytest.fixture
def env(ann_env: AnnEnv) -> AnnEnv:
    return setup(ann_env)


def _header(html: str) -> str:
    return html.split("</header>", 1)[0]


def _next_disabled(html: str) -> bool:
    tag = re.search(r"<button id='next'[^>]*>", html)
    assert tag
    return " disabled" in tag.group(0)


def _todo(html: str) -> list[str]:
    m = re.search(r"<div class='todo' id='todo'>(.*?)</div>", html)
    assert m
    return re.findall(r"<a href='#' data-goto='\d+'>(\d+)</a>", m.group(1)) or [m.group(1)]


def test_script_wires_header_next_to_done_and_previous_moves_freely() -> None:
    s = rv.SCRIPT
    handler = s.split("document.getElementById('next').addEventListener('click',", 1)[1]
    assert handler.lstrip().startswith("()=>{\n if(sections.length)markDone(sections[cur]);")
    assert "function markDone(sec){" in s and "post('/done',{comment_id:sec.dataset.cid})" in s
    assert "sec.querySelector('.next').addEventListener('click',()=>markDone(sec))" in s
    assert "document.getElementById('prev').addEventListener('click',()=>show(cur-1))" in s
    # → is disabled while a proposition on the screen has no mark, on show and on each mark.
    assert "document.getElementById('next').disabled=!sections.length||!canNext(" in s
    assert "if(sections[cur]===sec)document.getElementById('next').disabled=!canNext(sec)" in s
    # Opening a comment focuses its first unmarked proposition.
    assert "const f=ps.findIndex(p=>!p.dataset.mark);if(f>=0)focusProp(f);" in s
    # The not-done list is redrawn after every done.
    assert "progress(j);todo();" in s


def test_header_next_refused_until_marked_then_marks_done(env: AnnEnv, tmp_path: Path) -> None:
    props = default_props(env)
    lab = labels_for(props)
    ids = [env.main, env.long]
    g = grids(env)

    def load() -> rv.ReviewFile:
        return rv.load_review(env.data_dir, "set", "g" * 64, lab, review_file=REVIEW)

    server = rv.review_server(
        env.data_dir, load, lab, ids, built_tasks(env, ids), g, review_file=REVIEW
    )
    main_keys, long_keys = rv.keys(lab, env.main), rv.keys(lab, env.long)
    with running(server):

        def page() -> str:
            return http(server, f"/?t={server.token}")[2].decode()

        def post(path: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
            code, _, reply = http(server, path, body)
            return code, json.loads(reply)

        html = page()
        assert "id='todo'" in _header(html) and _todo(html) == ["1", "2"]
        assert _next_disabled(html)  # the first comment has unmarked propositions
        code, reply = post("/done", {"comment_id": env.main})
        assert code == 400 and "3 propositions" in reply["error"]
        for key in main_keys[:-1]:
            assert post("/mark", {"comment_id": env.main, "key": key, "mark": "agree"})[0] == 200
        assert _next_disabled(page())  # one still unmarked
        assert post("/done", {"comment_id": env.main})[0] == 400
        post("/mark", {"comment_id": env.main, "key": main_keys[-1], "mark": "disagree"})
        assert not _next_disabled(page())
        code, reply = post("/done", {"comment_id": env.main})
        assert code == 200 and reply["done"] == 1
        html = page()
        assert _todo(html) == ["2"]  # only the second comment is left, as a link
        assert _next_disabled(html)  # the page opens on it, and it has an unmarked one
        post("/mark", {"comment_id": env.long, "key": long_keys[0], "mark": "agree"})
        assert not _next_disabled(page())
        assert post("/done", {"comment_id": env.long})[1]["done"] == 2
        assert _todo(page()) == ["all comments done"]
    saved = rv.ReviewFile.model_validate_json((env.data_dir / REVIEW).read_text())
    assert rv.complete(saved, lab, ids)
