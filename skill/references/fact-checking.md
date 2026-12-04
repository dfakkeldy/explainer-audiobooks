# Pre-Packaging Fact-Checking Gate

Run this pass on every nonfiction audiobook after drafting and before EPUB
packaging or narration. Accuracy is the one writing rule that does not bend,
and checking prose only against `source/research.md` is not enough: research
notes compress multi-part records into shorthand, and authors naturally smooth
messy evidence into tidy narrative arcs.

This gate checks claims directly against **primary sources** and catches both
**count/scope drift** and **narrative conflation**.

## The rule

1. **Verify against primary sources, not just `research.md`.** Every specific
   named artifact, identifier, count, range, date, dollar amount, dataset or
   CSV figure, file path, command, statutory section, case or decision
   citation, and legal or procedural ground must be checked against its primary
   source (the actual issue, PR, file, dataset, statute, decision, or
   authoritative document). `source/research.md` is a locator index, never
   sufficient proof by itself.
2. **Audit every real story and narrative hook for conflation.** Check that the
   manuscript did not merge two separate events, mechanisms, actors, or legal
   grounds into one cleaner arc (for example, framing a procedural breadth or
   volume disregard as a substantive business-confidentiality redaction), or
   over-generalize a subset into "all N" (for example, describing 6 of 11
   requests as if all 11 asked for the same records).
