# Contributing

Use a separate branch. Describe the user-visible behavior, the smallest reproducible case and what you verified. Keep the upstream revision pinned unless the change explicitly targets compatibility.

## Local checks

```sh
make check
make lint
```

`make check` uses only the standard library, the macOS SDK and command line tools. On other platforms only portable tests run. For linting, install Ruff in an isolated developer environment. To measure coverage with the optional coverage package, use `PYTHONPATH=src python3 -m coverage run -m unittest discover -s tests` followed by `python3 -m coverage report`.

- Add a regression test that fails before a behavior change. Use synthetic OCR rows, generated pixel arrays and temporary directories. Never check in a screen capture or a real device profile.
- Keep `scripts/install.py` in preview mode by default. Test changes against a temporary home. Preserve unrelated entries in the Codex configuration.
- For input changes, test what happens if focus changes, a key release or reply is lost, the session is paused, or two calls race. A failed or uncertain submission must not cause a second submission.
- Keep skill instructions and tool schemas consistent. Verify real devices only with explicit permission. Device tests must never be part of the default offline suite.
- Run `make audit` on staged files before submitting. Inspect the diff yourself. The pattern scan is only one check.

See [testing](docs/testing.md) for real-device boundaries and [security](SECURITY.md) for sensitive reports.
