"""Temporal worker for the infrastructure repair agent."""
from __future__ import annotations

import asyncio
import os

from temporalio.client import Client
from temporalio.worker import Worker

from agent_harness.guards import run_guard_activity
from agent_harness.providers.claude import call_agent_api
from agent_harness.tools import run_tool_activity

from infra_repair_agent import TASK_QUEUE
from infra_repair_agent.workflow import InfraRepairWorkflow, InfraRepairWorkflowProactive


async def main() -> None:
    # Respect the same dotenv loading pattern as simple_chat_agent
    try:
        from simple_chat_agent.common.env import load_dotenv
        load_dotenv()
    except ImportError:
        pass

    client = await Client.connect(
        os.environ.get("TEMPORAL_ENDPOINT", "localhost:7233"),
        namespace=os.environ.get("TEMPORAL_NAMESPACE", "default"),
        tls=os.environ.get("TEMPORAL_TLS", "false").lower() in ("true", "1"),
    )

    worker = Worker(
        client,
        task_queue=TASK_QUEUE,
        workflows=[InfraRepairWorkflow, InfraRepairWorkflowProactive],
        activities=[
            call_agent_api,
            run_tool_activity,
            run_guard_activity,
        ],
    )
    print(f"Infra repair worker started on task queue: {TASK_QUEUE}")
    await worker.run()
