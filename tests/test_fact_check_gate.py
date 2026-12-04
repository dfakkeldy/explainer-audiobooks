from __future__ import annotations

import hashlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

REPO = Path(__file__).parents[1]
SCRIPTS = REPO / "skill" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import build_book
import fact_check_gate


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _make_chapters(root: Path) -> Path:
    chapters = root / "chapters"
    chapters.mkdir(parents=True, exist_ok=True)
    (chapters / "ch01.md").write_text(
        "# Chapter 1 - Setting the Record\n\n"
        "Six of the eleven filings were logged in example-org/tracker#412 as REQ-101 through REQ-106.\n",
        encoding="utf-8",
    )
    (chapters / "ch02.md").write_text(
        "# Chapter 2 - The Ruling\n\n"
        "In decision DEC-2026-04 on 2026-05-14, the office cited section 14(2)(a) and 25% of the $12,500 budget.\n",
        encoding="utf-8",
    )
    return chapters


def _passing_ledger(chapters: Path) -> str:
    h1 = _sha256(chapters / "ch01.md")
    h2 = _sha256(chapters / "ch02.md")
    return (
        "# Fact-Check Ledger\n\n"
        "- **Status:** PASS\n"
        "- **Reviewer:** independent-verifier-model (fresh context)\n"
        "- **Primary sources inspected:** example-org/tracker#412, DEC-2026-04, budget-2026.csv\n\n"
        "## Chapter coverage\n\n"
        "| Chapter | SHA-256 | Claims checked | Verified | Flagged | Primary-source checked |\n"
        "|---|---|---|---|---|---|\n"
        f"| ch01.md | `{h1}` | 1 | 1 | 0 | yes |\n"
        f"| ch02.md | `{h2}` | 2 | 1 | 0 | yes |\n\n"
        "## Claims\n\n"
        "### ch01.md\n"
        '- [VERIFIED] Claim: "Six of eleven filings were REQ-101..REQ-106." | '
        "Source: `example-org/tracker#412` (issue table) | Note: repaired from CONFLATED.\n\n"
        "### ch02.md\n"
        '- [VERIFIED] Claim: "Decision DEC-2026-04 cited section 14(2)(a) on 2026-05-14." | '
        "Source: `DEC-2026-04` paras. 2-4 | Note: procedural ground confirmed.\n"
        '- [REMOVED] Claim: "Dropped unsupported secondary percentage extrapolation." | '
        "Source: `n/a` | Note: removed by frontier author.\n"
    )


