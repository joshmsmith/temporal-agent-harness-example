"""FastAPI routes for the infrastructure repair agent."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any, Callable

from fastapi import APIRouter, HTTPException, Request
from temporalio.client import Client
from temporalio.common import WorkflowIDConflictPolicy
from temporalio.service import RPCError, RPCStatusCode

from infra_repair_agent import TASK_QUEUE
from infra_repair_agent.workflow import (
    InfraRepairRequest,
    InfraRepairWorkflow,
    InfraRepairWorkflowProactive,
)


@dataclass(frozen=True)
class InfraRepairRouteDeps:
    client: Callable[[], Client]
    current_user: Callable[[Request], Any]


def create_infra_repair_router(deps: InfraRepairRouteDeps) -> APIRouter:
    router = APIRouter()

    @router.post("/api/infra-repair/start")
    async def start_repair(request: Request, body: dict = None) -> dict[str, Any]:
        deps.current_user(request)
        body = body or {}
        workflow_id = f"infra-repair-{uuid.uuid4()}"
        wf_request = InfraRepairRequest(
            auto_approve=bool(body.get("auto_approve", False)),
            model=body.get("model", "claude-sonnet-4-5"),
        )
        client = deps.client()
        await client.start_workflow(
            InfraRepairWorkflow.run,
            wf_request,
            id=workflow_id,
            task_queue=TASK_QUEUE,
            id_conflict_policy=WorkflowIDConflictPolicy.FAIL,
        )
        return {"workflow_id": workflow_id}

    @router.get("/api/infra-repair/{workflow_id}/status")
    async def get_repair_status(request: Request, workflow_id: str) -> dict[str, Any]:
        deps.current_user(request)
        client = deps.client()
        handle = client.get_workflow_handle(workflow_id)
        try:
            ctx = await handle.query(InfraRepairWorkflow.get_context)
        except RPCError as exc:
            if exc.status == RPCStatusCode.NOT_FOUND:
                raise HTTPException(status_code=404, detail="Workflow not found")
            raise HTTPException(status_code=500, detail=str(exc))
        return ctx

    @router.post("/api/infra-repair/{workflow_id}/approve")
    async def approve_repair(request: Request, workflow_id: str, body: dict = None) -> dict[str, Any]:
        deps.current_user(request)
        body = body or {}
        approver = body.get("approver", "web-ui")
        client = deps.client()
        handle = client.get_workflow_handle(workflow_id)
        try:
            await handle.signal(InfraRepairWorkflow.approve_repair, approver)
        except RPCError as exc:
            if exc.status == RPCStatusCode.NOT_FOUND:
                raise HTTPException(status_code=404, detail="Workflow not found")
            raise HTTPException(status_code=500, detail=str(exc))
        return {"ok": True}

    @router.post("/api/infra-repair/{workflow_id}/reject")
    async def reject_repair(request: Request, workflow_id: str, body: dict = None) -> dict[str, Any]:
        deps.current_user(request)
        body = body or {}
        rejecter = body.get("rejecter", "web-ui")
        client = deps.client()
        handle = client.get_workflow_handle(workflow_id)
        try:
            await handle.signal(InfraRepairWorkflow.reject_repair, rejecter)
        except RPCError as exc:
            if exc.status == RPCStatusCode.NOT_FOUND:
                raise HTTPException(status_code=404, detail="Workflow not found")
            raise HTTPException(status_code=500, detail=str(exc))
        return {"ok": True}

    return router
