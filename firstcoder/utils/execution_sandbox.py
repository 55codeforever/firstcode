"""Execution sandbox for local subprocess tools."""

from __future__ import annotations

import os
import base64
import re
import shutil
from pathlib import Path

from firstcoder.runtime.cancellation import current_cancellation_token
from firstcoder.utils.sandbox_access import SandboxAccess
from firstcoder.utils.sandbox import PathSandbox
from firstcoder.utils.subprocess import CommandResult, run_command

_SENSITIVE_ENV_KEYWORDS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "COOKIE")


class ExecutionSandbox:
    """Small subprocess boundary layered above PathSandbox.

    This is intentionally not a policy engine. PermissionManager decides whether
    a command may run; this class constrains how approved subprocesses run.
    """

    def __init__(self, root: str | Path, *, access: SandboxAccess | None = None) -> None:
        self.path_sandbox = PathSandbox(root, access=access)
        self.root = self.path_sandbox.root

    def resolve_cwd(self, cwd: str | Path | None = ".") -> Path:
        return self.path_sandbox.resolve_validated(cwd, expect="dir")

    def relative(self, path: str | Path) -> str:
        return self.path_sandbox.relative(path)

    def build_env(self, extra_env: dict[str, str] | None = None) -> dict[str, str]:
        env = {key: value for key, value in os.environ.items() if not _is_sensitive_env_key(key)}
        for key, value in (extra_env or {}).items():
            if not _is_sensitive_env_key(key):
                env[str(key)] = str(value)
        return env

    def run(
        self,
        command: list[str] | str,
        *,
        cwd: str | Path | None = ".",
        timeout_seconds: int = 30,
        max_output_chars: int = 20000,
        shell: bool = False,
        extra_env: dict[str, str] | None = None,
    ) -> CommandResult:
        try:
            workdir = self.resolve_cwd(cwd)
        except ValueError as exc:
            return CommandResult(
                exit_code=-1,
                stdout="",
                stderr="",
                stdout_truncated=False,
                stderr_truncated=False,
                ok=False,
                error=str(exc),
            )
        return run_command(
            _adapt_shell_command(command) if shell else command,
            cwd=workdir,
            timeout_seconds=timeout_seconds,
            max_output_chars=max_output_chars,
            shell=shell,
            env=self.build_env(extra_env),
            cancellation_token=current_cancellation_token(),
        )


def _adapt_shell_command(command: list[str] | str) -> list[str] | str:
    """Make common PowerShell calls work when the Windows default shell is cmd.exe."""

    if os.name != "nt" or not isinstance(command, str):
        return command

    stripped = command.strip()
    if not stripped:
        return command

    # PowerShell 7 is commonly written as `pwsh`; fall back to the inbox
    # Windows PowerShell executable when that optional executable is absent.
    if stripped.lower().startswith(("pwsh ", "pwsh.exe ", "pwsh\t", "pwsh.exe\t")):
        if not shutil.which("pwsh") and shutil.which("powershell.exe"):
            return re.sub(r"^pwsh(?:\.exe)?", "powershell.exe", command, count=1, flags=re.IGNORECASE)
        return command

    if _looks_like_powershell(command) and not _starts_with_shell_executable(stripped):
        encoded = base64.b64encode(command.encode("utf-16le")).decode("ascii")
        return f"powershell.exe -NoLogo -NoProfile -NonInteractive -EncodedCommand {encoded}"
    return command


def _starts_with_shell_executable(command: str) -> bool:
    first = command.split(None, 1)[0].strip('"').lower()
    return first in {"cmd", "cmd.exe", "powershell", "powershell.exe", "pwsh", "pwsh.exe"}


def _looks_like_powershell(command: str) -> bool:
    if re.search(r"(?<![\w-])(?:Get|Set|Select|Format|Where|ForEach|Write|Measure|Test|New|Remove|Convert|Out|Invoke|Start|Stop)-[A-Za-z]", command):
        return True
    return bool(re.search(r"(?:^|[;&|])\s*\$[A-Za-z_]", command))


def _is_sensitive_env_key(key: str) -> bool:
    normalized = key.upper()
    return any(keyword in normalized for keyword in _SENSITIVE_ENV_KEYWORDS)
