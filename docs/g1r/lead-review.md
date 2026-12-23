# G1r lead review instructions: reviewing the model's memoryless U2 propositions

You review the propositions the model wrote for dev30's 28 shorter comments (`openspec/changes/g1r-qwen-review/`). The model is Qwen3 32B, in G0b's first complete run. For each sentence, mark each listed proposition Agree or Disagree, and add a Missing mark for each proposition the model left out. Your marks give D, the disagree rate. D is G1r's bar: the gate passes if D ≤ 0.10 (`gate.md`, Pass threshold).

The review is the same as G0b's. Only the source of the propositions changes, from reader A to the model. This file has no rules of its own: you judge by the rules the readers and the model followed.

## Before you start: reread the rules
1. **`docs/g0b/reader-u2m.md`**, the sections "What counts (rubric v1.1)" and "Which sentence a proposition goes under". U2 is memoryless: a proposition is listed under every sentence that states it, and only once within a sentence. A restatement in another sentence is correct, not a repeat.
2. **The rubric sections they name:** `docs/annotation-rubric.md`, version 1.1, §1.1, §1.2, §2.1, §2.2, §2.3 and §2.5 (and §2.4's question frames). Only these apply. In particular, §2.3's restatement and fuller-mention rules don't apply, and neither does §2.10.

You read these for G0b on 2026-12-23, so a reread takes about 10 minutes (assumption).

**Don't open** Opus's or Sonnet's G0b labels for dev30 before or during the review (`gate.md`, Inputs).

## What you mark (`gate.md`, Definitions)

- **The review.** For each sentence you see the model's propositions, each with its kind and statement, or "none". You judge by the readers' rules: the memoryless instruction file and the rubric sections it names.
  - **Agree:** this is a proposition of this kind, stated in this sentence.
  - **Disagree:** it isn't a proposition (rubric §2.1), it's the wrong kind (§2.2), it isn't stated in this sentence, or it repeats another proposition listed on the same sentence.
  - **Missing:** a proposition stated in this sentence isn't listed. Add one Missing mark per missing proposition, with its kind.
- **Splitting.** One listed proposition that should be two (§2.3): **Agree** on the listed one and **Missing** for the other. Two listed propositions that should be one: **Agree** on one and **Disagree** on the extra.
- **Statements** are judged only as far as they identify the proposition. The model's wording may be rougher than a Claude reader's, and that isn't a reason to disagree. Wording quality belongs to G3.
- **Every proposition gets a mark, and every comment gets marked done.** That includes the 2 comments where the model listed nothing: open each one, add any Missing marks, and mark it done. A sentence with no Missing mark counts as having nothing missing.

**Disagree reasons:** after Disagree you may pick one reason: not a proposition, wrong kind, wrong sentence, repeat on this sentence, or other. A reason is optional. Reasons are reported, not scored, and they guide any prompt revision if the gate fails.

## The page
Start it with `cd pipeline && uv run evidence-mapper g1r review`. It opens on 127.0.0.1 with a session token. It starts only after `data/manifests/g1r/frozen.json` is committed, and only if the model's outputs and the grids have `gate.md`'s hashes.
- **One comment per screen.** Every grid sentence of the comment is shown in order, so you have the context.
- **Under each sentence:** the model's propositions, each with its kind and statement, or "none". Each proposition has **Agree** and **Disagree** buttons. After Disagree, the optional reason appears.
- **Every sentence**, including those showing "none", has **+ Missing claim** and **+ Missing recommendation** buttons. Each press adds one Missing mark, and a mark can be removed.
- **The header** repeats the definitions above, shows your progress, and lists the comments not yet done. Each number in that list is a link to its comment.
- **Moving on:** **Next comment** at the bottom and **→** in the header do the same thing: they mark the comment done and open the next one. Both stay disabled until every proposition on the screen has a mark. **←** and **Previous comment** move back without marking anything. You can reopen a done comment and change its marks.
- **Keyboard:** when a comment opens, its first unmarked proposition is focused. A marks Agree and D marks Disagree; J and K move between propositions.
- **No model or reader name** is shown. If the page ever shows one, or shows a Claude reader's labels, stop: that's stop criterion 3.
- **Every click is saved** to `data/work/g1r/review.json` (gitignored), with the time each comment is open. You can stop with Ctrl+C and come back.

When you press Ctrl+C, the terminal prints how many comments are done and how many propositions are marked. The review is complete when it shows 28 of 28 comments done and every proposition marked. Then Claude Code runs `g1r score`.

## How long
187 sentences, 180 propositions, in 28 comments. At G0b's pace of 8.4 seconds per sentence, that's about 26 minutes (assumption), plus about 10 minutes to reread the rules.

The review has to be complete by 2027-01-31 (stop criterion 5).
