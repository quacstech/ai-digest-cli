"""
digest_chain.py
LangChain pipeline: content chunks → Claude → structured story list.

Two-pass approach:
  Pass 1 — each source is scored independently (batched, rate-limit safe)
  Pass 2 — Claude deduplicates across all sources, merging same-story coverage
"""

import json
import re
import time

from langchain_anthropic import ChatAnthropic
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from pydantic import BaseModel, Field


# ── Token limits ───────────────────────────────────────────────
MAX_BODY_CHARS  = 3000   # ~750 tokens per source
BATCH_SIZE      = 3      # sources per batch
BATCH_DELAY     = 20     # seconds between batches
MIN_RELEVANCE   = 3      # drop anything below this after pass 1


# ── Pass 1 prompt — extract from a single source ──────────────
EXTRACT_SYSTEM = """You are a strict AI news digest agent.
Extract ONLY stories that are directly and specifically useful to the user.
Be very selective — it is better to return nothing than to include weak matches.

Rules:
- ONLY include stories with a direct, clear match to an interest category
- The story must be actionable or immediately useful — not just tangentially related
- SKIP: cybersecurity news, hardware specs, social media features, company valuations
- SKIP: generic model releases unless they directly affect the user's listed tools
- SKIP: marketing/growth tips unless directly about monetising AI tools
- SKIP: anything where the AI angle is incidental or surface-level
- relevance 5 = directly actionable right now
- relevance 4 = very useful, worth reading today
- relevance 3 = interesting, worth a skim
- relevance 1-2 = skip entirely, do not include
- Return ONLY valid JSON array, no markdown, no commentary"""

EXTRACT_USER = """User interests:
{interests}

Source: {source_name} ({source_type})
---
{content}
---

Return a JSON array of relevant stories:
[
  {{
    "title": "clear story title",
    "summary": "2 sentences — what happened and why it matters to this user",
    "category": "exact interest category name from the list above",
    "relevance": 3-5,
    "source": "{source_name}"
  }}
]

If nothing clearly matches, return: []"""


# ── Pass 2 prompt — deduplicate across all sources ────────────
DEDUP_SYSTEM = """You are an editor reviewing a list of AI news stories
that were collected from multiple sources. Many stories cover the same
news event — your job is to merge duplicates into a single best entry.

Rules:
- Identify stories that cover the same underlying news event or announcement
- Keep the version with the highest relevance score
- If scores are equal, keep the version with the most informative summary
- Merge the source attribution: list all sources that covered it
- Do not add, invent, or change any factual content
- Return ONLY valid JSON array, no markdown, no commentary"""

DEDUP_USER = """Here are all extracted stories across all sources.
Deduplicate them — merge stories about the same event into one entry,
combining their sources.

Stories:
{stories_json}

Return the deduplicated list as a JSON array:
[
  {{
    "title": "story title",
    "summary": "best 2-sentence summary",
    "category": "interest category",
    "relevance": 3-5,
    "source": "Source A, Source B"
  }}
]"""


def _build_interest_string(interests: list[dict]) -> str:
    return "\n".join(
        f"- {i['name']}: {i['description'].strip()}"
        for i in interests
    )


def _parse_stories(raw: str, source_name: str) -> list[dict]:
    """Parse Claude's JSON response, tolerating minor formatting issues."""
    try:
        clean = re.sub(r"```json|```", "", raw).strip()
        # Strip trailing commas before } or ] which break json.loads
        clean = re.sub(r",\s*([}\]])", r"\1", clean)
        match = re.search(r"\[.*\]", clean, re.DOTALL)
        if not match:
            return []
        stories = json.loads(match.group())
        result = []
        for s in stories:
            if not isinstance(s, dict):
                continue
            relevance = max(1, min(5, int(s.get("relevance", 3))))
            if relevance < MIN_RELEVANCE:
                continue
            result.append({
                "title":     s.get("title", "").strip(),
                "summary":   s.get("summary", "").strip(),
                "category":  s.get("category", "General").strip(),
                "relevance": relevance,
                "source":    s.get("source", source_name).strip(),
            })
        return result
    except (json.JSONDecodeError, ValueError):
        return []

