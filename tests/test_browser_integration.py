import os
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest

from selenium_mcp_server.server import SeleniumBrowser


@pytest.fixture
def page_url(tmp_path):
    page = tmp_path / "browser_test.html"
    page.write_text(
        """<!doctype html>
<html>
  <head><title>Selenium integration</title></head>
  <body>
    <label for="message">Message</label>
    <input id="message">
    <button id="show-message" onclick="
      document.querySelector('#result').textContent =
        document.querySelector('#message').value
    ">Show message</button>
    <p id="result"></p>
  </body>
</html>
""",
        encoding="utf-8",
    )
    handler = partial(SimpleHTTPRequestHandler, directory=str(tmp_path))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/{page.name}"
        finally:
            server.shutdown()
            thread.join()


@pytest.mark.integration
def test_browser_navigation_and_interaction(page_url):
    browser = SeleniumBrowser(os.getenv("SELENIUM_BROWSER", "chrome"))
    try:
        browser.navigate(page_url)

        assert browser.title() == "Selenium integration"
        browser.type_text("id", "message", "works")
        browser.click("id", "show-message")
        assert "works" in browser.page_text()
    finally:
        browser.close()
