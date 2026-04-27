"""
digest.py — AI Digest CLI
Usage:  python digest.py
        python digest.py --days 14
        python digest.py --config myconfig.yaml --output ~/myblog/content/digest/
"""

import argparse
import os
import sys
import time
import yaml

from gmail_reader   import fetch_newsletter_threads
from web_scraper    import scrape_web_sources
from digest_chain   import run_digest_chain
from hugo_renderer  import render_hugo


def load_config(path: str) -> dict:
    if not os.path.exists(path):
        print(f"\n  Error: config file not found at '{path}'")
        print(f"  Copy the template first:  cp config.example.yaml config.yaml")
        print(f"  Then fill in your Anthropic API key and sources.\n")
        sys.exit(1)

    with open(path) as f:
        cfg = yaml.safe_load(f)

    if not cfg.get("anthropic_api_key") or cfg["anthropic_api_key"] == "YOUR_ANTHROPIC_API_KEY_HERE":
        # Fall back to environment variable (used in GitHub Actions)
        env_key = os.environ.get("ANTHROPIC_API_KEY")
        if not env_key:
            print("\n  Error: anthropic_api_key not set in config.yaml or environment\n")
            sys.exit(1)
        cfg["anthropic_api_key"] = env_key

    if not cfg.get("interests"):
        print("\n  Error: no interests defined in config.yaml\n")
        sys.exit(1)

    if not cfg.get("newsletters") and not cfg.get("web_sources"):
        print("\n  Error: no newsletters or web_sources defined in config.yaml\n")
        sys.exit(1)

    return cfg


def main():
    parser = argparse.ArgumentParser(
        description="AI Digest CLI — generates a Hugo Markdown article from your newsletters and web sources"
    )
    parser.add_argument("--config",   default="config.yaml",
                        help="Path to config file (default: config.yaml)")
    parser.add_argument("--days",     type=int, default=None,
                        help="Days back to scan (overrides config)")
    parser.add_argument("--output",   default=None,
                        help="Output directory — should be your Hugo content folder")
    parser.add_argument("--no-gmail", action="store_true",
                        help="Skip Gmail — only scrape web sources")
    parser.add_argument("--no-web",   action="store_true",
                        help="Skip web scraping — only read Gmail")
    args = parser.parse_args()

    print("\n━━━  AI Digest  ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")

    cfg        = load_config(args.config)
    days       = args.days   or cfg.get("days", 7)
    output_dir = args.output or cfg.get("output_dir", "./content/digest/")
    interests  = cfg["interests"]
    api_key    = cfg["anthropic_api_key"]

    print(f"  Config    : {args.config}")
    print(f"  Period    : last {days} days")
    print(f"  Output    : {output_dir}")
    print(f"  Interests : {', '.join(i['name'] for i in interests)}")
    print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n")

    all_sources = []
    start = time.time()

    # ── Step 1: Gmail ──────────────────────────────────────────
    if not args.no_gmail and cfg.get("newsletters"):
        print("[ 1/3 ] Reading Gmail newsletters...")
        threads = fetch_newsletter_threads(cfg["newsletters"], days)
        all_sources.extend(threads)
    else:
        print("[ 1/3 ] Gmail skipped")

    # ── Step 2: Web scraping ───────────────────────────────────
    if not args.no_web and cfg.get("web_sources"):
        print("\n[ 2/3 ] Scraping web sources...")
        pages = scrape_web_sources(cfg["web_sources"])
        all_sources.extend(pages)
    else:
        print("\n[ 2/3 ] Web scraping skipped")

    if not all_sources:
        print("\n  No content collected — check your config and try again.")
        sys.exit(1)

    print(f"\n  Total sources collected: {len(all_sources)}")

    # ── Step 3: LangChain + Claude ─────────────────────────────
    print("\n[ 3/3 ] Running digest chain (Claude)...")
    stories = run_digest_chain(all_sources, interests, api_key)

    if not stories:
        print("\n  No matching stories found. Try a wider date range or broader interests.\n")

    # ── Step 4: Hugo Markdown output ───────────────────────────
    print("\n[ MD  ] Writing Hugo article...")
    output_path = render_hugo(stories, cfg, output_dir)

    elapsed = time.time() - start
    print(f"\n━━━  Done in {elapsed:.1f}s  ━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
    print(f"  Article : {os.path.abspath(output_path)}")
    print(f"  Stories : {len(stories)}")
    print(f"\n  Drop it into your Hugo content folder and run:")
    print(f"  hugo server")
    print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n")


if __name__ == "__main__":
    main()
