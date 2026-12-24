"""Agent 7: write JSON and CSV files."""
from __future__ import annotations

import csv
import io
import json
import os
import re
from pathlib import Path

from core.schemas import CompanyResult

COLUMNS = ["domain", "company_name", "company_overview", "what_it_does", "products_services",
           "ideal_customer_profile", "target_customers", "business_types", "industries",
           "use_cases", "general_emails", "sales_emails", "support_emails", "partnership_emails",
           "phone_numbers", "contact_page", "leadership_team", "sources", "data_confidence_score",
           "scraping_status", "errors", "total_tokens", "estimated_cost_usd",
           "legal_emails", "privacy_emails", "security_emails", "team_members",
           "event_emails", "named_customers"]


def _cell(value: object) -> str:
    if isinstance(value, list):
        value = "; ".join(str(v) for v in value)
    text = "" if value is None else str(value)
    # Stop spreadsheet apps from running scraped text as a formula.
    return "'" + text if re.match(r"[=@\t\r]|[+-](?!\d)", text) else text


def to_row(result: CompanyResult) -> dict[str, str]:
    data = result.model_dump()
    flat = {**data, **data["target_audience"], **data["contact_points"], **(data["usage"] or {})}
    flat["sources"] = data["sources"]
    for column in ("leadership_team", "team_members"):
        flat[column] = [
            f"{p.name} ({p.job_title}) {p.linkedin_url or ''} [source: {p.source_url}]"
            for p in getattr(result, column)]
    return {column: _cell(flat.get(column)) for column in COLUMNS}


def _atomic_write(path: Path, content: str, encoding: str) -> None:
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(content, encoding=encoding, newline="")
    os.replace(temp, path)


class OutputAgent:
    def __init__(self, directory: str) -> None:
        self.directory = Path(directory)

    def write(self, results: list[CompanyResult]) -> tuple[Path, Path]:
        """Write output.json and output.csv atomically."""
        self.directory.mkdir(parents=True, exist_ok=True)
        json_path = self.directory / "output.json"
        csv_path = self.directory / "output.csv"
        payload = [r.model_dump(mode="json") for r in results]
        _atomic_write(json_path, json.dumps(payload, indent=2, ensure_ascii=False), "utf-8")
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(to_row(r) for r in results)
        _atomic_write(csv_path, buffer.getvalue(), "utf-8-sig")
        return json_path, csv_path
