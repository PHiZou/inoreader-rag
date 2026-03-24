"""Rename Inoreader folders by moving all feeds to a new label and removing the old one.

Inoreader has no rename API — you rename by reassigning every feed.
"""

import sys
import time
import requests
from authenticate import get_access_token

BASE_URL = "https://www.inoreader.com/reader/api/0"

RENAMES = [
    ("00_Daily_Brief",                     "Daily Brief"),
    ("10_Job_Intel",                       "Job Intel"),
    ("YouTube subscriptions",              "YouTube"),
    # Merge Career Focus into main DE&C folder, then it disappears
    ("Data Engineering & Cloud (Career Focus)", "Data Engineering & Cloud"),
]


def get_subscriptions(token):
    headers = {"Authorization": f"Bearer {token}"}
    resp = requests.get(f"{BASE_URL}/subscription/list", headers=headers)
    resp.raise_for_status()
    return resp.json().get("subscriptions", [])


def move_feed(token, stream_id, from_folder, to_folder):
    headers = {"Authorization": f"Bearer {token}"}
    data = {
        "ac": "edit",
        "s": stream_id,
        "a": f"user/-/label/{to_folder}",
        "r": f"user/-/label/{from_folder}",
    }
    resp = requests.post(f"{BASE_URL}/subscription/edit", headers=headers, data=data)
    return resp.text.strip() == "OK"


def main():
    token = get_access_token()
    if not token:
        sys.exit(1)

    print("Fetching subscriptions...")
    subs = get_subscriptions(token)
    print(f"Found {len(subs)} subscriptions\n")

    for old_name, new_name in RENAMES:
        # Find all feeds currently in old_name
        feeds_in_folder = [
            s for s in subs
            if any(c["label"] == old_name for c in s.get("categories", []))
        ]

        if not feeds_in_folder:
            print(f"  ⚠️  '{old_name}' — no feeds found, skipping")
            continue

        print(f"📁 '{old_name}' → '{new_name}' ({len(feeds_in_folder)} feeds)")

        moved = 0
        skipped = 0
        for sub in feeds_in_folder:
            stream_id = sub["id"]
            title = sub["title"]
            # Skip if already in the target folder (avoid no-op for the merge case)
            already_in_target = any(c["label"] == new_name for c in sub.get("categories", []))
            if already_in_target and old_name == new_name:
                skipped += 1
                continue

            ok = move_feed(token, stream_id, old_name, new_name)
            if ok:
                moved += 1
            else:
                print(f"    ❌ Failed: {title}")
            time.sleep(0.3)

        print(f"   ✅ Moved {moved} feeds" + (f", skipped {skipped}" if skipped else ""))

    print("\nDone. Reload Inoreader in your browser to see the changes.")


if __name__ == "__main__":
    main()
