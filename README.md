# Selenium MCP Server

A Model Context Protocol (MCP) server that lets an MCP client control Chrome,
Firefox, Edge, or Safari through Selenium.

Browse the [documentation website](https://rpallavisharma.github.io/seleniummcpserver/) for a more visual guide.

For a step-by-step Claude Desktop setup, see the
[Claude Desktop tutorial](docs/claude-desktop.md).

Read the [Selenium MCP Server introduction](docs/blog-pypi.md) for a guide to
the PyPI package.

## Requirements

- Python 3.11 or later
- For local sessions, one supported browser installed: Google Chrome/Chromium,
  Mozilla Firefox, Microsoft Edge, or Safari on macOS
- Safari automation enabled in Safari's Develop menu on macOS
- Selenium Manager network access on first local use to obtain a compatible
  driver

## Install and run

After the package is published to PyPI, install and launch it with:

```sh
python -m pip install seleniummcpservercommunity
selenium-mcp-server
```

To run from a source checkout instead:

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m selenium_mcp_server
```

The server communicates over standard input/output using MCP stdio transport.
Configure your MCP client to launch `selenium-mcp-server` (or
`python -m selenium_mcp_server`). The browser starts on the first browser tool
call.

Set `SELENIUM_HEADLESS=false` to show the browser window. Headless mode is enabled
by default for Chrome, Firefox, and Edge. Safari does not support headless mode.

Set `SELENIUM_BROWSER` to `chrome`, `firefox`, `edge`, or `safari` to select the
browser; it defaults to `chrome`. WebDriver setup is handled by Selenium Manager
where supported. Safari requires macOS and Safari's built-in safaridriver.

To connect to Selenium Grid instead of launching a local browser, set
`SELENIUM_REMOTE_URL` to the Grid WebDriver URL, for example
`http://localhost:4444`. `SELENIUM_BROWSER` selects the browser requested from
the Grid, so it must match a browser available on a Grid node. When
`SELENIUM_REMOTE_URL` is unset or empty, the server uses a local browser.

## Tools

Navigation and page inspection:

- `navigate(url)`, `navigate_history(direction)`: open a URL or go `back`,
  `forward`, or `refresh`.
- `get_current_url()`, `get_page_title()`, `get_page_text()`,
  `get_page_source(max_chars=20000)`: inspect the current page. Source output is
  capped at 100,000 characters.
- `get_accessibility_tree(interesting_only=true)`: return a readable accessibility
  snapshot of the current browsing context and reachable child frames.
- `take_screenshot()`: return a PNG screenshot.

Elements and interactions:

- `find_elements(strategy, selector, limit=50)`: list matching elements and
  their tag, text, and displayed/enabled/selected state (limit 1–200).
- `find_shadow_element(host_strategy, host_selector, strategy, selector)`,
  `click_shadow_element(...)`, and `type_shadow_text(...)` locate or interact
  inside a host element's shadow root.
- `find_relative_elements(strategy, selector, relation, anchor_strategy,
  anchor_selector, near_distance=50, limit=50)`: locate elements above, below,
  left/right of, or near an anchor, including straight-line variants.
- `get_element_attribute(strategy, selector, attribute)` and
  `get_element_state(strategy, selector)`.
- `get_element_accessibility_tree(strategy, selector, interesting_only=true)`:
  return an accessibility snapshot of the first matching element's subtree.
- `get_element_property(strategy, selector, name)`,
  `get_element_css_value(strategy, selector, property_name)`,
  `get_element_rect(strategy, selector)`, and
  `take_element_screenshot(strategy, selector)`.
- `click_element(strategy, selector)`, `submit_element(strategy, selector)`,
  `clear_element(strategy, selector)`, and
  `type_text(strategy, selector, text, clear=true)`.
- `press_key(strategy, selector, key)`: send a supported key such as `ENTER`,
  `TAB`, `ESCAPE`, or an arrow key.
- `select_option(strategy, selector, label|value|index)`: select one option in a
  `<select>` element using exactly one of the three selection criteria.
- `hover_element(strategy, selector)`, `click_action(strategy, selector, action)`
  for double/right-click, `drag_and_drop(source_strategy,
  source_selector, target_strategy, target_selector)`,
  `scroll_to_element(strategy, selector)`, and `scroll_page(x=0, y=0)`.
- `wait_for_element(strategy, selector, timeout=10, visible=true)`: wait for
  presence or visibility; timeout is limited to 120 seconds.
- `wait_for_title(title, timeout=10)` and `wait_for_url(url_fragment, timeout=10)`.
- `execute_async_javascript(script, arguments, timeout=10)`: execute an async
  script that calls Selenium's final callback argument; timeout is capped at
  120 seconds.
- `get_active_element()` and `switch_to_parent_frame()`.

Browser context and controls:

- `get_windows()`, `open_window(window_type=tab, url)`, `switch_window(handle)`,
  and `close_window()`.
- `switch_frame(strategy, selector)` and `switch_to_default_content()`.
- `get_alert_text()` and `handle_alert(action, text)`: inspect or accept/dismiss
  alerts and enter text in prompts.
- `get_cookies()`, `add_cookie(cookie)`, and `delete_cookies(name)`.
- `set_window_size(width, height)`, `maximize_window()`, and
  `fullscreen_window()`, plus `get_window_position()` and
  `set_window_position(x, y)`.
- `set_timeout(timeout_type, seconds)`: configure `implicit`, `page_load`, or
  `script` timeout (0–120 seconds).
- `execute_javascript(script, arguments)`: execute JavaScript in the current
  page; arguments must be JSON-serializable.
- `get_bidi_status()`, `get_bidi_context_tree(max_depth=5)`,
  `bidi_navigate(context, url)`, `get_bidi_user_contexts()`,
  `create_bidi_user_context()`, and `remove_bidi_user_context(user_context)`.
  WebDriver BiDi is requested at session creation; the selected browser and
  driver must support the specific BiDi command.
- `close_browser()`: end the current browser session.

Selenium Grid tools (require `SELENIUM_REMOTE_URL`):

- `get_grid_status()`, `list_grid_nodes()`, `get_grid_browser_availability()`,
  and `list_grid_sessions()` inspect Grid health, nodes, available browser slots,
  and active sessions.
- `create_grid_session(browser_name, capabilities={})` creates a separate Grid
  session; it is not controlled by the browser interaction tools.
- `delete_grid_session(session_id)` ends a Grid session, and
  `drain_grid_node(node_id)` stops a node from accepting new sessions while
  existing sessions finish.

Supported locator strategies are `id`, `name`, `css`, `xpath`, `tag`, `class`,
`link_text`, and `partial_link_text`.

Accessibility snapshots are computed by Selenium from the DOM, not read from the
browser's native accessibility tree. Set `interesting_only=false` to include all
rendered elements. The text format omits element references, descriptions, and
URLs; use the existing locator-based tools for interactions. Snapshots can include
sensitive page text and form values.

## Test

Install the development dependencies with `uv sync --locked` first. The complete
suite includes a browser integration test and requires an installed
browser plus Selenium Manager network access to obtain a compatible driver.
It uses Chrome by default; set `SELENIUM_BROWSER` to `chrome`, `firefox`,
`edge`, or `safari` to test another browser. Missing browsers or drivers fail
the test rather than being skipped. The CI workflow runs the test against
Chrome, Firefox, Edge, and Safari on compatible runners.

```sh
uv run --locked pytest -v
```

To run only the real-browser test for a specific browser:

```sh
SELENIUM_BROWSER=firefox uv run --locked pytest -v -m integration
```

On Windows, set `SELENIUM_BROWSER` with PowerShell syntax:
`$env:SELENIUM_BROWSER = "edge"`.

## Publishing

PyPI publishing runs when a GitHub Release is published. Before the first
release, configure a PyPI Trusted Publisher for the `seleniummcpservercommunity` project
with owner `rpallavisharma`, repository `seleniummcpserver`, workflow
`publish.yml`, and environment `pypi`. If the project does not
exist yet, create a pending publisher in PyPI. Bump the version in
`pyproject.toml` to match the release tag before publishing it.
