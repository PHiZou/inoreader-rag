"""Star specific articles in Inoreader by searching for them via the API."""

import sys
import time
from pathlib import Path

import requests

# Add scripts dir to path so we can import authenticate
sys.path.insert(0, str(Path(__file__).parent))

from authenticate import get_access_token

BASE_URL = "https://www.inoreader.com/reader/api/0"

# Articles to find and star, identified by partial title match and/or URL
ARTICLES_TO_STAR = [
    {
        "label": "AI's Enthusiasm Chasm (The Information)",
        "url": "https://www.theinformation.com/articles/ais-enthusiasm-chasm",
    },
    {
        "label": "Displaced families / Beirut (The Intercept)",
        "url": "https://theintercept.com/2026/03/22/beirut-lebanon-displaced-israel-iran-war/",
    },
    {
        "label": "67,800-year-old handprint",
        "url": "https://www.sciencedaily.com/releases/2026/03/260322020300.htm",
    },
    {
        "label": "Webb Telescope 'impossible' atmosphere",
        "url": "https://www.sciencedaily.com/releases/2026/03/260322020255.htm",
    },
    {
        "label": "Anduril Ohio factory (The Information)",
        "url": "https://www.theinformation.com/articles/inside-andurils-big-gamble-ohio-weapons-factory",
    },
    {
        "label": "Virginia Business rare earth / Virginia Tech",
        "url": "https://virginiabusiness.com/aclara-rare-earth-pilot-plant-virginia-tech/",
    },
    {
        "label": "50-state quest (Atlas Obscura)",
        "url": "https://www.atlasobscura.com/articles/i-asked-you-answered-50-state-quest",
    },
]

# Title search terms for articles (used to search the API)
TITLE_SEARCHES = [
    "Enthusiasm Chasm",
    "displaced Lebanon Beirut",
    "67800 handprint",
    "Webb impossible atmosphere",
    "Anduril Ohio factory",
    "rare earth Virginia Tech",
    "50 state quest",
]


def search_articles(token: str, query: str, n: int = 20) -> list[dict]:
    """Search Inoreader for articles matching a query."""
    url = f"{BASE_URL}/search/items/ids"
    headers = {"Authorization": f"Bearer {token}"}
    params = {"q": query, "n": n}
    resp = requests.get(url, headers=headers, params=params)
    if resp.status_code != 200:
        print(f"  Search failed ({resp.status_code}): {resp.text[:200]}")
        return []
    return resp.json().get("results", [])


def get_item_ids_by_url(token: str, url: str) -> list[str]:
    """Try to find article item IDs by searching for the URL."""
    # Search using a portion of the URL as query
    results = search_articles(token, url)
    return [r.get("id", "") for r in results if r.get("id")]


def fetch_stream_and_find(token, stream_id, target_url, days=7):
    """Fetch a stream and find an article by URL match."""
    from datetime import datetime, timedelta, timezone
    from urllib.parse import quote

    cutoff = int((datetime.now(timezone.utc) - timedelta(days=days)).timestamp())
    encoded = quote(stream_id, safe="")
    url = f"{BASE_URL}/stream/contents/{encoded}"
    headers = {"Authorization": f"Bearer {token}"}
    params = {"n": 100, "ot": cutoff}

    resp = requests.get(url, headers=headers, params=params)
    if resp.status_code != 200:
        return None

    data = resp.json()
    for item in data.get("items", []):
        # Check canonical and alternate URLs
        for link_list in [item.get("canonical", []), item.get("alternate", [])]:
            for link in link_list:
                if link.get("href", "") == target_url:
                    return item.get("id")

    # Also check continuation
    cont = data.get("continuation")
    if cont:
        params["c"] = cont
        resp = requests.get(url, headers=headers, params=params)
        if resp.status_code == 200:
            data = resp.json()
            for item in data.get("items", []):
                for link_list in [item.get("canonical", []), item.get("alternate", [])]:
                    for link in link_list:
                        if link.get("href", "") == target_url:
                            return item.get("id")
    return None


def star_article(token: str, item_id: str) -> bool:
    """Star an article using the edit-tag API."""
    url = f"{BASE_URL}/edit-tag"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/x-www-form-urlencoded",
    }
    data = {
        "i": item_id,
        "a": "user/-/state/com.google/starred",
    }
    resp = requests.post(url, headers=headers, data=data)
    return resp.status_code == 200


def main():
    token = get_access_token()
    if not token:
        print("Failed to get access token. Run authenticate.py first.")
        sys.exit(1)

    print("Got access token successfully.\n")

    # Map of article URL -> folder stream IDs to search in
    url_to_folders = {
        "https://www.theinformation.com/articles/ais-enthusiasm-chasm": [
            "user/-/label/Daily Brief",
        ],
        "https://theintercept.com/2026/03/22/beirut-lebanon-displaced-israel-iran-war/": [
            "user/-/label/World Stage",
        ],
        "https://www.sciencedaily.com/releases/2026/03/260322020300.htm": [
            "user/-/label/Science & Ideas",
        ],
        "https://www.sciencedaily.com/releases/2026/03/260322020255.htm": [
            "user/-/label/Science & Ideas",
        ],
        "https://www.theinformation.com/articles/inside-andurils-big-gamble-ohio-weapons-factory": [
            "user/-/label/Daily Brief",
        ],
        "https://virginiabusiness.com/aclara-rare-earth-pilot-plant-virginia-tech/": [
            "user/-/label/DMV Pulse",
        ],
        "https://www.atlasobscura.com/articles/i-asked-you-answered-50-state-quest": [
            "user/-/label/Science & Ideas",
        ],
    }

    results = []

    for article in ARTICLES_TO_STAR:
        label = article["label"]
        target_url = article["url"]
        print(f"--- {label} ---")
        print(f"  URL: {target_url}")

        item_id = None

        # Strategy 1: Search by URL
        print("  Trying search API...")
        search_results = search_articles(token, target_url)
        if search_results:
            item_id = search_results[0] if isinstance(search_results[0], str) else search_results[0].get("id")
            print(f"  Found via search: {item_id}")

        time.sleep(0.3)

        # Strategy 2: Fetch from the known folder stream and match by URL
        if not item_id:
            folders = url_to_folders.get(target_url, [])
            for folder in folders:
                print(f"  Searching stream: {folder}...")
                item_id = fetch_stream_and_find(token, folder, target_url, days=7)
                if item_id:
                    print(f"  Found via stream: {item_id}")
                    break
                time.sleep(0.5)

        if item_id:
            print(f"  Starring article (id={item_id})...")
            success = star_article(token, item_id)
            status = "STARRED" if success else "FAILED"
            print(f"  Result: {status}")
            results.append((label, target_url, item_id, status))
        else:
            print("  NOT FOUND - could not locate item ID")
            results.append((label, target_url, None, "NOT FOUND"))

        time.sleep(0.3)

    # Summary
    print("\n" + "=" * 70)
    print("SUMMARY")
    print("=" * 70)
    for label, url, item_id, status in results:
        print(f"  [{status:>9}] {label}")
        if item_id:
            print(f"             ID: {item_id}")

    starred = sum(1 for _, _, _, s in results if s == "STARRED")
    failed = sum(1 for _, _, _, s in results if s != "STARRED")
    print(f"\n  Starred: {starred}/{len(results)}")
    if failed:
        print(f"  Failed/Not Found: {failed}/{len(results)}")


if __name__ == "__main__":
    main()
