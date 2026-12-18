"""g0b-acceptability task 4.1: `g0b import` reuses G0's U2 reader schema and grid checks,
refuses reader B on the anchor, records counts and hashes only, and lets only a failed
comment be read again."""

import pytest
from fake_annotation import ANN_SENTINEL, AnnEnv
from g0b_helper import (
    anchor_grids,
    anchor_sid,
    dev30_grids,
    dev30_sid,
    freeze,
    import_labels,
    labels,
    setup,
    write_labels,
)

from evidence_mapper.evaluation.g0.reads import ReadsFile

SECRET = "statement words that must stay local"


@pytest.fixture
def env(ann_env: AnnEnv, monkeypatch: pytest.MonkeyPatch) -> AnnEnv:
    setup(ann_env, monkeypatch)
    freeze(ann_env, monkeypatch)
    return ann_env


def _reads(env: AnnEnv) -> tuple[ReadsFile, str]:
    body = (env.data_dir / "manifests" / "g0b" / "reads.json").read_text()
    return ReadsFile.model_validate_json(body), body


def test_reader_b_refused_on_the_anchor(env: AnnEnv) -> None:
    first = anchor_grids(env).comment(env.long).sentences[0].unit_id
    path = write_labels(
        env, "b.json", labels(anchor_sid(env), {env.long: {first: [("claim", SECRET)]}})
    )
    out = import_labels(env, "anchor", "b", path, code=2)
    assert "reader B doesn't read the anchor" in out
    assert not (env.data_dir / "manifests" / "g0b" / "reads.json").exists()


def test_anchor_import_and_failing_comment_by_id(env: AnnEnv) -> None:
    first = anchor_grids(env).comment(env.long).sentences[0].unit_id
    bad = labels(anchor_sid(env), {env.long: {f"{env.long}#s0999": [("claim", SECRET)]}})
    out = import_labels(env, "anchor", "a", write_labels(env, "a1.json", bad))
    assert f"failed {env.long}: {env.long}#s0999: not a unit" in out
    assert "0/1 valid, 1 failing" in out
    reads, body = _reads(env)
    for text in (out, body):
        assert SECRET not in text and ANN_SENTINEL not in text
    # The failed comment is re-read; then it can't be read again.
    good = labels(anchor_sid(env), {env.long: {first: [("claim", SECRET), ("claim", SECRET)]}})
    path = write_labels(env, "a2.json", good)
    out = import_labels(env, "anchor", "a", path)
    assert "1/1 valid, 0 failing" in out
    reads, _ = _reads(env)
    imp = reads.imports[-1]
    assert (imp.set_id, imp.reader, imp.model_id) == (anchor_sid(env), "a", "claude-opus-5-5")
    assert imp.positives.claim == 2 and imp.valid == [env.long]
    assert imp.stored.startswith("work/g0b/anchor/reads/a/")
    assert (env.data_dir / imp.stored).read_text() == path.read_text()
    # The same file again: unchanged.
    assert "Unchanged" in import_labels(env, "anchor", "a", path)
    assert len(_reads(env)[0].imports) == 2
    # A different file for a comment with a valid read: refused, nothing recorded.
    again = labels(anchor_sid(env), {env.long: {}})
    out = import_labels(env, "anchor", "a", write_labels(env, "a3.json", again), code=1)
    assert f"already read validly for u2/a: {env.long}" in out
    assert len(_reads(env)[0].imports) == 2


def test_dev30_both_readers(env: AnnEnv) -> None:
    first = dev30_grids(env).comment(env.main).sentences[0].unit_id
    body = labels(dev30_sid(env), {env.main: {first: [("recommendation", SECRET)]}})
    for reader in ("a", "b"):
        out = import_labels(env, "dev30", reader, write_labels(env, f"{reader}.json", body))
        assert f"dev30/{reader} so far: 1/1 valid" in out
    reads, _ = _reads(env)
    assert [i.reader for i in reads.imports] == ["a", "b"]


def test_wrong_set_id_and_other_comment_refused(env: AnnEnv) -> None:
    first = dev30_grids(env).comment(env.main).sentences[0].unit_id
    wrong = labels(dev30_sid(env), {env.main: {first: [("claim", SECRET)]}})
    out = import_labels(env, "anchor", "a", write_labels(env, "w.json", wrong), code=1)
    assert "Refused, nothing recorded" in out and SECRET not in out
    other = labels(anchor_sid(env), {env.main: {first: [("claim", SECRET)]}})
    out = import_labels(env, "anchor", "a", write_labels(env, "o.json", other))
    assert f"failed {env.main}: not a comment of this set" in out
