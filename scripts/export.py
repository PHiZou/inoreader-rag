"""Export Inoreader articles to markdown files for Claude Projects.

Reads config.yaml for folder configuration, fetches articles from the
Inoreader API, applies keyword filters, and writes one markdown file
per folder to the output directory.

Usage:
    python scripts/export.py                     # Export all folders, last 7 days
    python scripts/export.py --days 3            # Last 3 days
    python scripts/export.py --folder "DMV Pulse" # Single folder
    python scripts/export.py --dry-run           # Preview without writing
    python scripts/export.py --include-read      # Include already-read articles
"""

import argparse
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional
from urllib.parse import quote

import requests
import yaml

from authenticate import get_access_token
from utils import build_folder_markdown, clean_html

BASE_URL = "https://www.inoreader.com/reader/api/0"
PROJECT_ROOT = Path(__file__).parent.parent


def load_config() -> dict:
    """Load configuration from config.yaml."""
    config_path = PROJECT_ROOT / "config.yaml"
    if not config_path.exists():
        print(f"Error: {config_path} not found. Copy config.yaml.example and edit it.")
        sys.exit(1)
    with open(config_path) as f:
        return yaml.safe_load(f)


def fetch_stream_contents(
    token: str,
    stream_id: str,
    n: int = 100,
    older_than: Optional[int] = None,
    exclude_read: bool = True,
    continuation: Optional[str] = None,
) -> dict:
    """Fetch articles from an Inoreader stream.
    
    Args:
        token: OAuth access token
        stream_id: The stream to fetch (folder label, feed URL, or system tag)
        n: Number of articles to fetch (max 100 per request)
        older_than: Unix timestamp — only fetch articles newer than this
        exclude_read: Whether to exclude already-read articles
        continuation: Continuation token for pagination
    
    Returns:
        API response dict with 'items' list and optional 'continuation'
    """
    # URL-encode the stream ID (it goes in the URL path)
    encoded_stream_id = quote(stream_id, safe="")
    url = f"{BASE_URL}/stream/contents/{encoded_stream_id}"
    
    params = {"n": min(n, 100)}
    
    if older_than:
        params["ot"] = older_than
    
    if exclude_read:
        params["xt"] = "user/-/state/com.google/read"
    
    if continuation:
        params["c"] = continuation
    
    headers = {"Authorization": f"Bearer {token}"}
    
    resp = requests.get(url, headers=headers, params=params)
    
    if resp.status_code == 429:
        print("  Rate limited. Waiting 60 seconds...")
        time.sleep(60)
        return fetch_stream_contents(token, stream_id, n, older_than, exclude_read, continuation)
    
    resp.raise_for_status()
    return resp.json()


def fetch_all_articles(
    token: str,
    stream_id: str,
    max_articles: int = 100,
    days: int = 7,
    include_read: bool = False,
) -> list[dict]:
    """Fetch all articles from a stream, handling pagination.
    
    Args:
        token: OAuth access token
        stream_id: The stream to fetch
        max_articles: Maximum total articles to retrieve
        days: How many days back to look
        include_read: Whether to include already-read articles
    
    Returns:
        List of article dicts
    """
    cutoff = int((datetime.now(timezone.utc) - timedelta(days=days)).timestamp())
    all_articles = []
    continuation = None
    
    while len(all_articles) < max_articles:
        remaining = max_articles - len(all_articles)
        batch_size = min(remaining, 100)
        
        data = fetch_stream_contents(
            token=token,
            stream_id=stream_id,
            n=batch_size,
            older_than=cutoff,
            exclude_read=not include_read,
            continuation=continuation,
        )
        
        items = data.get("items", [])
        if not items:
            break
        
        all_articles.extend(items)
        
        continuation = data.get("continuation")
        if not continuation:
            break
        
        # Be nice to the API
        time.sleep(0.5)
    
    # Sort by published date (newest first)
    all_articles.sort(key=lambda a: a.get("published", 0), reverse=True)
    
    return all_articles


