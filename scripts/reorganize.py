"""One-time reorganization script: fix folder assignments and add missing high-value feeds.

Moves noisy feeds out of 10_Job_Intel, adds targeted job intel sources,
adds AI/ML feeds to Data Engineering, and adds target employer news.
"""

import sys
import time
import requests
from authenticate import get_access_token

BASE_URL = "https://www.inoreader.com/reader/api/0"


def get_subscriptions(token):
    headers = {"Authorization": f"Bearer {token}"}
    resp = requests.get(f"{BASE_URL}/subscription/list", headers=headers)
    resp.raise_for_status()
    return resp.json().get("subscriptions", [])


def edit_subscription(token, stream_id, add_folder=None, remove_folder=None):
    headers = {"Authorization": f"Bearer {token}"}
    data = {"ac": "edit", "s": stream_id}
    if add_folder:
        data["a"] = f"user/-/label/{add_folder}"
    if remove_folder:
        data["r"] = f"user/-/label/{remove_folder}"
    resp = requests.post(f"{BASE_URL}/subscription/edit", headers=headers, data=data)
    return resp.text.strip() == "OK"


def subscribe_and_assign(token, feed_url, folder, name):
    headers = {"Authorization": f"Bearer {token}"}
    resp = requests.post(
        f"{BASE_URL}/subscription/quickadd",
        headers=headers,
        data={"quickadd": f"feed/{feed_url}"},
    )
    resp.raise_for_status()
    result = resp.json()
    if result.get("numResults", 0) == 0:
        print(f"  ❌ {name} — feed not found")
        return False
    stream_id = result.get("streamId", f"feed/{feed_url}")
    ok = edit_subscription(token, stream_id, add_folder=folder)
    print(f"  ✅ {name} → {folder}" if ok else f"  ⚠️  {name} — added but folder assign failed")
    return True


