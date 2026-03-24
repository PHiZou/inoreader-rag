"""RSS fallback exporter — no Inoreader API key required.

Parses an OPML export from Inoreader and fetches each feed directly
via RSS/Atom. Slower and misses read/starred status, but works on
the free tier.

Usage:
    # First, export OPML from Inoreader:
    #   Settings → Import/Export → Export subscriptions (OPML)
    
    python scripts/rss_fallback.py --opml subscriptions.opml
    python scripts/rss_fallback.py --opml subscriptions.opml --days 3
    python scripts/rss_fallback.py --opml subscriptions.opml --folder "Data Engineering"
"""

import argparse
import re
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

import feedparser

from utils import clean_html, truncate_text, format_date_short

PROJECT_ROOT = Path(__file__).parent.parent


def parse_opml(opml_path: str) -> dict[str, list[dict]]:
    """Parse an OPML file into a dict of folder_name -> list of feeds.
    
    Each feed is a dict with 'title', 'xml_url', and 'html_url'.
    """
    tree = ET.parse(opml_path)
    root = tree.getroot()
    body = root.find("body")
    
    folders: dict[str, list[dict]] = {}
    
    for outline in body.findall("outline"):
        # Top-level outlines with children are folders
        children = outline.findall("outline")
        if children:
            folder_name = outline.get("title") or outline.get("text") or "Uncategorized"
            feeds = []
            for child in children:
                xml_url = child.get("xmlUrl")
                if xml_url:
                    feeds.append({
                        "title": child.get("title") or child.get("text") or "Unknown",
                        "xml_url": xml_url,
                        "html_url": child.get("htmlUrl", ""),
                    })
            if feeds:
                folders[folder_name] = feeds
        else:
            # Top-level feed without a folder
            xml_url = outline.get("xmlUrl")
            if xml_url:
                if "Uncategorized" not in folders:
                    folders["Uncategorized"] = []
                folders["Uncategorized"].append({
                    "title": outline.get("title") or outline.get("text") or "Unknown",
                    "xml_url": xml_url,
                    "html_url": outline.get("htmlUrl", ""),
                })
    
    return folders


def fetch_feed_articles(feed_url: str, days: int = 7) -> list[dict]:
    """Fetch articles from an RSS/Atom feed within the date range.
    
    Returns a list of dicts with keys matching the Inoreader API format
    so we can reuse the same markdown building functions.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    
    try:
        parsed = feedparser.parse(feed_url)
    except Exception as e:
        print(f"     Error parsing {feed_url}: {e}")
        return []
    
    articles = []
    for entry in parsed.entries:
        # Parse the published date
        published_parsed = entry.get("published_parsed") or entry.get("updated_parsed")
        if published_parsed:
            try:
                pub_dt = datetime(*published_parsed[:6], tzinfo=timezone.utc)
            except (ValueError, TypeError):
                pub_dt = datetime.now(timezone.utc)
        else:
            pub_dt = datetime.now(timezone.utc)
        
        # Skip articles older than cutoff
        if pub_dt < cutoff:
            continue
        
        # Get content (try content first, then summary)
        content = ""
        if hasattr(entry, "content") and entry.content:
            content = entry.content[0].get("value", "")
        elif hasattr(entry, "summary"):
            content = entry.summary or ""
        
        # Build article dict in Inoreader-compatible format
        articles.append({
            "title": entry.get("title", "Untitled"),
            "published": int(pub_dt.timestamp()),
            "author": entry.get("author", ""),
            "canonical": [{"href": entry.get("link", "")}],
            "summary": {"content": content},
            "origin": {
                "title": parsed.feed.get("title", "Unknown"),
                "htmlUrl": parsed.feed.get("link", ""),
            },
        })
    
    return articles


def main():
    parser = argparse.ArgumentParser(description="Export RSS feeds via OPML (no API key needed)")
    parser.add_argument("--opml", required=True, help="Path to OPML export file")
    parser.add_argument("--days", type=int, default=7, help="Days back to fetch (default: 7)")
    parser.add_argument("--folder", type=str, help="Export only this folder")
    parser.add_argument("--output-dir", type=str, default="output", help="Output directory")
    args = parser.parse_args()
    
    if not Path(args.opml).exists():
        print(f"Error: OPML file not found: {args.opml}")
        print("Export from Inoreader: Settings → Import/Export → Export subscriptions")
        sys.exit(1)
    
    output_dir = PROJECT_ROOT / args.output_dir
    output_dir.mkdir(parents=True, exist_ok=True)
    
    print(f"Parsing OPML: {args.opml}")
    folders = parse_opml(args.opml)
    print(f"Found {len(folders)} folders with {sum(len(f) for f in folders.values())} feeds\n")
    
    total_articles = 0
    
    for folder_name, feeds in sorted(folders.items()):
        if args.folder and folder_name != args.folder:
            continue
        
        print(f"📁 {folder_name} ({len(feeds)} feeds)")
        
        all_articles = []
        for feed in feeds:
            print(f"   Fetching: {feed['title']}...", end=" ", flush=True)
            articles = fetch_feed_articles(feed["xml_url"], days=args.days)
            print(f"{len(articles)} articles")
            all_articles.extend(articles)
            time.sleep(0.3)  # Be polite
        
        # Sort newest first
        all_articles.sort(key=lambda a: a.get("published", 0), reverse=True)
        
        # Build markdown using the shared utility
        from utils import build_folder_markdown
        
        safe_name = re.sub(r"[^\w\s-]", "", folder_name).strip().lower().replace(" ", "-")
        output_file = output_dir / f"{safe_name}.md"
        
        markdown = build_folder_markdown(
            folder_name=folder_name,
            description=f"RSS export — {len(all_articles)} articles from last {args.days} days",
            articles=all_articles,
        )
        
        output_file.write_text(markdown, encoding="utf-8")
        print(f"   → Wrote {len(all_articles)} articles to {output_file}\n")
        total_articles += len(all_articles)
    
    print(f"{'=' * 50}")
    print(f"Done! {total_articles} total articles exported to {output_dir}/")
    print(f"Next step: Upload these files to a Claude Project")


if __name__ == "__main__":
    main()
