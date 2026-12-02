import json
import unittest
from unittest.mock import Mock, patch

from mcp import Client
from selenium.common.exceptions import StaleElementReferenceException
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.accessibility_snapshot import AccessibilityNode

from selenium_mcp_server import server
from selenium_mcp_server.server import SeleniumBrowser


class SeleniumBrowserTests(unittest.TestCase):
    def setUp(self):
        self.browser = SeleniumBrowser()
        self.driver = Mock()
        self.driver.current_url = "https://example.com/"
        self.driver.title = "Example"
        self.driver.find_element.return_value = Mock(text="Example page")

    def _grid_response(self, payload):
        response = Mock()
        response.read.return_value = (
            json.dumps(payload).encode("utf-8") if payload is not None else b""
        )
        return response

    @patch("selenium_mcp_server.server.webdriver.Chrome")
    def test_navigate_starts_driver_lazily(self, chrome):
        chrome.return_value = self.driver
        self.browser = SeleniumBrowser("chrome")

        result = self.browser.navigate("https://example.com")

        self.assertEqual(result, "Navigated to https://example.com/")
        chrome.assert_called_once()
        self.assertTrue(chrome.call_args.kwargs["options"].enable_bidi)
        self.driver.get.assert_called_once_with("https://example.com")

    @patch("selenium_mcp_server.server.webdriver.Chrome")
    @patch("selenium_mcp_server.server.webdriver.Remote")
    @patch.dict("os.environ", {"SELENIUM_REMOTE_URL": "http://grid:4444"})
    def test_remote_url_starts_remote_driver(self, remote, chrome):
        remote.return_value = self.driver
        browser = SeleniumBrowser("chrome")

        self.assertEqual(browser.title(), "Example")

        remote.assert_called_once()
        self.assertEqual(
            remote.call_args.kwargs["command_executor"], "http://grid:4444"
        )
        self.assertTrue(remote.call_args.kwargs["options"].enable_bidi)
        chrome.assert_not_called()

    @patch.dict("os.environ", {"SELENIUM_REMOTE_URL": "http://grid:4444/wd/hub"})
    @patch("selenium_mcp_server.server.urlopen")
    def test_grid_status_uses_remote_url(self, urlopen):
        urlopen.return_value.__enter__.return_value = self._grid_response(
            {"value": {"ready": True}}
        )

        self.assertEqual(self.browser.grid_status(), {"value": {"ready": True}})

        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url, "http://grid:4444/wd/hub/status")
        self.assertEqual(request.get_method(), "GET")

    @patch.dict("os.environ", {"SELENIUM_REMOTE_URL": "http://grid:4444"})
    @patch("selenium_mcp_server.server.urlopen")
    def test_grid_browser_availability_and_sessions(self, urlopen):
        nodes = [
            {
                "id": "node-1",
                "status": "UP",
                "slots": [
                    {"stereotype": {"browserName": "chrome"}, "session": None},
                    {
                        "stereotype": {"browserName": "firefox"},
                        "session": {"id": "session-1"},
                    },
                ],
            },
            {
                "id": "node-2",
                "status": "DOWN",
                "slots": [{"stereotype": {"browserName": "chrome"}, "session": None}],
            },
        ]
        graphql_response = self._grid_response({"data": {"grid": {"nodes": nodes}}})
        urlopen.return_value.__enter__.return_value = graphql_response
        graphql_response.read.side_effect = [
            json.dumps({"data": {"grid": {"nodes": nodes}}}).encode("utf-8"),
            json.dumps({"data": {"grid": {"nodes": nodes}}}).encode("utf-8"),
        ]

        self.assertEqual(
            self.browser.grid_browser_availability(),
            {
                "chrome": {
                    "available": 1,
                    "busy": 0,
                    "unavailable": 1,
                    "total": 2,
                },
                "firefox": {
                    "available": 0,
                    "busy": 1,
                    "unavailable": 0,
                    "total": 1,
                },
            },
        )
        self.assertEqual(
            self.browser.grid_sessions(),
            [{"nodeId": "node-1", "id": "session-1"}],
        )

    @patch.dict("os.environ", {"SELENIUM_REMOTE_URL": "http://grid:4444"})
    @patch("selenium_mcp_server.server.urlopen")
    def test_grid_session_and_node_administration(self, urlopen):
        response = Mock()
        response.read.side_effect = [
            json.dumps(
                {
                    "value": {
                        "sessionId": "session-1",
                        "capabilities": {"browserName": "chrome"},
                    }
                }
            ).encode("utf-8"),
            b"",
            b"",
        ]
        urlopen.return_value.__enter__.return_value = response

        self.assertEqual(
            self.browser.create_grid_session(
                "chrome", {"platformName": "linux"}
            ),
            {
                "sessionId": "session-1",
                "capabilities": {"browserName": "chrome"},
            },
        )
        self.assertEqual(
            self.browser.delete_grid_session("session/1"),
            "Ended Grid session session/1",
        )
        self.assertEqual(
            self.browser.drain_grid_node("node/1"),
            "Started draining Grid node node/1",
        )

        requests = [call.args[0] for call in urlopen.call_args_list]
        self.assertEqual(
            [request.get_method() for request in requests],
            ["POST", "DELETE", "POST"],
        )
        self.assertEqual(
            [request.full_url for request in requests],
            [
                "http://grid:4444/session",
                "http://grid:4444/session/session%2F1",
                "http://grid:4444/se/grid/distributor/node/node%2F1/drain",
            ],
        )
        self.assertEqual(
            json.loads(requests[0].data),
            {
                "capabilities": {
                    "alwaysMatch": {
                        "browserName": "chrome",
                        "platformName": "linux",
                    }
                }
            },
        )

    def test_grid_tools_require_remote_url(self):
        with patch.dict("os.environ", {"SELENIUM_REMOTE_URL": ""}):
            with self.assertRaisesRegex(RuntimeError, "require SELENIUM_REMOTE_URL"):
                self.browser.grid_status()

    def test_grid_session_rejects_browser_name_in_extra_capabilities(self):
        with self.assertRaisesRegex(ValueError, "Set browserName"):
            self.browser.create_grid_session("chrome", {"browserName": "firefox"})

    @patch("selenium_mcp_server.server.webdriver.Safari")
    def test_safari_starts_without_headless_options(self, safari):
        safari.return_value = self.driver
        browser = SeleniumBrowser("safari")

        browser.title()

        safari.assert_called_once()

    @patch("selenium_mcp_server.server.webdriver.Edge")
    def test_edge_uses_headless_option_by_default(self, edge):
        edge.return_value = self.driver
        browser = SeleniumBrowser("edge")

        browser.title()

        options = edge.call_args.kwargs["options"]
        self.assertIn("--headless=new", options.arguments)

    @patch("selenium_mcp_server.server.webdriver.Firefox")
    def test_firefox_uses_headless_option_by_default(self, firefox):
        firefox.return_value = self.driver
        browser = SeleniumBrowser("firefox")

        browser.title()

        options = firefox.call_args.kwargs["options"]
        self.assertIn("-headless", options.arguments)

    def test_rejects_unsupported_browser(self):
        with self.assertRaisesRegex(ValueError, "Unsupported browser"):
            SeleniumBrowser("internet_explorer")

    @patch("selenium_mcp_server.server.webdriver.Chrome")
    def test_page_text_uses_body_element(self, chrome):
        chrome.return_value = self.driver

        self.assertEqual(self.browser.page_text(), "Example page")
        self.driver.find_element.assert_called_once_with(By.TAG_NAME, "body")

    @patch("selenium_mcp_server.server.webdriver.Chrome")
    def test_click_and_type_use_requested_locator(self, chrome):
        chrome.return_value = self.driver
        element = self.driver.find_element.return_value

        self.browser.click("id", "submit")
        self.browser.type_text("name", "query", "hello")

        self.assertEqual(
            self.driver.find_element.call_args_list,
            [unittest.mock.call(By.ID, "submit"), unittest.mock.call(By.NAME, "query")],
        )
        element.click.assert_called_once()
        element.clear.assert_called_once()
        element.send_keys.assert_called_once_with("hello")

    def test_rejects_unsupported_locator(self):
        with self.assertRaisesRegex(ValueError, "Unsupported locator strategy"):
            self.browser.click("invalid", "selector")

    @patch("selenium_mcp_server.server.webdriver.Chrome")
    def test_navigation_history_and_current_url(self, chrome):
        chrome.return_value = self.driver

        self.assertIn("Back to", self.browser.navigate_history("back"))
        self.assertIn("Forward to", self.browser.navigate_history("forward"))
        self.assertIn("Refresh to", self.browser.navigate_history("refresh"))
        self.assertEqual(self.browser.current_url(), "https://example.com/")
        self.driver.back.assert_called_once()
        self.driver.forward.assert_called_once()
        self.driver.refresh.assert_called_once()

    @patch("selenium_mcp_server.server.webdriver.Chrome")
    def test_page_source_is_capped(self, chrome):
        chrome.return_value = self.driver
        self.driver.page_source = "<html>content</html>"

        self.assertEqual(self.browser.page_source(7), "<html>c")
        with self.assertRaisesRegex(ValueError, "max_chars"):
            self.browser.page_source(0)

    @patch("selenium_mcp_server.server.webdriver.Chrome")
    def test_accessibility_tree_renders_page_snapshot(self, chrome):
        chrome.return_value = self.driver
        self.driver.accessibility_snapshot.return_value = AccessibilityNode(
            role="document",
            name="Example",
            children=[AccessibilityNode(role="button", name="Continue")],
        )

        self.assertEqual(
            self.browser.accessibility_tree(False),
            '- document "Example"\n  - button "Continue"',
        )
        self.driver.accessibility_snapshot.assert_called_once_with(interesting_only=False)

    @patch("selenium_mcp_server.server.webdriver.Chrome")
    def test_element_accessibility_tree_uses_locator(self, chrome):
        chrome.return_value = self.driver
        element = self.driver.find_element.return_value
        element.accessibility_snapshot.return_value = AccessibilityNode(
            role="button", name="Continue"
        )

        self.assertEqual(
            self.browser.element_accessibility_tree("css", "button"),
            '- button "Continue"',
        )
        self.driver.find_element.assert_called_once_with(By.CSS_SELECTOR, "button")
        element.accessibility_snapshot.assert_called_once_with(interesting_only=True)
        with self.assertRaisesRegex(ValueError, "Unsupported locator strategy"):
            self.browser.element_accessibility_tree("invalid", "button")

    @patch("selenium_mcp_server.server.webdriver.Chrome")
    def test_accessibility_snapshot_errors_propagate(self, chrome):
        chrome.return_value = self.driver
        self.driver.find_element.return_value.accessibility_snapshot.side_effect = (
            StaleElementReferenceException("stale root")
        )

        with self.assertRaises(StaleElementReferenceException):
            self.browser.element_accessibility_tree("id", "main")

    @patch("selenium_mcp_server.server.browser")
    def test_accessibility_tools_delegate_to_browser(self, browser):
        browser.accessibility_tree.return_value = "page"
        browser.element_accessibility_tree.return_value = "element"

        self.assertEqual(server.get_accessibility_tree(), "page")
        self.assertEqual(
            server.get_element_accessibility_tree("id", "main", False), "element"
        )
        browser.accessibility_tree.assert_called_once_with(True)
        browser.element_accessibility_tree.assert_called_once_with("id", "main", False)

    @patch("selenium_mcp_server.server.webdriver.Chrome")
    def test_find_elements_returns_element_state(self, chrome):
        chrome.return_value = self.driver
        element = Mock(
            tag_name="button",
            text="Continue",
        )
        element.is_displayed.return_value = True
        element.is_enabled.return_value = True
        element.is_selected.return_value = False
        self.driver.find_elements.return_value = [element]

        result = self.browser.find_elements("css", "button")

        self.driver.find_elements.assert_called_once_with(By.CSS_SELECTOR, "button")
        self.assertEqual(
            result,
            [
                {
                    "tag": "button",
                    "text": "Continue",
                    "displayed": True,
                    "enabled": True,
                    "selected": False,
                }
            ],
        )

    @patch("selenium_mcp_server.server.webdriver.Chrome")
    def test_select_option_requires_one_selector_mode(self, chrome):
        chrome.return_value = self.driver
        select_patcher = patch("selenium_mcp_server.server.Select")
        select = select_patcher.start()
        self.addCleanup(select_patcher.stop)

        with self.assertRaisesRegex(ValueError, "exactly one"):
            self.browser.select_option("id", "country")
        self.browser.select_option("id", "country", label="Canada")
        select.return_value.select_by_visible_text.assert_called_once_with("Canada")

    @patch("selenium_mcp_server.server.webdriver.Chrome")
    def test_window_switch_validates_handle(self, chrome):
        chrome.return_value = self.driver
        self.driver.window_handles = ["one", "two"]

        with self.assertRaisesRegex(ValueError, "Unknown window handle"):
            self.browser.switch_window("missing")
        self.assertEqual(self.browser.switch_window("two"), "Switched to window two")
        self.driver.switch_to.window.assert_called_once_with("two")

    @patch("selenium_mcp_server.server.webdriver.Chrome")
    def test_add_cookie_requires_name_and_value(self, chrome):
        chrome.return_value = self.driver

        with self.assertRaisesRegex(ValueError, "name and value"):
            self.browser.add_cookie({"name": "session"})
        self.assertEqual(
            self.browser.add_cookie({"name": "session", "value": "abc"}),
            "Added cookie 'session'",
        )
        self.driver.add_cookie.assert_called_once_with(
            {"name": "session", "value": "abc"}
        )

    @patch("selenium_mcp_server.server.webdriver.Chrome")
    def test_set_timeout_uses_matching_webdriver_command(self, chrome):
        chrome.return_value = self.driver

        self.browser.set_timeout("page_load", 15)

        self.driver.set_page_load_timeout.assert_called_once_with(15)

    @patch("selenium_mcp_server.server.webdriver.Chrome")
    def test_rejects_timeout_above_limit(self, chrome):
        chrome.return_value = self.driver

        with self.assertRaisesRegex(ValueError, "between 0 and 120"):
            self.browser.set_timeout("script", 121)

    @patch("selenium_mcp_server.server.webdriver.Chrome")
    def test_find_shadow_element_uses_host_shadow_root(self, chrome):
        chrome.return_value = self.driver
        shadow_element = Mock(tag_name="button", text="Continue")
        shadow_element.is_displayed.return_value = True
        shadow_element.is_enabled.return_value = True
        shadow_element.is_selected.return_value = False
        self.driver.find_element.return_value.shadow_root.find_element.return_value = (
            shadow_element
        )

        result = self.browser.shadow_element("id", "host", "css", "button")

        self.driver.find_element.return_value.shadow_root.find_element.assert_called_once_with(
            By.CSS_SELECTOR, "button"
        )
        self.assertEqual(result["tag"], "button")
        self.assertEqual(result["text"], "Continue")

    @patch("selenium_mcp_server.server.webdriver.Chrome")
    def test_type_shadow_text_clears_and_types(self, chrome):
        chrome.return_value = self.driver
        shadow_element = self.driver.find_element.return_value.shadow_root.find_element.return_value

        result = self.browser.type_shadow_text("css", "my-widget", "id", "query", "term")

        self.assertIn("shadow DOM", result)
        shadow_element.clear.assert_called_once()
        shadow_element.send_keys.assert_called_once_with("term")

    @patch("selenium_mcp_server.server.webdriver.Chrome")
    def test_relative_locator_queries_near_anchor(self, chrome):
        chrome.return_value = self.driver
        candidate = Mock(tag_name="button", text="Save")
        candidate.is_displayed.return_value = True
        candidate.is_enabled.return_value = True
        candidate.is_selected.return_value = False
        self.driver.find_elements.return_value = [candidate]

        result = self.browser.find_relative_elements(
            "tag", "button", "near", "id", "reference", near_distance=25
        )

        relative = self.driver.find_elements.call_args.args[0]
        self.assertEqual(relative.filters[0]["kind"], "near")
        self.assertEqual(relative.filters[0]["args"][1], 25)
        self.assertEqual(result[0]["text"], "Save")

    @patch("selenium_mcp_server.server.webdriver.Chrome")
    def test_execute_async_script_sets_timeout_and_passes_arguments(self, chrome):
        chrome.return_value = self.driver
        self.driver.execute_async_script.return_value = "done"

        result = self.browser.execute_async_script(
            "arguments[arguments.length - 1]('done')", ["value"], timeout=7
        )

        self.assertEqual(result, "done")
        self.driver.set_script_timeout.assert_called_once_with(7)
        self.driver.execute_async_script.assert_called_once_with(
            "arguments[arguments.length - 1]('done')", "value"
        )

    @patch("selenium_mcp_server.server.webdriver.Chrome")
    def test_active_element_and_parent_frame(self, chrome):
        chrome.return_value = self.driver
        active = self.driver.switch_to.active_element
        active.tag_name = "input"
        active.text = ""
        active.is_displayed.return_value = True
        active.is_enabled.return_value = True
        active.is_selected.return_value = False

        self.assertEqual(self.browser.active_element()["tag"], "input")
        self.assertEqual(self.browser.parent_frame(), "Switched to parent frame")
        self.driver.switch_to.parent_frame.assert_called_once()

    @patch("selenium_mcp_server.server.webdriver.Chrome")
    def test_window_position_get_and_set(self, chrome):
        chrome.return_value = self.driver
        self.driver.get_window_position.return_value = {"x": 1, "y": 2}
        self.driver.set_window_position.return_value = {"x": 30, "y": 40}

        self.assertEqual(self.browser.window_position(), {"x": 1, "y": 2})
        self.assertEqual(
            self.browser.set_window_position(30, 40), {"x": 30, "y": 40}
        )
        self.driver.set_window_position.assert_called_once_with(30, 40)

    @patch("selenium_mcp_server.server.webdriver.Chrome")
    def test_bidi_status_does_not_expose_websocket_url(self, chrome):
        chrome.return_value = self.driver
        self.driver.capabilities = {
            "browserName": "chrome",
            "webSocketUrl": "ws://localhost/private-session",
        }

        result = self.browser.bidi_status()

        self.assertEqual(result, {"browser": "chrome", "available": True})
        self.assertNotIn("webSocketUrl", result)

    @patch("selenium_mcp_server.server.webdriver.Chrome")
    def test_bidi_commands_require_bidi_capability(self, chrome):
        chrome.return_value = self.driver
        self.driver.capabilities = {"browserName": "chrome"}

        with self.assertRaisesRegex(RuntimeError, "BiDi is unavailable"):
            self.browser.bidi_user_contexts()

    @patch("selenium_mcp_server.server.webdriver.Chrome")
    def test_bidi_context_operations(self, chrome):
        chrome.return_value = self.driver
        self.driver.capabilities = {"browserName": "chrome", "webSocketUrl": "ws://"}
        self.driver.browser.get_user_contexts.return_value = ["default", "isolated"]
        self.driver.browser.create_user_context.return_value = "isolated"
        self.driver.browsing_context.navigate.return_value = {"navigation": "done"}

        self.assertEqual(self.browser.bidi_user_contexts(), ["default", "isolated"])
        self.assertEqual(self.browser.bidi_create_user_context(), "isolated")
        self.assertEqual(
            self.browser.bidi_navigate("context-1", "https://example.com"),
            {"navigation": "done"},
        )
        self.driver.browser.remove_user_context.assert_not_called()
        self.assertEqual(
            self.browser.bidi_remove_user_context("isolated"),
            "Removed BiDi user context isolated",
        )
        self.driver.browser.remove_user_context.assert_called_once_with("isolated")

    @patch("selenium_mcp_server.server.webdriver.Chrome")
    def test_close_quits_and_resets_driver(self, chrome):
        chrome.return_value = self.driver
        self.browser.title()

        self.assertEqual(self.browser.close(), "Browser closed")
        self.driver.quit.assert_called_once()
        self.assertIsNone(self.browser._driver)


