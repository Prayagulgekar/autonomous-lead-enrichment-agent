# Autonomous AI Lead Enrichment Agent

Give it company domains. It browses each website, finds the useful pages, and writes structured, source-backed lead data to JSON and CSV.

## Problem
Researching a lead by hand means opening many pages and copying facts into a sheet. Sites differ in structure, many render with JavaScript, and LLMs can invent details.

## Solution
A pipeline of small agents: Playwright renders pages, link scoring picks what to read, preprocessing shrinks the text, an LLM extracts facts, and code verifies them.

## Features
- Dynamic page discovery from real links, with low-priority fallback paths and limited pagination
- JavaScript rendering, robots.txt checks (including `*` and `$` rules), request pacing, no CAPTCHA or login bypass
- Emails and phones taken only from page text; leaders checked against their source page
- Pydantic validation, per-field source URLs, rule-based confidence score
- Retries with exponential backoff; one failed company does not stop the others
- Token and cost tracking; optional Tavily search for LinkedIn URLs

## Architecture
```mermaid
flowchart LR
    A[Domains] --> B[Domain agent]
    B --> C[Scraping agent]
    C <--> D[Discovery agent]
    C <--> P[Playwright]
    C --> E[Preprocessing]
    E --> F[LLM extraction agent]
    F --> G[Validation agent]
    E --> H[Enrichment agent]
    H --> G
    G --> I[Output agent: JSON and CSV]
```
This is a fixed multi-step workflow. The autonomy is in choosing which pages to visit and recovering from failures; the LLM does not control the browser. That keeps runs predictable and cheap.

## Technology
Python 3.11+, Playwright, BeautifulSoup, httpx, Pydantic, python-dotenv, pytest, logging.

## Structure
```
main.py              command line
config/settings.py   environment settings
agents/              domain, discovery, scraping, extraction, enrichment, validation, output
core/                pipeline, browser, preprocessing, llm_client, schemas, cost_tracker, errors
utils/               logger, validators, helpers
tests/               unit, pipeline and browser tests
output/              output.json, output.csv (created by a run)
```

## Setup in VS Code
1. Install Python 3.11 or newer (on Windows, tick **Add Python to PATH**), VS Code, and its Python extension.
2. Unzip the project, then **File > Open Folder** and **Terminal > New Terminal**.
3. Create a virtual environment:

Windows (PowerShell):
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
playwright install chromium
copy .env.example .env
```
macOS / Linux:
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
cp .env.example .env
```
4. Put your API key in `.env`. It is the only file that needs keys.

## Environment variables
| Name | Purpose |
|---|---|
| `LLM_PROVIDER` | `openai`, `gemini`, `groq` or `openrouter` |
| `LLM_API_KEY` | Key for that provider |
| `LLM_MODEL` | Model ID (default `gemini-3.5-flash-lite`) |
| `LLM_BASE_URL` | Provider's OpenAI-compatible address |
| `LLM_INPUT_PRICE_PER_M`, `LLM_OUTPUT_PRICE_PER_M` | USD per million tokens |
| `TAVILY_API_KEY` | Optional LinkedIn search |
| `MAX_PAGES`, `PAGE_TIMEOUT_MS`, `REQUEST_DELAY_SECONDS`, `CONCURRENCY`, `MAX_RETRIES` | Crawl limits |

Providers other than `openai` require their own `LLM_BASE_URL`. For Gemini, set `LLM_PROVIDER=gemini`, `LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai`, your key, and a model ID copied from Google AI Studio. Other providers follow the same pattern. A provider with a different API needs a new `LLMProvider` subclass registered in `PROVIDERS`.

## Run
```bash
python main.py --domains postman.com supabase.com vapi.ai --no-llm   # crawl check, no key
python main.py --domains postman.com supabase.com vapi.ai            # full run
python main.py --input domains.json --max-pages 10
python main.py --domains vapi.ai --headed --log-level DEBUG
```
Exit code: `0` at least one company succeeded or partly succeeded, `1` all failed, `2` configuration error.

## Output files
A run writes to `output/` (or `--output-dir`) and replaces earlier files.

`output.json` is a list with one object per domain:

| Field | Meaning |
|---|---|
| `company_name`, `company_overview`, `what_it_does`, `products_services` | Company profile; at most 10 products |
| `target_audience` | Ideal customer profile, segments, business types, industries, use cases, and `named_customers` |
| `contact_points` | Emails by type, phones, contact page, `sources`, `value_sources` |
| `leadership_team`, `team_members` | Name, title, role, source page, LinkedIn URL with its source and evidence, or `null` |
| `sources`, `field_sources` | Pages visited, and pages supporting each field |
| `data_confidence_score`, `scraping_status`, `errors`, `pages_visited`, `usage` | Run quality and cost |

`output.csv` has one row per domain. Lists are joined with `; `. It omits `field_sources` and `value_sources`, so use the JSON to check evidence.

LinkedIn URLs come from the company site, or from Tavily search when `TAVILY_API_KEY` is set. Without a key, profiles missing from the site stay `null`. A search makes up to `MAX_LINKEDIN_SEARCHES` (default 10) requests per company.

## Sample output
**Illustrative only, for a fictional company. These are not scraped results.**

