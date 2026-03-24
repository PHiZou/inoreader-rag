"""Daily news poem generator — powered by Claude.

Reads the curated poem-feed.md (produced by scripts/curate.py) and generates
platform-specific posts for LinkedIn, X/Twitter, Instagram, and TikTok.

Usage:
    python scripts/poem.py                         # Full pipeline: curate + generate
    python scripts/poem.py --skip-curate           # Use existing poem-feed.md
    python scripts/poem.py --dry-run               # Show prompt without calling API
    python scripts/poem.py --model claude-opus-4-6 # Use Opus for higher quality
"""

import argparse
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).parent.parent
load_dotenv(PROJECT_ROOT / ".env")

DEFAULT_MODEL = "claude-sonnet-4-6"

SYSTEM_PROMPT = """\
You are a poet and cultural storyteller who writes the daily news poem for a \
thoughtful, curious audience on social media. Your gift is finding the human \
truth inside news headlines — the wonder, the stakes, the irony — and \
translating it into language that makes people stop scrolling.

Your voice: precise, resonant, globally aware, quietly urgent. You don't \
moralize. You illuminate. You write for someone who wants to feel more alive \
and more awake to the world.

What makes content go viral is not shock — it's recognition. The reader thinks: \
"I didn't know this existed, but now that I do, I feel something." That feeling \
is your target."""

POEM_PROMPT = """\
Below are today's top curated news stories, scored and ranked by narrative and \
emotional potential:

{feed_content}

---

Your task has two steps.

**STEP 1 — Story selection (show your work)**
Identify the 2–3 stories with the strongest combination of:
- Emotional stakes (fear, wonder, grief, hope, irony, beauty)
- Cultural resonance (people are already sensing this in the world)
- Unexpected angle (the part that makes you say "wait — really?")
- Sensory / visual potential (can it be seen, heard, felt?)

Write 3–4 sentences explaining which stories you're drawing from and why. \
This thinking shapes everything that follows.

---

**STEP 2 — Four platform posts**

Generate all four, back to back, using these exact headers.

---

### LINKEDIN

*150–250 words. Free verse or lyrical prose. Professional but genuinely felt.*

Rules:
- Open with a single concrete image or moment from today's news (not a statistic)
- One idea per line — no dense paragraphs
- Build toward a larger truth about technology, power, humanity, or the world
- Close with one resonant question or observation that invites reflection
- Never use the phrases "In today's world", "Let that sink in", or "Food for thought"

---

### X

*Under 240 characters. No hashtags.*

Rules:
- The first 8 words must make someone stop
- One striking image, fact, or tension — nothing more
- Should feel like something worth screenshotting and sending to a friend
- If it reads like a press release, rewrite it

---

### INSTAGRAM

*80–130 words + hashtags on a separate final line.*

Rules:
- Write as if describing what today's story looks like as a photograph
- Sensory, lyrical, present-tense language
- The last line should invite the reader to sit with something
- 7–9 relevant hashtags, mix of broad and specific

---

### TIKTOK

*120–180 words. Written to be spoken aloud at a medium-fast conversational pace.*

Rules:
- First 6 words are the hook — "Nobody's talking about…" / "Something happened today…" \
/ "Here's what they're not showing you…"
- Short sentences. Each one lands before the next begins.
- 3–4 fast facts or images with emotional color
- Final line is the payoff — unexpected, quiet, or defiant
- Must feel like you're telling a friend something they genuinely need to hear

---

Write all four now. Do not add commentary after you finish."""


def load_feed(feed_path: Path) -> str:
    if not feed_path.exists():
        print(f"No poem feed found at {feed_path}")
        print("Run: python scripts/curate.py")
        sys.exit(1)
    content = feed_path.read_text(encoding="utf-8")
    # Trim to ~12k chars to stay well within context — the feed has full summaries
    if len(content) > 12000:
        content = content[:12000] + "\n\n[Feed truncated for context length]\n"
    return content


def run_curate(top: int = 15) -> None:
    """Run curate.py as a subprocess to refresh the poem feed."""
    script = PROJECT_ROOT / "scripts" / "curate.py"
    python = PROJECT_ROOT / ".venv" / "bin" / "python3"
    result = subprocess.run(
        [str(python), str(script), "--top", str(top)],
        cwd=str(PROJECT_ROOT),
    )
    if result.returncode != 0:
        print("curate.py failed — aborting.")
        sys.exit(1)


def generate_poems(feed_content: str, model: str, dry_run: bool = False) -> str:
    prompt = POEM_PROMPT.format(feed_content=feed_content)

    if dry_run:
        print("=" * 60)
        print("SYSTEM PROMPT:")
        print(SYSTEM_PROMPT)
        print("\nUSER PROMPT (first 800 chars):")
        print(prompt[:800] + "...")
        print("=" * 60)
        return ""

    api_key = os.getenv("ANTHROPIC_API_KEY", "").strip()
    if not api_key:
        print(
            "\nError: ANTHROPIC_API_KEY is not set.\n"
            "Add it to your .env file:\n"
            "  ANTHROPIC_API_KEY=sk-ant-...\n"
            "Get one at: https://console.anthropic.com/"
        )
        sys.exit(1)

    import anthropic

    client = anthropic.Anthropic(api_key=api_key)
    print(f"Generating poems with {model}...")

    message = client.messages.create(
        model=model,
        max_tokens=2048,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": prompt}],
    )
    return message.content[0].text


def save_output(poems: str, output_dir: Path) -> Path:
    date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    output_path = output_dir / f"poem-{date_str}.md"
    header = (
        f"# Daily News Poems — {date_str}\n"
        f"*Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}*\n\n"
    )
    output_path.write_text(header + poems + "\n", encoding="utf-8")
    return output_path


def main():
    parser = argparse.ArgumentParser(description="Generate daily news poems from curated feed")
    parser.add_argument(
        "--skip-curate",
        action="store_true",
        help="Skip running curate.py — use existing poem-feed.md",
    )
    parser.add_argument(
        "--top",
        type=int,
        default=15,
        help="Number of stories to curate (default: 15)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the prompt without calling the Claude API",
    )
    parser.add_argument(
        "--model",
        type=str,
        default=DEFAULT_MODEL,
        help=f"Claude model to use (default: {DEFAULT_MODEL})",
    )
    args = parser.parse_args()

    output_dir = PROJECT_ROOT / "output"
    output_dir.mkdir(parents=True, exist_ok=True)
    feed_path = output_dir / "poem-feed.md"

    # Step 1: curate
    if not args.skip_curate:
        print("Step 1/2: Curating today's stories...")
        run_curate(top=args.top)
        print()

    # Step 2: generate
    print("Step 2/2: Generating poems...")
    feed_content = load_feed(feed_path)
    poems = generate_poems(feed_content, model=args.model, dry_run=args.dry_run)

    if not args.dry_run and poems:
        output_path = save_output(poems, output_dir)
        print(f"\nPoems saved → {output_path}\n")
        print("=" * 60)
        print(poems)
        print("=" * 60)


if __name__ == "__main__":
    main()
