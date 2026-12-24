# Selenium MCP Server 1.1.0: A stronger foundation

December 24, 2026

Selenium MCP Server 1.1.0 is available on PyPI. This release updates the MCP
dependency, expands the test suite, and improves the tools used to develop and
maintain the project.

## Python 3.11 or later is required

Version 1.1.0 requires Python 3.11 or later. **Python 3.10 is no longer
supported.** If your MCP client uses a Python 3.10 virtual environment, create
a new environment with Python 3.11 or later and update the executable path in
your client configuration.

The release also updates the pinned MCP dependency from 2.3.0 to 2.4.1.

## Install or upgrade

With Python 3.11 or later and your virtual environment activated, run:

```sh
python -m pip install --upgrade seleniummcpservercommunity==1.1.0
```

Restart your MCP client after upgrading. For a complete setup example, see the
[PyPI installation guide](blog-pypi.html).

## Broader automated testing

The test suite now exercises dispatch for all 69 registered MCP tools,
checking argument forwarding and responses. Additional tests cover browser
operations and error paths, including Selenium Grid and WebDriver BiDi.
These tests use mocks; they are not a substitute for testing against a real
browser or Grid.

CI runs the test suite on Linux and Windows with Python 3.11 through 3.15.

## A smoother contributor workflow

Contributors can use uv to install the project and its locked development
dependencies, pytest to run the tests, Ruff for linting and formatting, and
pdoc to generate Python API documentation. The commands are in the
[contributing guide](https://github.com/rpallavisharma/seleniummcpserver/blob/1.1.0/CONTRIBUTING.md).

See the [1.1.0 release notes](https://github.com/rpallavisharma/seleniummcpserver/releases/tag/1.1.0)
and the [PyPI package](https://pypi.org/project/seleniummcpservercommunity/1.1.0/)
for more details. Thanks to everyone who contributed to the release!

Special thanks to [Corey Goldberg](https://www.linkedin.com/in/cgoldberg/), a
longtime member of the Selenium team, for the great pull requests that helped
improve this project.
