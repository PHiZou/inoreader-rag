"""Utility functions for the Inoreader RAG export pipeline."""

import re
from datetime import datetime, timezone
from typing import List, Optional

from bs4 import BeautifulSoup


def clean_html(html_content: str) -> str:
    """Strip HTML tags and clean up article content for markdown output.

    Preserves paragraph structure and basic formatting while removing
    all HTML markup, scripts, styles, and excessive whitespace.
    """
    if not html_content:
        return ""

    # Strip CDATA wrappers (pre-parse, catches literal occurrences)
    html_content = re.sub(r"<!\[CDATA\[|\]\]>", "", html_content)

    soup = BeautifulSoup(html_content, "lxml")

    # Remove scripts, styles, and other non-content elements
    for tag in soup.find_all(["script", "style", "nav", "footer", "aside"]):
        tag.decompose()

    # Convert common block elements to newlines
    for tag in soup.find_all(["p", "br", "div", "h1", "h2", "h3", "h4", "li"]):
        tag.insert_before("\n")
        tag.insert_after("\n")

    # Get text
    text = soup.get_text()

    # Strip CDATA wrappers again post-parse (catches HTML-entity-encoded variants
    # that BeautifulSoup decoded back to angle brackets)
    text = re.sub(r"<!\[CDATA\[|\]\]>", "", text)

    # Clean up whitespace
    # Collapse multiple spaces to single space
    text = re.sub(r"[ \t]+", " ", text)
    # Collapse 3+ newlines to 2
    text = re.sub(r"\n{3,}", "\n\n", text)
    # Strip leading/trailing whitespace per line
    text = "\n".join(line.strip() for line in text.splitlines())
    # Strip leading/trailing whitespace overall
    text = text.strip()
    
    return text


def truncate_text(text: str, max_chars: int = 3000) -> str:
    """Truncate text to a maximum character count, breaking at sentence boundaries.
    
    For Claude Projects, we want enough content to be useful but not so much
    that we blow the 200k token context window on a single article.
    """
    if len(text) <= max_chars:
        return text
    
    # Find the last sentence boundary before max_chars
    truncated = text[:max_chars]
    last_period = truncated.rfind(".")
    last_question = truncated.rfind("?")
    last_exclaim = truncated.rfind("!")
    
    best_break = max(last_period, last_question, last_exclaim)
    
    if best_break > max_chars * 0.5:  # Only use if we keep at least half
        return truncated[: best_break + 1] + "\n\n[Truncated]"
    else:
        return truncated + "...\n\n[Truncated]"


def format_timestamp(unix_ts: int) -> str:
    """Convert Unix timestamp to readable date string."""
    try:
        dt = datetime.fromtimestamp(unix_ts, tz=timezone.utc)
        return dt.strftime("%Y-%m-%d %H:%M UTC")
    except (ValueError, TypeError, OSError):
        return "Unknown date"


def format_date_short(unix_ts: int) -> str:
    """Convert Unix timestamp to short date string (YYYY-MM-DD)."""
    try:
        dt = datetime.fromtimestamp(unix_ts, tz=timezone.utc)
        return dt.strftime("%Y-%m-%d")
    except (ValueError, TypeError, OSError):
        return "Unknown"


def matches_keywords(text: str, keywords: list[str]) -> bool:
    """Check if text contains any of the given keywords (case-insensitive)."""
    if not keywords:
        return True  # No filter = include everything
    text_lower = text.lower()
    return any(kw.lower() in text_lower for kw in keywords)


def article_to_markdown(article: dict, include_content: bool = True) -> str:
    """Convert a single Inoreader article dict to a markdown section.
    
    Args:
        article: Article dict from the Inoreader API response
        include_content: Whether to include the full article body or just metadata
    
    Returns:
        Formatted markdown string for this article
    """
    title = article.get("title", "Untitled")
    source = article.get("origin", {}).get("title", "Unknown Source")
    author = article.get("author", "")
    published = article.get("published", 0)
    date_str = format_date_short(published)
    
    # Get the article URL
    url = ""
    canonical = article.get("canonical", [])
    if canonical and isinstance(canonical, list):
        url = canonical[0].get("href", "")
    if not url:
        alternate = article.get("alternate", [])
        if alternate and isinstance(alternate, list):
            url = alternate[0].get("href", "")
    
    # Build markdown
    lines = [
        f"### {title}",
        f"**Source:** {source} | **Date:** {date_str}",
    ]
    
    if author:
        lines.append(f"**Author:** {author}")
    if url:
        lines.append(f"**URL:** {url}")
    
    lines.append("")  # Blank line before content
    
    if include_content:
        raw_content = article.get("summary", {}).get("content", "")
        content = clean_html(raw_content)
        content = truncate_text(content)
        if content:
            lines.append(content)
        else:
            lines.append("*No content available*")
    
    lines.append("")
    lines.append("---")
    lines.append("")
    
    return "\n".join(lines)


def get_article_url(article: dict) -> str:
    """Extract the canonical URL from an article dict."""
    canonical = article.get("canonical", [])
    if canonical and isinstance(canonical, list):
        url = canonical[0].get("href", "")
        if url:
            return url
    alternate = article.get("alternate", [])
    if alternate and isinstance(alternate, list):
        return alternate[0].get("href", "")
    return ""


def build_folder_markdown(folder_name: str, description: str, articles: list[dict],
                          keywords_include: Optional[List[str]] = None,
                          keywords_exclude: Optional[List[str]] = None,
                          sources_exclude: Optional[List[str]] = None) -> str:
    """Build a complete markdown file for a folder of articles.

    Args:
        folder_name: Display name for the folder
        description: Brief description of what this folder covers
        articles: List of article dicts from the Inoreader API
        keywords_include: Only include articles matching these keywords
        keywords_exclude: Exclude articles matching these keywords
        sources_exclude: Exclude articles from these source names (case-insensitive)

    Returns:
        Complete markdown string ready to save to a file
    """
    header_lines = [
        f"# {folder_name}",
        f"*{description}*",
        f"*Exported: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}*",
        f"*Articles: {{count}}*",  # Placeholder, filled after filtering
        "",
        "---",
        "",
    ]

    article_sections = []
    seen_urls: set[str] = set()

    for article in articles:
        # Deduplicate by URL
        url = get_article_url(article)
        if url:
            if url in seen_urls:
                continue
            seen_urls.add(url)

        # Source exclusion filter
        source = article.get("origin", {}).get("title", "")
        if sources_exclude and any(ex.lower() in source.lower() for ex in sources_exclude):
            continue

        title = article.get("title", "")
        content = article.get("summary", {}).get("content", "")
        searchable = f"{title} {clean_html(content)}"

        # Keyword filters
        if keywords_include and not matches_keywords(searchable, keywords_include):
            continue
        if keywords_exclude and matches_keywords(searchable, keywords_exclude):
            continue

        article_sections.append(article_to_markdown(article))

    # Fill in the article count
    header = "\n".join(header_lines).replace("{count}", str(len(article_sections)))

    if not article_sections:
        return header + "*No articles matched the configured filters.*\n"

    return header + "\n".join(article_sections)
