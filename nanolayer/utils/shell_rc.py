"""Idempotent shell environment and PATH persistence across login and interactive shells."""

from __future__ import annotations

import os
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from shlex import quote

from nanolayer.utils.linux_information_desk import LinuxInformationDesk

ENV_NAME_REGEX = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
SAFE_PROFILE_ID_REGEX = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
SIMPLE_ENV_VALUE_REGEX = re.compile(r"^[A-Za-z0-9_./:@+-]+$")
PROFILE_HOOK_MARKER = "# nanolayer-profile-hook"

DEFAULT_SYSTEM_PROFILE_DIR = Path("/etc/profile.d")
DEFAULT_SYSTEM_RC_CANDIDATES: tuple[Path, ...] = (
    Path("/etc/bash.bashrc"),
    Path("/etc/bashrc"),
    Path("/etc/zsh/zshrc"),
    Path("/etc/zshrc"),
)


class ShellProfileManager:
    @staticmethod
    def validate_profile_name(name: str) -> str:
        cleaned = name.strip()
        if not SAFE_PROFILE_ID_REGEX.match(cleaned):
            raise ValueError(
                f"invalid profile snippet name {name!r}: use letters, digits, '.', '_', or '-'"
            )
        return cleaned

    @staticmethod
    def validate_env_name(env_name: str) -> str:
        cleaned = env_name.strip()
        if not ENV_NAME_REGEX.match(cleaned):
            raise ValueError(f"invalid environment variable name: {env_name!r}")
        return cleaned

    @classmethod
    def format_export(cls, env_name: str, env_value: str) -> str:
        validated_name = cls.validate_env_name(env_name)
        if SIMPLE_ENV_VALUE_REGEX.match(env_value):
            return f"export {validated_name}={env_value}"
        return f"export {validated_name}={quote(env_value)}"

    @staticmethod
    def format_prepend_path(directory: str) -> str:
        cleaned = directory.strip()
        if not cleaned or any(ch in cleaned for ch in ("\n", "\r", "\x00")):
            raise ValueError(f"invalid PATH directory: {directory!r}")
        quoted = quote(cleaned)
        return (
            f'case ":${{PATH:-}}:" in *:{quoted}:*) ;; '
            f'*) export PATH={quoted}"${{PATH:+:${{PATH}}}}" ;; esac'
        )

    @staticmethod
    def build_rc_hook_block(profile_dir: Path) -> str:
        quoted_dir = quote(profile_dir.as_posix())
        return (
            f"\n{PROFILE_HOOK_MARKER}\n"
            f"if [ -d {quoted_dir} ]; then\n"
            f"  for _nl_rc in {quoted_dir}/nanolayer-*.sh; do\n"
            '    if [ -r "$_nl_rc" ]; then . "$_nl_rc"; fi\n'
            "  done\n"
            "  unset _nl_rc\n"
            "fi\n"
        )

    @classmethod
    def ensure_rc_hook(cls, rc_file: Path, profile_dir: Path) -> bool:
        if not rc_file.is_file() or not os.access(rc_file, os.W_OK):
            return False

        existing = rc_file.read_text(encoding="utf-8")
        quoted_dir = quote(profile_dir.as_posix())
        if PROFILE_HOOK_MARKER in existing and quoted_dir in existing:
            return False

        hook = cls.build_rc_hook_block(profile_dir)
        separator = "" if not existing or existing.endswith("\n") else "\n"
        rc_file.write_text(
            f"{existing}{separator}{hook.lstrip(chr(10))}",
            encoding="utf-8",
            newline="\n",
        )
        return True

    @classmethod
    def ensure_system_rc_hooks(
        cls,
        profile_dir: Path = DEFAULT_SYSTEM_PROFILE_DIR,
        rc_candidates: Sequence[Path] = DEFAULT_SYSTEM_RC_CANDIDATES,
    ) -> None:
        for rc_path in rc_candidates:
            cls.ensure_rc_hook(rc_path, profile_dir)

    @classmethod
    def resolve_profile_dir_and_rc_targets(
        cls,
        *,
        system_profile_dir: str | os.PathLike[str] = DEFAULT_SYSTEM_PROFILE_DIR,
        system_rc_candidates: Sequence[Path] | None = None,
        user_home: str | os.PathLike[str] | None = None,
    ) -> tuple[Path, tuple[Path, ...]]:
        sys_dir = Path(system_profile_dir)
        if LinuxInformationDesk.is_writable_target_dir(sys_dir):
            if system_rc_candidates is not None:
                rc_targets = tuple(system_rc_candidates)
            elif sys_dir == DEFAULT_SYSTEM_PROFILE_DIR:
                rc_targets = DEFAULT_SYSTEM_RC_CANDIDATES
            else:
                rc_targets = ()
            return sys_dir, rc_targets

        home = Path(user_home) if user_home is not None else Path.home()
        user_profile_dir = home / ".config" / "nanolayer" / "profile.d"
        profile_file = home / ".profile"
        if LinuxInformationDesk.is_writable_target_file(profile_file):
            profile_file.parent.mkdir(parents=True, exist_ok=True)
            if not profile_file.exists():
                profile_file.touch()
        user_rc_targets = (
            profile_file,
            home / ".bashrc",
            home / ".zshrc",
        )
        return user_profile_dir, user_rc_targets

    @classmethod
    def write_profile_snippet(
        cls,
        name: str,
        *,
        envs: Mapping[str, str] | None = None,
        prepend_paths: Sequence[str] | None = None,
        system_profile_dir: str | os.PathLike[str] = DEFAULT_SYSTEM_PROFILE_DIR,
        system_rc_candidates: Sequence[Path] | None = None,
        user_home: str | os.PathLike[str] | None = None,
    ) -> Path:
        validated_name = cls.validate_profile_name(name)
        statements: list[str] = []
        for path_entry in prepend_paths or ():
            statements.append(cls.format_prepend_path(path_entry))
        for env_key, env_val in (envs or {}).items():
            statements.append(cls.format_export(env_key, env_val))

        if not statements:
            raise ValueError("at least one --env or --prepend-path must be provided")

        target_dir, rc_targets = cls.resolve_profile_dir_and_rc_targets(
            system_profile_dir=system_profile_dir,
            system_rc_candidates=system_rc_candidates,
            user_home=user_home,
        )
        target_dir.mkdir(parents=True, exist_ok=True)
        snippet_path = target_dir / f"nanolayer-{validated_name}.sh"
        current_content = (
            snippet_path.read_text(encoding="utf-8") if snippet_path.exists() else ""
        )

        modified = False
        for stmt in statements:
            if stmt not in current_content:
                current_content += f"\n{stmt}"
                modified = True

        if modified or not snippet_path.exists():
            snippet_path.write_text(
                current_content + "\n", encoding="utf-8", newline="\n"
            )

        for rc_target in rc_targets:
            cls.ensure_rc_hook(rc_target, target_dir)

        return snippet_path

    @staticmethod
    def list_profile_scripts(
        system_profile_dir: str | os.PathLike[str] = DEFAULT_SYSTEM_PROFILE_DIR,
        user_home: str | os.PathLike[str] | None = None,
    ) -> list[Path]:
        scripts: list[Path] = []
        sys_dir = Path(system_profile_dir)
        if sys_dir.is_dir():
            scripts.extend(sorted(sys_dir.glob("nanolayer-*.sh")))
        if user_home is not None:
            user_dir = Path(user_home) / ".config" / "nanolayer" / "profile.d"
            if user_dir.is_dir() and user_dir != sys_dir:
                scripts.extend(sorted(user_dir.glob("nanolayer-*.sh")))
        return scripts
