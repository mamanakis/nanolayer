#!/usr/bin/env python3
"""Check Python and Linux distro targets against endoflife.date and apply safe upgrades."""

import argparse
import http.client
import json
import sys
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

ENDOFLIFE_API_TEMPLATE = "https://endoflife.date/api/{product}.json"
DEFAULT_TIMEOUT_SECONDS = 20.0
DEFAULT_MAX_RETRIES = 3
DEFAULT_BACKOFF_SECONDS = 0.5
RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})


@dataclass
class TargetCheckResult:
    name: str
    product: str
    cycle: str
    status: str
    eol: str
    days_remaining: int | None
    recommended_cycle: str | None = None
    upgraded_image: str | None = None
    note: str = ""


def _parse_version_tuple(cycle: str) -> tuple[int, ...] | None:
    parts = cycle.strip().split(".")
    if not parts or any(not p.isdigit() for p in parts):
        return None
    return tuple(int(p) for p in parts)


def _evaluate_eol(
    raw_eol: Any, today: date, warn_days: int
) -> tuple[str, str, int | None]:
    if raw_eol is False:
        return ("active", "supported", None)
    if raw_eol is True:
        return ("eol", "true", -1)
    if isinstance(raw_eol, str):
        try:
            eol_date = date.fromisoformat(raw_eol)
        except ValueError:
            return ("unknown", raw_eol, None)
        days_left = (eol_date - today).days
        if days_left <= 0:
            return ("eol", raw_eol, days_left)
        if days_left <= warn_days:
            return ("approaching_eol", raw_eol, days_left)
        return ("active", raw_eol, days_left)
    return ("unknown", str(raw_eol), None)


def fetch_product_cycles(
    product: str,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    *,
    max_retries: int = DEFAULT_MAX_RETRIES,
    backoff_seconds: float = DEFAULT_BACKOFF_SECONDS,
) -> list[dict[str, Any]]:
    url = ENDOFLIFE_API_TEMPLATE.format(product=product)
    req = urllib.request.Request(
        url=url,
        headers={
            "Accept": "application/json",
            "User-Agent": "nanolayer-lifecycle-watch",
        },
    )
    payload: Any = None
    for attempt in range(max_retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:  # nosec B310
                payload = json.loads(resp.read().decode("utf-8"))
            break
        except urllib.error.HTTPError as exc:
            if exc.code not in RETRYABLE_STATUS_CODES or attempt == max_retries:
                raise
            exc.close()
            time.sleep(backoff_seconds * (2**attempt))
        except (
            urllib.error.URLError,
            TimeoutError,
            ConnectionError,
            http.client.HTTPException,
        ):
            if attempt == max_retries:
                raise
            time.sleep(backoff_seconds * (2**attempt))

    if not isinstance(payload, list):
        raise ValueError(f"Unexpected response format for {product!r}")
    return [item for item in payload if isinstance(item, dict)]


def _select_newer_cycle(
    current_cycle: str,
    cycles_data: list[dict[str, Any]],
    *,
    lts_only: bool,
    today: date,
    warn_days: int,
) -> dict[str, Any] | None:
    current_ver = _parse_version_tuple(current_cycle)
    if current_ver is None:
        return None

    candidates: list[tuple[tuple[int, ...], dict[str, Any]]] = []
    for entry in cycles_data:
        cand_cycle = str(entry.get("cycle", "")).strip()
        cand_ver = _parse_version_tuple(cand_cycle)
        if cand_ver is None or cand_ver <= current_ver:
            continue
        if lts_only and not bool(entry.get("lts", False)):
            continue
        status, _, _ = _evaluate_eol(entry.get("eol"), today, warn_days)
        if status != "active":
            continue
        candidates.append((cand_ver, entry))

    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0])
    return candidates[-1][1]


