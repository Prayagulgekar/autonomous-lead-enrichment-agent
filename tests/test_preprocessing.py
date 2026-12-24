from core.preprocessing import build_chunks, clean_html

HTML = """<html><head><title>Acme</title><style>.x{color:red}</style>
<script type="application/ld+json">{"@type":"Organization","name":"Acme Inc"}</script></head>
<body><nav><a href="/about">About</a>NavNoise</nav>
<main><h1>Build rockets</h1><p>Acme builds rockets.</p><p>Acme builds rockets.</p>
<div><h3>Jane Doe</h3><p>Chief Executive Officer</p>
<a href="https://linkedin.com/in/jane-doe?trk=1" aria-label="LinkedIn"></a></div>
<script>var secret = 1;</script><svg><text>vector</text></svg></main>
<div class="cookie-banner">Accept cookies</div>
<footer><a href="mailto:Sales@acme.com?subject=hi">Email us</a><a href="tel:+91 80 4718 2635">Call</a></footer>
</body></html>"""


def test_noise_removed_and_evidence_kept():
    page = clean_html(HTML, "https://acme.com/")
    assert "## Build rockets" in page.text and "Acme Inc" in page.text
    for noise in ("NavNoise", "secret", "color:red", "vector", "Accept cookies"):
        assert noise not in page.text
    assert page.text.count("Acme builds rockets.") == 1
    assert page.emails == ["sales@acme.com"]
    assert page.phones == ["+91 80 4718 2635"]
    assert page.linkedin_urls == ["https://linkedin.com/in/jane-doe"]
    assert ("https://acme.com/about", "About") in page.links


def test_empty_content():
    page = clean_html("", "https://acme.com/")
    assert page.text == "" and page.emails == []
    assert build_chunks([page], 1000, 5000) == []


def test_chunks_are_bounded_and_keep_sources():
    pages = [clean_html("".join(f"<p>page {n} line {i}</p>" for i in range(200)),
                        f"https://acme.com/{n}") for n in range(4)]
    chunks = build_chunks(pages, chunk_chars=2000, max_total=6000)
    assert len(chunks) > 1 and all(len(c) <= 2100 for c in chunks)
    assert all("=== SOURCE: https://acme.com/" in c for c in chunks)