class FactCheckGateTests(unittest.TestCase):
    def test_init_scaffolds_blocked_ledger_with_hashes_and_audit_cues(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            chapters = _make_chapters(root)
            ledger = root / "source" / "fact-check.md"

            rc = fact_check_gate.main(
                ["init", "--chapters-dir", str(chapters), "--out", str(ledger)]
            )
            self.assertEqual(0, rc)
            text = ledger.read_text(encoding="utf-8")
            self.assertIn("- **Status:** BLOCKED", text)
            self.assertIn(_sha256(chapters / "ch01.md"), text)
            self.assertIn(_sha256(chapters / "ch02.md"), text)
            self.assertIn("REQ-101", text)
            self.assertIn("DEC-2026-04", text)
            self.assertIn("section 14(2)(a)", text)

            # A freshly scaffolded ledger must fail the gate until completed.
            problems = fact_check_gate.check_ledger(chapters, ledger)
            self.assertTrue(problems)
            self.assertEqual(
                1,
                fact_check_gate.main(
                    ["check", "--chapters-dir", str(chapters), "--ledger", str(ledger)]
                ),
            )

    def test_hashes_subcommand_prints_current_chapter_digests(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            chapters = _make_chapters(root)
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = fact_check_gate.main(["hashes", "--chapters-dir", str(chapters)])
            self.assertEqual(0, rc)
            out = buf.getvalue()
            self.assertIn(f"| ch01.md | `{_sha256(chapters / 'ch01.md')}` |", out)
            self.assertIn(f"| ch02.md | `{_sha256(chapters / 'ch02.md')}` |", out)

    def test_clean_primary_source_ledger_passes(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            chapters = _make_chapters(root)
            ledger = root / "fact-check.md"
            ledger.write_text(_passing_ledger(chapters), encoding="utf-8")

            self.assertEqual([], fact_check_gate.check_ledger(chapters, ledger))
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = fact_check_gate.main(
                    ["check", "--chapters-dir", str(chapters), "--ledger", str(ledger)]
                )
            self.assertEqual(0, rc)
            self.assertEqual("fact_check_gate: clean", buf.getvalue().strip())

    def test_fails_when_chapter_edited_after_fact_check(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            chapters = _make_chapters(root)
            ledger = root / "fact-check.md"
            ledger.write_text(_passing_ledger(chapters), encoding="utf-8")

            # Simulate an un-rechecked edit during revision or redo.
            (chapters / "ch02.md").write_text(
                "# Chapter 2 - The Ruling\n\nEdited without re-running fact-check.\n",
                encoding="utf-8",
            )
            problems = fact_check_gate.check_ledger(chapters, ledger)
            self.assertTrue(any("SHA-256 mismatch" in p and "ch02.md" in p for p in problems), problems)

    def test_fails_when_chapter_missing_from_coverage(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            chapters = _make_chapters(root)
            ledger = root / "fact-check.md"
            ledger.write_text(_passing_ledger(chapters), encoding="utf-8")
            (chapters / "ch03.md").write_text("# Chapter 3 - Extra\n\nNew chapter.\n", encoding="utf-8")

            problems = fact_check_gate.check_ledger(chapters, ledger)
            self.assertTrue(any("ch03.md" in p and "missing" in p for p in problems), problems)

    def test_fails_on_unresolved_conflated_drifted_or_unsupported_claim(self) -> None:
        for verdict in ("CONFLATED", "DRIFTED", "UNSUPPORTED", "CONFLATED/DRIFTED"):
            with self.subTest(verdict=verdict), tempfile.TemporaryDirectory() as raw:
                root = Path(raw)
                chapters = _make_chapters(root)
                ledger = root / "fact-check.md"
                text = _passing_ledger(chapters).replace("[VERIFIED]", f"[{verdict}]", 1)
                ledger.write_text(text, encoding="utf-8")

                problems = fact_check_gate.check_ledger(chapters, ledger)
                self.assertTrue(
                    any(f"[{verdict}]" in p for p in problems),
                    f"expected [{verdict}] failure, got {problems}",
                )

    def test_fails_when_verified_claim_cites_only_research_md(self) -> None:
        for bad_source in (
            "source/research.md",
            "`research.md`",
            "research.md (lines 12-40)",
            "story-ledger.md",
            "research.md, outline.md",
            "model memory",
        ):
            with self.subTest(bad_source=bad_source), tempfile.TemporaryDirectory() as raw:
                root = Path(raw)
                chapters = _make_chapters(root)
                ledger = root / "fact-check.md"
                text = _passing_ledger(chapters).replace(
                    "`example-org/tracker#412` (issue table)", bad_source
                )
                ledger.write_text(text, encoding="utf-8")

                problems = fact_check_gate.check_ledger(chapters, ledger)
                self.assertTrue(
                    any("secondary/research notes" in p for p in problems),
                    f"expected secondary-only failure for {bad_source!r}, got {problems}",
                )

    def test_allows_primary_source_that_also_mentions_research_locator(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            chapters = _make_chapters(root)
            ledger = root / "fact-check.md"
            text = _passing_ledger(chapters).replace(
                "`example-org/tracker#412` (issue table)",
                "`example-org/tracker#412` (issue table; indexed in source/research.md)",
            )
            ledger.write_text(text, encoding="utf-8")
            self.assertEqual([], fact_check_gate.check_ledger(chapters, ledger))

    def test_fails_when_status_is_blocked_or_reviewer_is_placeholder(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            chapters = _make_chapters(root)
            ledger = root / "fact-check.md"
            text = (
                _passing_ledger(chapters)
                .replace("- **Status:** PASS", "- **Status:** BLOCKED")
                .replace("independent-verifier-model (fresh context)", "TBD")
            )
            ledger.write_text(text, encoding="utf-8")
            problems = fact_check_gate.check_ledger(chapters, ledger)
            self.assertTrue(any("Status must be PASS" in p for p in problems), problems)
            self.assertTrue(any("Reviewer" in p for p in problems), problems)

    def test_fails_when_symlink_or_missing_ledger(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            chapters = _make_chapters(root)
            missing = root / "missing.md"
            self.assertEqual(
                65,
                fact_check_gate.main(
                    ["check", "--chapters-dir", str(chapters), "--ledger", str(missing)]
                ),
            )

            real = root / "real.md"
            real.write_text(_passing_ledger(chapters), encoding="utf-8")
            link = root / "link.md"
            os.symlink(real, link)
            self.assertEqual(
                65,
                fact_check_gate.main(
                    ["check", "--chapters-dir", str(chapters), "--ledger", str(link)]
                ),
            )

    def test_fails_when_zero_claims_audited_across_book(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            chapters = _make_chapters(root)
            h1 = _sha256(chapters / "ch01.md")
            h2 = _sha256(chapters / "ch02.md")
            ledger = root / "fact-check.md"
            ledger.write_text(
                "# Fact-Check Ledger\n\n"
                "- **Status:** PASS\n"
                "- **Reviewer:** independent-verifier\n"
                "- **Primary sources inspected:** example-org/tracker#412\n\n"
                "## Chapter coverage\n\n"
                "| Chapter | SHA-256 | Claims checked | Verified | Flagged | Primary-source checked |\n"
                "|---|---|---|---|---|---|\n"
                f"| ch01.md | `{h1}` | 0 | 0 | 0 | n/a |\n"
                f"| ch02.md | `{h2}` | 0 | 0 | 0 | n/a |\n\n"
                "## Claims\n",
                encoding="utf-8",
            )
            problems = fact_check_gate.check_ledger(chapters, ledger)
            self.assertTrue(any("audited 0 claims" in p for p in problems), problems)

    def test_build_book_blocks_on_failed_fact_check_and_builds_on_pass(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            chapters = _make_chapters(root)
            out = root / "dist"
            ledger = root / "source" / "fact-check.md"
            ledger.parent.mkdir()
            ledger.write_text(
                _passing_ledger(chapters).replace("[VERIFIED]", "[CONFLATED]", 1),
                encoding="utf-8",
            )

            with self.assertRaisesRegex(ValueError, "fact-check gate failed"):
                build_book.build(
                    chapters, out, "Fixture", "Dan Fakkeldy", "", "fixture-book",
                    fact_check=ledger,
                )
            self.assertFalse((out / "fixture-book.epub").exists())

            ledger.write_text(_passing_ledger(chapters), encoding="utf-8")
            result = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS / "build_book.py"),
                    "--chapters-dir", str(chapters),
                    "--out-dir", str(out),
                    "--title", "Fixture",
                    "--author", "Dan Fakkeldy",
                    "--slug", "fixture-book",
                    "--fact-check", str(ledger),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertTrue((out / "fixture-book.epub").is_file())


class FactCheckingSkillContractTests(unittest.TestCase):
    def test_skill_routes_primary_source_fact_check_gate_and_redo_loop(self) -> None:
        skill = " ".join((REPO / "skill" / "SKILL.md").read_text(encoding="utf-8").split())
        for marker in (
            "references/fact-checking.md",
            "primary source",
            "not just `source/research.md`",
            "count/scope drift",
            "narrative conflation",
            "$BOOK_ROOT/source/fact-check.md",
            "fact_check_gate.py check",
            "--fact-check",
            "cross-chapter echoes",
        ):
            with self.subTest(marker=marker):
                self.assertIn(marker, skill)

    def test_reference_covers_core_audit_rules_and_author_boundary(self) -> None:
        ref = " ".join(
            (REPO / "skill" / "references" / "fact-checking.md").read_text(encoding="utf-8").split()
        )
        for marker in (
            "primary sources, not just `research.md`",
            "narrative conflation",
            "fresh-context fact-checker worker",
            "never rewrites prose",
            "VERIFIED",
            "CONFLATED",
            "DRIFTED",
            "UNSUPPORTED",
            "fact_check_gate.py check",
            "redo loop",
            "Cross-chapter echoes",
        ):
            with self.subTest(marker=marker):
                self.assertIn(marker, ref)

    def test_pipeline_reference_includes_fact_checker_role(self) -> None:
        pipeline = (
            REPO / "skill" / "references" / "frontier-manuscript-pipeline.md"
        ).read_text(encoding="utf-8")
        self.assertIn("Fact-checker worker", pipeline)
        self.assertIn("references/fact-checking.md", pipeline)
        self.assertIn("source/fact-check.md", pipeline)
        self.assertIn("fact_check_gate.py check", pipeline)


if __name__ == "__main__":
    unittest.main()