def _render_image(template: str, entry: dict[str, Any]) -> str | None:
    cycle = str(entry.get("cycle", "")).strip()
    codename_raw = str(entry.get("codename", "")).strip()
    codename_first = codename_raw.split()[0].lower() if codename_raw else ""
    if "{codename_lower}" in template and not codename_first:
        return None
    return template.format(cycle=cycle, codename_lower=codename_first)


def _write_lf_text(path: Path, content: str) -> None:
    normalized = content.replace("\r\n", "\n")
    path.write_bytes(normalized.encode("utf-8"))


def find_target_drift(repo_root: Path, manifest: dict[str, Any]) -> dict[str, list[str]]:
    drift: dict[str, list[str]] = {}
    for name, cfg in manifest.get("containers", {}).items():
        for rel_file in cfg.get("sync_files", []):
            target = repo_root / rel_file
            if not target.is_file() or cfg["image"] not in target.read_text(encoding="utf-8"):
                drift.setdefault(name, []).append(rel_file)
    return drift


def run_lifecycle_check(
    repo_root: Path,
    manifest_path: Path,
    *,
    today: date | None = None,
    warn_days_override: int | None = None,
    apply_upgrades: bool = False,
    upgrade_newer: bool = False,
    fetcher: Any = None,
) -> dict[str, Any]:
    effective_today = today or datetime.now(timezone.utc).date()
    effective_fetcher = fetcher if fetcher is not None else fetch_product_cycles
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    warn_days = (
        warn_days_override
        if warn_days_override is not None
        else int(manifest.get("policy", {}).get("warn_days_before_eol", 90))
    )

    cache: dict[str, list[dict[str, Any]]] = {}

    def _get_cycles(product: str) -> list[dict[str, Any]]:
        if product not in cache:
            cache[product] = effective_fetcher(product)
        return cache[product]

    results: list[TargetCheckResult] = []
    upgraded: list[dict[str, str]] = []
    alerts: list[dict[str, str]] = []
    manifest_dirty = False
    drift = find_target_drift(repo_root, manifest)
    for target, paths in drift.items():
        alerts.append(
            {
                "target": target,
                "status": "drift",
                "eol": "unknown",
                "recommendation": f"Restore manifest image in: {', '.join(paths)}",
            }
        )

    py_cfg = manifest.get("python", {})
    py_product = str(py_cfg.get("product", "python"))
    py_cycles_data = _get_cycles(py_product)
    py_by_cycle = {str(item.get("cycle")): item for item in py_cycles_data}
    tracked_py_cycles: list[str] = list(py_cfg.get("cycles", []))

    for py_cycle in tracked_py_cycles:
        entry = py_by_cycle.get(py_cycle)
        if entry is None:
            res = TargetCheckResult(
                name=f"python:{py_cycle}",
                product=py_product,
                cycle=py_cycle,
                status="unknown",
                eol="unknown",
                days_remaining=None,
                note="Cycle not found in endoflife.date response",
            )
        else:
            status, eol_str, days_left = _evaluate_eol(
                entry.get("eol"), effective_today, warn_days
            )
            newer = _select_newer_cycle(
                tracked_py_cycles[-1],
                py_cycles_data,
                lts_only=False,
                today=effective_today,
                warn_days=warn_days,
            )
            rec_cycle = str(newer["cycle"]) if newer is not None else None
            res = TargetCheckResult(
                name=f"python:{py_cycle}",
                product=py_product,
                cycle=py_cycle,
                status=status,
                eol=eol_str,
                days_remaining=days_left,
                recommended_cycle=rec_cycle,
            )
            if status in ("eol", "approaching_eol"):
                alerts.append(
                    {
                        "target": f"python:{py_cycle}",
                        "status": status,
                        "eol": eol_str,
                        "recommendation": (
                            f"Review Python {py_cycle} support window"
                            + (f" (newest stable: {rec_cycle})" if rec_cycle else "")
                        ),
                    }
                )
        if res.status == "unknown":
            alerts.append(
                {
                    "target": res.name,
                    "status": res.status,
                    "eol": res.eol,
                    "recommendation": res.note or "Verify lifecycle data for this Python cycle",
                }
            )
        results.append(res)

    containers: dict[str, dict[str, Any]] = manifest.get("containers", {})
    for name, cfg in containers.items():
        product = str(cfg["product"])
        cycle = str(cfg["cycle"])
        lts_only = bool(cfg.get("lts_only", False))
        old_image = str(cfg["image"])
        template = str(cfg["image_template"])
        sync_files = [str(p) for p in cfg.get("sync_files", [])]

        cycles_data = _get_cycles(product)
        by_cycle = {str(item.get("cycle")): item for item in cycles_data}
        entry = by_cycle.get(cycle)

        if entry is None:
            status, eol_str, days_left = ("unknown", "unknown", None)
        else:
            status, eol_str, days_left = _evaluate_eol(
                entry.get("eol"), effective_today, warn_days
            )

        newer_entry = _select_newer_cycle(
            cycle,
            cycles_data,
            lts_only=lts_only,
            today=effective_today,
            warn_days=warn_days,
        )
        rec_cycle = str(newer_entry["cycle"]) if newer_entry is not None else None
        should_upgrade = status in ("eol", "approaching_eol") or (
            upgrade_newer and newer_entry is not None
        )

        new_image: str | None = None
        note = ""
        if should_upgrade and newer_entry is not None:
            rendered = _render_image(template, newer_entry)
            if rendered is not None and rendered != old_image:
                new_image = rendered
                if apply_upgrades and not drift:
                    cfg["cycle"] = rec_cycle
                    codename_raw = str(newer_entry.get("codename", "")).strip()
                    if codename_raw and "codename" in cfg:
                        cfg["codename"] = codename_raw.split()[0].lower()
                    cfg["image"] = new_image
                    manifest_dirty = True
                    for rel_file in sync_files:
                        target_file = repo_root / rel_file
                        text = target_file.read_text(encoding="utf-8")
                        _write_lf_text(target_file, text.replace(old_image, new_image))
                    upgraded.append(
                        {
                            "target": name,
                            "from_image": old_image,
                            "to_image": new_image,
                            "from_cycle": cycle,
                            "to_cycle": str(rec_cycle),
                        }
                    )
                    note = f"Upgraded {old_image} -> {new_image}"
                else:
                    note = f"Upgrade available: {old_image} -> {new_image}"
            elif rendered is None:
                note = "Newer cycle found but missing codename metadata for template"

        applied = apply_upgrades and not drift and new_image is not None
        if status in ("eol", "approaching_eol", "unknown") and not applied:
            alerts.append(
                {
                    "target": name,
                    "status": status,
                    "eol": eol_str,
                    "recommendation": note or f"Verify lifecycle data or update {old_image}",
                }
            )

        results.append(
            TargetCheckResult(
                name=name,
                product=product,
                cycle=cycle,
                status=status,
                eol=eol_str,
                days_remaining=days_left,
                recommended_cycle=rec_cycle,
                upgraded_image=new_image if applied else None,
                note=note,
            )
        )

    if apply_upgrades and manifest_dirty:
        _write_lf_text(manifest_path, json.dumps(manifest, indent=2) + "\n")

    overall = "healthy"
    if upgraded:
        overall = "upgraded"
    if alerts:
        overall = "attention_needed"

    return {
        "date": effective_today.isoformat(),
        "warn_days_before_eol": warn_days,
        "status": overall,
        "drift": drift,
        "upgraded": upgraded,
        "alerts": alerts,
        "results": [asdict(r) for r in results],
    }


