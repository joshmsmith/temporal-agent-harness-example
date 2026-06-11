"""Start a one-shot InfraRepairWorkflow."""
from __future__ import annotations

import argparse
import asyncio
import os
import subprocess
import sys
import uuid

from temporalio.client import Client
from temporalio.common import WorkflowIDConflictPolicy

from infra_repair_agent import TASK_QUEUE
from infra_repair_agent.workflow import InfraRepairRequest, InfraRepairWorkflow


async def main() -> None:
    parser = argparse.ArgumentParser(description="Start an infrastructure repair workflow.")
    parser.add_argument("--auto-approve", action="store_true", help="Automatically approve the repair plan.")
    parser.add_argument("--reset-data", action="store_true", help="Reset JSON data files to git HEAD before starting.")
    parser.add_argument("--model", default="claude-sonnet-4-5", help="Claude model to use.")
    parser.add_argument("--workflow-id", default=None, help="Override workflow ID (default: auto-generated).")
    args = parser.parse_args()

    if args.reset_data:
        print("Resetting data files to git HEAD...")
        subprocess.run(
            ["git", "checkout", "HEAD", "--", "data/"],
            check=True,
            capture_output=True,
        )
        print("Data files reset.")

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

    workflow_id = args.workflow_id or f"infra-repair-{uuid.uuid4()}"
    request = InfraRepairRequest(
        auto_approve=args.auto_approve,
        model=args.model,
    )

    handle = await client.start_workflow(
        InfraRepairWorkflow.run,
        request,
        id=workflow_id,
        task_queue=TASK_QUEUE,
        id_conflict_policy=WorkflowIDConflictPolicy.FAIL,
    )
    print(f"Workflow started: {workflow_id}")
    print(f"Temporal UI: http://localhost:8233/namespaces/default/workflows/{workflow_id}")

    print("Waiting for workflow to reach PENDING-APPROVAL or complete...")
    while True:
        status = await handle.query(InfraRepairWorkflow.get_status)
        print(f"  Status: {status}")
        if status in ("PENDING-APPROVAL", "COMPLETED", "REJECTED"):
            break
        await asyncio.sleep(2)

    if status == "PENDING-APPROVAL":
        plan = await handle.query(InfraRepairWorkflow.get_plan)
        print("\n" + "=" * 60)
        print("PROPOSED REPAIR PLAN:")
        print("=" * 60)
        print(plan)
        print("=" * 60)
        print(f"\nTo approve: python -m infra_repair_agent.approve_workflow --workflow-id {workflow_id}")
        print(f"To reject:  python -m infra_repair_agent.approve_workflow --workflow-id {workflow_id} --reject")
        return

    result = await handle.result()
    print(f"\nWorkflow complete. Status: {result.status}")
    if result.repair_summary:
        print(f"\nRepair summary:\n{result.repair_summary}")


if __name__ == "__main__":
    asyncio.run(main())
