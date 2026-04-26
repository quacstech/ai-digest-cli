"""
digest_chain.py
LangChain pipeline: content chunks → Claude → structured story list.
Processes sources in small sequential batches to stay within rate limits.
"""

import json
import re
import time

from langchain_anthropic import ChatAnthropic
from langchain.prompts import ChatPromptTemplate
from langchain.schema.output_parser import StrOutputParser
from pydantic import BaseModel, Field


# ── Pydantic schema for a single story ────────────────────────
class Story(BaseModel):
    title: str = Field(description="Clear, concise story title")
    summary: str = Field(description="2-sentence summary in plain language")
    category: str = Field(description="Matched interest category name")
    relevance: int = Field(description="Relevance score 1-5", ge=1, le=5)
    source: str = Field(description="Source name")


# ── Token limits ───────────────────────────────────────────────
# Free tier: 30,000 input tokens/minute
# Cap each source body to stay well within limits
MAX_BODY_CHARS = 3000   # ~750 tokens per source
BATCH_SIZE     = 3      # sources per batch
BATCH_DELAY    = 20     # seconds to wait between batches


# ── Prompt ────────────────────────────────────────────────────
SYSTEM_PROMPT = """You are an AI news digest agent.
Your job is to read content from newsletters and web pages, then extract
stories that match the user's interest categories.

Rules:
- Only extract stories that clearly match at least one interest category
- Skip generic AI hype, irrelevant topics, ads, and promotional content
- relevance 5 = directly actionable for this user, 1 = loosely related
- Keep summaries concise — 2 sentences max
- Return ONLY valid JSON, no markdown fences, no commentary"""

USER_PROMPT = """Interest categories:
{interests}

Source: {source_name} ({source_type})
Content:
{content}

Extract relevant stories and return a JSON array:
[
  {{
    "title": "story title",
    "summary": "2-sentence summary",
    "category": "exact category name from the list above",
    "relevance": 1-5,
    "source": "{source_name}"
  }}
]

If no stories match, return an empty array: []"""


def _build_interest_string(interests: list[dict]) -> str:
    lines = []
    for i in interests:
        lines.append(f"- {i['name']}: {i['description'].strip()}")
    return "\n".join(lines)


def _parse_stories(raw: str, source_name: str) -> list[dict]:
    """Parse Claude's JSON response, tolerating minor formatting issues."""
    try:
        clean = re.sub(r"```json|```", "", raw).strip()
        match = re.search(r"\[.*\]", clean, re.DOTALL)
        if not match:
            return []
        stories = json.loads(match.group())
        result = []
        for s in stories:
            if not isinstance(s, dict):
                continue
            result.append({
                "title":     s.get("title", "").strip(),
                "summary":   s.get("summary", "").strip(),
                "category":  s.get("category", "General").strip(),
                "relevance": max(1, min(5, int(s.get("relevance", 3)))),
                "source":    s.get("source", source_name).strip(),
            })
        return result
    except (json.JSONDecodeError, ValueError):
        return []


def _chunk_list(lst: list, size: int) -> list[list]:
    return [lst[i:i + size] for i in range(0, len(lst), size)]


def run_digest_chain(
    sources: list[dict],
    interests: list[dict],
    api_key: str,
) -> list[dict]:
    """
    Run all sources through Claude in small batches with delays.
    Returns a flat list of story dicts sorted by relevance descending.
    """
    llm = ChatAnthropic(
        model="claude-sonnet-4-6",
        anthropic_api_key=api_key,
        max_tokens=800,
        temperature=0,
    )

    prompt = ChatPromptTemplate.from_messages([
        ("system", SYSTEM_PROMPT),
        ("human", USER_PROMPT),
    ])

    chain = prompt | llm | StrOutputParser()
    interest_str = _build_interest_string(interests)

    # Build inputs — cap body length to control token usage
    inputs = []
    for source in sources:
        inputs.append({
            "interests":   interest_str,
            "source_name": source["name"],
            "source_type": source.get("type", "web"),
            "content":     source["body"][:MAX_BODY_CHARS],
        })

    if not inputs:
        return []

    batches = _chunk_list(list(zip(inputs, sources)), BATCH_SIZE)
    print(f"  Processing {len(inputs)} sources in {len(batches)} batches "
          f"({BATCH_DELAY}s pause between batches)...")

    all_stories = []

    for batch_num, batch in enumerate(batches, 1):
        batch_inputs  = [item[0] for item in batch]
        batch_sources = [item[1] for item in batch]

        print(f"\n  Batch {batch_num}/{len(batches)}: "
              f"{', '.join(s['name'] for s in batch_sources)}")

        try:
            raw_outputs = chain.batch(
                batch_inputs,
                config={"max_concurrency": 2}
            )
        except Exception as e:
            print(f"  Warning: batch {batch_num} failed ({e}) — skipping")
            if batch_num < len(batches):
                print(f"  Waiting {BATCH_DELAY}s before retrying next batch...")
                time.sleep(BATCH_DELAY)
            continue

        for raw, source in zip(raw_outputs, batch_sources):
            stories = _parse_stories(raw, source["name"])
            all_stories.extend(stories)
            print(f"    {source['name']}: {len(stories)} stories")

        if batch_num < len(batches):
            print(f"  Waiting {BATCH_DELAY}s before next batch...")
            time.sleep(BATCH_DELAY)

    # Deduplicate by title
    seen_titles = set()
    unique_stories = []
    for story in all_stories:
        title_key = story["title"].lower()[:50]
        if title_key not in seen_titles:
            seen_titles.add(title_key)
            unique_stories.append(story)

    unique_stories.sort(key=lambda s: s["relevance"], reverse=True)
    print(f"\n  Total unique stories: {len(unique_stories)}")
    return unique_stories