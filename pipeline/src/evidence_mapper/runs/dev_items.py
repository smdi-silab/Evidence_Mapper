"""Gold dev occurrences and groups as statement items (spec 007 FR-9, FR-11; R2).

W and Q run on gold dev30 occurrences, and P1 and P2 on dev30's labeled group pairs, so each
stage is judged apart from extraction errors (plan R2). This module turns the adjudicated
records into `models.items.StatementItem`s, reading each span's text from the frozen pages.
Comments are checked by the dev guard before any text is read (FR-3).

A group's item has every member's quote, in the group's member order, and its first member's
statement, scope and recommendation fields (members of a gold group share scope, rubric
§3.1 rule 4). Its item ID is the group ID.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from evidence_mapper.annotate.adjudicate import load_adjudicated_occurrences
from evidence_mapper.annotate.groups import GroupsFile, load_groups
from evidence_mapper.annotate.inputs import AnnotateError
from evidence_mapper.annotate.models import Occurrence
from evidence_mapper.annotate.pairs import PairsFile, load_pairs
from evidence_mapper.annotate.tasks import page_texts
from evidence_mapper.models.items import FieldValue, StatementItem
from evidence_mapper.runs.guard import check_dev_only
from evidence_mapper.split.lookup import SplitIndex
from evidence_mapper.split.text import Freeze

SPAN_JOIN = " … "  # as pass 3 showed a multi-span occurrence


@dataclass
class DevGold:
    set_id: str
    occurrences: dict[str, Occurrence]
    groups: GroupsFile
    pairs: PairsFile
    quotes: dict[str, str]  # occurrence ID -> span text

    def occurrence_item(self, occurrence_id: str, item_id: str | None = None) -> StatementItem:
        o = self.occurrences[occurrence_id]
        return _item(item_id or occurrence_id, o, [self.quotes[occurrence_id]])

    def group_item(self, group_id: str, item_id: str | None = None) -> StatementItem:
        group = next(g for g in self.groups.groups if g.group_id == group_id)
        first = self.occurrences[group.members[0]]
        return _item(item_id or group_id, first, [self.quotes[m] for m in group.members])


def _field(v: object) -> FieldValue:
    value = getattr(v, "value", None)
    status = getattr(v, "status", None)
    return FieldValue(value=value, status=status.value if status is not None else "unknown")


def _item(item_id: str, o: Occurrence, quotes: list[str]) -> StatementItem:
    rec = {
        name: _field(getattr(o, name))
        for name in ("action", "target", "actor")
        if getattr(o, name) is not None
    }
    return StatementItem(
        item_id=item_id,
        kind=o.kind,
        quotes=quotes,
        statement=o.normalized_statement,
        scope={f.value: _field(v) for f, v in o.scope.items()},
        rec=rec,
    )


def load_dev_gold(data_dir: Path, freeze: Freeze, index: SplitIndex, set_id: str) -> DevGold:
    occurrences = load_adjudicated_occurrences(data_dir, set_id)
    comments = sorted({o.comment_id for o in occurrences})
    check_dev_only(data_dir, index, freeze.freeze_id, comment_ids=comments)
    groups = load_groups(data_dir, set_id)
    if groups is None:
        raise AnnotateError(f"No groups file for {set_id}")
    pages: dict[str, dict[tuple[str, int], str]] = {c: page_texts(freeze, c) for c in comments}
    quotes = {
        o.occurrence_id: SPAN_JOIN.join(
            pages[o.comment_id][(s.doc_id, s.page)][s.start : s.end] for s in o.spans
        )
        for o in occurrences
    }
    return DevGold(
        set_id=set_id,
        occurrences={o.occurrence_id: o for o in occurrences},
        groups=groups,
        pairs=load_pairs(data_dir, set_id),
        quotes=quotes,
    )
