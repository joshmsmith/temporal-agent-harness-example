"""Query the status and context of a running InfraRepairWorkflow."""
from __future__ import annotations

import argparse
import asyncio
import json
import os

from temporalio.client import Client

from infra_repair_agent.workflow import InfraRepairWorkflow


async def main() -> None:
    parser = argparse.ArgumentParser(description="Query an infra repair workflow.")
    parser.add_argument("--workflow-id", required=True, help="Workflow ID to query.")
    parser.add_argument("--plan", action="store_true", help="Print the full repair plan.")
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
    ctx = await handle.query(InfraRepairWorkflow.get_context)
    print(json.dumps(ctx, indent=2))

    if args.plan and ctx.get("plan"):
        print("\n" + "=" * 60)
        print("REPAIR PLAN:")
        print("=" * 60)
        print(ctx["plan"])


if __name__ == "__main__":
    asyncio.run(main())
