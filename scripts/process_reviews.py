#!/usr/bin/env python3
"""Process one-shot review results in the LeetCode Notion database.

GitHub Actions polls the data source. A result is processed exactly once because
all computed fields and clearing the result select are written in one page PATCH.
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import requests

API_BASE = "https://api.notion.com/v1"
NOTION_VERSION = "2025-09-03"
TIMEZONE = ZoneInfo("Asia/Taipei")
DATA_SOURCE_ID = os.environ.get("NOTION_DATA_SOURCE_ID", "")


def calculate_review(result: str, previous_count: int, last_review: str | None,
                     today: date) -> dict:
    """Return the next review state for a selected result."""
    previous_count = max(0, int(previous_count or 0))

    if result == "完全不會":
        return {
            "count": 0, "days": 2, "review": "Learning", "skill": "⭐",
            "master": False,
        }
    if result == "需要提示":
        return {
            "count": 0, "days": 3, "review": "Learning", "skill": "⭐",
            "master": False,
        }
    if result == "勉強通過":
        # A complete solution without hints counts as an independent success,
        # but the short interval consolidates a solution that is not yet fluent.
        return {
            "count": previous_count + 1, "days": 7, "review": "Reviewing",
            "skill": "⭐⭐", "master": False,
        }
    if result == "完全掌握":
        new_count = previous_count + 1
        elapsed = None
        if last_review:
            try:
                elapsed = (today - date.fromisoformat(last_review[:10])).days
            except ValueError:
                elapsed = None

        # Master requires at least three earlier independent successes AND
        # a full 90-day gap since the previous review, followed by full mastery.
        if previous_count >= 3 and elapsed is not None and elapsed >= 90:
            return {
                "count": new_count, "days": None, "review": "Master",
                "skill": "⭐⭐⭐", "master": True,
            }

        interval = 14 if new_count == 1 else 30 if new_count == 2 else 90
        return {
            "count": new_count, "days": interval, "review": "Reviewing",
            "skill": "⭐⭐⭐", "master": False,
        }

    raise ValueError(f"Unknown review result: {result!r}")


def self_test() -> None:
    today = date(2026, 12, 2)
    cases = [
        ("完全不會", 0, None, 0, 2, "Learning", False),
        ("需要提示", 2, "2026-11-20", 0, 3, "Learning", False),
        ("勉強通過", 0, None, 1, 7, "Reviewing", False),
        ("完全掌握", 0, None, 1, 14, "Reviewing", False),
        ("完全掌握", 1, "2026-11-18", 2, 30, "Reviewing", False),
        ("完全掌握", 2, "2026-11-03", 3, 90, "Reviewing", False),
        ("完全掌握", 3, "2026-09-03", 4, None, "Master", True),
        # A 90-day review that is only a pass is not Master.
        ("勉強通過", 3, "2026-09-03", 4, 7, "Reviewing", False),
    ]
    for result, count, last, expected_count, days, status, master in cases:
        actual = calculate_review(result, count, last, today)
        assert (actual["count"], actual["days"], actual["review"], actual["master"]) == (
            expected_count, days, status, master
        ), (result, count, last, actual)
    print(f"Self-test passed: {len(cases)} scheduling cases.")


class NotionClient:
    def __init__(self, token: str):
        self.session = requests.Session()
        self.session.headers.update({
            "Authorization": f"Bearer {token}",
            "Notion-Version": NOTION_VERSION,
            "Content-Type": "application/json",
        })

    def request(self, method: str, endpoint: str, **kwargs):
        response = self.session.request(
            method, API_BASE + endpoint, timeout=30, **kwargs
        )
        if not response.ok:
            try:
                detail = response.json()
            except ValueError:
                detail = response.text[:1000]
            raise RuntimeError(
                f"Notion API {method} {endpoint} failed "
                f"({response.status_code}): {detail}"
            )
        return response.json()

    def list_all_pages(self, data_source_id: str) -> list[dict]:
        pages, cursor = [], None
        while True:
            payload = {"page_size": 100}
            if cursor:
                payload["start_cursor"] = cursor
            response = self.request(
                "POST", f"/data_sources/{data_source_id}/query", json=payload
            )
            pages.extend(response.get("results", []))
            if not response.get("has_more"):
                return pages
            cursor = response.get("next_cursor")
            if not cursor:
                raise RuntimeError("Notion returned has_more without next_cursor.")

    def update_page(self, page_id: str, properties: dict) -> None:
        self.request("PATCH", f"/pages/{page_id}", json={"properties": properties})


def process_pages(client: NotionClient, data_source_id: str, today: date,
                  dry_run: bool = False) -> tuple[int, int]:
    pages = client.list_all_pages(data_source_id)
    processed = skipped = 0

    for page in pages:
        props = page.get("properties", {})
        selected = props.get("本次複習結果", {}).get("select")
        if not selected:
            skipped += 1
            continue

        result = selected.get("name")
        count_value = props.get("連續成功次數", {}).get("number") or 0
        last_date = props.get("Last Review", {}).get("date")
        last_review = last_date.get("start") if last_date else None

        plan = calculate_review(result, count_value, last_review, today)
        next_date = (
            (today + timedelta(days=plan["days"])).isoformat()
            if plan["days"] is not None else None
        )
        update = {
            "本次複習結果": {"select": None},
            "Last Review": {"date": {"start": today.isoformat()}},
            "Next Review": {"date": {"start": next_date} if next_date else None},
            "連續成功次數": {"number": plan["count"]},
            "熟練度": {"select": {"name": plan["skill"]}},
            "Review": {"status": {"name": plan["review"]}},
        }

        title = "Untitled"
        title_prop = props.get("Problem", {}).get("title", [])
        if title_prop:
            title = "".join(part.get("plain_text", "") for part in title_prop)
        print(
            f"{'DRY RUN ' if dry_run else ''}#{props.get('No.', {}).get('number')} "
            f"{title}: {result} -> {plan['review']}, "
            f"streak={plan['count']}, next={next_date or 'none'}"
        )
        if not dry_run:
            client.update_page(page["id"], update)
        processed += 1

    print(f"Scanned {len(pages)} pages; processed {processed}; skipped {skipped}.")
    return processed, skipped


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--today", help="Override date for deterministic testing (YYYY-MM-DD).")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()

    if args.self_test:
        self_test()
        return 0

    token = os.environ.get("NOTION_TOKEN")
    data_source_id = os.environ.get("NOTION_DATA_SOURCE_ID")
    if not token or not data_source_id:
        print("ERROR: NOTION_TOKEN and NOTION_DATA_SOURCE_ID are required.", file=sys.stderr)
        return 2

    today = date.fromisoformat(args.today) if args.today else datetime.now(TIMEZONE).date()
    client = NotionClient(token)
    process_pages(client, data_source_id, today, args.dry_run)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
