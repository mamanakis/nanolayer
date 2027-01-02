"""Top-level helper subcommands: verified download, privilege-dropped exec, and shell RC export."""

import hashlib
import hmac
import http.client
import os
import tempfile
import urllib.parse
import urllib.request
from collections.abc import Sequence
from pathlib import Path
from typing import List, Optional

import typer

from nanolayer.utils.github import github_urlopen
from nanolayer.utils.http import urlopen_with_retry
from nanolayer.utils.invoker import Invoker
from nanolayer.utils.linux_information_desk import LinuxInformationDesk
from nanolayer.utils.shell_rc import ShellProfileManager


def _parse_key_val_pairs(pairs: Optional[Sequence[str]]) -> dict[str, str]:
    parsed: dict[str, str] = {}
    for item in pairs or ():
        if "=" not in item:
            raise typer.BadParameter(f"Must be formatted as 'KEY=VALUE': {item!r}")
        key, value = item.split("=", 1)
        key = key.strip()
        if not key:
            raise typer.BadParameter(f"Key cannot be empty: {item!r}")
        try:
            ShellProfileManager.validate_env_name(key)
        except ValueError as exc:
            raise typer.BadParameter(str(exc)) from exc
        parsed[key] = value
    return parsed


def _parse_header_pairs(headers: Optional[Sequence[str]]) -> dict[str, str]:
    parsed: dict[str, str] = {}
    for item in headers or ():
        if ":" not in item:
            raise typer.BadParameter(
                f"Header must be formatted as 'Name:Value': {item!r}"
            )
        name, val = item.split(":", 1)
        name = name.strip()
        if not name:
            raise typer.BadParameter(f"Header name cannot be empty: {item!r}")
        parsed[name] = val.strip()
    return parsed


def _normalize_sha256(expected_sha256: str) -> str:
    cleaned = expected_sha256.strip().lower()
    if cleaned.startswith("sha256:"):
        cleaned = cleaned.split(":", 1)[1].strip()
    if len(cleaned) != 64 or any(ch not in "0123456789abcdef" for ch in cleaned):
        raise ValueError(f"invalid SHA-256 hex digest: {expected_sha256!r}")
    return cleaned


def _open_download_stream(
    url: str, headers: dict[str, str] | None = None
) -> http.client.HTTPResponse:
    req_headers = dict(headers) if headers is not None else {}
    hostname = (urllib.parse.urlparse(url).hostname or "").lower()
    if hostname == "api.github.com":
        return github_urlopen(url, extra_headers=req_headers)
    req_headers.setdefault("User-Agent", "nanolayer")
    request = urllib.request.Request(url=url, headers=req_headers)
    return urlopen_with_retry(request)


