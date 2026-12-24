"""Command-line entry point for the Autonomous AI Lead Enrichment Agent."""
from __future__ import annotations

import argparse
import asyncio
import logging
import sys
import time

from agents.domain_agent import DomainAgent
from agents.output_agent import OutputAgent
from config.settings import Settings
from core.browser import BrowserManager
from core.errors import AgentError
from core.llm_client import create_provider
from core.pipeline import Pipeline
from core.schemas import CompanyResult
from utils.logger import setup_logging

log = logging.getLogger("main")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Enrich company leads from their websites.")
    parser.add_argument("--domains", nargs="+", default=[], help="e.g. postman.com vapi.ai")
    parser.add_argument("--input", help="JSON file with a list of domains")
    parser.add_argument("--output-dir", default="output")
    parser.add_argument("--max-pages", type=int, help="pages per company")
    parser.add_argument("--no-llm", action="store_true", help="test crawling without an API key")
    parser.add_argument("--headed", action="store_true", help="show the browser window")
    parser.add_argument("--log-level", default="INFO", choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    args = parser.parse_args(argv)
    if not args.domains and not args.input:
        parser.error("provide --domains and/or --input")
    return args


def print_summary(results: list[CompanyResult], seconds: float) -> None:
    count = {s: sum(r.scraping_status == s for r in results) for s in ("success", "partial", "failed")}
    used = [r.usage for r in results if r.usage and r.usage.calls]
    tokens = [u.total_tokens for u in used]
    costs = [u.estimated_cost_usd for u in used]
    print("\n========== EXECUTION SUMMARY ==========")
    print(f"Domains processed : {len(results)}")
    print(f"Successful        : {count['success']}")
    print(f"Partial           : {count['partial']}")
    print(f"Failed            : {count['failed']}")
    print(f"Pages visited     : {sum(r.pages_visited for r in results)}")
    print(f"Processing time   : {seconds:.1f}s")
    for r in results:
        if r.usage:
            u = r.usage
            print(f"  {r.domain}: {u.provider}/{u.model} in={u.input_tokens} out={u.output_tokens} "
                  f"total={u.total_tokens} cost_usd={u.estimated_cost_usd}")
    print("Total tokens      : " + (str(sum(tokens)) if tokens and None not in tokens else "unavailable"))
    print("Estimated cost    : " + (f"${sum(costs):.6f}" if costs and None not in costs else "unavailable"))


async def run(args: argparse.Namespace) -> int:
    settings = Settings.from_env()
    settings.headless = not args.headed
    if args.max_pages:
        settings.max_pages = max(1, args.max_pages)
    provider = None if args.no_llm else create_provider(settings)

    domains, invalid = DomainAgent().run(args.domains, args.input)
    results = [CompanyResult(domain=raw, errors=[error]) for raw, error in invalid]
    for raw, error in invalid:
        log.error("%s", error)

    writer = OutputAgent(args.output_dir)
    finished: list[CompanyResult] = []

    def save(result: CompanyResult) -> None:
        finished.append(result)
        try:
            writer.write(results + finished)  # Save progress after every company.
        except OSError as exc:
            log.error("Could not save progress: %s", exc)

    started = time.monotonic()
    if domains:
        async with BrowserManager(settings) as browser:
            results_ordered = await Pipeline(settings, browser, provider).run(domains, save)
        results += results_ordered
    json_path, csv_path = writer.write(results)
    print_summary(results, time.monotonic() - started)
    print(f"Saved: {json_path} and {csv_path}")
    return 0 if any(r.scraping_status != "failed" for r in results) else 1


def main() -> int:
    args = parse_args()
    setup_logging(args.log_level)
    try:
        return asyncio.run(run(args))
    except (AgentError, ValueError, OSError) as exc:
        log.error("%s", exc)
        return 2
    except KeyboardInterrupt:
        log.warning("Interrupted; completed results were already saved")
        return 130


if __name__ == "__main__":
    sys.exit(main())
