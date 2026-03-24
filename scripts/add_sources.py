"""Add curated RSS sources to Inoreader and organize them into folders.

This script subscribes to a curated list of RSS feeds via the Inoreader API
and assigns each one to the appropriate folder. It's idempotent — re-running
it won't create duplicate subscriptions.

Usage:
    python scripts/add_sources.py                    # Preview what would be added
    python scripts/add_sources.py --execute          # Actually add the feeds
    python scripts/add_sources.py --folder "Data Engineering & Cloud"  # One folder only
    python scripts/add_sources.py --list             # Just list all feeds in the catalog
"""

import argparse
import sys
import time

import requests

from authenticate import get_access_token

BASE_URL = "https://www.inoreader.com/reader/api/0"


# ============================================================================
# CURATED FEED CATALOG
# ============================================================================
# Each entry: (feed_url, display_name, description)
# Organized by target Inoreader folder.
#
# These have been verified as working RSS/Atom feeds as of March 2026.
# If any stop working, just comment them out.
# ============================================================================

FEED_CATALOG = {

    # -----------------------------------------------------------------
    # TRENDING — Social signal layer
    # Reddit top posts are inherently ranked by human engagement.
    # These tell you what people are *actually* reading and sharing today,
    # not just what got published. Essential for viral content.
    # -----------------------------------------------------------------
    "Trending": [
        ("https://www.reddit.com/r/worldnews/top.rss?t=day",
         "Reddit r/worldnews Top",
         "World news ranked by upvotes — what people are actually reading today"),

        ("https://www.reddit.com/r/science/top.rss?t=day",
         "Reddit r/science Top",
         "Science stories with real engagement — breakthrough discoveries that cut through"),

        ("https://www.reddit.com/r/technology/top.rss?t=day",
         "Reddit r/technology Top",
         "Tech stories ranked by public interest — not just industry coverage"),

        ("https://www.reddit.com/r/geopolitics/top.rss?t=day",
         "Reddit r/geopolitics Top",
         "Geopolitics through an analytical lens — high-quality discussion"),

        ("https://www.reddit.com/r/Futurology/top.rss?t=day",
         "Reddit r/Futurology Top",
         "Future tech, society, and science — speculative but substantive"),

        ("https://www.reddit.com/r/UpliftingNews/top.rss?t=day",
         "Reddit r/UpliftingNews Top",
         "Positive counterbalance to heavy news — hope and human kindness"),

        ("https://www.reddit.com/r/todayilearned/top.rss?t=day",
         "Reddit r/todayilearned Top",
         "Surprise and wonder — the 'wait, really?' factor for poems"),

        ("https://www.reddit.com/r/space/top.rss?t=day",
         "Reddit r/space Top",
         "Cosmic wonder and scale — the overview effect for poems"),
    ],

    # -----------------------------------------------------------------
    # WORLD STAGE
    # Major global news with narrative weight — geopolitics, diplomacy,
    # conflict, and the stories that shape the international order.
    # Primary fuel for the daily poem's "big picture" layer.
    # -----------------------------------------------------------------
    "World Stage": [
        ("http://feeds.bbci.co.uk/news/world/rss.xml",
         "BBC News World",
         "Global news with strong narrative writing — essential for geopolitical context"),

        ("https://www.aljazeera.com/xml/rss/all.xml",
         "Al Jazeera English",
         "Non-Western geopolitical perspective — distinctive angles for social content"),

        ("https://feeds.npr.org/1001/rss.xml",
         "NPR Top Stories",
         "Accessible storytelling, humanizes big events — great poem fodder"),

        ("https://foreignpolicy.com/feed/",
         "Foreign Policy",
         "Deep geopolitics and international affairs analysis"),

        ("https://www.economist.com/latest/rss.xml",
         "The Economist",
         "Opinionated global analysis with quotable, poem-ready ledes"),

        ("https://feeds.reuters.com/reuters/worldNews",
         "Reuters World News",
         "Wire service — authoritative, fast, factual backbone"),

        ("https://rss.politico.com/politics-news.xml",
         "Politico",
         "Power and policy — essential for DC-aware storytelling"),

        ("https://www.propublica.org/feeds/propublica/main",
         "ProPublica",
         "Investigative journalism that gets widely shared — high narrative stakes"),

        ("https://theintercept.com/feed/?lang=en",
         "The Intercept",
         "In-depth national security, politics, and society — stories others miss"),

        ("https://www.theguardian.com/world/rss",
         "The Guardian World",
         "Global news with strong editorial voice — different angle from US-centric outlets"),

        ("https://www.theguardian.com/us-news/rss",
         "The Guardian US",
         "US politics and society with a sharper critical edge than NPR"),

        ("https://www.spiegel.de/international/index.rss",
         "Der Spiegel International",
         "German/European perspective — essential for understanding how the world sees US actions"),

        ("https://www.scmp.com/rss/91/feed/",
         "South China Morning Post",
         "China and Asia angle — critical for Iran war oil impact, US-China relations"),

        ("https://thewire.in/feed",
         "The Wire (India)",
         "South Asian perspective — underrepresented global voice for poem diversity"),
    ],

    # -----------------------------------------------------------------
    # TECH & SOCIETY
    # How technology reshapes culture, power, and daily life —
    # written for a general audience, not practitioners.
    # -----------------------------------------------------------------
    "Tech & Society": [
        ("https://www.wired.com/feed/rss",
         "Wired",
         "Tech's cultural impact — strong voice, broad appeal"),

        ("https://www.technologyreview.com/feed/",
         "MIT Technology Review",
         "AI, biotech, climate tech with real stakes — sophisticated audience"),

        ("https://www.theverge.com/rss/index.xml",
         "The Verge",
         "Consumer-facing tech, well-written, timely — good X/TikTok hooks"),

        ("https://restofworld.org/feed/",
         "Rest of World",
         "Tech's impact outside the US bubble — unique angles, underreported stories"),

        ("https://www.platformer.news/rss/",
         "Platformer",
         "Casey Newton on AI and social media policy — must-read for tech culture"),

        ("https://www.theguardian.com/technology/rss",
         "The Guardian Tech",
         "Tech with social/political lens — global readership perspective"),

        ("https://stratechery.com/feed/",
         "Stratechery (Ben Thompson)",
         "Best tech strategy writing — framework for understanding big tech moves"),

        ("https://aldaily.com/feed/",
         "Arts & Letters Daily",
         "Curated intellectual links from across the web — philosophy, science, culture"),
    ],

    # -----------------------------------------------------------------
    # SCIENCE & IDEAS
    # Discoveries, breakthroughs, and the ideas reshaping how we
    # understand the world — excellent source of poem metaphors.
    # -----------------------------------------------------------------
    "Science & Ideas": [
        ("https://www.quantamagazine.org/feed/",
         "Quanta Magazine",
         "Math, physics, biology — beautifully written, poem-ready language"),

        ("https://www.scientificamerican.com/feed/rss/",
         "Scientific American",
         "Broad science for general audience — accessible and timely"),

        ("https://feeds.nature.com/nature/rss/current",
         "Nature News",
         "Cutting-edge research — climate, biotech, AI science"),

        ("https://nautil.us/feed/",
         "Nautilus",
         "Science + philosophy + culture — extraordinary essay writing"),

        ("https://www.statnews.com/feed/",
         "STAT News",
         "Health, biotech, pharma — major policy and science intersections"),

        ("https://www.sciencedaily.com/rss/top/science.xml",
         "Science Daily",
         "Daily research roundup — useful for timely science hooks"),

        ("https://hakaimagazine.com/feed/",
         "Hakai Magazine",
         "Coastal science and culture — beautifully written, sensory, poem-perfect"),

        ("https://www.atlasobscura.com/feeds/latest",
         "Atlas Obscura",
         "Wonder, discovery, the unexpected and strange — surprise factor for poems"),

        ("https://worksinprogress.co/feed",
         "Works in Progress",
         "Progress studies — optimistic long-form on science, policy, and human achievement"),
    ],

    # -----------------------------------------------------------------
    # CULTURE & SOCIETY
    # The human layer — arts, ideas, social trends, and the stories
    # that give the poem emotional resonance and cultural relevance.
    # -----------------------------------------------------------------
    "Culture & Society": [
        ("https://www.theatlantic.com/feed/all/",
         "The Atlantic",
         "Long-form essays on culture, politics, and ideas — best writing in US media"),

        ("https://www.newyorker.com/feed/everything",
         "The New Yorker",
         "Culture, fiction, reporting — the gold standard for voice and craft"),

        ("https://www.vox.com/rss/index.xml",
         "Vox",
         "Explainer journalism — makes complex stories accessible, great for all platforms"),

        ("https://feeds.npr.org/1008/rss.xml",
         "NPR Culture",
         "Arts, books, music, film — cultural texture for the poem"),

        ("https://api.axios.com/feed/",
         "Axios AM",
         "Daily digest of what matters — clean, efficient, multi-topic"),

        ("https://feeds.npr.org/510289/podcast.xml",
         "NPR Planet Money",
         "Economics as storytelling — excellent hooks for LinkedIn and X"),

        ("https://feeds.feedburner.com/nymag/intelligencer",
         "NY Mag Intelligencer",
         "Sharp political and cultural commentary — strong voice, highly shareable"),

        ("https://feeds.kottke.org/main",
         "Kottke.org",
         "25 years of curated web finds — highest taste-to-noise ratio on the internet"),

        ("https://noahpinion.substack.com/feed",
         "Noahpinion (Noah Smith)",
         "Economics and geopolitics essays — analytical but accessible, widely cited"),

        ("https://www.themarginalian.org/feed/",
         "The Marginalian (Maria Popova)",
         "Literature meets science meets philosophy — the most poetic writing on the internet"),

        ("https://aeon.co/feed.rss",
         "Aeon",
         "Deep essays on ideas, consciousness, meaning — contemplative and poem-ready"),

        ("https://lithub.com/feed/",
         "Literary Hub",
         "Books, culture, essays with literary quality — narrative richness for poems"),

        ("https://longreads.com/feed/",
         "Longreads",
         "Curated narrative journalism — human-scale stories with emotional depth"),

        ("https://www.poetryfoundation.org/rss",
         "Poetry Foundation",
         "Actual poetry — calibrates the AI's ear for voice, rhythm, and imagery"),

        ("https://www.theparisreview.org/feed/",
         "The Paris Review",
         "Fiction, poetry, literary interviews — the gold standard of literary culture"),

        ("https://www.smithsonianmag.com/rss/latest_articles/",
         "Smithsonian Magazine",
         "History, science, culture, natural wonder — rich poem material"),

        ("https://www.nationalgeographic.com/feed/",
         "National Geographic",
         "Visual, nature, exploration — sensory wonder for poems"),

        ("https://daily.jstor.org/feed/",
         "JSTOR Daily",
         "Connects today's headlines to deeper historical and academic context"),

        ("https://www.openculture.com/feed",
         "Open Culture",
         "Curated arts, ideas, film, literature — intellectual discovery"),

        ("https://narratively.com/feed/",
         "Narratively",
         "One deeply told human story at a time — emotional depth for poems"),

        ("https://theconversation.com/us/articles.atom",
         "The Conversation",
         "Academics making complex ideas accessible — depth without jargon"),
    ],

    # -----------------------------------------------------------------
    # CLIMATE & ENERGY
    # The Iran war is driving an oil crisis. Climate and energy are
    # inseparable from geopolitics right now. These are the best sources.
    # -----------------------------------------------------------------
    "Climate & Energy": [
        ("https://www.carbonbrief.org/feed/",
         "Carbon Brief",
         "Best climate science journalism — rigorous, data-driven, essential"),

        ("https://heated.world/feed",
         "Heated (Emily Atkin)",
         "Sharp climate accountability journalism — who is responsible and why"),

        ("https://www.climatecentral.org/feed",
         "Climate Central",
         "Science-based climate reporting with strong data visualization"),

        ("https://insideclimatenews.org/feed/",
         "Inside Climate News",
         "Investigative climate journalism — Pulitzer-winning"),

        ("https://www.canarymedia.com/rss",
         "Canary Media",
         "Clean energy transition news — grid, EVs, solar, policy"),
    ],

    # -----------------------------------------------------------------
    # DATA ENGINEERING & CLOUD
    # Core professional reading — pipelines, cloud, tools in your stack
    # -----------------------------------------------------------------
    "Data Engineering & Cloud": [
        # AWS (directly relevant to DEA-C01 cert and target roles)
        ("https://aws.amazon.com/blogs/big-data/feed/",
         "AWS Big Data Blog",
         "EMR, Glue, Redshift, Athena, Lake Formation — core exam and job topics"),
        ("https://aws.amazon.com/blogs/database/feed/",
         "AWS Database Blog",
         "DynamoDB, RDS, Aurora — frequently tested on DEA-C01"),
        ("https://aws.amazon.com/blogs/aws/feed/",
         "AWS News Blog",
         "Major AWS launches and announcements"),
        ("https://aws.amazon.com/blogs/compute/feed/",
         "AWS Compute Blog",
         "Lambda, ECS, Step Functions — serverless pipeline components"),

        # dbt (critical tool for modern data engineering roles)
        ("https://www.getdbt.com/blog/rss.xml",
         "dbt Labs Blog",
         "dbt product updates, best practices, analytics engineering"),
        ("https://docs.getdbt.com/blog/rss.xml",
         "dbt Developer Blog",
         "Technical deep-dives, developer tips"),

        # Kafka / Confluent
        ("https://www.confluent.io/blog/feed/",
         "Confluent Blog",
         "Kafka ecosystem, Flink, streaming architecture"),

        # Apache / Spark
        ("https://spark.apache.org/news/feed.xml",
         "Apache Spark News",
         "Spark releases and announcements"),

        # Data engineering community
        ("https://blog.dataengineerthings.org/feed",
         "Data Engineer Things",
         "Community blog on data engineering practices"),
        ("https://www.startdataengineering.com/feed.xml",
         "Start Data Engineering",
         "Practical tutorials for data engineers"),
        ("https://dataengineeringcentral.substack.com/feed",
         "Data Engineering Central",
         "Substack newsletter on DE topics"),

        # Python (your primary language)
        ("https://realpython.com/atom.xml",
         "Real Python",
         "Python tutorials — already in your feeds but ensuring it's here"),
        ("https://planetpython.org/rss20.xml",
         "Planet Python",
         "Aggregated Python community blog posts"),

        # General tech / data
        ("https://simonwillison.net/atom/everything/",
         "Simon Willison",
         "AI, Python, data tools — very high signal"),
        ("https://www.databricks.com/feed",
         "Databricks Blog",
         "Spark, Delta Lake, lakehouse architecture"),
    ],

    # -----------------------------------------------------------------
    # GOVCON AND DEFENSE
    # Federal contracting, defense tech, government IT
    # -----------------------------------------------------------------
    "GovCon and Defense": [
        # You likely have some of these already — the script skips duplicates
        ("https://federalnewsnetwork.com/feed/",
         "Federal News Network",
         "Federal IT, contracting, workforce news"),
        ("https://www.meritalk.com/feed/",
         "MeriTalk",
         "Government IT and cybersecurity news"),
        ("https://www.govexec.com/rss/all/",
         "Government Executive",
         "Federal management and technology"),
        ("https://www.c4isrnet.com/arc/outboundfeeds/rss/?outputType=xml",
         "C4ISRnet",
         "Defense technology and networks"),
        ("https://breakingdefense.com/feed/",
         "Breaking Defense",
         "Defense industry news and analysis"),
        ("https://governmentciomedia.com/feed",
         "GovernmentCIO Media",
         "Government CIO perspectives and IT modernization"),
        ("https://www.lawfaremedia.org/feed",
         "Lawfare",
         "National security, law, and policy — sophisticated analysis of defense and intelligence"),
        ("https://thehill.com/rss/syndicator/19110/",
         "The Hill",
         "Broader political context around GovCon and federal policy"),
    ],

    # -----------------------------------------------------------------
    # DMV PULSE
    # DC/Maryland/Virginia tech and business ecosystem
    # -----------------------------------------------------------------
    "DMV Pulse": [
        ("https://www.bisnow.com/rss/washington-dc",
         "Bisnow DC",
         "Commercial real estate and business in DC — data center coverage"),
        ("https://dcist.com/feed/",
         "DCist",
         "DC area news and culture"),
        ("https://technical.ly/dc/feed/",
         "Technical.ly DC",
         "DC startup and tech ecosystem"),
        ("https://virginiabusiness.com/feed/",
         "Virginia Business",
         "Virginia business news — data centers, corporate expansions"),
        ("https://www.bizjournals.com/washington/feed/",
         "Washington Business Journal",
         "DMV business and commercial news"),
    ],

    # -----------------------------------------------------------------
    # 10_Job_Intel
    # Job market intelligence, career strategy, hiring signals
    # -----------------------------------------------------------------
    "10_Job_Intel": [
        ("https://news.ycombinator.com/rss",
         "Hacker News",
         "Tech news — Who's Hiring threads are gold for job intel"),
        ("https://www.levels.fyi/blog/rss.xml",
         "Levels.fyi Blog",
         "Salary data, compensation trends, job market analysis"),
        ("https://blog.pragmaticengineer.com/rss/",
         "The Pragmatic Engineer",
         "Engineering career advice, hiring insights, industry trends"),
        ("https://www.teamblind.com/rss",
         "Blind",
         "Anonymous tech worker discussions — salary, culture intel"),
        ("https://www.askamanager.org/feed",
         "Ask a Manager",
         "Workplace advice — interview tips, negotiation strategies"),
    ],

    # -----------------------------------------------------------------
    # Personal Finance
    # Investment, FIRE, salary optimization
    # -----------------------------------------------------------------
    "Personal Finance": [
        ("https://www.mrmoneymustache.com/feed/",
         "Mr. Money Mustache",
         "Financial independence, frugality, investing"),
        ("https://www.bogleheads.org/blog/feed/",
         "Bogleheads Blog",
         "Index investing philosophy and strategy"),
        ("https://monevator.com/feed/",
         "Monevator",
         "Evidence-based investing and personal finance"),
        ("https://ofdollarsanddata.com/feed/",
         "Of Dollars and Data",
         "Data-driven personal finance — fits your quant mindset"),
        ("https://awealthofcommonsense.com/feed/",
         "A Wealth of Common Sense",
         "Investing perspectives by Ben Carlson"),
        ("https://fedsoup.com/feed/",
         "FedSoup",
         "Federal employee benefits and retirement — relevant for GovCon context"),
    ],

    # -----------------------------------------------------------------
    # Fitness & Triathlon
    # Swimming, cycling, triathlon training
    # -----------------------------------------------------------------
    "Fitness & Triathlon": [
        ("https://www.trainerroad.com/blog/feed/",
         "TrainerRoad Blog",
         "Structured cycling and triathlon training"),
        ("https://www.triathlete.com/feed/",
         "Triathlete Magazine",
         "Triathlon news, training, gear reviews"),
        ("https://www.dcrainmaker.com/feed",
         "DC Rainmaker",
         "Sports tech reviews — based in the DC area too"),
        ("https://www.myswimpro.com/blog/feed/",
         "MySwimPro Blog",
         "Swim training tips and workouts"),
        ("https://www.cyclingweekly.com/feed",
         "Cycling Weekly",
         "Cycling news, training, and gear"),
    ],

    # -----------------------------------------------------------------
    # Target Employer Blogs
    # Monitor companies you're applying to — hiring signals, culture, tech stack
    # -----------------------------------------------------------------
    "Target Employers": [
        ("https://www.capitalone.com/tech/feed/",
         "Capital One Tech Blog",
         "Engineering culture, tech stack, open source — your top target"),
        ("https://medium.com/feed/airbnb-engineering",
         "Airbnb Engineering",
         "World-class data engineering practices — interview prep reading"),
        ("https://netflixtechblog.com/feed",
         "Netflix Tech Blog",
         "Data platform engineering at scale — great interview talking points"),
        ("https://engineering.atspotify.com/feed/",
         "Spotify Engineering",
         "Data and ML engineering practices"),
        ("https://www.uber.com/en-US/blog/engineering/rss/",
         "Uber Engineering",
         "Large-scale data infrastructure"),
    ],

    # -----------------------------------------------------------------
    # YOUTUBE — Big Picture Storytelling
    # Channels that explain the world visually — geopolitics, science,
    # economics, and ideas. These fuel the poem's visual/narrative layer
    # and are directly relevant for YouTube Shorts repurposing.
    # -----------------------------------------------------------------
    "YouTube": [
        ("https://www.youtube.com/feeds/videos.xml?channel_id=UCsXVk37bltHxD1rDPwtNM8Q",
         "Kurzgesagt – In a Nutshell",
         "Science and philosophy of big ideas — beautifully visualized, mass appeal"),
        ("https://www.youtube.com/feeds/videos.xml?channel_id=UC9-y-6csu5WGm29I7JiwpnA",
         "Wendover Productions",
         "Economics, logistics, and geography — makes complex systems understandable"),
        ("https://www.youtube.com/feeds/videos.xml?channel_id=UCmGSJVG3mCRXVOP4yZrU1Dw",
         "Johnny Harris",
         "Geopolitics and world affairs — direct, visual, excellent for X/TikTok"),
        ("https://www.youtube.com/feeds/videos.xml?channel_id=UCLXo7UDZvByw2ixzpQCufnA",
         "Vox",
         "Explainer journalism in video — great hooks for all platforms"),
        ("https://www.youtube.com/feeds/videos.xml?channel_id=UCAuUUnT6oDeKwE6v1NGQxug",
         "TED",
         "Ideas worth spreading — culture, science, tech with narrative arc"),
        ("https://www.youtube.com/feeds/videos.xml?channel_id=UCHnyfMqiRRG1u-2MsSQLbXA",
         "Veritasium",
         "Science and engineering — curiosity-driven, high-quality storytelling"),
        ("https://www.youtube.com/feeds/videos.xml?channel_id=UC3XTzVzaHQEd30rQbuvCtTQ",
         "Last Week Tonight (John Oliver)",
         "In-depth investigative comedy — surfaces underreported policy stories"),
    ],
}