def _parse_dedup(raw: str) -> list[dict]:
    """Parse dedup response — no MIN_RELEVANCE filter, more tolerant."""
    try:
        clean = re.sub(r"```json|```", "", raw).strip()
        match = re.search(r"\[.*\]", clean, re.DOTALL)
        if not match:
            return []
        stories = json.loads(match.group())
        result = []
        for s in stories:
            if not isinstance(s, dict) or not s.get("title"):
                continue
            try:
                relevance = max(1, min(5, int(s.get("relevance", 3))))
            except (ValueError, TypeError):
                relevance = 3
            result.append({
                "title":     s.get("title", "").strip(),
                "summary":   s.get("summary", "").strip(),
                "category":  s.get("category", "General").strip(),
                "relevance": relevance,
                "source":    s.get("source", "").strip(),
            })
        return result
    except (json.JSONDecodeError, ValueError):
        return []

def _chunk_list(lst: list, size: int) -> list[list]:
    return [lst[i:i + size] for i in range(0, len(lst), size)]


def _pass1_extract(sources, interests, chain) -> list[dict]:
    """Pass 1: extract relevant stories from each source independently."""
    interest_str = _build_interest_string(interests)

    inputs = []
    for source in sources:
        inputs.append({
            "interests":   interest_str,
            "source_name": source["name"],
            "source_type": source.get("type", "web"),
            "content":     source["body"][:MAX_BODY_CHARS],
        })

    batches = _chunk_list(list(zip(inputs, sources)), BATCH_SIZE)
    print(f"  Pass 1: extracting from {len(inputs)} sources "
          f"in {len(batches)} batches ({BATCH_DELAY}s pause between)...")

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
                time.sleep(BATCH_DELAY)
            continue

        for raw, source in zip(raw_outputs, batch_sources):
            stories = _parse_stories(raw, source["name"])
            all_stories.extend(stories)
            print(f"    {source['name']}: {len(stories)} stories")

        if batch_num < len(batches):
            print(f"  Waiting {BATCH_DELAY}s before next batch...")
            time.sleep(BATCH_DELAY)

    return all_stories


def _pass2_deduplicate(stories: list[dict], llm) -> list[dict]:
    """Pass 2: send all stories to Claude to merge duplicates."""
    if not stories:
        return []

    if len(stories) == 1:
        return stories

    print(f"\n  Pass 2: deduplicating {len(stories)} stories across all sources...")

    # Dedup needs more output space — 29 stories in needs 4k tokens out
    dedup_llm = ChatAnthropic(
        model="claude-sonnet-4-6",
        anthropic_api_key=llm.anthropic_api_key,
        max_tokens=4000,
        temperature=0,
    )
    prompt = ChatPromptTemplate.from_messages([
        ("system", DEDUP_SYSTEM),
        ("human",  DEDUP_USER),
    ])
    chain = prompt | dedup_llm | StrOutputParser()

    try:
        raw = chain.invoke({
            "stories_json": json.dumps(stories, indent=2, ensure_ascii=False)
        })
        deduped = _parse_dedup(raw)
        # Restore relevance scores (parse_stories normalises them)
        print(f"  After dedup: {len(deduped)} unique stories "
              f"(removed {len(stories) - len(deduped)} duplicates)")
        return deduped
    except Exception as e:
        print(f"  Warning: dedup pass failed ({e}) — returning unmerged stories")
        return stories


def run_digest_chain(
    sources: list[dict],
    interests: list[dict],
    api_key: str,
) -> list[dict]:
    """
    Two-pass digest chain:
      1. Extract relevant stories from each source (batched)
      2. Deduplicate across sources (single Claude call)
    Returns stories sorted by relevance descending.
    """
    llm = ChatAnthropic(
        model="claude-sonnet-4-6",
        anthropic_api_key=api_key,
        max_tokens=1000,
        temperature=0,
    )

    extract_prompt = ChatPromptTemplate.from_messages([
        ("system", EXTRACT_SYSTEM),
        ("human",  EXTRACT_USER),
    ])
    extract_chain = extract_prompt | llm | StrOutputParser()

    # Pass 1 — extract
    all_stories = _pass1_extract(sources, interests, extract_chain)
    print(f"\n  Pass 1 complete: {len(all_stories)} stories before dedup")

    # Pass 2 — deduplicate
    unique_stories = _pass2_deduplicate(all_stories, llm)

    # Final sort
    unique_stories.sort(key=lambda s: s["relevance"], reverse=True)
    print(f"  Final digest: {len(unique_stories)} stories")
    return unique_stories
