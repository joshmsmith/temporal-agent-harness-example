"""Agent tools for the infrastructure repair agent.

All side effects (file I/O) go through ctx.activity() and are routed by the
harness's generic run_tool_activity. The tool functions themselves are module-level
so the router can import them by qualified name.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from agent_harness.tool_types import ToolType
from agent_harness.tools import ToolContext, ToolResult, tool

from infra_repair_agent.tool_functions import TOOL_FUNCTIONS

_DATA_DIR = Path(__file__).resolve().parent.parent / "data"
_REPORTS_DIR = Path(__file__).resolve().parent.parent / "reports"


# ---------------------------------------------------------------------------
# Read tools
# ---------------------------------------------------------------------------

@tool(
    name="read_infrastructure_data",
    description=(
        "Load the current infrastructure inventory. Returns a list of all "
        "equipment with their id, type, location, status, firmware version, "
        "CPU/memory utilization, temperature, alerts, and warranty info."
    ),
    tool_type=ToolType.READ,
)
async def read_infrastructure_data(ctx: ToolContext) -> ToolResult:
    payload = await ctx.activity(_read_infrastructure_data_activity)
    return ToolResult(payload=payload, error="error" in payload)


async def _read_infrastructure_data_activity() -> dict:
    path = _DATA_DIR / "infrastructure_inventory.json"
    try:
        with open(path) as f:
            return json.load(f)
    except FileNotFoundError:
        return {"error": f"File not found: {path}"}
    except json.JSONDecodeError as exc:
        return {"error": f"JSON parse error: {exc}"}


@tool(
    name="read_health_metrics",
    description=(
        "Load the current health metrics for all equipment. Returns health "
        "scores, packet loss, latency, maintenance status, and recent "
        "telemetry readings."
    ),
    tool_type=ToolType.READ,
)
async def read_health_metrics(ctx: ToolContext) -> ToolResult:
    payload = await ctx.activity(_read_health_metrics_activity)
    return ToolResult(payload=payload, error="error" in payload)


async def _read_health_metrics_activity() -> dict:
    path = _DATA_DIR / "health_metrics.json"
    try:
        with open(path) as f:
            return json.load(f)
    except FileNotFoundError:
        return {"error": f"File not found: {path}"}
    except json.JSONDecodeError as exc:
        return {"error": f"JSON parse error: {exc}"}


@tool(
    name="read_equipment_life_expectancy",
    description=(
        "Load equipment life expectancy data. Returns age, expected end-of-life "
        "date, life used percentage, and status for each piece of equipment."
    ),
    tool_type=ToolType.READ,
)
async def read_equipment_life_expectancy(ctx: ToolContext) -> ToolResult:
    payload = await ctx.activity(_read_equipment_life_expectancy_activity)
    return ToolResult(payload=payload, error="error" in payload)


async def _read_equipment_life_expectancy_activity() -> dict:
    path = _DATA_DIR / "equipment_life_expectancy.json"
    try:
        with open(path) as f:
            return json.load(f)
    except FileNotFoundError:
        return {"error": f"File not found: {path}"}
    except json.JSONDecodeError as exc:
        return {"error": f"JSON parse error: {exc}"}


# ---------------------------------------------------------------------------
# Mutating tools
# ---------------------------------------------------------------------------

AVAILABLE_ACTIONS = list(TOOL_FUNCTIONS.keys())


@tool(
    name="execute_repair_action",
    description=(
        "Execute a single maintenance action on a piece of equipment. "
        f"Available actions: {', '.join(AVAILABLE_ACTIONS)}. "
        "The arguments dict should contain the parameters appropriate for the "
        "chosen action (e.g. firmware_version, component, replacement_part, "
        "configuration_changes, maintenance_window, renewal_period). "
        "Always include equipment_id in arguments."
    ),
    tool_type=ToolType.MUTATING,
)
async def execute_repair_action(
    ctx: ToolContext,
    equipment_id: str,
    action: str,
    arguments: dict,
) -> ToolResult:
    payload = await ctx.activity(
        _execute_repair_action_activity,
        args={
            "equipment_id": equipment_id,
            "action": action,
            "arguments": arguments,
            "idempotency_key": ctx.idempotency_key(equipment_id, action),
        },
    )
    return ToolResult(payload=payload, error=payload.get("status") == "error")


async def _execute_repair_action_activity(
    equipment_id: str,
    action: str,
    arguments: dict,
    idempotency_key: str,
) -> dict:
    fn = TOOL_FUNCTIONS.get(action)
    if fn is None:
        return {"status": "error", "message": f"Unknown action '{action}'. Available: {AVAILABLE_ACTIONS}"}
    try:
        result = fn(equipment_id=equipment_id, **arguments)
        return result
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "message": str(exc)}


@tool(
    name="write_report",
    description=(
        "Write a markdown report file to the reports/ directory. "
        "Use this to document the analysis, repair plan, or execution summary. "
        "Returns the path of the written file."
    ),
    tool_type=ToolType.READ,
)
async def write_report(ctx: ToolContext, title: str, content: str) -> ToolResult:
    payload = await ctx.activity(
        _write_report_activity,
        args={"title": title, "content": content},
    )
    return ToolResult(payload=payload, error="error" in payload)


async def _write_report_activity(title: str, content: str) -> dict:
    _REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    safe_title = "".join(c if c.isalnum() or c in "-_" else "_" for c in title.lower().replace(" ", "_"))
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    filename = f"{timestamp}_{safe_title}.md"
    path = _REPORTS_DIR / filename
    full_content = f"# {title}\n\n*Generated: {datetime.now(timezone.utc).isoformat()}Z*\n\n{content}"
    path.write_text(full_content)
    return {"path": str(path), "filename": filename}
