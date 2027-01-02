import io
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from collections import deque
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import IO, Any

from nanolayer.utils.linux_information_desk import LinuxInformationDesk
from nanolayer.utils.user import (
    UserIdentity,
    apply_user_environment,
    current_effective_uid,
    get_supplementary_gids,
    resolve_target_user,
)

logger = logging.getLogger(__name__)

# Some processes print UTF-8 while container stdout/stderr may default to ASCII,
# causing UnicodeEncodeError without explicit UTF-8 reconfiguration.
if isinstance(sys.stdout, io.TextIOWrapper):
    sys.stdout.reconfigure(encoding="utf-8")
if isinstance(sys.stderr, io.TextIOWrapper):
    sys.stderr.reconfigure(encoding="utf-8")

MAX_CAPTURED_STDERR_LINES = 25
DEFAULT_NETWORK_RETRIES = 2
DEFAULT_NETWORK_BACKOFF_SECONDS = 1.0
_ORIG_SUBPROCESS_RUN = subprocess.run


class Invoker:
    MAX_STDERR_LINES = 50
    MAX_STDERR_CHARS = 4000

    class InvokerException(Exception):
        def __init__(
            self, command: str, error: str, stderr: str = ""
        ) -> None:
            self.command = command
            self.error = error
            self.stderr = stderr
            super().__init__(str(self))

        def __str__(self) -> str:
            if self.stderr and self.stderr not in self.error:
                return (
                    f"The command '{self.command}' failed. "
                    f"error: {self.error}\nstderr:\n{self.stderr}"
                )
            if "\nstderr:\n" in self.error:
                return f"The command '{self.command}' failed. error: {self.error}"
            return (
                f"The command '{self.command}' failed. "
                f"error: {self.error}. see logs for details."
            )

    @staticmethod
    def _stream_and_capture_stderr(
        stream: IO[bytes], captured_lines: deque[str]
    ) -> None:
        for raw_line in iter(stream.readline, b""):
            decoded = raw_line.decode("utf-8", errors="replace")
            sys.stderr.write(decoded)
            sys.stderr.flush()
            stripped = decoded.rstrip("\r\n")
            if stripped.strip():
                captured_lines.append(stripped)

    @staticmethod
    def check_root_privileges() -> None:
        if not LinuxInformationDesk.has_root_privileges():
            raise PermissionError("You need to run this script with sudo or as root.")

    @staticmethod
    def _prepare_privilege_kwargs(
        env: dict[str, str],
        *,
        user: str | int | UserIdentity | None = None,
        provision_user: str | None = None,
        require_root: bool = True,
    ) -> tuple[UserIdentity | None, dict[str, Any]]:
        if user is None:
            if require_root:
                Invoker.check_root_privileges()
            return None, {}

        identity = (
            user
            if isinstance(user, UserIdentity)
            else resolve_target_user(user, provision_user=provision_user)
        )
        apply_user_environment(env, identity)

        euid = current_effective_uid()
        if euid is None or euid == identity.uid:
            return identity, {}

        if euid != 0:
            raise PermissionError(
                f"Root privileges are required to switch from UID {euid} "
                f"to user {identity.name!r} (UID {identity.uid})."
            )

        popen_kwargs: dict[str, Any] = {
            "user": identity.uid,
            "group": identity.gid,
            "extra_groups": get_supplementary_gids(identity),
        }
        return identity, popen_kwargs

    @staticmethod
    def invoke(
        command: str,
        raise_on_failure: bool = True,
        exception_class: type["Invoker.InvokerException"] = InvokerException,
        clean_history: bool = True,
        envs: dict[str, str] | None = None,
        *,
        require_root: bool = True,
        user: str | int | UserIdentity | None = None,
        provision_user: str | None = None,
        cwd: str | os.PathLike[str] | None = None,
    ) -> int:
        env = os.environ.copy()
        _, proc_kwargs = Invoker._prepare_privilege_kwargs(
            env,
            user=user,
            provision_user=provision_user,
            require_root=require_root,
        )
        if envs is not None:
            env.update(envs)
        if clean_history:
            env["HISTFILE"] = "/dev/null"

        env.setdefault("DEBIAN_FRONTEND", "noninteractive")
        if cwd is not None:
            proc_kwargs["cwd"] = str(cwd)

        shell = shutil.which("bash") or "/bin/sh"

        print(command, flush=True)
        stderr_text = ""
        if subprocess.run is not _ORIG_SUBPROCESS_RUN:
            result = subprocess.run(
                command,
                shell=True,
                executable=shell,
                env=env,
                check=False,
                **proc_kwargs,
            )
            returncode = result.returncode
            raw_stderr = getattr(result, "stderr", None)
            if isinstance(raw_stderr, bytes):
                raw_stderr = raw_stderr.decode("utf-8", errors="replace")
            if isinstance(raw_stderr, str) and raw_stderr.strip():
                tail = list(
                    deque(
                        (
                            ln.rstrip("\r\n")
                            for ln in raw_stderr.splitlines()
                            if ln.strip()
                        ),
                        maxlen=Invoker.MAX_STDERR_LINES,
                    )
                )
                stderr_text = "\n".join(tail)
        else:
            captured_stderr: deque[str] = deque(maxlen=MAX_CAPTURED_STDERR_LINES)
            proc = subprocess.Popen(
                command,
                shell=True,
                executable=shell,
                env=env,
                stderr=subprocess.PIPE,
                **proc_kwargs,
            )
            assert proc.stderr is not None
            reader = threading.Thread(
                target=Invoker._stream_and_capture_stderr,
                args=(proc.stderr, captured_stderr),
                daemon=True,
            )
            reader.start()
            try:
                returncode = proc.wait()
            except BaseException:
                proc.kill()
                proc.wait()
                raise
            finally:
                reader.join(timeout=2.0)
                if not reader.is_alive():
                    proc.stderr.close()
            stderr_text = "\n".join(captured_stderr)

        if len(stderr_text) > Invoker.MAX_STDERR_CHARS:
            stderr_text = "...\n" + stderr_text[-Invoker.MAX_STDERR_CHARS :]

        if raise_on_failure and returncode != 0:
            error_msg = f"Return Code: {returncode}"
            if stderr_text:
                error_msg = f"{error_msg}\nstderr:\n{stderr_text}"
            exc = exception_class(command=command, error=error_msg)
            exc.stderr = stderr_text
            raise exc

        return returncode

    @classmethod
    def invoke_argv(
        cls,
        args: Sequence[str],
        *,
        user: str | int | UserIdentity | None = None,
        provision_user: str | None = None,
        require_root: bool = False,
        envs: Mapping[str, str] | None = None,
        prepend_paths: Sequence[str] | None = None,
        cwd: str | os.PathLike[str] | None = None,
        load_profile: bool = True,
        system_profile_dir: str | os.PathLike[str] = "/etc/profile.d",
        raise_on_failure: bool = True,
    ) -> int:
        if not args:
            raise ValueError("command arguments cannot be empty")

        from nanolayer.utils.shell_rc import ShellProfileManager

        env = os.environ.copy()
        identity, proc_kwargs = cls._prepare_privilege_kwargs(
            env,
            user=user,
            provision_user=provision_user,
            require_root=require_root,
        )
        env["HISTFILE"] = "/dev/null"
        env.setdefault("DEBIAN_FRONTEND", "noninteractive")

        cleaned_prepend = [p.strip() for p in (prepend_paths or ()) if p.strip()]
        if cleaned_prepend:
            existing_path = env.get("PATH", "")
            joined_prepend = os.pathsep.join(cleaned_prepend)
            env["PATH"] = (
                f"{joined_prepend}{os.pathsep}{existing_path}"
                if existing_path
                else joined_prepend
            )

        explicit_envs = dict(envs) if envs is not None else {}
        for k in explicit_envs:
            ShellProfileManager.validate_env_name(k)
        env.update(explicit_envs)

        if cwd is not None:
            proc_kwargs["cwd"] = str(cwd)

        profile_scripts = (
            ShellProfileManager.list_profile_scripts(
                system_profile_dir=system_profile_dir,
                user_home=identity.home if identity is not None else None,
            )
            if load_profile and sys.platform != "win32"
            else []
        )

        exec_argv: list[str]
        if profile_scripts:
            sh_bin = shutil.which("sh") or "/bin/sh"
            override_lines: list[str] = []
            for idx, p_entry in enumerate(reversed(cleaned_prepend)):
                key_var = f"_NL_PREPEND_PATH_{idx}"
                env[key_var] = p_entry
                override_lines.append(
                    f'export PATH="${{{key_var}}}${{PATH:+:${{PATH}}}}"; unset {key_var}'
                )
            for idx, (env_k, env_v) in enumerate(explicit_envs.items()):
                val_var = f"_NL_OVR_VAL_{idx}"
                env[val_var] = env_v
                override_lines.append(
                    f'export {env_k}="${{{val_var}}}"; unset {val_var}'
                )
            for idx, script_path in enumerate(profile_scripts):
                src_var = f"_NL_SRC_FILE_{idx}"
                env[src_var] = str(Path(script_path))
            source_lines = [
                f'if [ -r "${{_NL_SRC_FILE_{idx}}}" ]; then . "${{_NL_SRC_FILE_{idx}}}"; fi; '
                f"unset _NL_SRC_FILE_{idx}"
                for idx in range(len(profile_scripts))
            ]
            wrapper_script = "; ".join([*source_lines, *override_lines, 'exec "$@"'])
            exec_argv = [sh_bin, "-c", wrapper_script, "nanolayer-exec", *args]
        else:
            resolved_bin = shutil.which(args[0], path=env.get("PATH"))
            if resolved_bin is None and os.path.sep not in args[0]:
                raise FileNotFoundError(
                    f"Executable {args[0]!r} was not found in PATH."
                )
            exec_argv = [resolved_bin or args[0], *args[1:]]

        completed = subprocess.run(
            exec_argv,
            shell=False,
            env=env,
            check=False,
            **proc_kwargs,
        )
        if raise_on_failure and completed.returncode != 0:
            raise cls.InvokerException(
                command=" ".join(args),
                error=f"Return Code: {completed.returncode}",
            )
        return completed.returncode

    TRANSIENT_STDERR_REGEX = re.compile(
        r"(?i)(?:temporary error"
        r"|temporary failure in name resolution"
        r"|could not resolve host"
        r"|name or service not known"
        r"|connection timed out"
        r"|operation timed out"
        r"|tls handshake timeout"
        r"|connection reset by peer"
        r"|network is unreachable"
        r"|failed to retrieve some files"
        r"|cannot download repomd\.xml"
        r"|\b(?:429|502|503|504)\b[^\n]*(?:too many requests|bad gateway|service unavailable|gateway time-?out))"
    )

    @staticmethod
    def _resolve_network_retries() -> int:
        raw = os.environ.get("NANOLAYER_NETWORK_RETRIES", "").strip()
        if raw:
            try:
                parsed = int(raw)
                if parsed >= 0:
                    return parsed
            except ValueError:
                pass
        return DEFAULT_NETWORK_RETRIES

    @classmethod
    def _is_transient_error(cls, details: str) -> bool:
        return cls.TRANSIENT_STDERR_REGEX.search(details) is not None

    @classmethod
    def invoke_with_transient_retry(
        cls,
        command: str,
        *,
        max_retries: int | None = None,
        backoff_seconds: float = DEFAULT_NETWORK_BACKOFF_SECONDS,
    ) -> int:
        effective_retries = (
            cls._resolve_network_retries() if max_retries is None else max_retries
        )
        for attempt in range(effective_retries + 1):
            try:
                return cls.invoke(command)
            except cls.InvokerException as exc:
                combined = f"{exc.error}\n{exc.stderr}"
                if attempt >= effective_retries or not cls._is_transient_error(
                    combined
                ):
                    raise
                delay = backoff_seconds * (2**attempt)
                logger.warning(
                    "Transient network/mirror failure while running %r "
                    "(attempt %d/%d); retrying in %.2fs",
                    command,
                    attempt + 1,
                    effective_retries + 1,
                    delay,
                )
                time.sleep(delay)

        raise AssertionError("unreachable")
