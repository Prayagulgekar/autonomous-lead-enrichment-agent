"""Pydantic models for LLM responses and final output."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class _LLMModel(BaseModel):
    """Lenient about extra keys and nulls, strict about types."""

    model_config = ConfigDict(extra="ignore")

    @field_validator("*", mode="before")
    @classmethod
    def _null_to_default(cls, value, info):
        if value is None:
            return cls.model_fields[info.field_name].get_default(call_default_factory=True)
        return value


class LLMLeader(_LLMModel):
    name: str = ""
    job_title: str = ""
    linkedin_url: str = ""
    source_url: str = ""


class LLMExtraction(_LLMModel):
    """Exactly what the LLM is asked to return."""

    company_name: str = ""
    company_overview: str = ""
    what_it_does: str = ""
    products_services: list[str] = Field(default_factory=list)
    ideal_customer_profile: str = ""
    target_customers: list[str] = Field(default_factory=list)
    business_types: list[str] = Field(default_factory=list)
    industries: list[str] = Field(default_factory=list)
    use_cases: list[str] = Field(default_factory=list)
    named_customers: list[str] = Field(default_factory=list)
    leadership_team: list[LLMLeader] = Field(default_factory=list)
    overview_sources: list[str] = Field(default_factory=list)
    products_sources: list[str] = Field(default_factory=list)
    audience_sources: list[str] = Field(default_factory=list)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class TargetAudience(_Strict):
    ideal_customer_profile: str | None = None
    target_customers: list[str] = Field(default_factory=list)
    business_types: list[str] = Field(default_factory=list)
    industries: list[str] = Field(default_factory=list)
    use_cases: list[str] = Field(default_factory=list)
    named_customers: list[str] = Field(default_factory=list)  # specific companies


class ContactPoints(_Strict):
    general_emails: list[str] = Field(default_factory=list)
    sales_emails: list[str] = Field(default_factory=list)
    support_emails: list[str] = Field(default_factory=list)
    partnership_emails: list[str] = Field(default_factory=list)
    legal_emails: list[str] = Field(default_factory=list)
    privacy_emails: list[str] = Field(default_factory=list)
    security_emails: list[str] = Field(default_factory=list)
    event_emails: list[str] = Field(default_factory=list)
    phone_numbers: list[str] = Field(default_factory=list)
    contact_page: str | None = None
    sources: list[str] = Field(default_factory=list)
    value_sources: dict[str, list[str]] = Field(default_factory=dict)  # email/phone -> pages


class Leader(_Strict):
    name: str = Field(min_length=2)
    job_title: str
    role: Literal["Founder", "Executive", "Leadership", "Team Member"]
    linkedin_url: str | None = None
    linkedin_source: Literal["company_website", "search_api"] | None = None
    source_url: str
    linkedin_evidence: str | None = None  # search result title, when found by search


class Usage(_Strict):
    provider: str
    model: str
    calls: int = 0
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    estimated_cost_usd: float | None = None
    note: str | None = None


class CompanyResult(_Strict):
    domain: str
    company_name: str | None = None
    company_overview: str | None = None
    what_it_does: str | None = None
    products_services: list[str] = Field(default_factory=list)
    target_audience: TargetAudience = Field(default_factory=TargetAudience)
    contact_points: ContactPoints = Field(default_factory=ContactPoints)
    leadership_team: list[Leader] = Field(default_factory=list)
    team_members: list[Leader] = Field(default_factory=list)  # verified non-leadership staff
    sources: list[str] = Field(default_factory=list)
    field_sources: dict[str, list[str]] = Field(default_factory=dict)
    data_confidence_score: float = Field(default=0.0, ge=0.0, le=1.0)
    scraping_status: Literal["success", "partial", "failed"] = "failed"
    pages_visited: int = Field(default=0, ge=0)
    errors: list[str] = Field(default_factory=list)
    usage: Usage | None = None
