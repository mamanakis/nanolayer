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
from typing import IO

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
        # credit: https://stackoverflow.com/a/69134255/5922329
        if not os.environ.get("SUDO_UID") and os.geteuid() != 0:
            raise PermissionError("You need to run this script with sudo or as root.")

    @staticmethod
    def invoke(
        command: str,
        raise_on_failure: bool = True,
        exception_class: type["Invoker.InvokerException"] = InvokerException,
        clean_history: bool = True,
        envs: dict[str, str] | None = None,
    ) -> int:
        Invoker.check_root_privileges()

        env = os.environ.copy()
        if envs is not None:
            env.update(envs)
        if clean_history:
            env["HISTFILE"] = "/dev/null"

        env.setdefault("DEBIAN_FRONTEND", "noninteractive")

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