def format_markdown_report(report: dict[str, Any]) -> str:
    lines = [
        "## Lifecycle & LTS Watchdog Report",
        "",
        f"- **Date**: `{report['date']}`",
        f"- **Warning Window**: `{report['warn_days_before_eol']}` days before EOL",
        f"- **Overall Status**: `{report['status']}`",
        "",
        "| Target | Cycle | Status | EOL | Days Left | Newer Cycle | Notes |",
        "|---|---|---|---|---|---|---|",
    ]
    for item in report["results"]:
        days = "-" if item["days_remaining"] is None else str(item["days_remaining"])
        rec = item["recommended_cycle"] or "-"
        note = item["note"] or "-"
        lines.append(
            f"| `{item['name']}` | `{item['cycle']}` | `{item['status']}` | "
            f"`{item['eol']}` | {days} | `{rec}` | {note} |"
        )

    if report["upgraded"]:
        lines.extend(["", "### Automated Target Bumps", ""])
        for upg in report["upgraded"]:
            lines.append(
                f"- **{upg['target']}**: `{upg['from_image']}` -> `{upg['to_image']}`"
            )

    if report["alerts"]:
        lines.extend(["", "### Action Items Requiring Review", ""])
        for alert in report["alerts"]:
            lines.append(
                f"- **{alert['target']}** (`{alert['status']}`, EOL `{alert['eol']}`): "
                f"{alert['recommendation']}"
            )

    return "\n".join(lines) + "\n"


