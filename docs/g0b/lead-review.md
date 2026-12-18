# G0b lead review instructions: reviewing reader A's memoryless U2 labels

You review the labels one Claude reader (reader A) wrote for the G0b anchor (`openspec/changes/g0b-acceptability/`). For each sentence you mark each listed proposition Agree or Disagree, and add a Missing mark for each proposition the reader left out. Your marks give D, the disagree rate, which is G0b's bar (`gate.md`, Metrics).

This file has no rules of its own. You judge by the same rules the reader followed.

## Before you start: read the readers' rules
1. **`docs/g0b/reader-u2m.md`**, the sections "What counts (rubric v1.1)" and "Which sentence a proposition goes under". Note that U2 is memoryless here: a proposition is listed under every sentence that states it, and once within a sentence. A restatement in another sentence is correct, not a repeat.
2. **The rubric sections they name:** `docs/annotation-rubric.md`, version 1.1, §1.1, §1.2, §2.1, §2.2, §2.3 and §2.5 (and §2.4's question frames). Only these apply. In particular §2.3's restatement and fuller-mention rules don't apply, and neither does §2.10.

Reading these takes about 20 minutes (assumption).

## What you mark (`gate.md`, Definitions, word for word)

- **The review.** For each anchor sentence the lead sees reader A's propositions, each with its kind and statement, or "none". The lead judges by the readers' own rules, the memoryless instruction file and the rubric sections it names.
  - **Agree:** this is a proposition of this kind, stated in this sentence.
  - **Disagree:** it isn't a proposition (rubric §2.1), it's the wrong kind (§2.2), it isn't stated in this sentence, or it repeats another proposition listed on the same sentence.
  - **Missing:** a proposition stated in this sentence isn't listed. The lead marks once per missing proposition, with a kind.
- **Splitting.** One listed proposition that should be two (§2.3) is **Agree** on the listed one and **Missing** for the other. Two listed propositions that should be one is **Agree** on one and **Disagree** on the extra.
- **Statements** are judged only as far as they identify the proposition. Their wording quality belongs to G3.
- **Every proposition gets a mark.** The review isn't complete until every one of reader A's anchor propositions is marked Agree or Disagree. Sentences with no Missing mark count as having nothing missing.

**Disagree reasons:** after Disagree you may pick one reason: not a proposition, wrong kind, wrong sentence, repeat on this sentence, other. A reason is optional. Reasons are reported, not scored.

## The page
Start it with `cd pipeline && uv run evidence-mapper g0b review`. It opens on 127.0.0.1 with a session token, and it starts only after reader A's anchor labels are imported.
- **One comment per screen.** Every grid sentence of the comment is shown in order, so the context is on the page. A long comment shows only its first 60 sentences, the same cut the reader saw.
- **Under each sentence:** reader A's propositions, each with its kind and statement, or "none". Each proposition has **Agree** and **Disagree** buttons. After Disagree, the optional reason appears.
- **Every sentence**, including those showing "none", has **+ Missing claim** and **+ Missing recommendation**. Each press adds one Missing mark. A mark can be removed.
- **The header** of every screen repeats the definitions above.
- **Next comment** is enabled only when every proposition on the screen has a mark. You can reopen a finished comment.
- **Keyboard:** A for Agree and D for Disagree on the focused proposition; J and K to move between propositions.
- **No reader or model name** is shown.
- **Every click is saved** to `data/work/g0b/anchor/review.json` (gitignored), with the time each comment is open. You can stop and come back.

The review is complete when every proposition has a mark. Then `g0b score` can run.

## How long
About 265 sentences in 17 comments. At 7 to 10 seconds per sentence, about 30 to 45 minutes (assumption).
