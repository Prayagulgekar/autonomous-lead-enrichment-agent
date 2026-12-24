# QA progress (24 December 2026)

Review environment: Python 3.12, Chromium available, **no internet**, and `pydantic`, `httpx`, `pytest` not installable.

## Completed
- [x] Source files reviewed and compiled
- [x] 31 checks passed with a minimal stand-in runner (**not pytest**): validators, preprocessing, crawling, real-Chromium local site, regressions (including browser relaunch)
- [x] Smoke run with temporary stand-ins for `pydantic`/`httpx` (**no real validation or HTTP**): pipeline, leader verification, JSON/CSV writing, a broken site beside a working one
- [x] CLI run on the three required domains with those stand-ins: all failed (DNS), run completed, files written outside the project and not kept
- [x] `.env`, `.env.local` ignored; `.env.example` and output files tracked; no key-like strings found

## Bugs fixed
- [x] robots.txt wildcard rules were ignored
- [x] Crawler did not recover after a browser crash
- [x] Product pages ("API management", "team collaboration") ranked as people pages
- [x] Repeated job titles were deleted during cleaning
- [x] Ordinary titles such as "Security Checks..." treated as anti-bot blocks
- [x] Encoded `mailto:` and JSON-LD contacts mishandled
- [x] A neighbour's job title could be assigned to the wrong person
- [x] Another provider's API key could be sent to OpenAI
- [x] Team cards inside buttons or page-wide forms could be removed
- [x] Confidence ignored unsupported LLM claims

## Pending (needs internet and an API key)
- [ ] `pip install -r requirements.txt`
- [ ] `pytest -v` (includes schema, LLM error and pipeline tests never run with real libraries)
- [ ] Live LLM call
- [ ] Crawl of postman.com, supabase.com, vapi.ai
- [ ] Genuine `output/output.json` and `output/output.csv`
- [ ] Manual check of facts, names, emails, LinkedIn links against sources
- [ ] Review of confidence scores on real data
- [ ] GitHub push, CI result, Loom video

## Requirement coverage
"Code" means implemented; it does not mean verified live.

| Requirement | Status |
|---|---|
| CLI and JSON input, validation, de-duplication | Code, checked |
| Discovery, JavaScript rendering, limits, retries, robots.txt | Code, checked locally |
| Preprocessing and chunking | Code, checked |
| LLM extraction and provider abstraction | Code, live call pending |
| Pydantic validation | Code, real library pending |
| Contacts, leadership, source URLs, confidence | Code, live accuracy pending |
| JSON and CSV for three domains | **Missing** |
| Error handling and logging | Code, partly checked |
| Token and cost tracking | Code, live usage pending |
| Execution summary | Code, checked with stand-ins |
| Search integration (bonus) | Code, never run |
| pytest suite | Written, **never run under pytest** |
| README, .env.example, .gitignore | Done |

## Data quality update
- [x] Placeholder phone rejection, leadership/team split, stricter LinkedIn matching, separate legal/privacy/security emails, per-field sources, confidence caps
- [x] New pure-logic tests run with the stand-in runner; `test_evidence.py` run only with stand-ins for Pydantic
- [ ] `pytest -v` with real libraries, live crawl, live search and LLM calls (still pending)

## Second data quality update
- [x] Compound Chief titles, event emails, product variants, named customers, per-field audience sources, team-member LinkedIn search
- [x] New rules run with the stand-in runner; model tests run only with stand-ins for Pydantic
- [ ] `pytest -v` on a machine with the dependencies
- [ ] Live rerun and review of the new output against sources
