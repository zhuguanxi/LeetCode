#!/usr/bin/env python3
"""Validate structured LeetCode Markdown files.

Legacy Markdown files without YAML front matter are skipped intentionally.
This validator checks local structure and consistency; it does not verify
LeetCode metadata against the live website.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
EXCLUDED = {"README.md", "TEMPLATE.md", "templete.md"}
REQUIRED_FIELDS = {
    "platform": str,
    "problem_id": int,
    "title": str,
    "slug": str,
    "difficulty": str,
}
VALID_DIFFICULTIES = {"Easy", "Medium", "Hard"}
REQUIRED_SECTIONS = [
    "## 1. Problem Description",
    "## 2. Key Insight",
    "## 3. Approaches",
    "## 4. Mistakes & Edge Cases",
]
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def error(path: Path, message: str) -> str:
    return f"ERROR {path.relative_to(ROOT)}: {message}"


def parse_front_matter(path: Path):
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        return None, text

    end = text.find("\n---\n", 4)
    if end == -1:
        raise ValueError("YAML front matter is not closed by a second '---'")

    raw = text[4:end]
    data = yaml.safe_load(raw)
    if not isinstance(data, dict):
        raise ValueError("YAML front matter must be a mapping/object")
    return data, text[end + 5:]


def validate_file(path: Path):
    issues = []
    try:
        data, body = parse_front_matter(path)
    except (UnicodeDecodeError, yaml.YAMLError, ValueError) as exc:
        return [error(path, f"cannot parse front matter: {exc}")], None

    # Old notes remain untouched and are not subject to the new schema.
    if data is None:
        return [], None

    for field, expected_type in REQUIRED_FIELDS.items():
        if field not in data:
            issues.append(error(path, f"missing YAML field '{field}'"))
        elif expected_type is int and (isinstance(data[field], bool) or not isinstance(data[field], int)):
            issues.append(error(path, f"'{field}' must be an integer"))
        elif expected_type is str and (not isinstance(data[field], str) or not data[field].strip()):
            issues.append(error(path, f"'{field}' must be a non-empty string"))

    if data.get("platform") != "LeetCode":
        issues.append(error(path, "'platform' must be 'LeetCode'"))
    if data.get("difficulty") not in VALID_DIFFICULTIES:
        issues.append(error(path, "'difficulty' must be Easy, Medium, or Hard"))

    slug = data.get("slug")
    if isinstance(slug, str) and not SLUG_RE.fullmatch(slug):
        issues.append(error(path, "'slug' must be lowercase words separated by hyphens"))

    for field in ("official_topics", "personal_tags"):
        value = data.get(field, [])
        if not isinstance(value, list) or any(not isinstance(x, str) or not x.strip() for x in value):
            issues.append(error(path, f"'{field}' must be a list of non-empty strings"))

    problem_id = data.get("problem_id")
    if isinstance(problem_id, int) and not isinstance(problem_id, bool) and problem_id <= 0:
        issues.append(error(path, "'problem_id' must be greater than 0"))

    title = data.get("title")
    if isinstance(title, str):
        expected_heading = f"# {problem_id}. {title}"
        if expected_heading not in body.splitlines():
            issues.append(error(path, f"main heading must be exactly '{expected_heading}'"))

    for section in REQUIRED_SECTIONS:
        if section not in body:
            issues.append(error(path, f"missing required section '{section}'"))

    if not re.search(r"^### Approach \d+:", body, re.MULTILINE):
        issues.append(error(path, "at least one '### Approach 1: ...' section is required"))

    # If filename starts with an ID, ensure it agrees with YAML.
    match = re.match(r"^0*(\d+)\.", path.name)
    if match and isinstance(problem_id, int) and int(match.group(1)) != problem_id:
        issues.append(error(path, f"filename ID {match.group(1)} does not match problem_id {problem_id}"))

    return issues, problem_id if isinstance(problem_id, int) else None


def main() -> int:
    files = sorted(
        p for p in ROOT.glob("*.md")
        if p.name not in EXCLUDED and p.is_file()
    )
    errors = []
    seen_ids = {}
    validated = 0
    skipped = 0

    for path in files:
        issues, problem_id = validate_file(path)
        if not path.read_text(encoding="utf-8").startswith("---\n"):
            skipped += 1
            continue
        validated += 1
        errors.extend(issues)
        if problem_id is not None:
            if problem_id in seen_ids:
                errors.append(
                    error(path, f"duplicate problem_id {problem_id}; also used by {seen_ids[problem_id].name}")
                )
            else:
                seen_ids[problem_id] = path

    print(f"Validated new-format files: {validated}")
    print(f"Skipped legacy/template files: {skipped}")

    if errors:
        print("\nValidation failed:")
        for item in errors:
            print(f"- {item}")
        return 1

    if validated == 0:
        print("No new-format Markdown files found.")
        return 1

    print("\nValidation passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