def export_folder(
    token: str,
    folder_config: dict,
    output_dir: Path,
    days: int,
    include_read: bool,
    dry_run: bool = False,
) -> int:
    """Export a single folder to a markdown file.
    
    Returns the number of articles exported.
    """
    name = folder_config["name"]
    output_file = folder_config.get("output_file", f"{name.lower().replace(' ', '-')}.md")
    description = folder_config.get("description", "")
    keywords_include = folder_config.get("keywords_include")
    keywords_exclude = folder_config.get("keywords_exclude")
    sources_exclude = folder_config.get("sources_exclude")
    
    stream_id = f"user/-/label/{name}"
    
    print(f"\n📁 Fetching: {name}")
    print(f"   Stream: {stream_id}")
    print(f"   Days back: {days}")
    
    articles = fetch_all_articles(
        token=token,
        stream_id=stream_id,
        max_articles=folder_config.get("max_articles", 100),
        days=days,
        include_read=include_read,
    )
    
    print(f"   Raw articles: {len(articles)}")
    
    # Build the markdown (filtering happens inside)
    markdown = build_folder_markdown(
        folder_name=name,
        description=description,
        articles=articles,
        keywords_include=keywords_include,
        keywords_exclude=keywords_exclude,
        sources_exclude=sources_exclude,
    )
    
    # Count filtered articles (parse from the markdown header)
    # The header contains "Articles: N"
    import re
    match = re.search(r"Articles: (\d+)", markdown)
    filtered_count = int(match.group(1)) if match else len(articles)
    
    if keywords_include:
        print(f"   After keyword filter: {filtered_count}")
    
    if dry_run:
        print(f"   [DRY RUN] Would write {len(markdown):,} chars to {output_file}")
    else:
        output_path = output_dir / output_file
        output_path.write_text(markdown, encoding="utf-8")
        print(f"   Wrote {len(markdown):,} chars to {output_path}")
    
    return filtered_count


def export_system_stream(
    token: str,
    stream_config: dict,
    output_dir: Path,
    days: int,
    dry_run: bool = False,
) -> int:
    """Export a system stream (starred, liked, etc.) to a markdown file."""
    stream_id = stream_config["stream_id"]
    output_file = stream_config.get("output_file", "system-stream.md")
    description = stream_config.get("description", "")
    
    print(f"\n⭐ Fetching: {description or stream_id}")
    
    articles = fetch_all_articles(
        token=token,
        stream_id=stream_id,
        max_articles=100,
        days=days,
        include_read=True,  # System streams should include read articles
    )
    
    print(f"   Articles: {len(articles)}")
    
    markdown = build_folder_markdown(
        folder_name=description or stream_id,
        description=description,
        articles=articles,
    )
    
    if dry_run:
        print(f"   [DRY RUN] Would write {len(markdown):,} chars to {output_file}")
    else:
        output_path = output_dir / output_file
        output_path.write_text(markdown, encoding="utf-8")
        print(f"   Wrote {len(markdown):,} chars to {output_path}")
    
    return len(articles)


def main():
    parser = argparse.ArgumentParser(description="Export Inoreader articles to markdown")
    parser.add_argument("--days", type=int, default=None, help="Days back to export (overrides config)")
    parser.add_argument("--folder", type=str, help="Export only this folder")
    parser.add_argument("--dry-run", action="store_true", help="Preview without writing files")
    parser.add_argument("--include-read", action="store_true", help="Include already-read articles")
    args = parser.parse_args()
    
    config = load_config()
    days = args.days or config.get("default_days", 7)
    output_dir = PROJECT_ROOT / config.get("output_dir", "output")
    
    # Create output directory
    if not args.dry_run:
        output_dir.mkdir(parents=True, exist_ok=True)
    
    # Authenticate
    token = get_access_token()
    if not token:
        sys.exit(1)
    
    total_articles = 0
    total_files = 0
    
    print(f"{'=' * 60}")
    print(f"Inoreader Export — {days} day(s) back")
    print(f"Output: {output_dir}")
    if args.dry_run:
        print("MODE: DRY RUN")
    print(f"{'=' * 60}")
    
    # Export folders
    for folder_config in config.get("folders", []):
        if args.folder and folder_config["name"] != args.folder:
            continue
        
        try:
            count = export_folder(
                token=token,
                folder_config=folder_config,
                output_dir=output_dir,
                days=days,
                include_read=args.include_read,
                dry_run=args.dry_run,
            )
            total_articles += count
            total_files += 1
        except Exception as e:
            print(f"   ERROR: {e}")
        
        # Rate limiting: be nice
        time.sleep(1)
    
    # Export system streams
    for stream_config in config.get("system_streams", []):
        if args.folder:
            continue  # Skip system streams when filtering by folder
        
        try:
            count = export_system_stream(
                token=token,
                stream_config=stream_config,
                output_dir=output_dir,
                days=days,
                dry_run=args.dry_run,
            )
            total_articles += count
            total_files += 1
        except Exception as e:
            print(f"   ERROR: {e}")
    
    # Summary
    print(f"\n{'=' * 60}")
    print(f"DONE — {total_articles} articles across {total_files} files")
    
    if not args.dry_run and total_files > 0:
        # Show token estimate
        total_chars = sum(
            f.stat().st_size for f in output_dir.iterdir() if f.suffix == ".md"
        )
        est_tokens = total_chars // 4  # rough estimate
        print(f"Total size: ~{total_chars:,} chars (~{est_tokens:,} tokens)")
        print(f"Claude Projects limit: ~200k tokens")
        pct = (est_tokens / 200_000) * 100
        print(f"Context usage: ~{pct:.1f}%")
    
    if not args.dry_run:
        print(f"\nNext step: Upload files from {output_dir}/ to a Claude Project")


if __name__ == "__main__":
    main()
