"""Source attribution and confidence on the Pydantic models."""
from agents.enrichment_agent import collect_contacts
from agents.validation_agent import ValidationAgent, confidence
from core.preprocessing import CleanPage
from core.schemas import CompanyResult, LLMExtraction, LLMLeader

URL = "https://a.com/about"


def test_unsupported_claims_get_no_source_and_are_removed():
    page = CleanPage(url=URL, text="Acme\nAcme builds rocket software.\nJane Doe\nCEO\nBo Ray\nEngineer")
    data = LLMExtraction(
        company_name="Acme", company_overview="A payments processor for banks.",
        overview_sources=[URL], products_services=["rocket software", "Payment Gateway"],
        leadership_team=[LLMLeader(name="Bo Ray", job_title="Engineer", source_url=URL),
                         LLMLeader(name="Jane Doe", job_title="CEO", source_url=URL)])
    result = CompanyResult(domain="a.com")
    assert ValidationAgent().run("a.com", data, [page], result) is True
    assert result.products_services == ["rocket software"]
    assert "company_overview" not in result.field_sources
    assert [p.name for p in result.leadership_team] == ["Jane Doe"]
    assert [p.name for p in result.team_members] == ["Bo Ray"]
    assert confidence(result, {}, True) <= 0.5


def test_each_contact_value_has_its_source():
    page = CleanPage(url=URL, emails=["legal@a.com"], phones=["+91 80 4718 2635"])
    contacts = collect_contacts("a.com", [page], {})
    assert contacts.general_emails == [] and contacts.legal_emails == ["legal@a.com"]
    assert contacts.value_sources == {"legal@a.com": [URL], "+91 80 4718 2635": [URL]}


def test_customers_are_separated_and_sourced():
    page = CleanPage(url=URL, text="Acme\nBuilt for startups in healthcare.\nTrusted by Globex")
    data = LLMExtraction(company_name="Acme", business_types=["startups"],
                         industries=["healthcare"], target_customers=["Globex"],
                         named_customers=["Globex", "Unlisted Corp"])
    result = CompanyResult(domain="a.com")
    ValidationAgent().run("a.com", data, [page], result)
    assert result.target_audience.named_customers == ["Globex"]
    assert result.target_audience.target_customers == []
    assert result.field_sources["industries"] == [URL]
    assert "use_cases" not in result.field_sources


def test_failed_linkedin_search_does_not_lower_confidence():
    result = CompanyResult(domain="a.com", company_name="Acme", company_overview="x",
                           field_sources={"company_name": [URL], "company_overview": [URL]})
    before = confidence(result, {})
    result.errors = ["Search enrichment failed: HTTPError"]
    assert confidence(result, {}) == before
