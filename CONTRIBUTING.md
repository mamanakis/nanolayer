# Contributing to Nanolayer

Thanks for your interest in contributing!

## Development Setup

See [docs/architecture.md](docs/architecture.md), [MAINTAINING.md](MAINTAINING.md), and [SUPPORT.md](SUPPORT.md) for an overview of the repository layout, installer architecture, test tiers, lifecycle policy, and CI/CD workflows.

Use the included `.devcontainer` or a Linux environment with Python 3.12+:

```shell
python3 -m pip install -e ".[dev]"
```

## Checks Before Opening a Pull Request

Run the static checks, offline unit tests, and offline packaging checks locally (no Docker or network required):

```shell
python3 -m ruff check .
python3 -m mypy nanolayer tests scripts
python3 -m pytest -m "not (integration or packaging or binary)" -v
python3 -m pytest -m packaging -v tests/test_packaging.py
```

If your changes touch installers or container behavior, run the Docker-backed integration suite (requires Docker and `@devcontainers/cli`):

```shell
python3 -m pytest -m integration -v
```

## Pull Requests

- Keep changes focused and include or update tests where appropriate.
- Follow the existing code style (`ruff` / `mypy` clean).
- Fill out the pull request template with a brief summary and the tests you ran.
