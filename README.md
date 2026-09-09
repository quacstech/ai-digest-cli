# AI Digest CLI

A Python CLI tool that reads your Gmail newsletters, scrapes configured 
tech news pages, and generates a personalised AI digest as a Hugo-compatible 
Markdown article — filtered to your interests using Claude via LangChain. 
Runs automatically every Monday via GitHub Actions and publishes directly 
to your Hugo blog.

```
python digest.py
```
→ `content/digest/digest-2026-04-19.md` ready for Hugo.

---

## Automated publishing

The app runs automatically every Monday at 4:13am UTC via GitHub Actions:

1. GitHub spins up a fresh Ubuntu runner
2. Injects your Gmail credentials and API key from repository secrets
3. Runs the digest pipeline
4. Commits the generated `.md` file to your Hugo blog repo
5. Your blog deploys automatically

To trigger manually: go to Actions tab → Weekly AI Digest → Run workflow.

---

## GitHub Actions setup

To run automatically you need these repository secrets in your 
`ai-digest-cli` repo (Settings → Secrets → Actions):

| Secret | Value |
|---|---|
| `ANTHROPIC_API_KEY` | Your Anthropic API key |
| `GMAIL_CREDENTIALS` | Contents of `credentials.json` |
| `GMAIL_TOKEN` | Contents of `token.json` |
| `BLOG_REPO_PAT` | Personal Access Token with `repo` + `workflow` scopes |

And one repository variable:

| Variable | Value |
|---|---|
| `BLOG_REPO` | `yourname/your-blog-repo` |


The workflow runs every Monday at 4:13am UTC — deliberately off the
exact hour, since GitHub Actions queues scheduled workflows and
exact-hour crons see the worst congestion. Even so, `schedule`-triggered
workflows have no timing SLA and can still run late.
To change the schedule edit the `cron` line in 
`.github/workflows/digest.yaml`.

---

## How it works

1. **Gmail** — searches your inbox for configured newsletter senders (last N days)
2. **Web scraper** — fetches configured URLs and extracts article text
3. **LangChain + Claude** — scores and summarises stories against your interest profile
4. **Hugo renderer** — writes a dated Markdown article with front matter,
   ready to drop into your Hugo content folder

---

## Setup

### 1. Clone the repo

```bash
git clone https://github.com/yourname/ai-digest-cli
cd ai-digest-cli
```

### 2. Python environment

```bash
python3 -m venv venv
source venv/bin/activate       # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Google Cloud — Gmail credentials

You need a `credentials.json` file from Google Cloud. Do this once:

1. Go to [console.cloud.google.com](https://console.cloud.google.com)
2. Create a new project (e.g. `ai-digest`)
3. Go to **APIs & Services → Library** → search **Gmail API** → Enable
4. Go to **Google Auth Platform** → click **Get started** → fill in app name + email → Audience: **External** → under **Audience** add your newsletter Gmail as a test user → click **Publish App** so the token never expires
5. Go to **APIs & Services → Credentials → Create Credentials → OAuth client ID**
   - Application type: **Desktop app**
   - Download the JSON → rename it `credentials.json` → place in this folder

### 4. Config file

```bash
cp config.example.yaml config.yaml
```

Edit `config.yaml`:
- Add your **Anthropic API key** (get one at [console.anthropic.com](https://console.anthropic.com))
- Add your newsletter sender addresses
- Add web sources to scrape
- Customise your interest categories

### 5. First run

```bash
python digest.py
```

On first run, a browser window opens for Gmail sign-in — sign in with your **newsletter Gmail account**. A `token.json` is saved locally. Every subsequent run is fully silent.

---

## Usage

```bash
# Default (uses config.yaml, last 7 days)
python digest.py

# Override days
python digest.py --days 14

# Override output directory
python digest.py --output ~/Documents/digests/

# Skip Gmail (web only)
python digest.py --no-gmail

# Skip web scraping (Gmail only)
python digest.py --no-web

# Use a different config file
python digest.py --config myconfig.yaml
```

---

## Project structure

```
ai-digest-cli/
├── .github/
│   └── workflows/
│       └── digest.yaml    ← GitHub Actions workflow
├── digest.py              ← Entry point — run this
├── config.yaml            ← Your config (gitignored)
├── config.example.yaml    ← Template to copy
├── gmail_reader.py        ← Gmail OAuth + thread fetching
├── hugo_renderer.py       ← Hugo Markdown article renderer
├── web_scraper.py         ← BeautifulSoup URL scraper
├── digest_chain.py        ← LangChain + Claude pipeline
├── credentials.json       ← Google OAuth credentials (gitignored)
├── token.json             ← Saved Gmail session (gitignored)
├── requirements.txt
└── README.md
```

---

## Testing

Check whether a URL is accessible to the scraper before adding it to `config.yaml`:

```bash
python check_source.py https://example.com/some-page
python check_source.py --config config.example.yaml   # check every configured web source
```

Run the same check as an automated test suite over the sources in `config.example.yaml`:

```bash
pip install -r requirements-dev.txt
pytest                    # runs live network checks
pytest -m "not network"   # skip them
```

This also runs in CI via `.github/workflows/check-sources.yaml`, every Monday
at 3:13am UTC — an hour before the digest workflow — so a blocked source is
caught before it silently drops from that week's digest. Trigger it manually
from the Actions tab → Check Source Accessibility → Run workflow.

---

## Security

- `credentials.json` and `token.json` are gitignored — never committed
- `config.yaml` (contains your API key) is gitignored
- The app only requests `gmail.readonly` scope — it cannot send email or modify anything
- Your Anthropic API key is only sent to `api.anthropic.com`

---

## Requirements

- Python 3.10+
- Anthropic API key ([console.anthropic.com](https://console.anthropic.com))
- Google Cloud project with Gmail API enabled

---

## License

MIT
