# Loom walkthrough (about 5 minutes)

1. **Problem (30s):** company domains go in; validated lead data comes out as JSON and CSV.
2. **Architecture (60s):** show the README diagram and `core/pipeline.py`.
3. **Live run (90s):** `python main.py --domains postman.com supabase.com vapi.ai`; show the logs, summary, and both output files.
4. **No invented data (60s):** `verify_leaders` in `agents/validation_agent.py`; emails and phones come from page text, not the LLM; confidence is calculated in code.
5. **Resilience (45s):** run `python main.py --domains vapi.ai not-a-domain no-such-site-12345.com` and show that the run continues.
6. **Tests and limits (45s):** `pytest -v`, then one or two honest limitations and what you would improve next.
