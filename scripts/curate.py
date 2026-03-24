"""Daily curation engine — selects the top stories for the poem generator.

Fetches articles from poem-relevant Inoreader folders, scores them by
recency, source prestige, and narrative impact, deduplicates, and writes
the top N to output/poem-feed.md.

Usage:
    python scripts/curate.py              # Top 15 stories, last 24h
    python scripts/curate.py --top 20     # More stories
    python scripts/curate.py --days 2     # Look further back
    python scripts/curate.py --dry-run    # Print scores without writing
"""

import argparse
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

import requests
import yaml

sys.path.insert(0, str(Path(__file__).parent))
from authenticate import get_access_token
from utils import clean_html, format_date_short, truncate_text

PROJECT_ROOT = Path(__file__).parent.parent
BASE_URL = "https://www.inoreader.com/reader/api/0"


# ---------------------------------------------------------------------------
# SOURCE PRESTIGE WEIGHTS
# Reflects editorial quality and narrative richness for poem generation.
# Higher weight = story more likely to surface in the final poem feed.
# ---------------------------------------------------------------------------
SOURCE_WEIGHTS = {
    "the economist": 1.6,
    "the atlantic": 1.5,
    "the new yorker": 1.5,
    "quanta magazine": 1.5,
    "nautilus": 1.5,
    "propublica": 1.4,
    "foreign policy": 1.4,
    "mit technology review": 1.4,
    "noahpinion": 1.3,
    "lawfare": 1.3,
    "nature": 1.3,
    "scientific american": 1.3,
    "rest of world": 1.3,
    "platformer": 1.3,
    "stratechery": 1.3,
    "arts & letters daily": 1.3,
    "kottke": 1.3,
    "the intercept": 1.2,
    "wired": 1.2,
    "bbc": 1.2,
    "reuters": 1.2,
    "npr": 1.2,
    "al jazeera": 1.2,
    "ny mag": 1.2,
    "intelligencer": 1.2,
    "daily intelligencer": 1.2,
    "planet money": 1.2,
    "the guardian": 1.1,
    "the verge": 1.1,
    "vox": 1.1,
    "axios": 1.1,
    "stat ": 1.1,
    "politico": 1.1,
    "reddit": 1.1,
    "bloomberg": 1.1,
    "the hill": 1.0,
    "hacker news": 0.9,
    "science daily": 0.9,
    "the guardian": 1.2,
    "south china morning post": 1.2,
    "spiegel": 1.3,
    "carbon brief": 1.4,
    "heated": 1.3,
    "inside climate news": 1.3,
    "canary media": 1.1,
    "the marginalian": 1.6,
    "aeon": 1.5,
    "literary hub": 1.4,
    "longreads": 1.4,
    "hakai magazine": 1.5,
    "atlas obscura": 1.3,
    "upliftingnews": 1.1,
    "todayilearned": 1.1,
    "poetry foundation": 1.6,
    "paris review": 1.5,
    "smithsonian": 1.4,
    "national geographic": 1.3,
    "jstor daily": 1.4,
    "open culture": 1.3,
    "narratively": 1.5,
    "the conversation": 1.2,
    "the wire": 1.2,
    "works in progress": 1.4,
}

# Maximum articles from a single source in the final poem feed.
# Prevents any one outlet (e.g. The Atlantic) from crowding out everything else.
MAX_PER_SOURCE = 2

# ---------------------------------------------------------------------------
# HIGH-IMPACT KEYWORDS
# Words that signal narrative weight, emotional stakes, or cultural significance.
# Each match adds 8% to the story's score.
# ---------------------------------------------------------------------------
IMPACT_KEYWORDS = [
    # Crisis / conflict
    "war", "crisis", "collapse", "attack", "threat", "ban", "disaster",
    "conflict", "explosion", "protest", "revolt", "strike", "sanction",
    # Discovery / breakthrough
    "discovery", "breakthrough", "first ever", "first time", "record",
    "historic", "reveals", "scientists find", "study finds", "invented",
    # Human stakes
    "death", "killed", "rescue", "survival", "missing", "millions",
    "billion", "global", "worldwide", "unprecedented", "largest ever",
    # Wonder / mystery
    "ancient", "universe", "never before", "impossible", "mystery",
    "secret", "hidden", "rare", "extraordinary", "stunning", "surprising",
    # Change / urgency
    "end of", "beginning of", "transform", "reshape", "revolution",
    "turning point", "could change", "will change", "future of",
    # Big themes
    "artificial intelligence", "climate", "extinction", "pandemic",
    "democracy", "inequality", "consciousness", "gene editing",
    # Emotion / resonance
    "fear", "hope", "anger", "grief", "joy", "wonder", "love", "loss",
]


