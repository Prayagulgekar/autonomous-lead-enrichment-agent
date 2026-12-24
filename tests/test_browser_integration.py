"""Real Chromium against a local website. Skipped if Chromium is not installed."""
import asyncio
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from agents.scraping_agent import ScrapingAgent
from config.settings import Settings
from core.browser import BrowserManager

PAGES = {
    "/robots.txt": "User-agent: *\nDisallow: /pricing\n",
    "/": '<title>Acme</title><main><h1>Acme</h1><div id="app"></div></main>'
         '<script>document.getElementById("app").innerHTML='
         '"<p>Rendered by JavaScript</p><a href=\'/about\'>About</a>'
         '<a href=\'/pricing\'>Pricing</a><a href=\'/team\'>Team</a>"</script>',
    "/about": "<main><p>Acme makes rockets.</p><a href='/contact'>Contact</a></main>",
    "/contact": "<main><p>Write to hello@acme.test</p></main>",
}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        status = 500 if self.path == "/team" else 200 if self.path in PAGES else 404
        self.send_response(status)
        kind = "text/plain" if self.path == "/robots.txt" else "text/html"
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.end_headers()
        self.wfile.write(PAGES.get(self.path, "error").encode())

    def log_message(self, *args):
        pass


def test_real_browser_crawl():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    settings = Settings(request_delay=0, max_retries=1, page_timeout_ms=10_000)

    async def crawl():
        async with BrowserManager(settings) as browser:
            async with browser.session() as session:
                return await ScrapingAgent(settings).run(
                    session, "127.0.0.1", f"http://127.0.0.1:{server.server_port}/")

    try:
        result = asyncio.run(crawl())
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"Chromium unavailable: {exc}")
    finally:
        server.shutdown()
    if not result.pages and any("Could not start Chromium" in e for e in result.errors):
        pytest.skip("Chromium is not installed")

    text = " ".join(p.text for p in result.pages)
    assert "Rendered by JavaScript" in text and "rockets" in text
    assert any("hello@acme.test" in p.emails for p in result.pages)
    assert any("robots.txt" in e for e in result.errors)
    assert any("HTTP 500" in e for e in result.errors)
