# AI Digest CLI — Claude Code Handover

**Project:** `ai-digest-cli`
**Owner:** Mat Rakowski (quacstech)
**Date:** 2026-04-26
**Status:** Working, automated, publishing to blog

---

## What was built

A Python CLI tool that:
1. Reads Gmail newsletters (configured senders)
2. Scrapes configured web pages
3. Runs content through a two-pass LangChain + Claude pipeline
4. Outputs a Hugo-compatible Markdown article
5. Automatically publishes to quacs-blog every Monday via GitHub Actions

---

## Repositories

| Repo | URL | Purpose |
|---|---|---|
| Digest app | `https://github.com/quacstech/ai-digest-cli` | The CLI tool + GitHub Actions workflow |
| Blog | `https://github.com/quacstech/quacs-blog` | Hugo blog — digest articles land here |

---

## Project structure

```
ai-digest-cli/
├── .github/
│   └── workflows/
│       └── digest.yaml        ← GitHub Actions workflow
├── digest.py                  ← Entry point
├── gmail_reader.py            ← Gmail OAuth + thread fetching
├── web_scraper.py             ← BeautifulSoup scraper
├── digest_chain.py            ← LangChain + Claude two-pass pipeline
├── hugo_renderer.py           ← Hugo Markdown article renderer
├── config.example.yaml        ← Template (committed)
├── config.yaml                ← Real config (gitignored)
├── credentials.json           ← Google OAuth credentials (gitignored)
├── token.json                 ← Saved Gmail session (gitignored)
├── requirements.txt
└── README.md
```

---

## How the pipeline works

### Pass 1 — Extract
- Each source (newsletter or web page) is sent to Claude independently
- Batched in groups of 3 with 20s delay between batches (rate limit: 30k tokens/min)
- Claude scores each story 1-5 against user interests
- Stories with relevance below 3 (i.e. 1-2) are dropped

### Pass 2 — Deduplicate
- All extracted stories sent to Claude in one call
- Claude merges stories covering the same event
- Sources are combined: "The Neuron, TLDR AI"
- Uses `max_tokens=4000` — important, lower values cause empty responses
- Parser strips trailing commas before JSON parsing (Claude sometimes adds them)

### Output
- Hugo Markdown with front matter (title, date, tags, categories, draft status)
- Stories grouped by interest category
- Relevance shown as unicode dots `████░`

---

## Key technical decisions & fixes made

### Gmail
- Uses `google-auth-oauthlib` for OAuth — first run opens browser, saves `token.json`
- Gmail API uses `id` not `threadId` as parameter name (fixed)
- OAuth app published (not in Testing mode) so token never expires
- Body cleaned before sending to Claude — strips image links, URLs, unicode padding

### LangChain
- Uses `langchain_core.prompts` not `langchain.prompts` (newer versions moved it)
- Uses `langchain_core.output_parsers` not `langchain.schema.output_parser`
- `chain.batch()` with `max_concurrency=2` for parallel processing

### Rate limiting
- Free tier: 30,000 input tokens/minute
- Bodies capped at 3,000 chars per source
- Batches of 3 with 20s pause between

### Dedup parser
- Must strip trailing commas: `re.sub(r",\s*([}\]])", r"\1", clean)`
- Without this Claude's JSON fails to parse and returns empty

---

## GitHub Actions workflow

**File:** `.github/workflows/digest.yaml`
**Schedule:** Every Monday at 5am UTC
**Manual trigger:** Actions tab → Weekly AI Digest → Run workflow

### Secrets required (in `ai-digest-cli` repo)

| Secret | Value |
|---|---|
| `ANTHROPIC_API_KEY` | Anthropic API key |
| `GMAIL_CREDENTIALS` | Full contents of `credentials.json` |
| `GMAIL_TOKEN` | Full contents of `token.json` |
| `BLOG_REPO_PAT` | Personal Access Token with `repo` + `workflow` scopes |

### Variables required

| Variable | Value |
|---|---|
| `BLOG_REPO` | `quacstech/quacs-blog` |

