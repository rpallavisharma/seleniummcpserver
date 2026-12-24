# Selenium MCP Server: Now Available on PyPI

The Selenium MCP Server Python package lets an MCP client control a browser
using Selenium. It is now available on PyPI.

The server supports Chrome, Firefox, Edge, and Safari. This example uses
Firefox.

## 1. Install the package

Install Python 3.11 or later and Firefox. Create a virtual environment and
install the package:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install seleniummcpservercommunity
```

On Windows, use `python -m venv .venv` and activate it with
`.venv\Scripts\activate` instead.

## 2. Configure your MCP client

Add the following to your client's MCP configuration:

```json
{
  "mcpServers": {
    "selenium": {
      "command": "/absolute/path/to/venv/bin/python",
      "args": ["-m", "selenium_mcp_server"],
      "env": {
        "SELENIUM_BROWSER": "firefox",
        "SELENIUM_HEADLESS": "false"
      }
    }
  }
}
```

The path shown above is a placeholder, not a command you can use as-is. With
the virtual environment activated, run the following and copy the output into
the `command` field:

```sh
python -c "import sys; print(sys.executable)"
```

On Windows, escape each backslash as `\\` in JSON. In Claude Desktop, open
**Settings > Developer > Edit Config** and add the `selenium` entry inside the
existing `mcpServers` object.

Restart your MCP client after saving the configuration. The server communicates
over standard input/output and starts Firefox when the first browser tool is
called.

Firefox shows a browser window in this example. Set `SELENIUM_HEADLESS` to
`true` to run without one. Selenium Manager may need network access to obtain
GeckoDriver on first use; you can also use a compatible `geckodriver` on your
`PATH`.

To use another browser, change `SELENIUM_BROWSER` to `chrome`, `edge`, or
`safari` and install that browser. Safari requires macOS and does not support
headless mode.

## 3. Try it

Try asking your MCP client: **Open https://www.selenium.dev, report the page
title, and close the browser.**

![Claude Desktop using the Selenium integration to open selenium.dev in Firefox and select the Python code example.](selenium-claude-firefox.png)

Explore the project on [GitHub](https://github.com/rpallavisharma/seleniummcpserver).

Continuing the long-held tradition of Selenium people... here's the release of
`seleniummcpservercommunity` for the Selenium community on Christmas!
