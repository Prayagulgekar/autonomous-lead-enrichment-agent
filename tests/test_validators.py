import pytest

from utils.validators import normalize_domain, normalize_url, prepare_domains, same_site, url_key


@pytest.mark.parametrize("raw", ["postman.com", "https://www.Postman.com/pricing?a=1", " POSTMAN.COM. "])
def test_normalize_domain(raw):
    assert normalize_domain(raw) == "postman.com"


@pytest.mark.parametrize("raw", ["", "localhost", "not a domain", "127.0.0.1", "ftp://a.com",
                                 "-bad.com", "user@a.com"])
def test_invalid_domain(raw):
    with pytest.raises(ValueError):
        normalize_domain(raw)


def test_duplicates_and_invalid_are_separated():
    valid, invalid = prepare_domains(["vapi.ai", "https://www.vapi.ai/", "???", "supabase.com"])
    assert valid == ["vapi.ai", "supabase.com"]
    assert [raw for raw, _ in invalid] == ["???"]


def test_url_helpers():
    assert normalize_url("/about/?utm_source=x#team", "https://A.com/") == "https://a.com/about"
    assert normalize_url("javascript:void(0)", "https://a.com") is None
    assert same_site("https://docs.a.com/x", "a.com") and not same_site("https://evila.com", "a.com")
    assert url_key("https://www.a.com/About/") == url_key("http://a.com/about")
