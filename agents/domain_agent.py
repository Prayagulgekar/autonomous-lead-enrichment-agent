"""Agent 1: read and validate the requested domains."""
from __future__ import annotations

import json
from pathlib import Path

from utils.validators import prepare_domains


def load_domains_file(path: str) -> list[str]:
    """Accept either ["a.com"] or {"domains": ["a.com"]}."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read {path}: {exc}") from exc
    if isinstance(data, dict):
        data = data.get("domains")
    if not isinstance(data, list) or not all(isinstance(item, str) for item in data):
        raise ValueError(f"{path} must contain a list of domain strings")
    return data


class DomainAgent:
    def run(self, cli_domains: list[str], input_file: str | None
            ) -> tuple[list[str], list[tuple[str, str]]]:
        """Return (valid unique domains, invalid inputs with reasons)."""
        raw = list(cli_domains or [])
        if input_file:
            raw += load_domains_file(input_file)
        return prepare_domains(raw)
