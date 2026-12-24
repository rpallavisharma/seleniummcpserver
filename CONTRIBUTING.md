# Contributing

Contributions are welcome via pull requests from a fork.

1. Fork the repository and create a branch.
2. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and
   run `uv sync --locked` to install the project and development tools.
3. Make your change, then run:

   ```sh
   uv run --locked ruff check .
   uv run --locked ruff format --check .
   uv run --locked pytest
   ```

   Run `uv run --locked ruff format .` to format Python files. Generate local
   Python API documentation with:

   ```sh
   uv run --locked pdoc -o build/api selenium_mcp_server.server
   ```

   Open `build/api/selenium_mcp_server/server.html` in a browser. This documents
   the Python API; the README describes the MCP tools.
4. If dependencies change, update `uv.lock` with `uv lock` and include it in
   your pull request.
5. Open a pull request against `main`. All changes need review by a maintainer
   and passing checks before merging.

## License

This project is licensed under the Apache License 2.0. By submitting a
contribution, you agree it is licensed under the same terms (see section 5 of
the [LICENSE](LICENSE)).

## Security

Report vulnerabilities privately as described in [SECURITY.md](SECURITY.md).
