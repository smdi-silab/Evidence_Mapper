# G0 anchor: instructions for the lead (U2)

You label the **anchor**: 8 short dev30 comments (about 97 sentences), at U2, on a local page. Your labels are compared with the two Claude readers' labels, to check that a person agrees with Claude (`gate.md`, metric G). Budget: 45 to 60 minutes (assumption: 5 to 10 seconds per sentence).

## Stay blind
- Label before you see any Claude or model output for these comments. Don't open `data/work/g0/` or any G0 labels, task files or run outputs until scoring.
- If you see Claude or model output for an anchor comment before you've labeled it, don't label it. Tell Claude Code which comment. Claude Code runs `g0 anchor --replace <comment-id>`, which swaps in the next comment from the anchor order and logs it.
  - After 2 replacements, a third one stops the anchor.
  - So does any replacement that would take the anchor above 360 sentences.
  - If the anchor stops, G is "not measured" and the gate stops (fallback 3).

## Start the page
In a terminal, from the `pipeline/` folder, run:
```bash
uv run evidence-mapper g0 anchor
```
A page opens in your browser. If it doesn't, open the link the terminal prints. It works only on your machine. Every click is saved as you go. To take a break, press **Ctrl+C** in the terminal. Run the same command again to carry on where you left off. The page records the time each comment is open, and the command prints the total.

## What you do on each comment
The page shows one comment at a time, split into numbered sentences. The split is fixed and may be imperfect: use it as it is.

For each sentence, press **+ claim** or **+ recommendation** once for each proposition the sentence states. A sentence can have none, one or several. You can remove one you added by mistake. When the comment is done, press **Next comment**.

**Statements are optional.** Each proposition has a short statement box. You may leave it empty: the gate compares only how many claims and recommendations you put on each sentence. Type a few words only where it helps you keep two propositions apart.

## What counts (rubric v1.1, the same rules the Claude readers follow)
- **A proposition** is a statement EPA could assess (true or false) or act on (adopt or reject) (rubric §2.1).
  - A **claim** asserts, predicts or describes something about the world.
  - A **recommendation** asks EPA or someone else to do something about the rule. Support and opposition count ("I support the rule" = EPA should finalize it).
  - **Test:** does it ask someone to do something? A claim that implies a request stays a claim. "EPA cannot keep delaying …" is a recommendation; "the criteria cannot be met" is a claim (§2.2).
  - **Rhetorical questions:** one that asks for an action is a recommendation ("Why not phase the upgrades in over a decade?"; §2.4, question frames). One that asserts a fact is a claim ("Why would EPA ignore twenty years of monitoring data?"; §2.2).
- **One proposition per independently assessable part** (§2.3). Split "X and Y" when each could be true, or adopted, on its own. Keep qualifiers, conditions, units and timeframes with what they modify. "Because X, EPA should Y" is one claim and one recommendation.
- **Not propositions** (§2.1): greetings, thanks, who the commenter is (unless it's offered as evidence), pure feelings, neutral descriptions of the proposal or the record, text quoted without endorsing it, claims that appear only inside an "if". In "We are concerned that X", the proposition is X.
- **Which sentence:**
  - The one that states the assertion, or for a recommendation the requested action. If it runs over several sentences, that one, or the first if it's still split.
  - **Once per comment:** a restatement isn't counted again. Count it at the fuller mention, or the first if they're equally full. A copied page or letter counts only once.
  - A qualifier in another sentence doesn't add anything to its own sentence.

When unsure, go with your first reading and move on. The rubric (`docs/annotation-rubric.md` §2.1 to §2.3) has the full rules, but you don't need to reread it for this.

## When you finish
Press **Ctrl+C**, and tell Claude Code you're done and roughly how long it took. Claude Code checks that every anchor comment is labeled. Scoring (`g0 score`) refuses to run until it is.