def main():
    token = get_access_token()
    if not token:
        sys.exit(1)

    print("Fetching subscriptions...")
    subs = get_subscriptions(token)
    existing_ids = {sub["id"] for sub in subs}

    # Build title → {stream_id, categories} map
    feed_map = {}
    for sub in subs:
        feed_map[sub["title"].lower()] = {
            "stream_id": sub["id"],
            "title": sub["title"],
            "categories": [c["label"] for c in sub.get("categories", [])],
        }

    print(f"Found {len(subs)} subscriptions\n")

    # ----------------------------------------------------------------
    # STEP 1: Move Hacker News out of 10_Job_Intel
    # HN is great tech signal but generates 300+ articles of noise in job intel.
    # Move it to Data Engineering & Cloud where it belongs.
    # ----------------------------------------------------------------
    print("=" * 60)
    print("Step 1: Fixing folder assignments")
    print("=" * 60)

    if "hacker news" in feed_map:
        hn = feed_map["hacker news"]
        if "10_Job_Intel" in hn["categories"]:
            print(f"Moving Hacker News: 10_Job_Intel → Data Engineering & Cloud")
            ok = edit_subscription(
                token, hn["stream_id"],
                add_folder="Data Engineering & Cloud",
                remove_folder="10_Job_Intel",
            )
            print(f"  {'✅ OK' if ok else '❌ FAILED'}")
        else:
            print("  Hacker News — already out of 10_Job_Intel")
    else:
        print("  Hacker News — not found in subscriptions")

    # Move Bloomberg Technology from 10_Job_Intel to 00_Daily_Brief
    for title_lower, info in feed_map.items():
        if "bloomberg" in title_lower and "technology" in title_lower:
            if "10_Job_Intel" in info["categories"]:
                print(f"Moving '{info['title']}': 10_Job_Intel → 00_Daily_Brief")
                ok = edit_subscription(
                    token, info["stream_id"],
                    add_folder="00_Daily_Brief",
                    remove_folder="10_Job_Intel",
                )
                print(f"  {'✅ OK' if ok else '❌ FAILED'}")
            else:
                print(f"  Bloomberg Technology — already out of 10_Job_Intel")
            break

    print()

    # ----------------------------------------------------------------
    # STEP 2: Add targeted job intel feeds to 10_Job_Intel
    # Replace the HN noise with actual salary/hiring intelligence.
    # ----------------------------------------------------------------
    print("=" * 60)
    print("Step 2: Adding job intel sources")
    print("=" * 60)

    job_intel_feeds = [
        # Salary and compensation data
        ("https://www.levels.fyi/blog/rss.xml",
         "Levels.fyi Blog"),
        # Google News: job searches tuned for your target market
        ("https://news.google.com/rss/search?q=data+engineer+hiring+DC+Virginia+%22data+engineer%22&hl=en-US&gl=US&ceid=US:en",
         "Google News: Data Engineer Jobs DC/VA"),
        ("https://news.google.com/rss/search?q=govcon+%22data+engineer%22+OR+%22data+analyst%22+contract+award&hl=en-US&gl=US&ceid=US:en",
         "Google News: GovCon Data Roles"),
        ("https://news.google.com/rss/search?q=%22capital+one%22+OR+%22navy+federal%22+OR+%22costar%22+hiring+technology&hl=en-US&gl=US&ceid=US:en",
         "Google News: Target Employers Hiring"),
        # Tech layoffs/hiring signals
        ("https://news.google.com/rss/search?q=tech+layoffs+OR+%22tech+hiring%22+2026&hl=en-US&gl=US&ceid=US:en",
         "Google News: Tech Hiring Signals"),
    ]

    for url, name in job_intel_feeds:
        feed_id = f"feed/{url}"
        if feed_id in existing_ids:
            print(f"  ⏭  {name} — already subscribed")
            continue
        print(f"  ➕ Adding: {name}...", end=" ", flush=True)
        try:
            subscribe_and_assign(token, url, "10_Job_Intel", name)
        except Exception as e:
            print(f"ERROR: {e}")
        time.sleep(1)

    print()

    # ----------------------------------------------------------------
    # STEP 3: Add AI/ML feeds to Data Engineering & Cloud
    # It's 2026 — AI tooling is core to data engineering now.
    # ----------------------------------------------------------------
    print("=" * 60)
    print("Step 3: Adding AI/ML data engineering feeds")
    print("=" * 60)

    de_feeds = [
        ("https://towardsdatascience.com/feed",
         "Towards Data Science"),
        ("https://www.deeplearning.ai/the-batch/feed/",
         "The Batch (Andrew Ng)"),
        ("https://oreilly.com/radar/feed/",
         "O'Reilly Radar"),
        ("https://huggingface.co/blog/feed.xml",
         "Hugging Face Blog"),
        ("https://news.google.com/rss/search?q=dbt+OR+%22apache+spark%22+OR+%22apache+kafka%22+data+engineering&hl=en-US&gl=US&ceid=US:en",
         "Google News: dbt/Spark/Kafka"),
    ]

    for url, name in de_feeds:
        feed_id = f"feed/{url}"
        if feed_id in existing_ids:
            print(f"  ⏭  {name} — already subscribed")
            continue
        print(f"  ➕ Adding: {name}...", end=" ", flush=True)
        try:
            subscribe_and_assign(token, url, "Data Engineering & Cloud", name)
        except Exception as e:
            print(f"ERROR: {e}")
        time.sleep(1)

    print()

    # ----------------------------------------------------------------
    # STEP 4: Add target employer news to Target Employers folder
    # Google News searches for each of your specific target employers.
    # ----------------------------------------------------------------
    print("=" * 60)
    print("Step 4: Adding target employer news feeds")
    print("=" * 60)

    employer_feeds = [
        ("https://news.google.com/rss/search?q=%22Capital+One%22+technology+OR+data+OR+engineering&hl=en-US&gl=US&ceid=US:en",
         "Google News: Capital One Tech"),
        ("https://news.google.com/rss/search?q=%22Navy+Federal%22+technology+OR+data+OR+hiring&hl=en-US&gl=US&ceid=US:en",
         "Google News: Navy Federal Tech"),
        ("https://news.google.com/rss/search?q=%22CoStar+Group%22+technology+OR+data+OR+hiring&hl=en-US&gl=US&ceid=US:en",
         "Google News: CoStar Tech"),
        ("https://news.google.com/rss/search?q=Steampunk+OR+%22ICF+International%22+OR+MetroStar+govcon+technology&hl=en-US&gl=US&ceid=US:en",
         "Google News: Steampunk/ICF/MetroStar"),
        ("https://news.google.com/rss/search?q=NAHB+OR+NRECA+technology+data+OR+hiring&hl=en-US&gl=US&ceid=US:en",
         "Google News: NAHB/NRECA Tech"),
    ]

    for url, name in employer_feeds:
        feed_id = f"feed/{url}"
        if feed_id in existing_ids:
            print(f"  ⏭  {name} — already subscribed")
            continue
        print(f"  ➕ Adding: {name}...", end=" ", flush=True)
        try:
            subscribe_and_assign(token, url, "Target Employers", name)
        except Exception as e:
            print(f"ERROR: {e}")
        time.sleep(1)

    print()
    print("=" * 60)
    print("Reorganization complete.")
    print("=" * 60)


if __name__ == "__main__":
    main()
