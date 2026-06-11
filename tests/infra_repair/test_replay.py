"""Replay test — captures a real workflow history and replays it to confirm no non-determinism.

Run this test after capturing a workflow history:
    temporal workflow show -w <workflow-id> -o json > tests/infra_repair/fixtures/completed_run.json

The fixture file is not committed; this test is skipped when it is absent.
"""
from __future__ import annotations

from pathlib import Path

import pytest
from temporalio.client import WorkflowHistory
from temporalio.worker import Replayer

from infra_repair_agent.workflow import InfraRepairWorkflow, InfraRepairWorkflowProactive

_FIXTURE_DIR = Path(__file__).parent / "fixtures"


@pytest.mark.asyncio
async def test_replay_one_shot_workflow():
    history_file = _FIXTURE_DIR / "completed_run.json"
    if not history_file.exists():
        pytest.skip("No captured history fixture — run a workflow and export it first.")

    replayer = Replayer(workflows=[InfraRepairWorkflow, InfraRepairWorkflowProactive])
    history = WorkflowHistory.from_json("infra-repair", history_file.read_text())
    await replayer.replay_workflow(history)
