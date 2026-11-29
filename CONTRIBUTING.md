# Contributing

Thanks for your interest! Bug reports, ideas and pull requests are welcome.

## Reporting a bug

Please [open an issue](../../issues) with:

- the command you ran (replace your playlist IDs with placeholders if you like),
- what happened (the full output, with tokens or other secrets removed) and what you expected,
- your OS and Python version (`python --version`).

**Never paste the contents of `client_secret.json` or `youtube-token.json`.**

## Making a change

1. Fork the repository and create a branch from `main`.
2. Install it from source as described in the [README](README.md#1-install) (`pip install -e .`),
   plus the pinned test dependencies: `pip install -r src/requirements.txt`.
3. Make your change and **add or update tests** in `src/tests/`. The tests use the fake
   YouTube API in `src/tests/fake_youtube.py`. Extend it if your change needs an API call
   the fake does not support yet.
4. Run the tests:

   ```bash
   cd src/tests
   python -m unittest discover -s . -p "test_*.py"
   ```

5. Check the code with ruff (GitHub runs the same check on every push):

   ```bash
   pip install -r src/requirements-lint.txt
   ruff check .
   ```

6. Open a pull request that describes what changed and why.

## Code style

- Follow the style of the code around your change: `camelCase` names, small functions,
  and comments that explain *why* the code does something.
- Anything that changes a playlist must support `--dry-run` and must use the daily API quota
  sparingly. Read before you write, and skip the calls that would change nothing.
- If an error affects only one video, report it and go on with the others. If the quota
  error comes, stop the run (see `isQuotaError`).
- Keep the dependencies minimal. A new one goes into `pyproject.toml` (as a minimum version)
  and into `src/requirements.txt` (pinned, for the tests).

## License

By contributing, you agree that your contributions are licensed under the
[MIT License](LICENSE).
