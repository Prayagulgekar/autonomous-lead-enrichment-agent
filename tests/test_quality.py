"""Phone, email, title, evidence and LinkedIn matching rules."""
import pytest

from core.preprocessing import clean_html
from utils.quality import (classify_email, dedupe_products, linkedin_match, role_category,
                           supports, title_is_qualified, valid_phone, without_customers)


@pytest.mark.parametrize("number", ["+1234567890", "+1 (000) 000-0000", "+1 111 111 1111",
                                    "+1 415 555 0100", "+9876543210", "12345", "+1 800 CALL NOW"])
def test_invalid_phones(number):
    assert not valid_phone(number)


def test_phones_need_real_page_evidence():
    html = ("<p>Call sales: +91 80 4718 2635</p><p>Order id +44 20 7946 1836</p>"
            "<p>Phone format example: +44 20 8765 1029</p><pre>call +44 161 496 8273</pre>"
            '<input placeholder="Phone +44 113 496 2837"><a href="tel:+1234567890">x</a>')
    assert clean_html(html, "https://a.com").phones == ["+91 80 4718 2635"]


@pytest.mark.parametrize("email,group", [
    ("hello@a.com", "general_emails"), ("sales@a.com", "sales_emails"),
    ("support@a.com", "support_emails"), ("partners@a.com", "partnership_emails"),
    ("legal@a.com", "legal_emails"), ("privacy@a.com", "privacy_emails"),
    ("security@a.com", "security_emails"), ("jane@a.com", None), ("history@a.com", None)])
def test_email_classification(email, group):
    assert classify_email(email) == group


@pytest.mark.parametrize("title,role", [
    ("Co-Founder & CEO", "Founder"), ("Chief Technology Officer", "Executive"),
    ("COO", "Executive"), ("President", "Executive"), ("Vice President, Sales", "Leadership"),
    ("Head of Design", "Leadership"), ("Tech Lead", "Team Member"),
    ("Software Engineer", "Team Member"), ("Founding Engineer", "Team Member"),
    ("Executive Assistant to the CEO", "Team Member"), ("Founder's Associate", "Team Member"),
    ("Former CTO", None), ("Advisor", None)])
def test_leadership_classification(title, role):
    assert role_category(title) == role


def test_shortened_titles_are_not_accepted():
    assert title_is_qualified("jane doe former ceo", "ceo")
    assert title_is_qualified("jane doe vice president", "president")
    assert not title_is_qualified("jane doe ceo", "ceo")
    assert not title_is_qualified("jane doe vice president", "vice president")


def test_missing_evidence():
    page = "Acme builds rocket software for space teams."
    assert supports("rocket software", page)
    assert not supports("payment gateway", page)
    assert not supports("", page)


def test_linkedin_needs_name_and_current_company():
    def hit(slug, title, content=""):
        return {"url": f"https://www.linkedin.com/in/{slug}", "title": title, "content": content}

    good = hit("jane-doe", "Jane Doe - CEO - Acme | LinkedIn")
    assert linkedin_match([good], "Jane Doe", "Acme")[0].endswith("/in/jane-doe")
    for bad in (hit("x", "John Roe - Acme"), hit("x", "Jane Doe - Other Corp"),
                hit("x", "Jane Doe - Engineer", "Previously at Acme"),
                {"url": "https://linkedin.com/company/acme", "title": "Jane Doe Acme"}):
        assert linkedin_match([bad], "Jane Doe", "Acme") is None
    twin = hit("jane-doe-2", "Jane Doe - Acme")
    assert linkedin_match([good, twin], "Jane Doe", "Acme") is None  # ambiguous


@pytest.mark.parametrize("title", ["Chief Product & AI Officer", "Chief Product and AI Officer",
                                   "Chief Trust/Security Officer"])
def test_compound_chief_titles_are_executives(title):
    assert role_category(title) == "Executive"


@pytest.mark.parametrize("email", ["events@a.com", "support-events@a.com", "team.summit@a.com",
                                   "launchweek@a.com"])
def test_event_emails_are_separate(email):
    assert classify_email(email) == "event_emails"


def test_form_only_contact_page_yields_no_email():
    page = clean_html('<h1>Contact sales</h1><form><input placeholder="you@a.com">'
                      "<button>Send</button></form>", "https://a.com/contact")
    assert page.emails == []


def test_product_variants_are_merged_but_distinct_products_kept():
    items = ["Acme Auth", "Auth", "Database", "Vector Database", "Edge Functions", "Edge Function"]
    assert dedupe_products(items, "Acme") == ["Acme Auth", "Database", "Vector Database",
                                              "Edge Functions"]


def test_company_names_leave_generic_categories():
    values = ["Startups", "Globex", "Companies like Initech", "Developers"]
    assert without_customers(values, ["Globex", "Initech"]) == ["Startups", "Developers"]


def test_team_member_profile_needs_matching_title():
    result = {"url": "https://linkedin.com/in/bo-ray", "title": "Bo Ray - Acme | LinkedIn",
              "content": "Designer based in Pune"}
    assert linkedin_match([result], "Bo Ray", "Acme", "Designer", require_title=True)
    assert linkedin_match([result], "Bo Ray", "Acme", "Engineer", require_title=True) is None
