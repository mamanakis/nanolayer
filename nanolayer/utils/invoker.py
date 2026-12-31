import io
import os
import shutil
import subprocess
import sys
from collections import deque

# Some processes print UTF-8 while container stdout/stderr may default to ASCII,
# causing UnicodeEncodeError without explicit UTF-8 reconfiguration.
if isinstance(sys.stdout, io.TextIOWrapper):
    sys.stdout.reconfigure(encoding="utf-8")
if isinstance(sys.stderr, io.TextIOWrapper):
    sys.stderr.reconfigure(encoding="utf-8")

_ORIG_SUBPROCESS_RUN = subprocess.run


class Invoker:
    MAX_STDERR_LINES = 50
    MAX_STDERR_CHARS = 4000

    class InvokerException(Exception):
        def __init__(self, command: str, error: str, stderr: str = "") -> None:
            self.command = command
            self.error = error
            self.stderr = stderr

        def __str__(self) -> str:
            return (
                f"The command '{self.command}' failed. "
                f"error: {self.error}. see logs for details."
            )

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
                        (ln for ln in raw_stderr.splitlines() if ln.strip()),
                        maxlen=Invoker.MAX_STDERR_LINES,
                    )
                )
                stderr_text = "\n".join(tail)
        else:
            stderr_lines: deque[str] = deque(maxlen=Invoker.MAX_STDERR_LINES)
            with subprocess.Popen(
                command,
                shell=True,
                executable=shell,
                env=env,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
            ) as proc:
                assert proc.stderr is not None
                for line in proc.stderr:
                    sys.stderr.write(line)
                    sys.stderr.flush()
                    stripped = line.rstrip("\r\n")
                    if stripped:
                        stderr_lines.append(stripped)
                returncode = proc.wait()
            stderr_text = "\n".join(stderr_lines)

        if len(stderr_text) > Invoker.MAX_STDERR_CHARS:
            stderr_text = "...\n" + stderr_text[-Invoker.MAX_STDERR_CHARS :]

        if raise_on_failure and returncode != 0:
            error_detail = f"Return Code: {returncode}"
            if stderr_text:
                error_detail = f"{error_detail}\nstderr:\n{stderr_text}"
            exc = exception_class(command=command, error=error_detail)
            if isinstance(exc, Invoker.InvokerException):
                exc.stderr = stderr_text
            raise exc

        return returncode
