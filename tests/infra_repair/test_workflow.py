"""Workflow integration tests using WorkflowEnvironment with time-skipping."""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from agent_harness.guards import run_guard_activity
from agent_harness.providers.claude import call_agent_api
from agent_harness.tools import run_tool_activity
from infra_repair_agent.workflow import (
    InfraRepairRequest,
    InfraRepairWorkflow,
    InfraRepairWorkflowProactive,
)


@pytest.fixture()
def patched_data(tmp_path, monkeypatch):
    """Copy data files into a tmp dir and patch tool_functions + tools paths."""
    real_data = Path(__file__).resolve().parent.parent.parent / "data"
    dest = tmp_path / "data"
    shutil.copytree(real_data, dest)

    import infra_repair_agent.tool_functions as tf
    import infra_repair_agent.tools as t

    monkeypatch.setattr(tf, "_DATA_DIR", dest)
    monkeypatch.setattr(tf, "_INVENTORY_PATH", dest / "infrastructure_inventory.json")
    monkeypatch.setattr(tf, "_HEALTH_PATH", dest / "health_metrics.json")
    monkeypatch.setattr(t, "_DATA_DIR", dest)
    monkeypatch.setattr(t, "_REPORTS_DIR", tmp_path / "reports")
    return dest


@pytest.mark.asyncio
async def test_workflow_auto_approve_completes(patched_data):
    """With auto_approve=True the workflow should reach COMPLETED end-to-end."""
    async with await WorkflowEnvironment.start_time_skipping() as env:
        async with Worker(
            env.client,
            task_queue="test-infra-repair",
            workflows=[InfraRepairWorkflow],
            activities=[call_agent_api, run_tool_activity, run_guard_activity],
        ):
            handle = await env.client.start_workflow(
                InfraRepairWorkflow.run,
                InfraRepairRequest(auto_approve=True),
                id="test-auto-approve",
                task_queue="test-infra-repair",
            )
            result = await handle.result()
            assert result.status == "COMPLETED"
            assert result.plan  # Agent should have produced a plan


@pytest.mark.asyncio
async def test_workflow_approval_gate(patched_data):
    """Workflow should pause at PENDING-APPROVAL until signalled."""
    async with await WorkflowEnvironment.start_time_skipping() as env:
        async with Worker(
            env.client,
            task_queue="test-infra-repair",
            workflows=[InfraRepairWorkflow],
            activities=[call_agent_api, run_tool_activity, run_guard_activity],
        ):
            handle = await env.client.start_workflow(
                InfraRepairWorkflow.run,
                InfraRepairRequest(auto_approve=False),
                id="test-approval-gate",
                task_queue="test-infra-repair",
            )

            # Wait until PENDING-APPROVAL
            import asyncio
            for _ in range(60):
                status = await handle.query(InfraRepairWorkflow.get_status)
                if status == "PENDING-APPROVAL":
                    break
                await asyncio.sleep(0.5)

            status = await handle.query(InfraRepairWorkflow.get_status)
            assert status == "PENDING-APPROVAL"

            # Approve
            await handle.signal(InfraRepairWorkflow.approve_repair, "test-approver")
            result = await handle.result()
            assert result.status == "COMPLETED"


@pytest.mark.asyncio
async def test_workflow_rejection(patched_data):
    """Workflow should return REJECTED status when RejectRepair signal is sent."""
    async with await WorkflowEnvironment.start_time_skipping() as env:
        async with Worker(
            env.client,
            task_queue="test-infra-repair",
            workflows=[InfraRepairWorkflow],
            activities=[call_agent_api, run_tool_activity, run_guard_activity],
        ):
            handle = await env.client.start_workflow(
                InfraRepairWorkflow.run,
                InfraRepairRequest(auto_approve=False),
                id="test-rejection",
                task_queue="test-infra-repair",
            )

            import asyncio
            for _ in range(60):
                status = await handle.query(InfraRepairWorkflow.get_status)
                if status == "PENDING-APPROVAL":
                    break
                await asyncio.sleep(0.5)

            await handle.signal(InfraRepairWorkflow.reject_repair, "test-rejecter")
            result = await handle.result()
            assert result.status == "REJECTED"


@pytest.mark.asyncio
async def test_proactive_workflow_exits_on_signal(patched_data):
    """Proactive workflow should exit cleanly when RequestExit is signalled."""
    async with await WorkflowEnvironment.start_time_skipping() as env:
        async with Worker(
            env.client,
            task_queue="test-infra-repair",
            workflows=[InfraRepairWorkflowProactive],
            activities=[call_agent_api, run_tool_activity, run_guard_activity],
        ):
            handle = await env.client.start_workflow(
                InfraRepairWorkflowProactive.run,
                InfraRepairRequest(auto_approve=True),
                id="test-proactive-exit",
                task_queue="test-infra-repair",
            )

            # Let one cycle start then request exit
            import asyncio
            await asyncio.sleep(1)
            await handle.signal(InfraRepairWorkflowProactive.request_exit)

            result = await handle.result()
            assert result.status in ("EXITED", "COMPLETED")
