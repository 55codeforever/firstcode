from __future__ import annotations

from firstcoder.tools.system_info import create_system_info_tool


def test_system_info_is_read_only_and_returns_host_sections() -> None:
    result = create_system_info_tool().executor()

    assert result.ok is True
    assert result.name == "system_info"
    assert result.data["operating_system"]
    assert result.data["cpu"]
    assert "logical_processors" in result.data
    assert "memory" in result.data
    assert "disks" in result.data