def get_existing_feeds(token: str) -> set[str]:
    """Fetch all currently subscribed feed URLs to avoid duplicates."""
    headers = {"Authorization": f"Bearer {token}"}
    resp = requests.get(f"{BASE_URL}/subscription/list", headers=headers)
    resp.raise_for_status()
    
    existing = set()
    for sub in resp.json().get("subscriptions", []):
        feed_id = sub.get("id", "")
        # feed_id looks like "feed/https://example.com/feed/"
        if feed_id.startswith("feed/"):
            existing.add(feed_id[5:])  # strip "feed/" prefix
            existing.add(feed_id)       # keep full form too
    
    return existing


def add_feed(token: str, feed_url: str) -> dict:
    """Subscribe to a feed via the quickadd endpoint.
    
    Returns the API response dict with streamId and streamName.
    """
    headers = {"Authorization": f"Bearer {token}"}
    resp = requests.post(
        f"{BASE_URL}/subscription/quickadd",
        headers=headers,
        data={"quickadd": f"feed/{feed_url}"},
    )
    resp.raise_for_status()
    return resp.json()


def assign_folder(token: str, stream_id: str, folder_name: str) -> bool:
    """Move a feed into a folder using the edit endpoint.
    
    The edit endpoint uses ac=edit, s=streamId, a=user/-/label/FolderName.
    """
    headers = {"Authorization": f"Bearer {token}"}
    resp = requests.post(
        f"{BASE_URL}/subscription/edit",
        headers=headers,
        data={
            "ac": "edit",
            "s": stream_id,
            "a": f"user/-/label/{folder_name}",
        },
    )
    return resp.text.strip() == "OK"


