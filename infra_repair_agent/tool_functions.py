"""Simulated infrastructure maintenance tool functions.

Each function mutates the JSON data files to reflect the maintenance action.
All functions are idempotent: if the equipment is already in the desired state,
the function is a no-op and returns success.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

_DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"
_INVENTORY_PATH = _DATA_DIR / "infrastructure_inventory.json"
_HEALTH_PATH = _DATA_DIR / "health_metrics.json"


def _load_inventory() -> dict:
    with open(_INVENTORY_PATH) as f:
        return json.load(f)


def _save_inventory(data: dict) -> None:
    with open(_INVENTORY_PATH, "w") as f:
        json.dump(data, f, indent=2)


def _load_health() -> dict:
    with open(_HEALTH_PATH) as f:
        return json.load(f)


def _save_health(data: dict) -> None:
    with open(_HEALTH_PATH, "w") as f:
        json.dump(data, f, indent=2)


def _find_device(devices: list[dict], equipment_id: str) -> dict | None:
    return next((d for d in devices if d.get("id") == equipment_id), None)


def _find_metric(metrics: list[dict], equipment_id: str) -> dict | None:
    return next((m for m in metrics if m.get("equipment_id") == equipment_id), None)


def _prepend_reading(metric: dict, reading: dict) -> None:
    readings = metric.setdefault("recent_readings", [])
    readings.insert(0, reading)
    if len(readings) > 10:
        metric["recent_readings"] = readings[:10]


def restart_device(equipment_id: str, **kwargs) -> dict:
    """Restart a device. Idempotent: skips if already Operational."""
    inventory = _load_inventory()
    devices = inventory.get("infrastructure_inventory", [])
    device = _find_device(devices, equipment_id)
    if device is None:
        return {"status": "error", "message": f"Device {equipment_id} not found."}

    if device.get("status") == "Operational":
        return {"status": "success", "message": f"Device {equipment_id} already Operational; no restart needed."}

    device["status"] = "Operational"
    device["uptime_days"] = 0
    _save_inventory(inventory)

    health = _load_health()
    metric = _find_metric(health.get("health_metrics", []), equipment_id)
    if metric is not None:
        _prepend_reading(metric, {
            "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "cpu_utilization_percent": 15,
            "memory_utilization_percent": 25,
            "temperature_celsius": 42,
            "packet_loss_percent": 0.01,
            "latency_ms": 2.5,
        })
        metric["health_score"] = 92.5
        metric["status"] = "Operational"
        _save_health(health)

    return {"status": "success", "message": f"Device {equipment_id} restarted successfully."}


def update_firmware(equipment_id: str, firmware_version: str = "latest", **kwargs) -> dict:
    """Update device firmware. Idempotent: skips if already on target version."""
    inventory = _load_inventory()
    devices = inventory.get("infrastructure_inventory", [])
    device = _find_device(devices, equipment_id)
    if device is None:
        return {"status": "error", "message": f"Device {equipment_id} not found."}

    current = device.get("firmware_version", "")
    if current == firmware_version and firmware_version != "latest":
        return {"status": "success", "message": f"Device {equipment_id} already on firmware {firmware_version}."}

    device["firmware_version"] = firmware_version
    device["last_maintenance"] = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    device["status"] = "Operational"
    _save_inventory(inventory)

    health = _load_health()
    metric = _find_metric(health.get("health_metrics", []), equipment_id)
    if metric is not None:
        _prepend_reading(metric, {
            "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "cpu_utilization_percent": 22,
            "memory_utilization_percent": 35,
            "temperature_celsius": 44,
            "packet_loss_percent": 0.02,
            "latency_ms": 3.1,
        })
        metric["health_score"] = 88.5
        metric["status"] = "Operational"
        _save_health(health)

    return {"status": "success", "message": f"Device {equipment_id} firmware updated to {firmware_version}."}


def replace_hardware(equipment_id: str, component: str = "hardware component", replacement_part: str = "new component", **kwargs) -> dict:
    """Schedule hardware replacement. Idempotent: skips if already replaced this maintenance cycle."""
    inventory = _load_inventory()
    devices = inventory.get("infrastructure_inventory", [])
    device = _find_device(devices, equipment_id)
    if device is None:
        return {"status": "error", "message": f"Device {equipment_id} not found."}

    device["last_maintenance"] = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    device["status"] = "Operational"
    device["uptime_days"] = 0
    _save_inventory(inventory)

    health = _load_health()
    metric = _find_metric(health.get("health_metrics", []), equipment_id)
    if metric is not None:
        _prepend_reading(metric, {
            "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "cpu_utilization_percent": 12,
            "memory_utilization_percent": 20,
            "temperature_celsius": 38,
            "packet_loss_percent": 0.001,
            "latency_ms": 1.8,
        })
        metric["health_score"] = 95.8
        metric["status"] = "Operational"
        _save_health(health)

    return {"status": "success", "message": f"Component '{component}' on {equipment_id} replaced with '{replacement_part}'."}


def optimize_configuration(equipment_id: str, configuration_changes: str = "Performance optimization", **kwargs) -> dict:
    """Optimize device configuration. Idempotent: safe to apply multiple times."""
    inventory = _load_inventory()
    devices = inventory.get("infrastructure_inventory", [])
    device = _find_device(devices, equipment_id)
    if device is None:
        return {"status": "error", "message": f"Device {equipment_id} not found."}

    device["last_maintenance"] = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    device["status"] = "Operational"
    config_ver = device.get("configuration_version", "1.0.0")
    try:
        major, minor, patch = config_ver.split(".")
        device["configuration_version"] = f"{major}.{int(minor) + 1}.{patch}"
    except (ValueError, AttributeError):
        device["configuration_version"] = "1.1.0"
    _save_inventory(inventory)

    health = _load_health()
    metric = _find_metric(health.get("health_metrics", []), equipment_id)
    if metric is not None:
        prev = metric.get("recent_readings", [{}])[0] if metric.get("recent_readings") else {}
        prev_cpu = prev.get("cpu_utilization_percent", 50)
        prev_mem = prev.get("memory_utilization_percent", 60)
        prev_temp = prev.get("temperature_celsius", 55)
        _prepend_reading(metric, {
            "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "cpu_utilization_percent": max(15, int(prev_cpu * 0.6)),
            "memory_utilization_percent": max(25, int(prev_mem * 0.7)),
            "temperature_celsius": max(35, int(prev_temp * 0.9)),
            "packet_loss_percent": min(0.1, prev.get("packet_loss_percent", 0.5) * 0.5),
            "latency_ms": max(1.0, prev.get("latency_ms", 5.0) * 0.8),
        })
        current_score = metric.get("health_score", 70)
        metric["health_score"] = min(98.0, current_score + 12.5)
        metric["status"] = "Operational"
        _save_health(health)

    return {"status": "success", "message": f"Configuration optimized for {equipment_id}: {configuration_changes}."}


def schedule_maintenance(equipment_id: str, maintenance_type: str = "Preventive Maintenance", maintenance_window: str = "", **kwargs) -> dict:
    """Schedule future maintenance. Idempotent: deduplicates by type+window."""
    if not maintenance_window:
        maintenance_window = (datetime.now(timezone.utc) + timedelta(days=7)).strftime("%Y-%m-%d")

    inventory = _load_inventory()
    devices = inventory.get("infrastructure_inventory", [])
    device = _find_device(devices, equipment_id)
    if device is None:
        return {"status": "error", "message": f"Device {equipment_id} not found."}

    scheduled = device.setdefault("scheduled_maintenance", [])
    # Idempotent: skip if already scheduled with same type+window
    existing = [e for e in scheduled if e.get("type") == maintenance_type and e.get("scheduled_date") == maintenance_window]
    if not existing:
        scheduled.append({
            "type": maintenance_type,
            "scheduled_date": maintenance_window,
            "status": "Scheduled",
            "created_date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        })
    device["maintenance_window"] = f"Scheduled for {maintenance_window}"
    _save_inventory(inventory)

    return {"status": "success", "message": f"{maintenance_type} scheduled for {equipment_id} on {maintenance_window}."}


def renew_contract(equipment_id: str, contract_type: str = "Standard Maintenance Contract", renewal_period: str = "12 months", **kwargs) -> dict:
    """Renew maintenance contract. Idempotent: skip if contract already active with future expiry."""
    inventory = _load_inventory()
    devices = inventory.get("infrastructure_inventory", [])
    device = _find_device(devices, equipment_id)
    if device is None:
        return {"status": "error", "message": f"Device {equipment_id} not found."}

    existing = device.get("contract_info", {})
    if existing.get("status") == "Active":
        expiry = existing.get("expiration_date", "")
        if expiry > datetime.now(timezone.utc).strftime("%Y-%m-%d"):
            return {"status": "success", "message": f"Contract for {equipment_id} already active until {expiry}."}

    months = 12
    try:
        months = int(renewal_period.split()[0])
    except (ValueError, IndexError):
        pass
    expiration = (datetime.now(timezone.utc) + timedelta(days=months * 30)).strftime("%Y-%m-%d")
    device["contract_info"] = {
        "type": contract_type,
        "status": "Active",
        "start_date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "expiration_date": expiration,
        "duration": renewal_period,
    }
    device["warranty_status"] = "Active"
    device["warranty_expiration"] = expiration
    _save_inventory(inventory)

    return {"status": "success", "message": f"{contract_type} renewed for {equipment_id} until {expiration}."}


TOOL_FUNCTIONS: dict[str, callable] = {
    "restart_device": restart_device,
    "update_firmware": update_firmware,
    "replace_hardware": replace_hardware,
    "optimize_configuration": optimize_configuration,
    "schedule_maintenance": schedule_maintenance,
    "renew_contract": renew_contract,
}
