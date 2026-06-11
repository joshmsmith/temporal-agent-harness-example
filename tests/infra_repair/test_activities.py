"""Unit tests for infra_repair_agent tool activity functions."""
from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest


@pytest.fixture()
def data_dir(tmp_path: Path) -> Path:
    """Copy the real data files into a temp dir and patch the module paths."""
    real_data = Path(__file__).resolve().parent.parent.parent / "data"
    dest = tmp_path / "data"
    shutil.copytree(real_data, dest)
    return dest


@pytest.fixture(autouse=True)
def patch_data_dir(data_dir: Path, monkeypatch):
    """Point tool_functions and tools at the tmp data directory."""
    import infra_repair_agent.tool_functions as tf
    import infra_repair_agent.tools as t

    monkeypatch.setattr(tf, "_DATA_DIR", data_dir)
    monkeypatch.setattr(tf, "_INVENTORY_PATH", data_dir / "infrastructure_inventory.json")
    monkeypatch.setattr(tf, "_HEALTH_PATH", data_dir / "health_metrics.json")
    monkeypatch.setattr(t, "_DATA_DIR", data_dir)


class TestToolFunctions:
    def test_restart_device_sets_operational(self, data_dir: Path):
        from infra_repair_agent.tool_functions import restart_device

        result = restart_device("EQ-10001")
        assert result["status"] == "success"

        inventory = json.loads((data_dir / "infrastructure_inventory.json").read_text())
        device = next(d for d in inventory["infrastructure_inventory"] if d["id"] == "EQ-10001")
        assert device["status"] == "Operational"
        assert device["uptime_days"] == 0

    def test_restart_device_idempotent(self, data_dir: Path):
        """Calling restart_device twice should still succeed (idempotent)."""
        from infra_repair_agent.tool_functions import restart_device

        restart_device("EQ-10001")
        result = restart_device("EQ-10001")
        # Already Operational — should return success (no-op message)
        assert result["status"] == "success"

    def test_restart_device_unknown_id(self):
        from infra_repair_agent.tool_functions import restart_device

        result = restart_device("EQ-NOTEXIST")
        assert result["status"] == "error"

    def test_update_firmware(self, data_dir: Path):
        from infra_repair_agent.tool_functions import update_firmware

        result = update_firmware("EQ-10001", firmware_version="13.0.0")
        assert result["status"] == "success"

        inventory = json.loads((data_dir / "infrastructure_inventory.json").read_text())
        device = next(d for d in inventory["infrastructure_inventory"] if d["id"] == "EQ-10001")
        assert device["firmware_version"] == "13.0.0"

    def test_update_firmware_idempotent(self, data_dir: Path):
        from infra_repair_agent.tool_functions import update_firmware

        update_firmware("EQ-10001", firmware_version="13.0.0")
        result = update_firmware("EQ-10001", firmware_version="13.0.0")
        assert result["status"] == "success"

    def test_optimize_configuration_increments_version(self, data_dir: Path):
        from infra_repair_agent.tool_functions import optimize_configuration

        inventory_before = json.loads((data_dir / "infrastructure_inventory.json").read_text())
        device_before = next(d for d in inventory_before["infrastructure_inventory"] if d["id"] == "EQ-10001")
        version_before = device_before.get("configuration_version", "1.0.0")

        result = optimize_configuration("EQ-10001")
        assert result["status"] == "success"

        inventory_after = json.loads((data_dir / "infrastructure_inventory.json").read_text())
        device_after = next(d for d in inventory_after["infrastructure_inventory"] if d["id"] == "EQ-10001")
        major_b, minor_b, patch_b = version_before.split(".")
        major_a, minor_a, patch_a = device_after["configuration_version"].split(".")
        assert major_a == major_b
        assert int(minor_a) == int(minor_b) + 1

    def test_schedule_maintenance_adds_entry(self, data_dir: Path):
        from infra_repair_agent.tool_functions import schedule_maintenance

        result = schedule_maintenance("EQ-10001", maintenance_type="Preventive", maintenance_window="2026-12-01")
        assert result["status"] == "success"

        inventory = json.loads((data_dir / "infrastructure_inventory.json").read_text())
        device = next(d for d in inventory["infrastructure_inventory"] if d["id"] == "EQ-10001")
        entries = device.get("scheduled_maintenance", [])
        assert any(e["type"] == "Preventive" and e["scheduled_date"] == "2026-12-01" for e in entries)

    def test_schedule_maintenance_idempotent(self, data_dir: Path):
        from infra_repair_agent.tool_functions import schedule_maintenance

        schedule_maintenance("EQ-10001", maintenance_type="Preventive", maintenance_window="2026-12-01")
        schedule_maintenance("EQ-10001", maintenance_type="Preventive", maintenance_window="2026-12-01")

        inventory = json.loads((data_dir / "infrastructure_inventory.json").read_text())
        device = next(d for d in inventory["infrastructure_inventory"] if d["id"] == "EQ-10001")
        entries = [
            e for e in device.get("scheduled_maintenance", [])
            if e["type"] == "Preventive" and e["scheduled_date"] == "2026-12-01"
        ]
        assert len(entries) == 1

    def test_renew_contract(self, data_dir: Path):
        from infra_repair_agent.tool_functions import renew_contract

        result = renew_contract("EQ-10003", contract_type="Extended Warranty", renewal_period="12 months")
        assert result["status"] == "success"

        inventory = json.loads((data_dir / "infrastructure_inventory.json").read_text())
        device = next(d for d in inventory["infrastructure_inventory"] if d["id"] == "EQ-10003")
        assert device["contract_info"]["status"] == "Active"
        assert device["warranty_status"] == "Active"

    def test_replace_hardware(self, data_dir: Path):
        from infra_repair_agent.tool_functions import replace_hardware

        result = replace_hardware("EQ-10003", component="NIC", replacement_part="NIC-v2")
        assert result["status"] == "success"

        inventory = json.loads((data_dir / "infrastructure_inventory.json").read_text())
        device = next(d for d in inventory["infrastructure_inventory"] if d["id"] == "EQ-10003")
        assert device["status"] == "Operational"