### What the workflow does
1. Injects `credentials.json` and `token.json` from secrets
2. Generates `config.yaml` inline (file is gitignored, not in repo)
3. Runs `python digest.py --output ./output/`
4. Checks out `quacstech/quacs-blog`
5. Copies `./output/*.md` to `blog/content/digest/`
6. Commits and pushes with message `digest YYYY-MM-DD`

---

## Config structure (config.yaml — gitignored)

```yaml
output_dir: /path/to/quacs-blog/content/digest
days: 7
interests:
  - name: Vibe & agentic coding
    description: >
      AI-assisted coding tools, vibe coding, agentic coding workflows,
      Claude Code, Cursor, Windsurf, Copilot, no-code/low-code builders.
  - name: AI agents & automation
    description: >
      Multi-agent systems, agentic workflows, agent orchestration,
      autonomous AI pipelines, agent frameworks.
  - name: QA & testing
    description: >
      AI in quality assurance, automated testing, AI-assisted QA,
      test automation tools, evaluation frameworks.

newsletters:
  - sender: theneuron@newsletter.theneurondaily.com
    name: The Neuron
  - sender: news@daily.therundown.ai
    name: The Rundown AI
  - sender: dan@tldrnewsletter.com
    name: TLDR AI
  - sender: bensbites@substack.com
    name: Ben's Bites
  - sender: importai@substack.com
    name: Import AI

web_sources:
  - url: https://techcrunch.com/category/artificial-intelligence/
    name: TechCrunch AI
  - url: https://news.ycombinator.com
    name: Hacker News
  - url: https://simonwillison.net
    name: Simon Willison
```

---

## Known issues & gotchas

| Issue | Status | Notes |
|---|---|---|
| VentureBeat returns 429 | Known | Remove from config — always blocked |
| Product Hunt returns 403 | Known | Remove from config — always blocked |
| TLDR sends multiple editions | Known | All fetched, Claude filters by relevance |
| Node.js 20 deprecation warning | Minor | Not urgent until June 2026 — update `actions/checkout@v4` to v5 when available |
| Publish time drifts 3-6h from schedule | Explained, mitigated | GH Actions `schedule` triggers have no timing SLA — run history showed the old exact-hour `0 5 * * 1` cron firing 27min-6h15m late. Moved to `13 4 * * 1` (off exact hour, less congested) in both workflows, but delay can still happen — not a code bug, article `date` field correctly reflects actual (possibly delayed) run time |

---

## Next feature to build — Draft Article Publisher

**Status:** Planned, not started
**Location:** `quacs-blog` repo (separate workflow)

### What it should do
- Run every 3 days
- 30% random chance of publishing on each run
- Scan blog content folder for articles with `draft: true`
- Pick one randomly
- Change `draft: true` → `draft: false`
- Update `date:` field to today's date
- Commit and push to blog
- If no drafts found → send email notification to Mat

### Open questions (Mat to answer)
1. Which folder do draft articles live in? (`content/posts/`, `content/articles/`, other?)
2. Minimum gap between publications? (or fully random — no minimum)

### Email notification
- Option B chosen: direct email via Gmail SMTP
- Needs one new GitHub secret for email credentials
- Triggers when draft pool is empty

### Files to create (in `quacs-blog` repo)
- `.github/workflows/publish-draft.yml`
- `scripts/publish_draft.py`

---

## Local development setup

```bash
cd ~/Documents/AI_newsletter_digest/ai-digest-cli
source venv/bin/activate
python digest.py                    # full run
python digest.py --no-web          # Gmail only
python digest.py --no-gmail        # web scraping only
python digest.py --days 14         # extend date range
```

---

## Mat's profile (for context)

- Senior QA Engineer / QA-AI specialist
- Based in Warsaw, Poland
- Runs quacstech GitHub org
- Blog at quacs.tech
- Interests: vibe coding, agentic coding, AI in QA, monetising AI, non-IT automation
- Prefers direct, honest responses — no sugarcoating