```json
{
  "domain": "example.com",
  "company_name": "Example Co",
  "company_overview": "A fictional company used to show the format.",
  "products_services": ["Example API"],
  "target_audience": {"ideal_customer_profile": "Developer teams", "industries": [], "use_cases": []},
  "contact_points": {"sales_emails": ["sales@example.com"], "phone_numbers": [], "contact_page": "https://example.com/contact"},
  "leadership_team": [{"name": "Jane Doe", "job_title": "CEO", "role": "Executive", "linkedin_url": null, "source_url": "https://example.com/about"}],
  "sources": ["https://example.com/", "https://example.com/about"],
  "data_confidence_score": 0.7,
  "scraping_status": "success",
  "errors": []
}
```
CSV (selected columns; lists are joined with `; `):
```csv
domain,company_name,products_services,sales_emails,data_confidence_score,scraping_status
example.com,Example Co,Example API,sales@example.com,0.7,success
```
`output.json` is a list of such objects. `partial` means some data was saved but a step failed or was skipped.

## Tests
```bash
pytest -v
```
No API key or internet is needed. The browser test uses a local server and is skipped without Chromium.

## Error handling
| Problem | Behaviour |
|---|---|
| Invalid domain | Recorded as `failed`; others continue |
| 404 | Page skipped |
| 401, 403, CAPTCHA, robots.txt | Not retried or bypassed |
| 429, 5xx, timeout, network | Retried with backoff, then recorded |
| Browser crash | Context reset, browser relaunched |
| Empty content | No LLM call; `failed` |
| LLM rate limit or server error | Retried |
| Invalid LLM JSON | One more request, then recorded; scraped contacts are kept |
| Unexpected exception | Contained to that company |

Results are saved after each company. Logs go to `logs/agent.log`.

## Data quality rules
**Phones.** Taken from `tel:` links, structured data, or visible `+` numbers with a contact word just before them. Sequential, repeated, `555-01XX` and code-sample numbers are rejected. This checks plausibility, not that the line works.

**Leadership.** `leadership_team` holds founders, executives (CEO, CTO, CFO, COO and so on) and VP, head-of or director roles. Other verified staff go to `team_members`. Former staff, advisors and investors are left out.

**LinkedIn.** A search result is accepted only if its title starts with the person's name, it ties them to the company now, and it is the only such profile. `linkedin_evidence` records the result title. Check these by hand.

**Emails.** Sales, support, partnership, legal, privacy, security and general addresses are separate. Press and media count as general. Event addresses go to `event_emails`. Personal and unrecognised addresses are omitted.

**Sources.** `field_sources` lists supporting pages per field, `contact_points.value_sources` per email and phone, and each person has `source_url`. Summaries are matched by word overlap, which is not proof. A missing key means no supporting page was found. Company names and products not found on the site are removed.

## Confidence score
Calculated in code: overview 0.20, products 0.15, audience 0.15 (each halved without a source), email 0.12, phone 0.03, contact page 0.05, leaders up to 0.20 (VP and director roles count half), key source pages 0.10. Multiplied by 0.9 for errors and again for rejected claims. Capped at 0.95 overall, 0.75 with no leaders, 0.6 for partial results and 0.5 without a sourced overview. The weights are judgement calls, not calibrated against real data.

## Schema compatibility
No fields or CSV columns were removed or renamed. Added: `team_members`, `legal_emails`, `privacy_emails`, `security_emails`, `value_sources`, `linkedin_evidence`; new CSV columns are at the end. Two behaviours changed: non-leaders are no longer in `leadership_team`, and legal, privacy and security addresses are no longer in `general_emails`.

## Tokens and cost

Token usage is collected from the LLM provider's API response, including repeat requests after invalid JSON responses.

If token usage or pricing information is unavailable, the estimated cost is displayed as `null` or "unavailable".

Failed API calls that return no usage information are not included in token totals. For accurate billing information, always check your LLM provider's official billing dashboard.

Model pricing can change and is not assumed by the application. Configure `LLM_INPUT_PRICE_PER_M` and `LLM_OUTPUT_PRICE_PER_M` to enable cost estimation. Tavily API charges are not included.

## Troubleshooting
| Message | Fix |
|---|---|
| `Executable doesn't exist` | `playwright install chromium` (Linux: add `--with-deps`) |
| `ModuleNotFoundError` | Activate `.venv`, then `pip install -r requirements.txt` |
| PowerShell blocks activation | `Set-ExecutionPolicy -Scope Process RemoteSigned` |
| `LLM_API_KEY is not set` | Create `.env` from `.env.example` |
| LLM HTTP 401 | Wrong key, or key and base URL are from different providers |
| LLM HTTP 404 | Wrong model ID or base URL |
| LLM HTTP 429 `insufficient_quota` | Add credit or change provider |
| `PermissionError` on `output.csv` | Close the file in Excel and rerun |
| Frequent timeouts | Raise `PAGE_TIMEOUT_MS` |

## Limitations
- Grouping related features depends on the LLM; code only merges spelling variants and limits the list to 10.
- A customer company is removed from audience categories only if the LLM also lists it in `named_customers`.
- Team members need their job title in the search result, so many will have no LinkedIn URL.
- Website terms cannot be checked by code; confirm you may crawl a site.
- Discovery favours English URLs and link text.
- Leader verification is strict, so it can drop real people. The title must be on the name's line or the two below it, so title-before-name layouts are missed. A testimonial on a homepage could still pass.
- Company overview and audience are LLM summaries; page-level sources do not prove every sentence.
- Search only adds LinkedIn URLs to people already found on the site. Verify them before use.
- Contacts hidden by obfuscation or behind forms are not collected.

## Future improvements
Sitemap discovery, a fuller robots.txt parser, page caching, per-claim evidence quotes, and an evaluation set with hand-checked answers.