class TestToolActivities:
    @pytest.mark.asyncio
    async def test_read_infrastructure_data_activity(self, data_dir: Path):
        from infra_repair_agent.tools import _read_infrastructure_data_activity

        result = await _read_infrastructure_data_activity()
        assert "infrastructure_inventory" in result
        assert len(result["infrastructure_inventory"]) > 0

    @pytest.mark.asyncio
    async def test_read_health_metrics_activity(self, data_dir: Path):
        from infra_repair_agent.tools import _read_health_metrics_activity

        result = await _read_health_metrics_activity()
        assert "health_metrics" in result

    @pytest.mark.asyncio
    async def test_read_equipment_life_expectancy_activity(self, data_dir: Path):
        from infra_repair_agent.tools import _read_equipment_life_expectancy_activity

        result = await _read_equipment_life_expectancy_activity()
        assert "equipment_life_expectancy" in result

    @pytest.mark.asyncio
    async def test_execute_repair_action_activity(self, data_dir: Path):
        from infra_repair_agent.tools import _execute_repair_action_activity

        result = await _execute_repair_action_activity(
            equipment_id="EQ-10001",
            action="restart_device",
            arguments={},
            idempotency_key="test-key",
        )
        assert result["status"] == "success"

    @pytest.mark.asyncio
    async def test_execute_repair_action_unknown_action(self):
        from infra_repair_agent.tools import _execute_repair_action_activity

        result = await _execute_repair_action_activity(
            equipment_id="EQ-10001",
            action="blow_up_datacenter",
            arguments={},
            idempotency_key="test-key",
        )
        assert result["status"] == "error"

    @pytest.mark.asyncio
    async def test_write_report_activity(self, tmp_path: Path):
        from infra_repair_agent import tools as t
        import infra_repair_agent.tools as tools_mod

        monkeypatched_reports = tmp_path / "reports"
        original = tools_mod._REPORTS_DIR
        tools_mod._REPORTS_DIR = monkeypatched_reports
        try:
            result = await tools_mod._write_report_activity(
                title="Test Report",
                content="## Test\n\nThis is a test.",
            )
            assert "path" in result
            written = Path(result["path"])
            assert written.exists()
            text = written.read_text()
            assert "Test Report" in text
            assert "## Test" in text
        finally:
            tools_mod._REPORTS_DIR = original
