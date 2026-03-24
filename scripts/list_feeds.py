"""List all Inoreader feeds and folders with their stream IDs.

This helps you discover the exact names to use in config.yaml.

Usage:
    python scripts/list_feeds.py
    python scripts/list_feeds.py --json          # Output raw JSON
    python scripts/list_feeds.py --folders-only   # Only show folders
"""

import warnings
warnings.filterwarnings("ignore", message=".*urllib3 v2 only supports OpenSSL.*", category=UserWarning)

import argparse
import json
import sys

import requests

from authenticate import get_access_token

BASE_URL = "https://www.inoreader.com/reader/api/0"


def get_headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def list_folders(token: str) -> list[dict]:
    """Fetch all folders/tags."""
    resp = requests.get(f"{BASE_URL}/tag/list", headers=get_headers(token))
    resp.raise_for_status()
    return resp.json().get("tags", [])


def list_subscriptions(token: str) -> list[dict]:
    """Fetch all feed subscriptions."""
    resp = requests.get(f"{BASE_URL}/subscription/list", headers=get_headers(token))
    resp.raise_for_status()
    return resp.json().get("subscriptions", [])


def get_unread_counts(token: str) -> dict:
    """Fetch unread counts per feed/folder."""
    resp = requests.get(f"{BASE_URL}/unread-count", headers=get_headers(token))
    resp.raise_for_status()
    counts = {}
    for item in resp.json().get("unreadcounts", []):
        counts[item["id"]] = int(item["count"])
    return counts


def main():
    parser = argparse.ArgumentParser(description="List Inoreader feeds and folders")
    parser.add_argument("--json", action="store_true", help="Output raw JSON")
    parser.add_argument("--folders-only", action="store_true", help="Only show folders")
    args = parser.parse_args()
    
    token = get_access_token()
    if not token:
        sys.exit(1)
    
    folders = list_folders(token)
    subscriptions = list_subscriptions(token)
    unread_counts = get_unread_counts(token)
    
    if args.json:
        print(json.dumps({
            "folders": folders,
            "subscriptions": subscriptions,
            "unread_counts": unread_counts,
        }, indent=2))
        return
    
    # Organize subscriptions by folder
    folder_feeds: dict[str, list] = {}
    uncategorized = []
    
    for sub in subscriptions:
        categories = sub.get("categories", [])
        if not categories:
            uncategorized.append(sub)
        for cat in categories:
            label = cat.get("label", "Unknown")
            if label not in folder_feeds:
                folder_feeds[label] = []
            folder_feeds[label].append(sub)
    
    # Print folders
    print("=" * 70)
    print("INOREADER FOLDERS & FEEDS")
    print("=" * 70)
    
    # Extract folder names from tag list (user/-/label/FolderName)
    folder_names = set()
    for tag in folders:
        tag_id = tag.get("id", "")
        if "/label/" in tag_id:
            name = tag_id.split("/label/")[-1]
            folder_names.add(name)
    
    for folder_name in sorted(folder_feeds.keys()):
        feeds = folder_feeds[folder_name]
        stream_id = f"user/-/label/{folder_name}"
        unread = unread_counts.get(stream_id, "?")
        
        print(f"\n📁 {folder_name}  (unread: {unread})")
        print(f"   Stream ID: {stream_id}")
        
        if not args.folders_only:
            for feed in feeds:
                feed_title = feed.get("title", "Unknown")
                feed_id = feed.get("id", "")
                feed_unread = unread_counts.get(feed_id, 0)
                print(f"   ├── {feed_title}  ({feed_unread} unread)")
                # print(f"   │   {feed_id}")  # Uncomment to see feed stream IDs
    
    if uncategorized and not args.folders_only:
        print(f"\n📁 (Uncategorized)")
        for feed in uncategorized:
            feed_title = feed.get("title", "Unknown")
            feed_unread = unread_counts.get(feed.get("id", ""), 0)
            print(f"   ├── {feed_title}  ({feed_unread} unread)")
    
    # Print system streams
    print(f"\n{'=' * 70}")
    print("SYSTEM STREAMS")
    print("=" * 70)
    system_streams = [
        ("Starred", "user/-/state/com.google/starred"),
        ("Read", "user/-/state/com.google/read"),
        ("Broadcast", "user/-/state/com.google/broadcast"),
        ("Liked", "user/-/state/com.google/like"),
        ("Saved Web Pages", "user/-/state/com.google/saved-web-pages"),
        ("Annotated", "user/-/state/com.google/annotated"),
    ]
    for name, stream_id in system_streams:
        count = unread_counts.get(stream_id, "—")
        print(f"  ⭐ {name}: {stream_id}  ({count})")
    
    print(f"\n{'=' * 70}")
    print(f"Total feeds: {len(subscriptions)}")
    print(f"Total folders: {len(folder_feeds)}")
    print(f"\nCopy folder names into config.yaml to configure exports.")


if __name__ == "__main__":
    main()
