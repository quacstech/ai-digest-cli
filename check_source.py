"""
check_source.py — verify a URL is accessible to the scraper before adding
it to config.yaml.

Usage:
    python check_source.py <url> [<url> ...]
    python check_source.py --config config.example.yaml   # check every web_source in a config file
"""

import argparse
import sys

import yaml

from web_scraper import check_accessibility


def main():
    parser = argparse.ArgumentParser(
        description="Check whether one or more URLs are accessible to the scraper"
    )
    parser.add_argument("urls", nargs="*", help="URL(s) to check")
    parser.add_argument("--config", help="Check every web_source listed in this config file")
    args = parser.parse_args()

    urls = list(args.urls)
    if args.config:
        with open(args.config) as f:
            cfg = yaml.safe_load(f)
        urls += [s["url"] for s in cfg.get("web_sources", [])]

    if not urls:
        parser.error("provide one or more URLs, or --config <file>")

    failed = False
    for url in urls:
        result = check_accessibility(url)
        status = "OK  " if result["accessible"] else "FAIL"
        detail = f"{result['chars_extracted']} chars extracted"
        if result["error"]:
            detail += f" — {result['error']}"
        print(f"[{status}] {url} — {detail}")
        if not result["accessible"]:
            failed = True

    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
