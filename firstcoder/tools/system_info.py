"""Cross-platform read-only host configuration inspection."""

from __future__ import annotations

import ctypes
import json
import os
import platform
import shutil
import string
from pathlib import Path
from typing import Any

from firstcoder.tools.types import Tool, ToolResult, make_error_result, make_text_result
from firstcoder.utils.introspection import tool_from_function


def create_system_info_tool() -> Tool:
    """Create a read-only tool for basic host configuration."""

    def system_info() -> ToolResult:
        """Read safe OS, CPU, memory, disk, and display-adapter information."""

        try:
            info = _collect_system_info()
        except Exception as exc:  # noqa: BLE001
            return make_error_result("system_info", f"读取系统配置失败：{exc}")

        content = json.dumps(info, ensure_ascii=False, indent=2, sort_keys=True)
        return make_text_result("system_info", content, **info)

    return tool_from_function(system_info)


def _collect_system_info() -> dict[str, Any]:
    info: dict[str, Any] = {
        "operating_system": platform.system() or os.name,
        "os_release": platform.release(),
        "os_version": platform.version(),
        "architecture": platform.machine(),
        "hostname": platform.node(),
        "python_version": platform.python_version(),
        "cpu": platform.processor() or "unknown",
        "logical_processors": os.cpu_count(),
        "memory": _memory_info(),
        "disks": _disk_info(),
    }
    if os.name == "nt":
        info["windows_display_adapters"] = _windows_display_adapters()
    return info


def _memory_info() -> dict[str, float | None]:
    if os.name == "nt":
        try:
            class _MemoryStatus(ctypes.Structure):
                _fields_ = [
                    ("length", ctypes.c_ulong),
                    ("memory_load", ctypes.c_ulong),
                    ("total_physical", ctypes.c_ulonglong),
                    ("available_physical", ctypes.c_ulonglong),
                    ("total_page_file", ctypes.c_ulonglong),
                    ("available_page_file", ctypes.c_ulonglong),
                    ("total_virtual", ctypes.c_ulonglong),
                    ("available_virtual", ctypes.c_ulonglong),
                    ("available_extended_virtual", ctypes.c_ulonglong),
                ]

            status = _MemoryStatus()
            status.length = ctypes.sizeof(_MemoryStatus)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return {
                    "total_gb": round(status.total_physical / 1024**3, 1),
                    "available_gb": round(status.available_physical / 1024**3, 1),
                    "load_percent": int(status.memory_load),
                }
        except (AttributeError, OSError, TypeError):
            pass
    return {"total_gb": None, "available_gb": None, "load_percent": None}


def _disk_info() -> list[dict[str, Any]]:
    disks: list[dict[str, Any]] = []
    roots = (f"{letter}:\\" for letter in string.ascii_uppercase) if os.name == "nt" else ("/",)
    for root in roots:
        if os.name == "nt" and not os.path.exists(root):
            continue
        try:
            usage = shutil.disk_usage(root)
        except OSError:
            continue
        disks.append(
            {
                "path": root,
                "total_gb": round(usage.total / 1024**3, 1),
                "used_gb": round(usage.used / 1024**3, 1),
                "free_gb": round(usage.free / 1024**3, 1),
            }
        )
    return disks


def _windows_display_adapters() -> list[dict[str, str]]:
    try:
        import winreg

        root_path = r"SYSTEM\CurrentControlSet\Control\Video"
        adapters: list[dict[str, str]] = []
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, root_path) as root:
            for index in range(winreg.QueryInfoKey(root)[0]):
                try:
                    guid = winreg.EnumKey(root, index)
                    with winreg.OpenKey(root, f"{guid}\\0000") as adapter:
                        description = _registry_value(adapter, "DriverDesc")
                        provider = _registry_value(adapter, "ProviderName")
                        if description:
                            adapters.append({"name": description, "provider": provider or ""})
                except OSError:
                    continue
        return adapters
    except (ImportError, OSError):
        return []


def _registry_value(key: Any, name: str) -> str | None:
    try:
        value, _ = __import__("winreg").QueryValueEx(key, name)
    except OSError:
        return None
    return str(value) if value is not None else None
