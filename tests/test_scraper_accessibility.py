"""
Live-network test: verifies every web source in config.example.yaml is
reachable and yields enough text for the scraper to use.

Run with:  pytest -m network
Skip with: pytest -m "not network"
"""

import os

import pytest
import yaml

from web_scraper import check_accessibility

CONFIG_PATH = os.path.join(os.path.dirname(__file__), "..", "config.example.yaml")

with open(CONFIG_PATH) as f:
    _CONFIG = yaml.safe_load(f)

WEB_SOURCES = _CONFIG.get("web_sources", [])


@pytest.mark.network
@pytest.mark.parametrize("source", WEB_SOURCES, ids=lambda s: s["name"])
def test_source_is_accessible(source):
    result = check_accessibility(source["url"])
    assert result["accessible"], (
        f"{source['name']} ({source['url']}) not accessible: "
        f"{result['error'] or 'insufficient text extracted'}"
    )
