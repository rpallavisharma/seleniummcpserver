import json
import unittest
from dataclasses import dataclass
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
            self.browser.create_grid_session("chrome", {"platformName": "linux"}),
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

    def test_grid_endpoint_rejects_invalid_urls(self):
        for remote_url in ("ftp://grid:4444", "not-a-url"):
            with self.subTest(remote_url=remote_url):
                with patch.dict("os.environ", {"SELENIUM_REMOTE_URL": remote_url}):
                    with self.assertRaisesRegex(ValueError, "HTTP or HTTPS"):
                        self.browser.grid_status()

    def test_grid_nodes_rejects_graphql_errors_and_missing_nodes(self):
        with patch.dict("os.environ", {"SELENIUM_REMOTE_URL": "http://grid:4444"}):
            with patch.object(
                self.browser,
                "_grid_request",
                side_effect=[
                    {"errors": [{"message": "unavailable"}]},
                    {"data": {"grid": {}}},
                ],
            ):
                with self.assertRaisesRegex(RuntimeError, "GraphQL query failed"):
                    self.browser.grid_nodes()
                with self.assertRaisesRegex(RuntimeError, "nodes list"):
                    self.browser.grid_nodes()

    def test_grid_session_rejects_browser_name_in_extra_capabilities(self):
        with self.assertRaisesRegex(ValueError, "Set browserName"):
            self.browser.create_grid_session("chrome", {"browserName": "firefox"})

    @patch.dict("os.environ", {"SELENIUM_REMOTE_URL": "http://grid:4444"})
    def test_grid_session_requires_returned_session_id(self):
        with patch.object(
            self.browser,
            "_grid_request",
            return_value={"value": {"capabilities": {"browserName": "chrome"}}},
        ):
            with self.assertRaisesRegex(RuntimeError, "did not return a session ID"):
                self.browser.create_grid_session("chrome")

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
        self.driver.accessibility_snapshot.assert_called_once_with(
            interesting_only=False
        )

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
        shadow_element = (
            self.driver.find_element.return_value.shadow_root.find_element.return_value
        )

        result = self.browser.type_shadow_text(
            "css", "my-widget", "id", "query", "term"
        )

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

    @patch("selenium_mcp_server.server.locate_with")
    @patch("selenium_mcp_server.server.webdriver.Chrome")
    def test_relative_locator_supports_each_relation(self, chrome, locate):
        chrome.return_value = self.driver
        self.driver.find_elements.return_value = []
        relative = Mock()
        locate.return_value = relative
        anchor = self.driver.find_element.return_value
        relations = {
            "above": "above",
            "below": "below",
            "left": "to_left_of",
            "right": "to_right_of",
            "near": "near",
            "straight_above": "straight_above",
            "straight_below": "straight_below",
            "straight_left": "straight_left_of",
            "straight_right": "straight_right_of",
        }

        for relation, method_name in relations.items():
            with self.subTest(relation=relation):
                self.browser.find_relative_elements(
                    "tag", "button", relation, "id", "anchor", near_distance=25
                )
                relation_method = getattr(relative, method_name)
                expected_args = (anchor, 25) if relation == "near" else (anchor,)
                relation_method.assert_called_with(*expected_args)
                self.driver.find_elements.assert_called_with(relative)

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
        self.assertEqual(self.browser.set_window_position(30, 40), {"x": 30, "y": 40})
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

    def test_element_queries_and_basic_actions(self):
        self.browser._driver = self.driver
        element = self.driver.find_element.return_value
        element.get_attribute.return_value = "https://example.com"
        element.get_property.return_value = "value"
        element.value_of_css_property.return_value = "red"
        element.rect = {"x": 1, "y": 2, "width": 3, "height": 4}
        element.is_displayed.return_value = True
        element.is_enabled.return_value = True
        element.is_selected.return_value = False

        self.assertEqual(
            self.browser.element_attribute("id", "item", "href"), "https://example.com"
        )
        self.assertEqual(self.browser.element_property("id", "item", "value"), "value")
        self.assertEqual(self.browser.element_css_value("id", "item", "color"), "red")
        self.assertEqual(self.browser.element_rect("id", "item"), element.rect)
        self.assertEqual(
            self.browser.element_state("id", "item"),
            {"displayed": True, "enabled": True, "selected": False},
        )
        self.browser.submit("id", "item")
        self.browser.clear_element("id", "item")
        self.browser.press_key("id", "item", " enter ")
        element.get_attribute.assert_called_once_with("href")
        element.get_property.assert_called_once_with("value")
        element.value_of_css_property.assert_called_once_with("color")
        element.submit.assert_called_once()
        element.clear.assert_called_once()
        element.send_keys.assert_called_once_with(server.Keys.ENTER)
        with self.assertRaisesRegex(ValueError, "Unsupported key"):
            self.browser.press_key("id", "item", "invalid")

    def test_shadow_click_actions_and_scrolling(self):
        self.browser._driver = self.driver
        element = self.driver.find_element.return_value
        shadow = element.shadow_root.find_element.return_value
        self.browser.click_shadow_element("id", "host", "css", "button")
        shadow.click.assert_called_once()

        with patch("selenium_mcp_server.server.ActionChains") as actions:
            chain = actions.return_value
            self.browser.hover("id", "item")
            chain.move_to_element.assert_called_once_with(element)
            chain.move_to_element.return_value.perform.assert_called_once()
            self.browser.click_action("id", "item", "double")
            self.browser.click_action("id", "item", "right")
            chain.double_click.assert_called_once_with(element)
            chain.context_click.assert_called_once_with(element)
            self.assertEqual(chain.perform.call_count, 2)
            self.browser.drag_and_drop("id", "source", "id", "target")
            chain.drag_and_drop.assert_called_once_with(element, element)
            chain.drag_and_drop.return_value.perform.assert_called_once()

        self.browser.scroll_to_element("id", "item")
        self.browser.scroll_page(5, 10)
        self.assertEqual(
            self.driver.execute_script.call_args_list,
            [
                unittest.mock.call(
                    "arguments[0].scrollIntoView({block: 'center'});", element
                ),
                unittest.mock.call(
                    "window.scrollBy(arguments[0], arguments[1]);", 5, 10
                ),
            ],
        )
        self.driver.execute_script.return_value = 7
        self.assertEqual(self.browser.execute_script("return arguments[0]", [7]), 7)
        self.driver.execute_script.assert_called_with("return arguments[0]", 7)

    def test_waits_use_requested_condition_and_validate_timeout(self):
        self.browser._driver = self.driver
        with patch("selenium_mcp_server.server.WebDriverWait") as wait:
            with patch("selenium_mcp_server.server.EC") as conditions:
                self.browser.wait_for_element("id", "item", 3, True)
                conditions.visibility_of_element_located.assert_called_once_with(
                    (By.ID, "item")
                )
                wait.return_value.until.assert_called_with(
                    conditions.visibility_of_element_located.return_value
                )
                self.browser.wait_for_element("id", "item", 3, False)
                conditions.presence_of_element_located.assert_called_once_with(
                    (By.ID, "item")
                )
                wait.return_value.until.assert_called_with(
                    conditions.presence_of_element_located.return_value
                )
                self.browser.wait_for_title("Example", 3)
                wait.return_value.until.assert_called_with(
                    conditions.title_is.return_value
                )
                conditions.title_is.assert_called_once_with("Example")
                self.browser.wait_for_url("example", 3)
                wait.return_value.until.assert_called_with(
                    conditions.url_contains.return_value
                )
                conditions.url_contains.assert_called_once_with("example")
                wait.assert_called_with(self.driver, 3)
        for operation, args in (
            (self.browser.wait_for_element, ("id", "item")),
            (self.browser.wait_for_title, ("Example",)),
            (self.browser.wait_for_url, ("example",)),
        ):
            with self.subTest(operation=operation.__name__):
                with self.assertRaisesRegex(ValueError, "timeout"):
                    operation(*args, timeout=0)

    def test_windows_frames_and_alerts(self):
        self.browser._driver = self.driver
        self.driver.current_window_handle = "one"
        self.driver.window_handles = ["one", "two"]
        self.assertEqual(
            self.browser.window_handles(), {"current": "one", "handles": ["one", "two"]}
        )
        self.assertEqual(self.browser.open_window("tab", "https://example.com"), "one")
        self.driver.switch_to.new_window.assert_called_once_with("tab")
        self.driver.get.assert_called_once_with("https://example.com")
        self.assertIn("remaining window", self.browser.close_window())
        self.driver.switch_to.window.assert_called_once_with("two")
        self.browser.switch_frame("id", "frame")
        self.driver.switch_to.frame.assert_called_once_with(
            self.driver.find_element.return_value
        )
        self.browser.default_content()
        self.driver.switch_to.default_content.assert_called_once()
        alert = self.driver.switch_to.alert
        alert.text = "Continue?"
        self.assertEqual(self.browser.alert_text(), "Continue?")
        self.browser.handle_alert("accept", "yes")
        alert.send_keys.assert_called_once_with("yes")
        alert.accept.assert_called_once()
        self.browser.handle_alert("dismiss")
        alert.dismiss.assert_called_once()
        self.driver.window_handles = []
        self.assertEqual(
            self.browser.close_window(), "Closed last window; browser session ended"
        )
        self.assertIsNone(self.browser._driver)

    def test_cookies_and_window_commands(self):
        self.browser._driver = self.driver
        self.driver.get_cookies.return_value = [{"name": "n", "value": "v"}]
        self.assertEqual(self.browser.cookies(), [{"name": "n", "value": "v"}])
        self.browser.delete_cookie("n")
        self.browser.delete_cookie()
        self.driver.delete_cookie.assert_called_once_with("n")
        self.driver.delete_all_cookies.assert_called_once()
        self.browser.set_window_size(800, 600)
        self.driver.set_window_size.assert_called_once_with(800, 600)
        with self.assertRaisesRegex(ValueError, "positive"):
            self.browser.set_window_size(0, 600)
        self.browser.maximize_window()
        self.browser.fullscreen_window()
        self.driver.maximize_window.assert_called_once()
        self.driver.fullscreen_window.assert_called_once()

    def test_bidi_context_tree_and_grid_nodes(self):
        self.browser._driver = self.driver
        self.driver.capabilities = {"webSocketUrl": "ws://"}
        self.driver.browsing_context.get_tree.return_value = [{"context": "one"}]
        self.assertEqual(self.browser.bidi_context_tree(2), [{"context": "one"}])
        self.driver.browsing_context.get_tree.assert_called_once_with(max_depth=2)
        with self.assertRaisesRegex(ValueError, "max_depth"):
            self.browser.bidi_context_tree(21)
        with patch.object(
            self.browser, "_grid_nodes", return_value=[{"id": "node-1"}]
        ) as nodes:
            self.assertEqual(self.browser.grid_nodes(), [{"id": "node-1"}])
            nodes.assert_called_once()

    def test_bidi_context_tree_serializes_dataclasses_and_navigation_results(self):
        @dataclass
        class Context:
            context: str

        self.browser._driver = self.driver
        self.driver.capabilities = {"webSocketUrl": "ws://"}
        self.driver.browsing_context.get_tree.return_value = [Context("context-1")]
        self.assertEqual(
            self.browser.bidi_context_tree(),
            [{"context": "context-1"}],
        )

        self.driver.browsing_context.navigate.return_value = "navigation-1"
        self.assertEqual(
            self.browser.bidi_navigate("context-1", "https://example.com"),
            {"result": "navigation-1"},
        )

    @patch("selenium_mcp_server.server.Select")
    def test_select_option_by_index(self, select_class):
        self.browser._driver = self.driver

        self.assertEqual(
            self.browser.select_option("id", "country", index=2),
            "Selected option by index 2",
        )

        select_class.assert_called_once_with(self.driver.find_element.return_value)
        select_class.return_value.select_by_index.assert_called_once_with(2)

    def test_open_window_without_url_does_not_navigate(self):
        self.browser._driver = self.driver
        self.driver.current_window_handle = "new-tab"

        self.assertEqual(self.browser.open_window("tab"), "new-tab")

        self.driver.switch_to.new_window.assert_called_once_with("tab")
        self.driver.get.assert_not_called()


