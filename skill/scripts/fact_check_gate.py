#!/usr/bin/env python3
"""Pre-packaging primary-source fact-check ledger helper and gate.

Scaffolds and validates a plain-Markdown fact-check ledger (`source/fact-check.md`)
against the canonical chapter Markdown files (`ch*.md`) before EPUB packaging
and narration.

Subcommands:
  init    Create a draft ledger with current chapter SHA-256 hashes and
          non-exhaustive claim cues (IDs, counts, dates, amounts, sections).
  hashes  Print current `chNN.md` SHA-256 rows for updating re-verified chapters.
  check   Fail unless every chapter is covered at its exact current SHA-256,
          primary sources were checked, status is PASS, and zero claims remain
          flagged (CONFLATED, DRIFTED, UNSUPPORTED, or other non-passing state).

Exit codes: 0 pass, 1 gate failed, 64 usage, 65 unreadable or malformed input.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import stat
import sys
from pathlib import Path

SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
CHAPTER_HEADING_RE = re.compile(r"^###\s+(ch[^\s]+\.md)\s*$")
CLAIM_BULLET_RE = re.compile(r"^-\s+\[([A-Za-z0-9_/-]+)\]\s*(.+)$")
META_RE = re.compile(
    r"^-\s+\*\*(Status|Reviewer|Primary sources inspected):\*\*\s*(.+?)\s*$",
    re.IGNORECASE,
)
PLACEHOLDER_RE = re.compile(r"(?:^|\b)(?:TBD|TODO)(?:\b|$)|<[^>]+>", re.IGNORECASE)

PASSING_VERDICTS = frozenset({"VERIFIED", "REMOVED"})
BLOCKING_VERDICTS = frozenset(
    {"CONFLATED", "DRIFTED", "UNSUPPORTED", "CONFLATED/DRIFTED", "OPEN", "BLOCKED", "PENDING"}
)

# Derived/secondary notes that cannot serve as the sole primary-source citation.
SECONDARY_ONLY_TOKENS = (
    "research.md",
    "source/research.md",
    "story-ledger.md",
    "research/story-ledger.md",
    "outline.md",
    "source/outline.md",
    "brief.md",
    "source/brief.md",
    "fact-pack",
    "notes.md",
    "author memory",
    "model memory",
    "memory",
    "none",
    "n/a",
    "tbd",
    "todo",
)

# Non-exhaustive patterns to surface concrete details for the verifier during `init`.
SIGNAL_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("issue/PR ref", re.compile(r"(?:[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)?#[0-9]{1,6}\b")),
    ("identifier", re.compile(r"\b[A-Z]{1,5}\d{0,2}(?:-\d{2,6})+\b")),
    (
        "statutory/section",
        re.compile(
            r"\b(?:sections?|ss?\.|subsections?|clauses?|paras?\.|paragraphs?)\s*"
            r"\d+[A-Za-z]?(?:\([0-9A-Za-z]+\))*",
            re.IGNORECASE,
        ),
    ),
    ("dollar amount", re.compile(r"\$[0-9][0-9,]*(?:\.[0-9]+)?(?:\s*(?:million|billion|thousand|M|B|K))?\b")),
    ("percentage", re.compile(r"\b\d+(?:\.\d+)?%")),
    (
        "date",
        re.compile(
            r"\b(?:(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
            r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|"
            r"Dec(?:ember)?)\s+\d{1,2}(?:,\s*\d{4})?|"
            r"\d{1,2}\s+(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
            r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|"
            r"Dec(?:ember)?)(?:\s+\d{4})?|"
            r"\d{4}-\d{2}-\d{2})\b"
        ),
    ),
    ("file path", re.compile(r"(?:`[^`\s]+/[^`\s]+`|\b[\w.-]+/[\w./-]+\.[A-Za-z0-9]{1,6}\b)")),
)


class FactCheckInputError(ValueError):
    """The chapters directory or ledger cannot be read or parsed."""


class FactCheckGateError(ValueError):
    """The fact-check ledger fails one or more pre-packaging checks."""


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _regular_file(path: Path, label: str) -> str:
    try:
        if stat.S_ISLNK(path.lstat().st_mode) or not path.is_file():
            raise FactCheckInputError(f"{label} must be a regular file: {path}")
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise FactCheckInputError(f"cannot read {label} {path}: {error}") from error


def chapter_hashes(chapters_dir: Path) -> dict[str, str]:
    if not chapters_dir.is_dir():
        raise FactCheckInputError(f"chapters directory not found: {chapters_dir}")
    chapters = sorted(chapters_dir.glob("ch*.md"))
    if not chapters:
        raise FactCheckInputError(f"no chapter files (ch*.md) found in {chapters_dir}")
    hashes: dict[str, str] = {}
    for chapter in chapters:
        if stat.S_ISLNK(chapter.lstat().st_mode) or not chapter.is_file():
            raise FactCheckInputError(f"chapter must be a regular file: {chapter}")
        hashes[chapter.name] = _sha256(chapter)
    return hashes


def extract_signals(text: str, limit: int = 12) -> list[str]:
    """Return a deduplicated, non-exhaustive sample of verifiable tokens in a chapter."""
    found: list[str] = []
    seen: set[str] = set()
    for _label, pattern in SIGNAL_PATTERNS:
        for match in pattern.finditer(text):
            token = match.group(0).strip("`").strip()
            if token and token not in seen:
                seen.add(token)
                found.append(token)
                if len(found) >= limit:
                    return found
    return found


def render_ledger_template(chapters_dir: Path) -> str:
    hashes = chapter_hashes(chapters_dir)
    lines = [
        "# Fact-Check Ledger",
        "",
        "- **Status:** BLOCKED",
        "- **Reviewer:** <independent fresh-context verifier model/worker>",
        "- **Primary sources inspected:** <list actual repos, issues, statutes, datasets, files>",
        "",
        "## Chapter coverage",
        "",
        "| Chapter | SHA-256 | Claims checked | Verified | Flagged | Primary-source checked |",
        "|---|---|---|---|---|---|",
    ]
    for name, digest in hashes.items():
        lines.append(f"| {name} | `{digest}` | 0 | 0 | 0 | no |")
    lines += ["", "## Claims", ""]
    for name in hashes:
        chapter_text = (chapters_dir / name).read_text(encoding="utf-8")
        signals = extract_signals(chapter_text)
        lines.append(f"### {name}")
        if signals:
            cue_list = ", ".join(f"`{token}`" for token in signals)
            lines.append(f"<!-- Audit cues (non-exhaustive): {cue_list} -->")
        lines.append(
            "- [UNSUPPORTED] Claim: \"<replace with audited claim>\" | "
            "Source: `<primary source and exact locator>` | "
            "Note: <verification result or conflation/drift finding>"
        )
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _strip_code(cell: str) -> str:
    value = cell.strip()
    if len(value) >= 2 and value.startswith("`") and value.endswith("`"):
        return value[1:-1].strip()
    return value


def _extract_source_field(body: str) -> str | None:
    segments = [segment.strip() for segment in body.split("|")]
    for segment in segments:
        match = re.match(r"^(?:primary\s+)?source\s*:\s*(.+)$", segment, re.IGNORECASE)
        if match:
            return match.group(1).strip()
    return None


def _is_secondary_only_source(source_text: str) -> bool:
    cleaned = source_text.strip().strip("`").strip()
    if not cleaned:
        return True
    normalized = re.sub(r"\s+", " ", cleaned.casefold())
    if PLACEHOLDER_RE.search(cleaned):
        return True
    # Strip parenthetical line/section suffixes when testing bare secondary file names.
    bare = re.sub(r"\s*\([^)]*\)\s*", " ", normalized).strip()
    bare = re.sub(r"[:#]l?\d+(?:[-–]\d+)?$", "", bare).strip()
    for token in SECONDARY_ONLY_TOKENS:
        if bare == token or bare.endswith("/" + token):
            return True
    # Also catch comma/semicolon lists composed exclusively of secondary notes.
    parts = [p.strip(" `.") for p in re.split(r"[,;+]|(?:\band\b)", bare) if p.strip(" `.")]
    if parts and all(
        any(part == tok or part.endswith("/" + tok) for tok in SECONDARY_ONLY_TOKENS)
        for part in parts
    ):
        return True
    return False


def _parse_coverage_table(lines: list[str]) -> tuple[dict[str, dict[str, object]], list[str]]:
    problems: list[str] = []
    rows: dict[str, dict[str, object]] = {}
    in_coverage = False
    header_seen = False
    separator_seen = False
    for lineno, raw in enumerate(lines, start=1):
        stripped = raw.strip()
        if stripped.startswith("## "):
            if stripped.casefold() == "## chapter coverage":
                in_coverage = True
                continue
            if in_coverage:
                break
        if not in_coverage:
            continue
        if not stripped or not stripped.startswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if not header_seen:
            header_seen = True
            continue
        if not separator_seen and all(re.fullmatch(r":?-{3,}:?", c) for c in cells if c):
            separator_seen = True
            continue
        if len(cells) < 6:
            problems.append(
                f"line {lineno}: chapter coverage row must have 6 columns "
                "(Chapter | SHA-256 | Claims checked | Verified | Flagged | Primary-source checked)"
            )
            continue
        chapter = _strip_code(cells[0])
        digest = _strip_code(cells[1]).lower()
        if chapter in rows:
            problems.append(f"line {lineno}: duplicate chapter row for {chapter}")
            continue
        if not SHA256_RE.fullmatch(digest):
            problems.append(f"line {lineno}: {chapter} has invalid SHA-256 {digest!r}")
        counts: list[int] = []
        valid_counts = True
        for label, raw_count in (
            ("Claims checked", cells[2]),
            ("Verified", cells[3]),
            ("Flagged", cells[4]),
        ):
            try:
                value = int(raw_count)
                if value < 0:
                    raise ValueError
                counts.append(value)
            except ValueError:
                problems.append(
                    f"line {lineno}: {chapter} {label} must be a non-negative integer, got {raw_count!r}"
                )
                valid_counts = False
        primary_flag = _strip_code(cells[5]).lower()
        if primary_flag not in {"yes", "no", "n/a"}:
            problems.append(
                f"line {lineno}: {chapter} Primary-source checked must be yes, no, or n/a, got {cells[5]!r}"
            )
        rows[chapter] = {
            "line": lineno,
            "sha256": digest,
            "claims_checked": counts[0] if valid_counts else -1,
            "verified": counts[1] if valid_counts else -1,
            "flagged": counts[2] if valid_counts else -1,
            "primary_checked": primary_flag,
        }
    if not rows:
        problems.append("missing `## Chapter coverage` table with chapter rows")
    return rows, problems


def _parse_claims(lines: list[str]) -> tuple[dict[str, list[dict[str, object]]], list[str]]:
    problems: list[str] = []
    by_chapter: dict[str, list[dict[str, object]]] = {}
    in_claims = False
    current_chapter: str | None = None
    for lineno, raw in enumerate(lines, start=1):
        stripped = raw.strip()
        if stripped.startswith("## "):
            if stripped.casefold() == "## claims":
                in_claims = True
                continue
            if in_claims:
                break
        if not in_claims:
            continue
        heading = CHAPTER_HEADING_RE.match(stripped)
        if heading:
            current_chapter = heading.group(1)
            by_chapter.setdefault(current_chapter, [])
            continue
        bullet = CLAIM_BULLET_RE.match(stripped)
        if bullet:
            if current_chapter is None:
                problems.append(f"line {lineno}: claim entry appears before any `### chNN.md` heading")
                continue
            verdict = bullet.group(1).upper()
            body = bullet.group(2).strip()
            by_chapter[current_chapter].append(
                {"line": lineno, "verdict": verdict, "body": body}
            )
    return by_chapter, problems


def check_ledger(chapters_dir: Path, ledger_path: Path) -> list[str]:
    """Return a list of gate failure messages (empty list means clean pass)."""
    actual_hashes = chapter_hashes(chapters_dir)
    text = _regular_file(ledger_path, "fact-check ledger")
    lines = text.splitlines()
    problems: list[str] = []

    meta: dict[str, str] = {}
    for raw in lines:
        match = META_RE.match(raw.strip())
        if match:
            meta[match.group(1).lower()] = match.group(2).strip()

    status = meta.get("status", "")
    if status.upper() != "PASS":
        problems.append(f"ledger Status must be PASS, got {status or '(missing)'!r}")

    reviewer = meta.get("reviewer", "")
    if not reviewer or PLACEHOLDER_RE.search(reviewer) or reviewer.casefold() in {"none", "n/a"}:
        problems.append(f"ledger Reviewer must name the independent verifier, got {reviewer or '(missing)'!r}")

    primary_sources = meta.get("primary sources inspected", "")
    if primary_sources and _is_secondary_only_source(primary_sources):
        problems.append(
            "ledger Primary sources inspected must list actual primary sources, "
            f"got {primary_sources!r}"
        )

    rows, table_problems = _parse_coverage_table(lines)
    problems.extend(table_problems)

    claims_by_chapter, claim_parse_problems = _parse_claims(lines)
    problems.extend(claim_parse_problems)

    expected_names = set(actual_hashes)
    covered_names = set(rows)
    for missing in sorted(expected_names - covered_names):
        problems.append(f"chapter {missing} is missing from the Chapter coverage table")
    for stale in sorted(covered_names - expected_names):
        problems.append(f"Chapter coverage table lists unknown/stale chapter {stale}")

    total_claims = 0
    for name in sorted(expected_names & covered_names):
        row = rows[name]
        if row["sha256"] != actual_hashes[name]:
            problems.append(
                f"{name}: SHA-256 mismatch (chapter edited since fact-check; "
                f"ledger has {row['sha256']}, disk has {actual_hashes[name]})"
            )
        claims_checked = int(row["claims_checked"])
        verified_count = int(row["verified"])
        flagged_count = int(row["flagged"])
        primary_checked = str(row["primary_checked"])
        if claims_checked > 0:
            total_claims += claims_checked

        if flagged_count > 0:
            problems.append(f"{name}: coverage table still reports {flagged_count} flagged claim(s)")
        if claims_checked > 0 and primary_checked != "yes":
            problems.append(f"{name}: Primary-source checked must be 'yes' when claims were audited")
        elif claims_checked == 0 and primary_checked == "no":
            problems.append(f"{name}: Primary-source checked is 'no'")

        chapter_claims = claims_by_chapter.get(name, [])
        if claims_checked >= 0 and len(chapter_claims) != claims_checked:
            problems.append(
                f"{name}: coverage table says {claims_checked} claim(s) checked, "
                f"but `## Claims` lists {len(chapter_claims)}"
            )
        actual_verified = sum(1 for item in chapter_claims if item["verdict"] == "VERIFIED")
        if verified_count >= 0 and actual_verified != verified_count:
            problems.append(
                f"{name}: coverage table says {verified_count} verified, "
                f"but `## Claims` has {actual_verified} [VERIFIED] entry/entries"
            )

        for item in chapter_claims:
            lineno = item["line"]
            verdict = str(item["verdict"])
            body = str(item["body"])
            if verdict not in PASSING_VERDICTS:
                problems.append(
                    f"{name} line {lineno}: unresolved claim verdict [{verdict}] "
                    f"(repair in canonical prose and re-verify against primary source)"
                )
                continue
            if PLACEHOLDER_RE.search(body):
                problems.append(f"{name} line {lineno}: claim entry still contains placeholder text")
            if verdict == "VERIFIED":
                source = _extract_source_field(body)
                if source is None:
                    problems.append(
                        f"{name} line {lineno}: [VERIFIED] claim missing `| Source: <primary locator>`"
                    )
                elif _is_secondary_only_source(source):
                    problems.append(
                        f"{name} line {lineno}: [VERIFIED] claim cites only secondary/research notes "
                        f"({source!r}); verify directly against the primary source"
                    )

    if expected_names and covered_names and total_claims == 0:
        problems.append("ledger audited 0 claims across the entire manuscript")

    for extra_chapter in sorted(set(claims_by_chapter) - expected_names):
        problems.append(f"`## Claims` includes unknown/stale chapter section {extra_chapter}")

    return problems


def verify_fact_check(chapters_dir: Path, ledger_path: Path) -> None:
    """Verify the fact-check ledger or raise FactCheckGateError / FactCheckInputError."""
    problems = check_ledger(chapters_dir, ledger_path)
    if problems:
        summary = "; ".join(problems[:5])
        if len(problems) > 5:
            summary += f" (+{len(problems) - 5} more)"
        raise FactCheckGateError(f"fact-check gate failed ({len(problems)} problem(s)): {summary}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Scaffold and verify a pre-packaging primary-source fact-check ledger."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Write a draft source/fact-check.md with chapter SHA-256 hashes")
    p_init.add_argument("--chapters-dir", type=Path, required=True, help="Directory containing ch*.md")
    p_init.add_argument("--out", type=Path, required=True, help="Output path for fact-check.md")
    p_init.add_argument("--overwrite", action="store_true", help="Overwrite an existing ledger file")

    p_hashes = sub.add_parser("hashes", help="Print current ch*.md SHA-256 values")
    p_hashes.add_argument("--chapters-dir", type=Path, required=True, help="Directory containing ch*.md")

    p_check = sub.add_parser("check", help="Verify fact-check.md against chapters before packaging")
    p_check.add_argument("--chapters-dir", type=Path, required=True, help="Directory containing ch*.md")
    p_check.add_argument("--ledger", type=Path, required=True, help="Path to source/fact-check.md")

    try:
        args = parser.parse_args(argv)
    except SystemExit as exit_:
        return 0 if exit_.code == 0 else 64

    try:
        if args.command == "init":
            if args.out.exists() and not args.overwrite:
                print(
                    f"fact_check_gate: {args.out} already exists (pass --overwrite to replace)",
                    file=sys.stderr,
                )
                return 65
            content = render_ledger_template(args.chapters_dir)
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(content, encoding="utf-8")
            print(f"fact_check_gate: wrote draft ledger to {args.out}")
            return 0

        if args.command == "hashes":
            for name, digest in chapter_hashes(args.chapters_dir).items():
                print(f"| {name} | `{digest}` |")
            return 0

        problems = check_ledger(args.chapters_dir, args.ledger)
    except FactCheckInputError as error:
        print(f"fact_check_gate: {error}", file=sys.stderr)
        return 65

    if problems:
        for problem in problems:
            print(f"fact_check_gate: FAIL {problem}", file=sys.stderr)
        print(
            f"fact_check_gate: {len(problems)} problem(s). Repair flagged claims in canonical "
            "chapters, re-verify against primary sources, update source/fact-check.md, and rerun.",
            file=sys.stderr,
        )
        return 1

    print("fact_check_gate: clean")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
