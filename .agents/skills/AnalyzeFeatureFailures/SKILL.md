---
name: AnalyzeFeatureFailures
description: Fetch the last N GitHub Actions workflow runs (default 10), summarize failures into fails.md, audit nanolayer for root causes vs. downstream issues, propose and apply approved fixes with unit tests, and verify with pytest.
---

# Analyze Feature Failures

Use this skill to investigate recent CI/workflow failures (for example in `mamanakis/devcontainers-extra-features`), separate `nanolayer` bugs from downstream feature script issues, and implement verified fixes in this repository.

## Parameters

- **N**: Number of recent workflow runs to inspect. **Default: `10`** if the user does not specify `N`.
- **Target repo**: GitHub `owner/repo` to inspect. **Default: `mamanakis/devcontainers-extra-features`**.

## Step 1: Collect the Last N Runs & Write `fails.md`

1. Query the last `N` workflow runs via GitHub CLI (`gh api /repos/<owner>/<repo>/actions/runs?per_page=<N>` or `gh run list -R <owner>/<repo> -L <N>`).
2. For each failed run, inspect failed jobs and fetch their failure log snippets.
3. Group failures into clear root-cause categories (e.g., `InvokerException` / `install.sh` exit code 1, `HTTP Error 404`, `UnicodeEncodeError: 'idna'`, `npm error`, `APT` resolution/cleanup errors, shell errors).
4. Write or update `fails.md` at the repository root containing:
   - Run counts (total reviewed, succeeded, in progress, cancelled, failed).
   - Root-cause categories with affected features and representative error messages.
   - A markdown table of failed runs (`Run ID`, `Workflow`, `Created At`, `Failed Jobs`, `URL`).

## Step 2: Audit `nanolayer` Against `fails.md` (Propose First)

Do **not** edit source files yet. Inspect the relevant `nanolayer` modules and classify each failure category into one of three buckets:

1. **Already Implemented in `nanolayer`** — Confirm existing safeguards (e.g., `stderr` tail capture in `nanolayer/utils/invoker.py`, 401 unauthenticated fallback and rate-limit logging in `nanolayer/utils/github.py`, retry/backoff in `nanolayer/utils/http.py`).
2. **Actionable Fix in `nanolayer`** — Identify defensive hardening or bug fixes in `nanolayer` (e.g., URL/IDNA validation in `nanolayer/utils/http.py`, existence guards before copying `/var/lib/apt/lists` in `nanolayer/installers/apt_common.py`).
3. **Downstream / Upstream** — Note failures that belong in `devcontainers-extra-features` or upstream tools (e.g., stale 404 asset URLs, retired SDKMAN candidates, `npm` `EEXIST`/build errors, missing distro packages, feature `install.sh` bugs).

Present a concise summary table of findings, list the proposed changes, and ask the user for approval (and to add any needed read-only files to the chat).

## Step 3: Apply Approved Fixes & Add Unit Tests

Once the user approves:

1. Propose minimal, targeted *SEARCH/REPLACE* edits for the approved `nanolayer` files.
2. Add or update unit tests under `tests/` covering the new behavior and edge cases.
3. If a test module imports optional dependencies (such as `pydantic` via `nanolayer.utils.oci_registry`) that may be absent in lightweight environments, guard the import with `pytest.importorskip("pydantic")` so collection skips cleanly rather than erroring.

## Step 4: Verify & Clean Up

1. Run the new unit tests first (`pytest tests/utils/<new_test>.py`).
2. Run the non-integration utility suite (`pytest tests/utils -m "not integration"`).
3. Remove any temporary JSON/log files created during log inspection (e.g., `tmp_*.json`, `tmp_log_*.txt`).
4. Check `git status -s` and `git diff --stat`, then present a final summary of verified changes, already-implemented safeguards, and downstream items.