def load_config() -> dict:
    config_path = PROJECT_ROOT / "config.yaml"
    with open(config_path) as f:
        return yaml.safe_load(f)


def fetch_folder_articles(token: str, folder_name: str, days: int = 1) -> list[dict]:
    """Fetch articles from a single Inoreader folder via the stream API."""
    stream_id = f"user/-/label/{folder_name}"
    encoded = quote(stream_id, safe="")
    url = f"{BASE_URL}/stream/contents/{encoded}"
    cutoff = int((datetime.now(timezone.utc) - timedelta(days=days)).timestamp())
    headers = {"Authorization": f"Bearer {token}"}
    params = {"n": 100, "ot": cutoff}

    resp = requests.get(url, headers=headers, params=params)
    if resp.status_code == 429:
        print("  Rate limited — waiting 60s...")
        time.sleep(60)
        resp = requests.get(url, headers=headers, params=params)
    if resp.status_code != 200:
        print(f"  Warning: {folder_name} returned HTTP {resp.status_code}")
        return []

    items = resp.json().get("items", [])
    for item in items:
        item["_folder"] = folder_name
    return items


def get_article_url(article: dict) -> str:
    """Extract the best URL for an article.

    For Reddit posts, the canonical link points to the Reddit thread.
    We look inside the post's HTML content for the actual linked article.
    """
    source = article.get("origin", {}).get("title", "").lower()
    is_reddit = "reddit" in source or "top scoring" in source

    if is_reddit:
        # Reddit RSS wraps the external link in an <a> tag inside the content
        raw = article.get("summary", {}).get("content", "")
        if raw:
            from bs4 import BeautifulSoup
            soup = BeautifulSoup(raw, "lxml")
            for a in soup.find_all("a", href=True):
                href = a["href"]
                if href.startswith("http") and "reddit.com" not in href:
                    return href

    for field in ["canonical", "alternate"]:
        links = article.get(field, [])
        if links and isinstance(links, list):
            href = links[0].get("href", "")
            if href:
                return href
    return ""


def score_article(article: dict, now: datetime) -> float:
    """Score an article for poem-worthiness. Returns a float, higher = better."""
    score = 1.0

    # Recency: linear decay 0→48h, floor at 0.2 so older gems still surface
    published = article.get("published", 0)
    if published:
        age_hours = (now.timestamp() - published) / 3600
        recency = max(0.0, 1.0 - (age_hours / 48.0))
        score *= (0.2 + 0.8 * recency)

    # Source prestige
    source = article.get("origin", {}).get("title", "").lower()
    for key, weight in SOURCE_WEIGHTS.items():
        if key in source:
            score *= weight
            break

    # Narrative impact keywords (title + first 500 chars of content)
    title = article.get("title", "").lower()
    raw = article.get("summary", {}).get("content", "")
    snippet = clean_html(raw)[:500].lower()
    searchable = f"{title} {snippet}"
    hits = sum(1 for kw in IMPACT_KEYWORDS if kw in searchable)
    score *= (1.0 + hits * 0.08)

    # Title length sweet spot: specific but not clickbait (7–15 words)
    word_count = len(article.get("title", "").split())
    if 7 <= word_count <= 15:
        score *= 1.05

    return round(score, 4)


