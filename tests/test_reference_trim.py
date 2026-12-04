from __future__ import annotations

import unittest
from pathlib import Path

REPO = Path(__file__).parents[1]
REFS = REPO / "skill" / "references"

SURVIVING = (
    "narration-style.md", "voice-design.md", "cover-art.md",
    "curriculum-patterns.md", "frontier-manuscript-pipeline.md", "road-book-mode.md",
    "learning-design.md", "fact-checking.md",
)

RETIRED_VOCABULARY = (
    "unattended-first-listen",
    "governed-final",
    "public-first-listen",
    "comprehension pilot",
    "learning receipt",
    "package-or-blocker",
)


class ReferenceTrimTests(unittest.TestCase):
    def test_surviving_references_exist(self) -> None:
        for name in SURVIVING:
            self.assertTrue((REFS / name).is_file(), f"missing reference: {name}")

    def test_retired_reference_and_templates_are_gone(self) -> None:
        self.assertFalse((REFS / "unattended-production.md").exists())
        self.assertFalse((REPO / "skill" / "templates" / "learning-design").exists())

    def test_prose_policing_is_retired(self) -> None:
        for retired in (
            REFS / "humanizer-pass.md",
            REFS / "declaudification.md",
            REPO / "skill" / "scripts" / "prose_qc.py",
            REPO / "skill" / "scripts" / "prose_metrics.py",
        ):
            with self.subTest(retired=retired.name):
                self.assertFalse(retired.exists())
        for path in sorted(REPO.glob("skill*/**/*.md")):
            text = path.read_text(encoding="utf-8")
            for banned in (
                "humanizer-pass.md",
                "declaudification.md",
                "prose_qc.py",
                "--fail-on-style",
            ):
                with self.subTest(path=str(path.relative_to(REPO)), banned=banned):
                    self.assertNotIn(banned, text)

    def test_surviving_references_drop_retired_vocabulary(self) -> None:
        for name in SURVIVING:
            text = (REFS / name).read_text(encoding="utf-8")
            for banned in RETIRED_VOCABULARY:
                self.assertNotIn(banned, text, f"{name} still teaches {banned!r}")

    def test_skill_only_cites_references_that_exist(self) -> None:
        skill = (REPO / "skill" / "SKILL.md").read_text(encoding="utf-8")
        for line in skill.splitlines():
            if "references/" in line and ".md" in line:
                for token in line.replace("`", " ").replace("(", " ").replace(")", " ").split():
                    if token.startswith("references/") and token.endswith(".md"):
                        self.assertTrue(
                            (REFS / token.split("/", 1)[1]).is_file(),
                            f"SKILL.md cites missing {token}",
                        )

    def test_learning_design_retains_the_teaching_and_blind_review_contracts(self) -> None:
        text = (REFS / "learning-design.md").read_text(encoding="utf-8").casefold()
        for marker in (
            "chapter teaching plan",
            "durable outcome",
            "prerequisites",
            "definition",
            "reason",
            "mechanism",
            "concrete case",
            "misconception",
            "expected ability",
            "blind sequential beginner review",
        ):
            with self.subTest(marker=marker):
                self.assertIn(marker, text)

    def test_road_book_retains_concept_and_working_memory_budgets(self) -> None:
        text = (REFS / "road-book-mode.md").read_text(encoding="utf-8").casefold()
        for marker in (
            "concept budget",
            "audio working-memory budget",
            "optional material",
            "main listen must remain complete",
        ):
            with self.subTest(marker=marker):
                self.assertIn(marker, text)

    def test_road_book_retains_practical_checkpoint_contract(self) -> None:
        road_book = (REFS / "road-book-mode.md").read_text(encoding="utf-8").casefold()
        learning = (REFS / "learning-design.md").read_text(encoding="utf-8").casefold()
        narration = (REFS / "narration-style.md").read_text(encoding="utf-8").casefold()

        for marker in (
            "situation, a choice or action, and a consequence",
            "spoken key-points checkpoints",
            "not after every minor section",
            "two to four",
            "introduces no new facts",
        ):
            with self.subTest(surface="road-book", marker=marker):
                self.assertIn(marker, road_book)

        for marker in (
            "practical example or analogy plan",
            "listening checkpoint",
            "what the listener could recall or apply",
        ):
            with self.subTest(surface="learning-design", marker=marker):
                self.assertIn(marker, learning)

        for marker in (
            "key-points checkpoints",
            'spoken cue "key points."',
            "reads like an on-page list",
            "works while driving",
        ):
            with self.subTest(surface="narration-style", marker=marker):
                self.assertIn(marker, narration)

    def test_drift_and_reentry_contract_survives(self) -> None:
        def normalized(name: str) -> str:
            text = (REFS / name).read_text(encoding="utf-8").casefold()
            return " ".join(text.split())

        road_book = normalized("road-book-mode.md")
        learning = normalized("learning-design.md")
        narration = normalized("narration-style.md")

        for marker in (
            "## drift and re-entry",
            "joined cold",
            "re-naming, not announcing",
            "adhd",
            "structure marks what is central",
        ):
            with self.subTest(surface="road-book", marker=marker):
                self.assertIn(marker, road_book)

        for marker in ("joined cold", "cannot rewind"):
            with self.subTest(surface="narration-style", marker=marker):
                self.assertIn(marker, narration)

        for marker in ("could not re-enter",):
            with self.subTest(surface="learning-design", marker=marker):
                self.assertIn(marker, learning)


if __name__ == "__main__":
    unittest.main()