def download_to_path(
    url: str,
    output: str | os.PathLike[str],
    *,
    sha256: str | None = None,
    mode: str | None = None,
    headers: dict[str, str] | None = None,
) -> Path:
    dest = Path(output)
    if dest.exists() and dest.is_dir():
        raise IsADirectoryError(f"Destination {dest} is an existing directory.")
    if not LinuxInformationDesk.is_writable_target_file(dest):
        raise PermissionError(
            f"Cannot write to '{dest}'. Run with sudo/root or choose a writable destination."
        )

    expected_hex = _normalize_sha256(sha256) if sha256 else None
    octal_mode = int(mode, 8) if mode is not None else None

    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{dest.name}.", dir=str(dest.parent))
    tmp_path = Path(tmp_name)
    hasher = hashlib.sha256()

    try:
        with os.fdopen(fd, "wb") as out_f, _open_download_stream(
            url, headers=headers
        ) as resp:
            while True:
                try:
                    chunk = resp.read(65536)
                except TypeError:
                    chunk = resp.read()
                    if chunk:
                        hasher.update(chunk)
                        out_f.write(chunk)
                    break
                if not chunk:
                    break
                hasher.update(chunk)
                out_f.write(chunk)

        if expected_hex is not None:
            actual_hex = hasher.hexdigest().lower()
            if not hmac.compare_digest(actual_hex, expected_hex):
                raise ValueError(
                    f"SHA-256 mismatch for {url!r}: expected {expected_hex}, got {actual_hex}"
                )

        if octal_mode is not None:
            os.chmod(tmp_path, octal_mode)

        os.replace(tmp_path, dest)
        return dest
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def register_helper_commands(app: typer.Typer) -> None:
    @app.command("download")
    def download_command(
        url: str = typer.Argument(..., help="HTTP/HTTPS URL to download"),
        output: str = typer.Argument(..., help="Destination file path"),
        sha256: Optional[str] = typer.Option(
            None, "--sha256", help="Expected SHA-256 checksum (hex or sha256:<hex>)"
        ),
        mode: Optional[str] = typer.Option(
            None, "--mode", help="Octal file permissions to set (e.g. 755)"
        ),
        header: Optional[List[str]] = typer.Option(
            None, "--header", help="Repeatable HTTP header formatted as 'Name:Value'"
        ),
    ) -> None:
        """Download a URL with retries and optional SHA-256 verification."""
        if mode is not None:
            try:
                int(mode, 8)
            except ValueError as exc:
                raise typer.BadParameter(f"Invalid octal mode: {mode!r}") from exc
        if sha256 is not None:
            try:
                _normalize_sha256(sha256)
            except ValueError as exc:
                raise typer.BadParameter(str(exc)) from exc

        download_to_path(
            url=url,
            output=output,
            sha256=sha256,
            mode=mode,
            headers=_parse_header_pairs(header),
        )

    @app.command("exec")
    def exec_command(
        command: List[str] = typer.Argument(
            ...,
            help="Command and arguments to run (place '--' before command flags)",
        ),
        user: str = typer.Option(
            "auto",
            "--user",
            help="Target user ('auto' resolves non-root remote user, or pass username/UID)",
        ),
        provision_user: Optional[str] = typer.Option(
            None,
            "--provision-user",
            help="Create this non-root user automatically when running in a root-only container",
        ),
        env: Optional[List[str]] = typer.Option(
            None,
            "--env",
            help="Repeatable environment variable assignment formatted as 'KEY=VALUE'",
        ),
        prepend_path: Optional[List[str]] = typer.Option(
            None,
            "--prepend-path",
            help="Repeatable directory to prepend to PATH",
        ),
        cwd: Optional[str] = typer.Option(
            None,
            "--cwd",
            help="Working directory for the command",
        ),
        load_profile: bool = typer.Option(
            True,
            "--load-profile/--no-load-profile",
            help="Source /etc/profile.d/nanolayer-*.sh exports before executing",
        ),
    ) -> None:
        """Execute a command with clean non-root UID/GID demotion and sanitized HOME/USER."""
        cleaned_cmd = list(command)
        if cleaned_cmd and cleaned_cmd[0] == "--":
            cleaned_cmd = cleaned_cmd[1:]
        if not cleaned_cmd:
            raise typer.BadParameter("Command cannot be empty")

        rc = Invoker.invoke_argv(
            cleaned_cmd,
            user=user,
            provision_user=provision_user,
            envs=_parse_key_val_pairs(env),
            prepend_paths=prepend_path,
            cwd=cwd,
            load_profile=load_profile,
            raise_on_failure=False,
        )
        if rc != 0:
            raise typer.Exit(code=rc)

    @app.command("env-export")
    def env_export_command(
        name: str = typer.Option(
            ...,
            "--name",
            help="Identifier for the profile snippet (writes nanolayer-<name>.sh)",
        ),
        env: Optional[List[str]] = typer.Option(
            None,
            "--env",
            help="Repeatable environment variable formatted as 'KEY=VALUE'",
        ),
        prepend_path: Optional[List[str]] = typer.Option(
            None,
            "--prepend-path",
            help="Repeatable directory to idempotently prepend to PATH",
        ),
    ) -> None:
        """Persist idempotent environment exports across login and interactive shells."""
        parsed_envs = _parse_key_val_pairs(env)
        cleaned_paths = [p.strip() for p in (prepend_path or ()) if p.strip()]
        if not parsed_envs and not cleaned_paths:
            raise typer.BadParameter(
                "Provide at least one --env KEY=VALUE or --prepend-path DIR"
            )
        try:
            ShellProfileManager.validate_profile_name(name)
        except ValueError as exc:
            raise typer.BadParameter(str(exc)) from exc

        ShellProfileManager.write_profile_snippet(
            name=name,
            envs=parsed_envs,
            prepend_paths=cleaned_paths,
        )
