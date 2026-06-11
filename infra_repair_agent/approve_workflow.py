"""Send ApproveRepair or RejectRepair signal to a running InfraRepairWorkflow."""
from __future__ import annotations

import argparse
import asyncio
import os

from temporalio.client import Client

from infra_repair_agent.workflow import InfraRepairWorkflow, InfraRepairWorkflowProactive


async def main() -> None:
    parser = argparse.ArgumentParser(description="Approve or reject a pending infra repair.")
    parser.add_argument("--workflow-id", required=True, help="ID of the workflow to signal.")
    parser.add_argument("--reject", action="store_true", help="Reject the repair (default: approve).")
    parser.add_argument("--approver", default="", help="Name of the approver (logged in workflow context).")
    parser.add_argument("--exit", dest="exit_workflow", action="store_true", help="Send RequestExit to a proactive workflow.")
    args = parser.parse_args()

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

    handle = client.get_workflow_handle(args.workflow_id)

    if args.exit_workflow:
        await handle.signal(InfraRepairWorkflowProactive.request_exit)
        print(f"Exit signal sent to {args.workflow_id}")
    elif args.reject:
        await handle.signal(InfraRepairWorkflow.reject_repair, args.approver or "cli-user")
        print(f"Rejection sent to {args.workflow_id}")
    else:
        await handle.signal(InfraRepairWorkflow.approve_repair, args.approver or "cli-user")
        print(f"Approval sent to {args.workflow_id}")


if __name__ == "__main__":
    asyncio.run(main())