3. **Use an independent, fresh-context fact-checker worker.** Hand a read-only
   verifier the chapters in full plus direct access to the primary sources
   (withholding the author's drafting rationale or defenses). The verifier
   produces `$BOOK_ROOT/source/fact-check.md` and returns repair requests; it
   **never rewrites prose**. One frontier author still owns every substantive
   edit.
4. **Record a verdict for every audited claim.** Mark each claim:
   - `VERIFIED` — matches the primary source, with an exact primary locator;
   - `CONFLATED` — merges separate events, mechanisms, actors, or grounds, or
     over-generalizes a subset to a whole;
   - `DRIFTED` — count, range, date, amount, identifier, path, quote, or
     statutory citation disagrees with the primary source;
   - `UNSUPPORTED` — cannot be traced to an inspected primary source (including
     shorthand present only in `research.md` or model memory).
5. **Block EPUB packaging and narration until zero flagged items remain.** The
   frontier author repairs every `CONFLATED`, `DRIFTED`, or `UNSUPPORTED`
   finding (fixing the prose to match the primary source, narrowing it to what
   the source actually supports, or deleting it), and the checker re-verifies
   the repaired passage against the primary source. Repaired claims move to
   `VERIFIED` (noting the repair) or `REMOVED`. Pass
   `skill/scripts/fact_check_gate.py check` and pass
   `--fact-check "$BOOK_ROOT/source/fact-check.md"` to
   `skill/scripts/build_book.py`.
6. **Re-run in the redo loop.** When any chapter changes during a redo,
   re-verify every factual claim in the changed material **and** sweep earlier
   and later chapters for shorthand echoes, callbacks, and `Key points`
   checkpoints that repeat the changed fact. Update `$BOOK_ROOT/source/fact-check.md`
   with the new chapter hashes and re-pass the gate before rebuilding the EPUB.

## What fails most often

Check these explicitly in every chapter:

- **Counts and ranges:** "eleven requests tracked as REQ-101 through REQ-106" (6
  IDs are not 11), subset-to-whole leaps ("all N asked for X" when only 2 did),
  row/record totals, percentages, and off-by-one counts.
- **Narrative conflation:** grafting a real record onto a chapter's teaching
  mechanism when the real record turned on a different mechanism (procedural
  disregard vs. substantive redaction, timeout vs. rejection, draft vs.
  enacted rule).
- **Identifiers and locators:** GitHub issue and PR numbers, request/tender/case
  IDs, file paths, symbol names, commands, and decision numbers.
- **Statutory, legal, and procedural grounds:** exact section and subsection
  citations, what the agency actually argued vs. what the applicant argued, and
  what the decision-maker actually ruled.
- **Dates, amounts, and chronology:** filing vs. ruling dates, bid estimate vs.
  award vs. final contract cost, and whether A actually caused B.
- **Cross-chapter echoes:** a dramatic shorthand line in Chapter 1 or Chapter 5
  that still carries an old count or conflated framing after Chapter 9 is fixed.

If a primary source cannot be accessed or inspected, mark the claim
`UNSUPPORTED`. Never treat an uninspected primary source as verified because
`research.md` summarizes it; either narrow/remove the specific assertion or
report the access blocker honestly.

## Fresh-context verifier workflow

1. **Scaffold the ledger** from the canonical chapters:

```bash
/usr/local/bin/python3 "$EXPLAINER_ROOT/skill/scripts/fact_check_gate.py" init \
  --chapters-dir "$BOOK_ROOT/source/chapters" \
  --out "$BOOK_ROOT/source/fact-check.md"
```

   `init` records each chapter's exact SHA-256 hash and prints non-exhaustive
   audit cues (issue/PR refs, IDs, statutory sections, dollar figures, dates,
   file paths) as HTML comments. The draft ledger starts `BLOCKED`.

2. **Run a fresh-context verifier** with read-only access to the chapters,
   `source/research.md` (as a locator map only), and the primary sources
   (local repos, files, datasets, `gh` issues/PRs, statutes, or authoritative
   primary documents). Use a prompt along these lines:

> Audit every chapter in `$BOOK_ROOT/source/chapters/` against primary sources
> and complete `$BOOK_ROOT/source/fact-check.md`. Do not edit chapter prose.
> Treat `source/research.md` only as a locator index — inspect the actual
> primary source for every named artifact, identifier, count, range, date,
> amount, statutory section, legal ground, and real story. Specifically hunt
> for count/scope drift (subset generalized to "all N") and narrative
> conflation (two separate events or legal mechanisms merged into one arc).
> Also check earlier and later chapters for shorthand echoes of each story.
> Mark every claim `VERIFIED`, `CONFLATED`, `DRIFTED`, or `UNSUPPORTED`, with
> exact primary-source locators and concise repair requests for the frontier
> author. Set Status to `BLOCKED` if any finding is not `VERIFIED`.

3. **Repair and re-verify.** If any item is `CONFLATED`, `DRIFTED`, or
   `UNSUPPORTED`:
   - The **frontier author** edits the canonical chapter(s) (and any
     cross-chapter echoes) so the book keeps one voice.
   - The **verifier** re-checks every modified passage against the primary
     source, updates the claim entry to `[VERIFIED]` (with primary locator and
     brief repair note) or `[REMOVED]`, refreshes only the re-verified
     chapters' SHA-256 hashes (`fact_check_gate.py hashes --chapters-dir ...`),
     and sets `Status: PASS` only when zero flagged claims remain.

4. **Run the mechanical gate before packaging:**

```bash
/usr/local/bin/python3 "$EXPLAINER_ROOT/skill/scripts/fact_check_gate.py" check \
  --chapters-dir "$BOOK_ROOT/source/chapters" \
  --ledger "$BOOK_ROOT/source/fact-check.md"
```

   Pass `--fact-check "$BOOK_ROOT/source/fact-check.md"` when running
   `skill/scripts/build_book.py`. Both commands refuse to proceed if any
   chapter is uncovered, edited since verification (SHA-256 mismatch), cited
   only to `research.md`, or still carrying a flagged verdict.

## Ledger format (`$BOOK_ROOT/source/fact-check.md`)

```markdown
# Fact-Check Ledger

- **Status:** PASS
- **Reviewer:** <independent model/worker identity, fresh context>
- **Primary sources inspected:** <primary repos, issues, statutes, datasets, files>

## Chapter coverage

| Chapter | SHA-256 | Claims checked | Verified | Flagged | Primary-source checked |
|---|---|---|---|---|---|
| ch01.md | `<64-hex sha256>` | 2 | 2 | 0 | yes |
| ch02.md | `<64-hex sha256>` | 1 | 0 | 0 | yes |

## Claims

### ch01.md
- [VERIFIED] Claim: "Six of the eleven requests were tracked as REQ-101 through REQ-106, and two (REQ-104, REQ-106) asked for itemized unit prices." | Source: `example-org/records-tracker#412` (issue body table) | Note: repaired from CONFLATED; count and scope now match primary issue.
- [VERIFIED] Claim: "The agency applied to disregard the batch for combined breadth under s. 14(2)(a) and (d)." | Source: `DEC-2026-04` ruling text, paras. 2-4 | Note: separated procedural disregard from s. 29 redaction story.

### ch02.md
- [REMOVED] Claim: "Removed unsupported cost-ratio extrapolation." | Source: `n/a` | Note: deleted by frontier author after primary dataset lacked the denominator.
```

## Limits and honesty

This gate catches source drift, broken counts, and conflated arcs before an
EPUB is frozen and narrated. It does not replace qualified legal, medical,
financial, or subject-matter expert review, and it cannot verify sources that
were not accessible. Report inspected primary sources, material corrections,
and any unavailable sources separately and honestly.