def has_unupgraded_eol(report: dict[str, Any]) -> bool:
    return any(
        item.get("status") == "eol" and not item.get("upgraded_image")
        for item in report.get("results", [])
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--manifest",
        default="ci-targets.json",
        help="Path to ci-targets.json manifest",
    )
    parser.add_argument(
        "--warn-days",
        type=int,
        default=None,
        help="Override days-before-EOL warning threshold",
    )
    parser.add_argument(
        "--apply-upgrades",
        action="store_true",
        help="Update ci-targets.json and synced files when targets reach the EOL window",
    )
    parser.add_argument(
        "--upgrade-newer",
        action="store_true",
        help="Also upgrade active container targets when a newer LTS/stable cycle exists",
    )
    parser.add_argument(
        "--fail-on-eol",
        action="store_true",
        help="Exit non-zero for unresolved EOL, unknown lifecycle data or target drift",
    )
    parser.add_argument(
        "--check-sync", action="store_true", help="Check declared image references offline"
    )
    parser.add_argument("--json-report", default=None, help="Write JSON report to path")
    parser.add_argument(
        "--markdown-report", default=None, help="Write Markdown report to path"
    )
    args = parser.parse_args(argv)

    manifest_path = Path(args.manifest).resolve()
    repo_root = manifest_path.parent
    if args.check_sync:
        drift = find_target_drift(repo_root, json.loads(manifest_path.read_text(encoding="utf-8")))
        for target, paths in drift.items():
            print(f"{target}: image missing from {', '.join(paths)}", file=sys.stderr)
        return int(bool(drift))
    try:
        report = run_lifecycle_check(
            repo_root=repo_root,
            manifest_path=manifest_path,
            warn_days_override=args.warn_days,
            apply_upgrades=args.apply_upgrades,
            upgrade_newer=args.upgrade_newer,
        )
    except urllib.error.URLError as exc:
        print(f"Warning: could not reach endoflife.date ({exc})", flush=True)
        return 1

    markdown = format_markdown_report(report)
    print(markdown, flush=True)

    if args.json_report:
        _write_lf_text(Path(args.json_report), json.dumps(report, indent=2) + "\n")
    if args.markdown_report:
        _write_lf_text(Path(args.markdown_report), markdown)

    if args.apply_upgrades and report["drift"]:
        print("Error: target drift prevented all updates; see report.", file=sys.stderr)
        return 1
    if args.fail_on_eol and (
        report["drift"] or any(item["status"] == "unknown" for item in report["results"])
    ):
        print("Error: lifecycle data or image references could not be verified.", file=sys.stderr)
        return 1
    if args.fail_on_eol and has_unupgraded_eol(report):
        eol_names = [
            str(item["name"])
            for item in report.get("results", [])
            if item.get("status") == "eol" and not item.get("upgraded_image")
        ]
        print(
            f"Error: un-upgraded EOL target(s) detected: {', '.join(eol_names)}",
            file=sys.stderr,
            flush=True,
        )
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
