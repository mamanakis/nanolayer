"""POSIX user resolution, privilege-drop environment setup, and user provisioning."""

from __future__ import annotations

import os
import re
import shlex
import shutil
import sys
from dataclasses import dataclass
from typing import Any

if sys.platform != "win32":
    import pwd
else:
    pwd = None

VALID_POSIX_USERNAME_REGEX = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")
ORDERED_NON_ROOT_USERS: tuple[str, ...] = (
    "vscode",
    "node",
    "codespace",
    "linuxbrew",
)
DEFAULT_NON_ROOT_UID = 1000
SUDO_ENV_KEYS: tuple[str, ...] = (
    "SUDO_COMMAND",
    "SUDO_GID",
    "SUDO_UID",
    "SUDO_USER",
)


@dataclass(frozen=True)
class UserIdentity:
    name: str
    uid: int
    gid: int
    home: str
    shell: str = "/bin/sh"


def validate_posix_username(username: str) -> str:
    cleaned = username.strip()
    if not VALID_POSIX_USERNAME_REGEX.match(cleaned):
        raise ValueError(f"invalid POSIX username: {username!r}")
    return cleaned


def _from_passwd_entry(entry: Any) -> UserIdentity:
    return UserIdentity(
        name=str(entry.pw_name),
        uid=int(entry.pw_uid),
        gid=int(entry.pw_gid),
        home=str(entry.pw_dir),
        shell=str(getattr(entry, "pw_shell", "/bin/sh") or "/bin/sh"),
    )


def lookup_user(spec: str | int) -> UserIdentity | None:
    if sys.platform == "win32":
        return None

    if isinstance(spec, int):
        try:
            return _from_passwd_entry(pwd.getpwuid(spec))
        except KeyError:
            return None

    cleaned = spec.strip()
    if not cleaned:
        return None
    try:
        return _from_passwd_entry(pwd.getpwnam(cleaned))
    except KeyError:
        pass
    if cleaned.isdigit():
        try:
            return _from_passwd_entry(pwd.getpwuid(int(cleaned)))
        except KeyError:
            return None
    return None


def current_effective_uid() -> int | None:
    if sys.platform == "win32":
        return None
    return os.geteuid()


def get_supplementary_gids(identity: UserIdentity) -> list[int]:
    if sys.platform != "win32":
        try:
            return list(os.getgrouplist(identity.name, identity.gid))
        except OSError:
            return [identity.gid]
    return [identity.gid]


def provision_linux_user(username: str) -> UserIdentity:
    validated = validate_posix_username(username)
    existing = lookup_user(validated)
    if existing is not None:
        return existing

    euid = current_effective_uid()
    if euid is not None and euid != 0:
        raise PermissionError(
            f"Root privileges are required to provision user {validated!r}."
        )

    from nanolayer.utils.invoker import Invoker

    login_shell = shutil.which("bash") or "/bin/sh"
    useradd_bin = shutil.which("useradd")
    adduser_bin = shutil.which("adduser")

    if useradd_bin is not None:
        cmd = shlex.join([useradd_bin, "-m", "-s", login_shell, validated])
    elif adduser_bin is not None:
        cmd = shlex.join([adduser_bin, "-D", "-s", login_shell, validated])
    else:
        raise FileNotFoundError(
            f"Cannot provision user {validated!r}: neither 'useradd' nor 'adduser' found in PATH."
        )

    Invoker.invoke(cmd)
    created = lookup_user(validated)
    if created is None:
        raise RuntimeError(
            f"Provisioned user {validated!r}, but lookup in passwd database failed."
        )
    return created


def resolve_target_user(
    user_spec: str | int = "auto",
    *,
    provision_user: str | None = None,
) -> UserIdentity:
    if isinstance(user_spec, int) or user_spec.strip() != "auto":
        found = lookup_user(user_spec)
        if found is not None:
            return found
        if (
            isinstance(user_spec, str)
            and provision_user is not None
            and user_spec.strip() == provision_user.strip()
        ):
            return provision_linux_user(provision_user)
        raise LookupError(f"Target user {user_spec!r} was not found.")

    env_remote_user = os.environ.get("_REMOTE_USER", "").strip()
    if env_remote_user and env_remote_user != "root":
        remote_identity = lookup_user(env_remote_user)
        if remote_identity is not None and remote_identity.uid != 0:
            return remote_identity

    for candidate_name in ORDERED_NON_ROOT_USERS:
        candidate = lookup_user(candidate_name)
        if candidate is not None and candidate.uid != 0:
            return candidate

    uid_1000 = lookup_user(DEFAULT_NON_ROOT_UID)
    if uid_1000 is not None and uid_1000.uid != 0:
        return uid_1000

    for sudo_key in ("SUDO_USER", "SUDO_UID"):
        sudo_val = os.environ.get(sudo_key, "").strip()
        if sudo_val and sudo_val not in {"0", "root"}:
            sudo_identity = lookup_user(sudo_val)
            if sudo_identity is not None and sudo_identity.uid != 0:
                return sudo_identity

    euid = current_effective_uid()
    if euid is not None and euid != 0:
        current = lookup_user(euid)
        if current is not None:
            return current

    if provision_user is not None:
        return provision_linux_user(provision_user)

    raise LookupError(
        "No non-root user was found in this container. "
        "Pass '--provision-user <name>' (e.g., '--provision-user linuxbrew') "
        "to create one automatically, or '--user root' to run as root."
    )


def apply_user_environment(env: dict[str, str], identity: UserIdentity) -> None:
    env["HOME"] = identity.home
    env["USER"] = identity.name
    env["LOGNAME"] = identity.name
    if identity.uid != 0:
        for key in SUDO_ENV_KEYS:
            env.pop(key, None)
