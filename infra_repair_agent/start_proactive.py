"""Start a proactive (continuous loop) InfraRepairWorkflowProactive."""
from __future__ import annotations

import argparse
import asyncio
import os
import subprocess

from temporalio.client import Client
from temporalio.common import WorkflowIDConflictPolicy

from infra_repair_agent import TASK_QUEUE
from infra_repair_agent.workflow import InfraRepairRequest, InfraRepairWorkflowProactive


async def main() -> None:
    parser = argparse.ArgumentParser(description="Start the proactive infrastructure repair workflow.")
    parser.add_argument("--auto-approve", action="store_true", help="Auto-approve routine repairs.")
    parser.add_argument("--reset-data", action="store_true", help="Reset JSON data files to git HEAD before starting.")
    parser.add_argument("--model", default="claude-sonnet-4-5", help="Claude model to use.")
    parser.add_argument("--user", default="local", help="User identifier (used in workflow ID).")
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

    workflow_id = f"infra-repair-proactive-{args.user}"
    request = InfraRepairRequest(
        auto_approve=args.auto_approve,
        model=args.model,
    )

    handle = await client.start_workflow(
        InfraRepairWorkflowProactive.run,
        request,
        id=workflow_id,
        task_queue=TASK_QUEUE,
        # ALLOW_DUPLICATE lets the script be safely re-run if the workflow is
        # already running — it will just attach and print the current status.
        id_conflict_policy=WorkflowIDConflictPolicy.USE_EXISTING,
    )
    print(f"Proactive workflow running: {workflow_id}")
    print(f"Temporal UI: http://localhost:8233/namespaces/default/workflows/{workflow_id}")

    print("Polling status (Ctrl-C to detach)...")
    try:
        while True:
            status = await handle.query(InfraRepairWorkflowProactive.get_status)
            iteration = await handle.query(InfraRepairWorkflowProactive.get_iteration)
            print(f"  Iteration {iteration} — Status: {status}")
            if status in ("EXITED", "COMPLETED"):
                break
            await asyncio.sleep(3)
    except KeyboardInterrupt:
        print("\nDetached. Workflow continues running in the background.")
        print(f"To exit: python -m infra_repair_agent.approve_workflow --workflow-id {workflow_id} --exit")


if __name__ == "__main__":
    asyncio.run(main())