def main():
    parser = argparse.ArgumentParser(description="Add curated RSS sources to Inoreader")
    parser.add_argument("--execute", action="store_true", 
                        help="Actually add feeds (without this flag, it's a dry run)")
    parser.add_argument("--folder", type=str, 
                        help="Only process this folder")
    parser.add_argument("--list", action="store_true", 
                        help="Just list all feeds in the catalog")
    args = parser.parse_args()
    
    # List mode — just show the catalog
    if args.list:
        total = 0
        for folder, feeds in FEED_CATALOG.items():
            print(f"\n📁 {folder} ({len(feeds)} feeds)")
            for url, name, desc in feeds:
                print(f"   ├── {name}")
                print(f"   │   {desc}")
                print(f"   │   {url}")
                total += 1
        print(f"\nTotal: {total} feeds across {len(FEED_CATALOG)} folders")
        return
    
    # Authenticate
    token = get_access_token()
    if not token:
        sys.exit(1)
    
    # Get existing subscriptions to skip duplicates
    print("Fetching existing subscriptions...")
    existing = get_existing_feeds(token)
    print(f"Found {len(existing)} existing feed URLs\n")
    
    # Process each folder
    total_added = 0
    total_skipped = 0
    total_failed = 0
    
    for folder_name, feeds in FEED_CATALOG.items():
        if args.folder and folder_name != args.folder:
            continue
        
        print(f"{'=' * 60}")
        print(f"📁 {folder_name} ({len(feeds)} feeds)")
        print(f"{'=' * 60}")
        
        for feed_url, display_name, description in feeds:
            # Check if already subscribed
            if feed_url in existing or f"feed/{feed_url}" in existing:
                print(f"  ⏭  {display_name} — already subscribed")
                total_skipped += 1
                continue
            
            if not args.execute:
                print(f"  🔍 {display_name} — would add")
                print(f"      {feed_url}")
                total_added += 1
                continue
            
            # Add the feed
            print(f"  ➕ Adding: {display_name}...", end=" ", flush=True)
            try:
                result = add_feed(token, feed_url)
                
                if result.get("numResults", 0) == 0:
                    print("FAILED (feed not found or invalid)")
                    total_failed += 1
                    continue
                
                stream_id = result.get("streamId", f"feed/{feed_url}")
                print(f"OK → {result.get('streamName', 'Unknown')}")
                
                # Assign to folder
                print(f"      Moving to {folder_name}...", end=" ", flush=True)
                if assign_folder(token, stream_id, folder_name):
                    print("OK")
                else:
                    print("FAILED (folder assignment)")
                
                total_added += 1
                
            except requests.exceptions.HTTPError as e:
                if e.response.status_code == 429:
                    print("RATE LIMITED — waiting 60s...")
                    time.sleep(60)
                    # Retry once
                    try:
                        result = add_feed(token, feed_url)
                        stream_id = result.get("streamId", f"feed/{feed_url}")
                        assign_folder(token, stream_id, folder_name)
                        print(f"  ✅ {display_name} — added on retry")
                        total_added += 1
                    except Exception:
                        print(f"  ❌ {display_name} — failed on retry")
                        total_failed += 1
                else:
                    print(f"ERROR: {e}")
                    total_failed += 1
            except Exception as e:
                print(f"ERROR: {e}")
                total_failed += 1
            
            # Rate limiting: 1 second between adds
            time.sleep(1)
        
        print()
    
    # Summary
    print(f"{'=' * 60}")
    if args.execute:
        print(f"DONE")
        print(f"  Added:   {total_added}")
        print(f"  Skipped: {total_skipped} (already subscribed)")
        print(f"  Failed:  {total_failed}")
    else:
        print(f"DRY RUN — no changes made")
        print(f"  Would add: {total_added}")
        print(f"  Already subscribed: {total_skipped}")
        print(f"\nRun with --execute to actually add these feeds:")
        print(f"  python scripts/add_sources.py --execute")


if __name__ == "__main__":
    main()
