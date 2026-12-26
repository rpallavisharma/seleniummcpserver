import os

import pytest

from selenium_mcp_server.server import SeleniumBrowser


@pytest.mark.integration
def test_browser_navigation_and_interaction(tmp_path):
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
    browser = SeleniumBrowser(os.getenv("SELENIUM_BROWSER", "chrome"))
    try:
        browser.navigate(page.as_uri())

        assert browser.title() == "Selenium integration"
        browser.type_text("id", "message", "works")
        browser.click("id", "show-message")
        assert "works" in browser.page_text()
    finally:
        browser.close()