class MCPServerTests(unittest.IsolatedAsyncioTestCase):
    async def test_tool_returns_error_when_browser_operation_raises(self):
        with patch("selenium_mcp_server.server.browser", autospec=True) as browser:
            browser.navigate.side_effect = RuntimeError("navigation failed")
            async with Client(server.mcp) as client:
                with self.assertLogs(level="ERROR"):
                    result = await client.call_tool(
                        "navigate", {"url": "https://example.com"}
                    )

        self.assertTrue(result.is_error)
        self.assertEqual(result.content[0].text, "Error executing tool navigate")

    async def test_all_tools_dispatch_arguments_and_return_results(self):
        locator = {"strategy": "id", "selector": "item"}
        shadow = {
            "host_strategy": "css",
            "host_selector": "#host",
            "strategy": "id",
            "selector": "item",
        }
        cases = {
            "navigate": (
                "navigate",
                {"url": "https://example.com"},
                ("https://example.com",),
            ),
            "get_page_title": ("title", {}, ()),
            "get_page_text": ("page_text", {}, ()),
            "get_page_source": ("page_source", {"max_chars": 42}, (42,)),
            "get_accessibility_tree": (
                "accessibility_tree",
                {"interesting_only": False},
                (False,),
            ),
            "get_element_accessibility_tree": (
                "element_accessibility_tree",
                {**locator, "interesting_only": False},
                ("id", "item", False),
            ),
            "get_current_url": ("current_url", {}, ()),
            "navigate_history": ("navigate_history", {"direction": "back"}, ("back",)),
            "find_elements": (
                "find_elements",
                {**locator, "limit": 4},
                ("id", "item", 4),
            ),
            "get_element_attribute": (
                "element_attribute",
                {**locator, "attribute": "href"},
                ("id", "item", "href"),
            ),
            "get_element_property": (
                "element_property",
                {**locator, "name": "value"},
                ("id", "item", "value"),
            ),
            "get_element_css_value": (
                "element_css_value",
                {**locator, "property_name": "color"},
                ("id", "item", "color"),
            ),
            "get_element_rect": ("element_rect", locator, ("id", "item")),
            "take_element_screenshot": ("element_screenshot", locator, ("id", "item")),
            "get_element_state": ("element_state", locator, ("id", "item")),
            "find_shadow_element": (
                "shadow_element",
                shadow,
                ("css", "#host", "id", "item"),
            ),
            "click_shadow_element": (
                "click_shadow_element",
                shadow,
                ("css", "#host", "id", "item"),
            ),
            "type_shadow_text": (
                "type_shadow_text",
                {**shadow, "text": "hello", "clear": False},
                ("css", "#host", "id", "item", "hello", False),
            ),
            "find_relative_elements": (
                "find_relative_elements",
                {
                    **locator,
                    "relation": "near",
                    "anchor_strategy": "name",
                    "anchor_selector": "anchor",
                    "near_distance": 20,
                    "limit": 4,
                },
                ("id", "item", "near", "name", "anchor", 20, 4),
            ),
            "click_element": ("click", locator, ("id", "item")),
            "submit_element": ("submit", locator, ("id", "item")),
            "clear_element": ("clear_element", locator, ("id", "item")),
            "type_text": (
                "type_text",
                {**locator, "text": "hello", "clear": False},
                ("id", "item", "hello", False),
            ),
            "press_key": (
                "press_key",
                {**locator, "key": "ENTER"},
                ("id", "item", "ENTER"),
            ),
            "select_option": (
                "select_option",
                {**locator, "value": "choice"},
                ("id", "item", None, "choice", None),
            ),
            "hover_element": ("hover", locator, ("id", "item")),
            "click_action": (
                "click_action",
                {**locator, "action": "right"},
                ("id", "item", "right"),
            ),
            "drag_and_drop": (
                "drag_and_drop",
                {
                    "source_strategy": "id",
                    "source_selector": "a",
                    "target_strategy": "css",
                    "target_selector": "#b",
                },
                ("id", "a", "css", "#b"),
            ),
            "scroll_to_element": ("scroll_to_element", locator, ("id", "item")),
            "scroll_page": ("scroll_page", {"x": 12, "y": 34}, (12, 34)),
            "wait_for_element": (
                "wait_for_element",
                {**locator, "timeout": 3, "visible": False},
                ("id", "item", 3, False),
            ),
            "wait_for_title": (
                "wait_for_title",
                {"title": "Example", "timeout": 3},
                ("Example", 3),
            ),
            "wait_for_url": (
                "wait_for_url",
                {"url_fragment": "example", "timeout": 3},
                ("example", 3),
            ),
            "execute_javascript": (
                "execute_script",
                {"script": "return arguments[0]", "arguments": [7]},
                ("return arguments[0]", [7]),
            ),
            "execute_async_javascript": (
                "execute_async_script",
                {"script": "callback()", "arguments": [7], "timeout": 3},
                ("callback()", [7], 3),
            ),
            "get_active_element": ("active_element", {}, ()),
            "switch_to_parent_frame": ("parent_frame", {}, ()),
            "get_windows": ("window_handles", {}, ()),
            "open_window": (
                "open_window",
                {"window_type": "window", "url": "https://example.com"},
                ("window", "https://example.com"),
            ),
            "switch_window": ("switch_window", {"handle": "handle-1"}, ("handle-1",)),
            "close_window": ("close_window", {}, ()),
            "switch_frame": ("switch_frame", locator, ("id", "item")),
            "switch_to_default_content": ("default_content", {}, ()),
            "get_alert_text": ("alert_text", {}, ()),
            "handle_alert": (
                "handle_alert",
                {"action": "accept", "text": "hello"},
                ("accept", "hello"),
            ),
            "get_cookies": ("cookies", {}, ()),
            "add_cookie": (
                "add_cookie",
                {"cookie": {"name": "n", "value": "v"}},
                ({"name": "n", "value": "v"},),
            ),
            "delete_cookies": ("delete_cookie", {"name": "n"}, ("n",)),
            "set_window_size": (
                "set_window_size",
                {"width": 800, "height": 600},
                (800, 600),
            ),
            "get_window_position": ("window_position", {}, ()),
            "set_window_position": (
                "set_window_position",
                {"x": 12, "y": 34},
                (12, 34),
            ),
            "maximize_window": ("maximize_window", {}, ()),
            "fullscreen_window": ("fullscreen_window", {}, ()),
            "set_timeout": (
                "set_timeout",
                {"timeout_type": "script", "seconds": 3},
                ("script", 3),
            ),
            "get_bidi_status": ("bidi_status", {}, ()),
            "get_bidi_context_tree": ("bidi_context_tree", {"max_depth": 2}, (2,)),
            "get_bidi_user_contexts": ("bidi_user_contexts", {}, ()),
            "create_bidi_user_context": ("bidi_create_user_context", {}, ()),
            "remove_bidi_user_context": (
                "bidi_remove_user_context",
                {"user_context": "ctx"},
                ("ctx",),
            ),
            "bidi_navigate": (
                "bidi_navigate",
                {"context": "ctx", "url": "https://example.com"},
                ("ctx", "https://example.com"),
            ),
            "take_screenshot": ("screenshot", {}, ()),
            "close_browser": ("close", {}, ()),
            "get_grid_status": ("grid_status", {}, ()),
            "list_grid_nodes": ("grid_nodes", {}, ()),
            "get_grid_browser_availability": ("grid_browser_availability", {}, ()),
            "list_grid_sessions": ("grid_sessions", {}, ()),
            "create_grid_session": (
                "create_grid_session",
                {"browser_name": "chrome", "capabilities": {"platformName": "linux"}},
                ("chrome", {"platformName": "linux"}),
            ),
            "delete_grid_session": (
                "delete_grid_session",
                {"session_id": "session-1"},
                ("session-1",),
            ),
            "drain_grid_node": ("drain_grid_node", {"node_id": "node-1"}, ("node-1",)),
        }
        dict_tools = {
            "get_element_rect",
            "get_element_state",
            "find_shadow_element",
            "get_active_element",
            "get_windows",
            "get_window_position",
            "set_window_position",
            "get_bidi_status",
            "bidi_navigate",
            "get_grid_status",
            "get_grid_browser_availability",
            "create_grid_session",
        }
        list_tools = {
            "find_elements",
            "find_relative_elements",
            "get_cookies",
            "get_bidi_context_tree",
            "list_grid_nodes",
            "list_grid_sessions",
        }
        image_tools = {"take_screenshot", "take_element_screenshot"}

        with patch("selenium_mcp_server.server.browser", autospec=True) as browser:
            async with Client(server.mcp) as client:
                tools = await client.list_tools()
                self.assertEqual(set(cases), {tool.name for tool in tools.tools})
                for name, (method, arguments, expected_args) in cases.items():
                    with self.subTest(tool=name):
                        if name in image_tools:
                            expected = server.Image(data=b"image-png", format="png")
                        elif name in dict_tools:
                            expected = {"example": "value"}
                        elif name in list_tools:
                            expected = [{"example": "value"}]
                        elif name == "get_bidi_user_contexts":
                            expected = ["context-1"]
                        else:
                            expected = "example result"
                        target = getattr(browser, method)
                        target.reset_mock()
                        target.return_value = expected

                        result = await client.call_tool(name, arguments)

                        self.assertFalse(result.is_error, result.content)
                        target.assert_called_once_with(*expected_args)
                        if name in image_tools:
                            self.assertEqual(result.content[0].type, "image")
                            self.assertEqual(result.content[0].mime_type, "image/png")
                            self.assertEqual(result.content[0].data, "aW1hZ2UtcG5n")
                        elif result.structured_content is None:
                            self.assertEqual(result.content[0].type, "text")
                            actual = result.content[0].text
                            self.assertEqual(
                                json.loads(actual)
                                if isinstance(expected, dict)
                                else actual,
                                expected,
                            )
                        else:
                            self.assertEqual(
                                result.structured_content, {"result": expected}
                            )

    async def test_tool_defaults_and_invalid_arguments(self):
        with patch("selenium_mcp_server.server.browser", autospec=True) as browser:
            browser.open_window.return_value = "opened"
            async with Client(server.mcp) as client:
                result = await client.call_tool("open_window", {})
                self.assertFalse(result.is_error, result.content)
                browser.open_window.assert_called_once_with("tab", None)

                result = await client.call_tool(
                    "navigate_history", {"direction": "invalid"}
                )
                self.assertTrue(result.is_error)
                browser.navigate_history.assert_not_called()

                result = await client.call_tool("click_element", {"strategy": "id"})
                self.assertTrue(result.is_error)
                browser.click.assert_not_called()

    async def test_tools_are_exposed_and_return_text_and_images(self):
        driver = Mock()
        driver.title = "Example"
        driver.get_screenshot_as_png.return_value = b"page-png"
        driver.find_element.return_value.screenshot_as_png = b"element-png"

        with patch("selenium_mcp_server.server.browser", SeleniumBrowser("chrome")):
            with patch(
                "selenium_mcp_server.server.webdriver.Chrome", return_value=driver
            ):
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
                        "take_element_screenshot",
                        {"strategy": "id", "selector": "item"},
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
