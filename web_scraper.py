"""
web_scraper.py
Fetches configured URLs and extracts article text using BeautifulSoup.
Runs server-side — no browser required.
"""

import requests
from bs4 import BeautifulSoup

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
}
TIMEOUT = 10
MIN_TEXT_CHARS = 100  # below this, assume the site blocked/starved the scraper


def _extract_text(soup: BeautifulSoup, url: str) -> str:
    """Extract readable article text from a parsed page."""
    # Remove noise
    for tag in soup(["script", "style", "nav", "footer", "header",
                      "aside", "form", "noscript", "iframe"]):
        tag.decompose()

    # Hacker News: grab story titles from the front page
    if "news.ycombinator.com" in url:
        items = soup.select(".titleline a")
        lines = [item.get_text(strip=True) for item in items[:30]]
        return "\n".join(lines)

    # Product Hunt: grab product names and taglines
    if "producthunt.com" in url:
        items = soup.select("[data-test='post-name'], [data-test='post-tagline']")
        if items:
            lines = [i.get_text(strip=True) for i in items[:40]]
            return "\n".join(lines)

    # Generic: try <article> tags first, fall back to <p> tags
    articles = soup.find_all("article")
    if articles:
        texts = []
        for article in articles[:15]:
            title_el = article.find(["h1", "h2", "h3"])
            title = title_el.get_text(strip=True) if title_el else ""
            paras = article.find_all("p")
            body = " ".join(p.get_text(strip=True) for p in paras[:3])
            if title:
                texts.append(f"{title}. {body}")
        return "\n\n".join(texts)

    # Last resort: all paragraphs
    paras = soup.find_all("p")
    return "\n".join(p.get_text(strip=True) for p in paras[:40])


def check_accessibility(url: str) -> dict:
    """
    Check whether a URL is reachable and yields enough text to be usable
    as a scraping source. Does not raise — errors are reported in the result.

    Returns: {url, accessible, status_code, chars_extracted, error}
    """
    try:
        resp = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        text = _extract_text(soup, url).strip()
        return {
            "url": url,
            "accessible": len(text) >= MIN_TEXT_CHARS,
            "status_code": resp.status_code,
            "chars_extracted": len(text),
            "error": None,
        }
    except requests.exceptions.Timeout:
        return {"url": url, "accessible": False, "status_code": None,
                "chars_extracted": 0, "error": "timed out"}
    except requests.exceptions.HTTPError as e:
        return {"url": url, "accessible": False, "status_code": e.response.status_code,
                "chars_extracted": 0, "error": f"HTTP {e.response.status_code}"}
    except Exception as e:
        return {"url": url, "accessible": False, "status_code": None,
                "chars_extracted": 0, "error": str(e)}


def scrape_web_sources(sources: list[dict]) -> list[dict]:
    """
    Fetch and parse each configured web source.
    Returns list of dicts: {name, url, body}
    """
    results = []

    for source in sources:
        url = source["url"]
        name = source["name"]
        print(f"  Scraping: {name}...")

        try:
            resp = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
            resp.raise_for_status()
            soup = BeautifulSoup(resp.text, "html.parser")
            text = _extract_text(soup, url).strip()

            if len(text) < MIN_TEXT_CHARS:
                print(f"  Warning: very little text extracted from {name} — site may block scrapers")
                continue

            results.append({
                "type": "web",
                "name": name,
                "url": url,
                "body": text[:6000],  # cap per source
            })

        except requests.exceptions.Timeout:
            print(f"  Warning: {name} timed out — skipping")
        except requests.exceptions.HTTPError as e:
            print(f"  Warning: {name} returned HTTP {e.response.status_code} — skipping")
        except Exception as e:
            print(f"  Warning: could not scrape {name}: {e}")

    print(f"  Scraped {len(results)} web sources")
    return results
