# Inoreader RAG Export Pipeline

Export your Inoreader feeds to markdown files for use in Claude Projects (Week 1) and later as the ingestion layer for a full RAG pipeline (Weeks 2+).

## Quick Start

### 1. Get Your Inoreader API Credentials

1. Go to [inoreader.com/developers/register-app](https://www.inoreader.com/developers/register-app)
2. Register a new app:
   - **Name:** `news-rag-pipeline` (or whatever you like)
   - **Redirect URI:** `http://localhost:8080/oauth/redirect`
   - **Scope:** Read and Write
3. Note your **App ID** and **App Key**

> **Note:** Inoreader requires a Pro plan to access the API for personal/private apps.
> If you're on the free tier, see the "Free Tier Workaround" section below.

### 2. Set Up the Project

```bash
cd inoreader-rag
cp .env.example .env
# Edit .env with your credentials

python -m venv venv
source venv/bin/activate  # or `venv\Scripts\activate` on Windows
pip install -r requirements.txt
```

### 3. Authenticate (First Time Only)

```bash
python scripts/authenticate.py
```

This opens a browser window for OAuth. After you authorize, the token is saved to `.tokens.json`.

### 4. Discover Your Feeds & Folders

```bash
python scripts/list_feeds.py
```

This prints all your folders and feeds with their stream IDs. Copy the folder names you want into `config.yaml`.

### 5. Export Articles

```bash
# Export last 7 days from all configured folders
python scripts/export.py

# Export last 3 days only
python scripts/export.py --days 3

# Export a specific folder
python scripts/export.py --folder "GovCon and Defense"

# Dry run (show what would be exported, don't write files)
python scripts/export.py --dry-run
```

### 6. Upload to Claude Projects

Exported files land in `output/`. Each folder gets its own markdown file with all articles concatenated. Upload these to a Claude Project called "Personal News Intel" and start chatting.

---

## Free Tier Workaround

If you don't have Inoreader Pro, you can still export via OPML + RSS:

1. Export your subscriptions as OPML: Inoreader → Settings → Import/Export → Export OPML
2. Use the included `scripts/rss_fallback.py` which parses the OPML and fetches each feed directly via RSS (no API key needed)
3. This is slower and misses read/starred status, but gets you the articles

```bash
python scripts/rss_fallback.py --opml subscriptions.opml --days 7
```

---

## Project Structure

```
inoreader-rag/
├── .env.example          # Template for API credentials
├── .env                  # Your actual credentials (gitignored)
├── .tokens.json          # OAuth tokens (gitignored)
├── config.yaml           # Which folders to export, filtering rules
├── requirements.txt      # Python dependencies
├── output/               # Exported markdown files (gitignored)
│   ├── govcon-and-defense.md
│   ├── data-engineering-cloud.md
│   ├── dmv-pulse.md
│   └── job-intel.md
└── scripts/
    ├── authenticate.py   # OAuth flow
    ├── list_feeds.py     # Discover feeds and folder stream IDs
    ├── export.py         # Main export script
    ├── rss_fallback.py   # Free tier alternative (no API needed)
    └── utils.py          # HTML cleaning, text processing
```

## What's Next (Week 2+)

Once you've validated the concept in Claude Projects, the next phase adds:
- SQLite storage for article history
- ChromaDB vector embeddings
- Streamlit chat interface with Claude API
- Obsidian vault ingestion
- Automated daily digests

See the architecture doc for the full roadmap.
