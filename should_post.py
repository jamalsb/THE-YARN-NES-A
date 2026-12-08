"""Decides whether the automatic blog workflow should publish a post right now (standard library only).

GitHub's scheduled runs are often delayed or skipped, so the workflow is triggered every hour and this
gate keeps the target of two posts per Pakistan day (slots at 10:00 and 18:00 Pakistan time):
a post is due when fewer posts exist today than slots whose time has already passed.
A failed run is therefore retried automatically on the next hourly trigger.
"""
import datetime, json, os, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PKT = datetime.timezone(datetime.timedelta(hours=5))
SLOT_HOURS = (10, 18)


def main():
    force = os.environ.get("FORCE", "").lower() == "true"
    now = datetime.datetime.now(datetime.timezone.utc).astimezone(PKT)
    history_path = ROOT / "keyword_history.json"
    history = json.loads(history_path.read_text(encoding="utf-8")) if history_path.exists() else {"used": []}
    published_today = 0
    for entry in history.get("used", []):
        try:
            when = datetime.datetime.fromisoformat(entry["published_at"].replace("Z", "+00:00")).astimezone(PKT)
        except (KeyError, ValueError, AttributeError):
            continue
        if when.date() == now.date():
            published_today += 1
    slots_due = sum(1 for hour in SLOT_HOURS if now.hour >= hour)
    run = force or published_today < slots_due
    print(f"Pakistan time {now:%Y-%m-%d %H:%M}: {published_today} posts today, {slots_due} slot(s) due, force={force} -> run={run}")
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as fh:
            fh.write(f"run={'true' if run else 'false'}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
