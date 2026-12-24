import csv
import json

import pytest
from pydantic import ValidationError

from agents.output_agent import OutputAgent
from agents.validation_agent import confidence, verify_leaders
from core.preprocessing import CleanPage
from core.schemas import CompanyResult, Leader, LLMExtraction, LLMLeader


def test_score_range_and_types_are_enforced():
    with pytest.raises(ValidationError):
        CompanyResult(domain="a.com", data_confidence_score=1.5)
    with pytest.raises(ValidationError):
        LLMExtraction.model_validate({"products_services": "not a list"})
    assert LLMExtraction.model_validate({"company_name": None}).company_name == ""


def test_invented_people_and_profiles_are_dropped():
    url = "https://a.com/team"
    page = CleanPage(url=url, text="Jane Doe\nChief Executive Officer",
                     linkedin_urls=["https://linkedin.com/in/jane-doe"])
    data = LLMExtraction(leadership_team=[
        LLMLeader(name="Jane Doe", job_title="Chief Executive Officer", source_url=url,
                  linkedin_url="https://linkedin.com/in/made-up"),
        LLMLeader(name="John Ghost", job_title="CTO", source_url=url)])
    leaders = verify_leaders(data, [page])
    assert [(p.name, p.role, p.linkedin_url) for p in leaders] == [("Jane Doe", "Executive", None)]


def test_confidence_is_low_without_evidence():
    assert confidence(CompanyResult(domain="a.com"), {}) == 0.0


def test_json_and_csv_generation(tmp_path):
    result = CompanyResult(domain="a.com", company_name="=HYPERLINK(1)",
                           products_services=["API", "SDK"], leadership_team=[
                               Leader(name="Jane Doe", job_title="CEO", role="Executive",
                                      source_url="https://a.com/team")])
    json_path, csv_path = OutputAgent(str(tmp_path)).write([result])
    assert json.loads(json_path.read_text(encoding="utf-8"))[0]["domain"] == "a.com"
    with csv_path.open(encoding="utf-8-sig", newline="") as handle:
        row = next(csv.DictReader(handle))
    assert row["products_services"] == "API; SDK"
    assert row["company_name"].startswith("'=")
    assert "Jane Doe (CEO)" in row["leadership_team"]


def test_neighbours_title_and_outside_employers_are_rejected():
    url = "https://a.com/team"
    page = CleanPage(url=url, text="Jane Doe\nCEO\nJohn Smith\nCTO")
    claims = [("Jane Doe", "CEO"), ("John Smith", "CTO"), ("Jane Doe", "CTO"),
              ("John Smith", "CEO"), ("John Smith", "CTO at OtherCo")]
    data = LLMExtraction(company_name="Acme", leadership_team=[
        LLMLeader(name=n, job_title=t, source_url=url) for n, t in claims])
    assert [(p.name, p.job_title) for p in verify_leaders(data, [page])] == claims[:2]