def deduplicate(articles: list[dict], max_per_source: int = MAX_PER_SOURCE) -> list[dict]:
    """Remove URL duplicates, near-identical titles, and enforce per-source cap.

    The per-source cap prevents any single outlet from dominating the poem feed
    regardless of how highly it scores (e.g. The Atlantic publishing 10 pieces
    in one day should not crowd out everything else).
    """
    seen_urls: set[str] = set()
    seen_title_words: list[set] = []
    source_counts: dict[str, int] = {}
    unique = []

    for article in articles:
        url = get_article_url(article)
        if url:
            if url in seen_urls:
                continue
            seen_urls.add(url)

        # Near-duplicate title check (>60% word overlap)
        title_words = set(
            re.sub(r"[^\w\s]", "", article.get("title", "").lower()).split()
        )
        is_dupe = False
        if len(title_words) > 4:
            for seen in seen_title_words:
                if len(seen) > 4:
                    overlap = len(title_words & seen) / max(len(title_words), len(seen))
                    if overlap > 0.6:
                        is_dupe = True
                        break
        if is_dupe:
            continue

        # Per-source cap
        source = article.get("origin", {}).get("title", "Unknown")
        if source_counts.get(source, 0) >= max_per_source:
            continue
        source_counts[source] = source_counts.get(source, 0) + 1

        seen_title_words.append(title_words)
        unique.append(article)

    return unique


def build_poem_feed(articles: list[dict], top_n: int) -> str:
    """Render the top N articles into a focused markdown file for the poem generator."""
    now = datetime.now(timezone.utc)
    date_str = now.strftime("%Y-%m-%d")
    time_str = now.strftime("%Y-%m-%d %H:%M UTC")
    selected = articles[:top_n]

    lines = [
        f"# Daily Poem Feed — {date_str}",
        f"*Curated: {time_str} | {len(selected)} stories selected for narrative and emotional potential*",
        "",
        "---",
        "",
    ]

    for i, article in enumerate(selected, 1):
        title = article.get("title", "Untitled")
        source = article.get("origin", {}).get("title", "Unknown")
        published = article.get("published", 0)
        date = format_date_short(published)
        url = get_article_url(article)
        folder = article.get("_folder", "")
        score = article.get("_score", 0)

        raw = article.get("summary", {}).get("content", "")
        summary = truncate_text(clean_html(raw), max_chars=500)

        lines.append(f"## {i}. {title}")
        lines.append(
            f"**Source:** {source} | **Section:** {folder} | **Date:** {date} | **Score:** {score:.2f}"
        )
        if url:
            lines.append(f"**URL:** {url}")
        lines.append("")
        lines.append(summary if summary else "*No preview available — see URL.*")
        lines.append("")
        lines.append("---")
        lines.append("")

    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(
        description="Curate top stories for the daily poem generator"
    )
    parser.add_argument(
        "--top", type=int, default=15, help="Number of stories to select (default: 15)"
    )
    parser.add_argument(
        "--days", type=int, default=1, help="Days back to pull articles (default: 1)"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print ranked scores without writing poem-feed.md",
    )
    args = parser.parse_args()

    config = load_config()
    poem_folders = config.get("poem_folders", [])
    if not poem_folders:
        print("Error: poem_folders not defined in config.yaml")
        sys.exit(1)

    token = get_access_token()
    if not token:
        sys.exit(1)

    print(f"Fetching from {len(poem_folders)} poem folders (last {args.days}d)...")
    all_articles = []
    for folder in poem_folders:
        articles = fetch_folder_articles(token, folder, days=args.days)
        print(f"  {folder}: {len(articles)} articles")
        all_articles.extend(articles)
        time.sleep(0.5)

    print(f"\nRaw total:  {len(all_articles)}")

    # Score
    now = datetime.now(timezone.utc)
    for a in all_articles:
        a["_score"] = score_article(a, now)

    # Sort and deduplicate
    all_articles.sort(key=lambda a: a["_score"], reverse=True)
    unique = deduplicate(all_articles)
    print(f"After dedup: {len(unique)}")
    print(f"Selecting top {args.top}\n")

    if args.dry_run:
        print("=== TOP STORIES (dry run) ===")
        for i, a in enumerate(unique[: args.top], 1):
            print(f"{i:2}. [{a['_score']:.2f}] {a.get('title', '')[:75]}")
            print(f"      {a.get('origin', {}).get('title', '')} | {a.get('_folder', '')}")
        return

    output_dir = PROJECT_ROOT / config.get("output_dir", "output")
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / "poem-feed.md"

    content = build_poem_feed(unique, top_n=args.top)
    output_path.write_text(content, encoding="utf-8")

    char_count = len(content)
    print(f"Wrote poem feed → {output_path}  ({char_count:,} chars)")
    print("Ready for: python scripts/poem.py")


if __name__ == "__main__":
    main()