class MCPServerTests(unittest.IsolatedAsyncioTestCase):
    async def test_tools_are_exposed_and_return_text_and_images(self):
        driver = Mock()
        driver.title = "Example"
        driver.get_screenshot_as_png.return_value = b"page-png"
        driver.find_element.return_value.screenshot_as_png = b"element-png"

        with patch("selenium_mcp_server.server.browser", SeleniumBrowser("chrome")):
            with patch("selenium_mcp_server.server.webdriver.Chrome", return_value=driver):
                async with Client(server.mcp) as client:
                    tools = await client.list_tools()
                    self.assertTrue(
                        {"get_page_title", "take_screenshot", "take_element_screenshot"}
                        <= {tool.name for tool in tools.tools}
                    )

                    title = await client.call_tool("get_page_title")
                    self.assertFalse(title.is_error)
                    self.assertEqual(title.content[0].text, "Example")

                    page = await client.call_tool("take_screenshot")
                    element = await client.call_tool(
                        "take_element_screenshot", {"strategy": "id", "selector": "item"}
                    )
                    for result, data in (
                        (page, "cGFnZS1wbmc="),
                        (element, "ZWxlbWVudC1wbmc="),
                    ):
                        self.assertFalse(result.is_error)
                        self.assertEqual(result.content[0].type, "image")
                        self.assertEqual(result.content[0].mime_type, "image/png")
                        self.assertEqual(result.content[0].data, data)


if __name__ == "__main__":
    unittest.main()
