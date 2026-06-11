"""Infrastructure Repair Agent workflows.

Two workflow types:
- InfraRepairWorkflow: one-shot DAPER cycle with human approval gate.
- InfraRepairWorkflowProactive: continuous loop that runs DAPER on a timer,
  auto-approving when the model's confidence is high enough.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import timedelta

from temporalio import workflow
from temporalio.exceptions import ApplicationError

with workflow.unsafe.imports_passed_through():
    from agent_harness.agent import ContinueAsNewPolicy
    from agent_harness.guards import GuardPolicy
    from agent_harness.messages import message_text
    from agent_harness.providers.claude import ClaudeAgent
    from agent_harness.tool_types import ToolType
    from agent_harness.tools import ToolSet
    from infra_repair_agent.tools import (
        execute_repair_action,
        read_equipment_life_expectancy,
        read_health_metrics,
        read_infrastructure_data,
        write_report,
    )

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

DEFAULT_MODEL = "claude-sonnet-4-5"
DEFAULT_MAX_TOKENS = 8_192
DEFAULT_MAX_TURNS = 20
APPROVAL_TIMEOUT = timedelta(hours=12)
PROACTIVE_CYCLE_WAIT = timedelta(days=1)
ITERATIONS_BEFORE_CAN = 10

# Keywords the model must include in its analysis phase reply to qualify for
# auto-approval in the proactive workflow.
AUTO_APPROVE_MARKER = "AUTO-APPROVE"

_ANALYSIS_SYSTEM_PROMPT = """\
You are an expert infrastructure reliability engineer performing a DAPER analysis
(Detect, Analyze, Plan, Execute, Report).

You have three read tools available:
- read_infrastructure_data: load the equipment inventory
- read_health_metrics: load the current health metrics
- read_equipment_life_expectancy: load end-of-life data
- write_report: write a markdown report documenting your analysis

## Your task

1. DETECT: Call all three read tools to gather the full picture.
2. ANALYZE: Identify which equipment has critical issues (Down, high utilization,
   past end-of-life, low health score). Categorize by severity: critical / warning / info.
3. PLAN: For each affected piece of equipment, propose one or more maintenance actions.
   Available actions: restart_device, update_firmware, replace_hardware,
   optimize_configuration, schedule_maintenance, renew_contract.
4. Write a planning report with write_report summarizing your findings and proposed actions.
5. Return a structured plain-text summary of the proposed repair plan in your final
   reply, formatted as follows:

REPAIR PLAN:
- EQ-XXXXX: <action_name>(arg1=val1, ...): <reason>
- EQ-XXXXX: <action_name>(...): <reason>
...
OVERALL CONFIDENCE: <0.0-1.0>
<If confidence > 0.9 and all issues are routine (no hardware replacement, no
 contract renewal for critical gear), append exactly: AUTO-APPROVE>
"""

_EXECUTION_SYSTEM_PROMPT = """\
You are an infrastructure reliability engineer executing an approved repair plan.

You have access to:
- execute_repair_action: run a maintenance action on a piece of equipment
- write_report: write a markdown report documenting the work done

## Your task

Execute every action in the approved plan below. For each action:
1. Call execute_repair_action with the appropriate equipment_id, action, and arguments.
2. Record the result.

After all actions are complete, call write_report with:
- title: "Infrastructure Repair Execution Report"
- content: a markdown summary of every action taken, its result, and the
  equipment status after the action.

Return a brief plain-text summary of what was done in your final reply.
"""


# ---------------------------------------------------------------------------
# Dataclasses
# ---------------------------------------------------------------------------

@dataclass
class InfraRepairRequest:
    auto_approve: bool = False
    model: str = DEFAULT_MODEL
    max_tokens: int = DEFAULT_MAX_TOKENS
    max_turns: int = DEFAULT_MAX_TURNS


@dataclass
class InfraRepairResult:
    status: str
    plan: str = ""
    repair_summary: str = ""
    report_path: str = ""


# ---------------------------------------------------------------------------
# One-shot workflow
# ---------------------------------------------------------------------------

@workflow.defn
class InfraRepairWorkflow:
    def __init__(self) -> None:
        self._status: str = "INITIALIZING"
        self._plan: str = ""
        self._repair_summary: str = ""
        self._report_path: str = ""
        self._approved: bool = False
        self._rejected: bool = False
        self._approver: str = ""

    # -- Signals (state mutations only, no awaits) --

    @workflow.signal
    async def approve_repair(self, approver: str = "") -> None:
        if self._status == "PENDING-APPROVAL":
            self._approved = True
            self._approver = approver or "unknown"

    @workflow.signal
    async def reject_repair(self, rejecter: str = "") -> None:
        if self._status == "PENDING-APPROVAL":
            self._rejected = True

    # -- Queries --

    @workflow.query
    def get_status(self) -> str:
        return self._status

    @workflow.query
    def get_plan(self) -> str:
        return self._plan

    @workflow.query
    def get_context(self) -> dict:
        return {
            "status": self._status,
            "plan": self._plan,
            "repair_summary": self._repair_summary,
            "report_path": self._report_path,
            "approved": self._approved,
            "rejected": self._rejected,
            "approver": self._approver,
        }

    # -- Main run --

    @workflow.run
    async def run(self, request: InfraRepairRequest) -> InfraRepairResult:
        # Phase 1: analysis (read-only tools + write_report)
        self._status = "ANALYZING"
        workflow.set_current_details(f"Phase: {self._status}")

        analysis_tools = ToolSet(
            guard_policy=GuardPolicy(
                required_pre=frozenset(),
                required_post=frozenset(),
            )
        )
        analysis_tools.add_tool(
            read_infrastructure_data,
            read_health_metrics,
            read_equipment_life_expectancy,
            write_report,
        )

        analysis_agent = ClaudeAgent(
            _ANALYSIS_SYSTEM_PROMPT,
            analysis_tools,
            model=request.model,
            max_tokens=request.max_tokens,
            stream_id=workflow.info().workflow_id,
            continue_as_new_policy=ContinueAsNewPolicy(enabled=False),
        )
        analysis_result = await analysis_agent.run(
            "Perform a full DAPER analysis of the current infrastructure. "
            "Propose a repair plan and return a structured summary.",
            max_turns=request.max_turns,
        )
        self._plan = message_text(analysis_result.message)

        # Extract report path if written
        # (Agent will have returned it in its final message or tool output)

        # Phase 2: approval gate
        if request.auto_approve:
            self._approved = True
            self._approver = "auto-approve"
            self._status = "APPROVED"
        else:
            self._status = "PENDING-APPROVAL"
            workflow.set_current_details(f"Phase: {self._status} — awaiting human approval")
            try:
                await workflow.wait_condition(
                    lambda: self._approved or self._rejected,
                    timeout=APPROVAL_TIMEOUT,
                )
            except asyncio.TimeoutError:
                # Guard: only auto-reject if still pending (not already decided by a racing signal)
                if self._status == "PENDING-APPROVAL" and not self._approved:
                    self._rejected = True

            if self._rejected:
                self._status = "REJECTED"
                workflow.set_current_details("Phase: REJECTED")
                return InfraRepairResult(
                    status="REJECTED",
                    plan=self._plan,
                )
            self._status = "APPROVED"

        # Phase 3: execution
        self._status = "EXECUTING"
        workflow.set_current_details(f"Phase: {self._status}")

        execution_tools = ToolSet(
            guard_policy=GuardPolicy(
                required_pre=frozenset(),
                required_post=frozenset(),
            )
        )
        execution_tools.add_tool(execute_repair_action, write_report)

        execution_agent = ClaudeAgent(
            _EXECUTION_SYSTEM_PROMPT,
            execution_tools,
            model=request.model,
            max_tokens=request.max_tokens,
            stream_id=workflow.info().workflow_id,
            continue_as_new_policy=ContinueAsNewPolicy(enabled=False),
        )
        execution_result = await execution_agent.run(
            f"Execute the following approved repair plan:\n\n{self._plan}",
            max_turns=request.max_turns,
        )
        self._repair_summary = message_text(execution_result.message)
        self._status = "COMPLETED"
        workflow.set_current_details("Phase: COMPLETED")

        return InfraRepairResult(
            status="COMPLETED",
            plan=self._plan,
            repair_summary=self._repair_summary,
        )


# ---------------------------------------------------------------------------
# Proactive (continuous loop) workflow
# ---------------------------------------------------------------------------

@workflow.defn
class InfraRepairWorkflowProactive(InfraRepairWorkflow):
    """Continuously monitors infrastructure and runs DAPER cycles on a timer.

    Auto-approves when the model signals AUTO-APPROVE in its plan.
    Runs until RequestExit is signalled or ITERATIONS_BEFORE_CAN is reached,
    then continues-as-new.
    """

    def __init__(self) -> None:
        super().__init__()
        self._exit_requested: bool = False
        self._stop_waiting: bool = False
        self._iteration: int = 0

    @workflow.signal
    async def request_exit(self) -> None:
        self._exit_requested = True

    @workflow.signal
    async def stop_waiting(self) -> None:
        self._stop_waiting = True

    @workflow.query
    def get_iteration(self) -> int:
        return self._iteration

    @workflow.run
    async def run(self, request: InfraRepairRequest) -> InfraRepairResult:  # type: ignore[override]
        while not self._exit_requested and self._iteration < ITERATIONS_BEFORE_CAN:
            self._iteration += 1
            self._approved = False
            self._rejected = False
            self._stop_waiting = False

            # Wait for next cycle (dev server time-skips past idle timers)
            self._status = "WAITING-FOR-NEXT-CYCLE"
            workflow.set_current_details(f"Iteration {self._iteration} — waiting for next cycle")
            try:
                await workflow.wait_condition(
                    lambda: self._exit_requested or self._stop_waiting,
                    timeout=PROACTIVE_CYCLE_WAIT,
                )
            except asyncio.TimeoutError:
                pass  # Normal: timer fired — run next cycle

            if self._exit_requested:
                break

            # Analysis phase
            self._status = "ANALYZING"
            workflow.set_current_details(f"Iteration {self._iteration} — {self._status}")

            analysis_tools = ToolSet(
                guard_policy=GuardPolicy(
                    required_pre=frozenset(),
                    required_post=frozenset(),
                )
            )
            analysis_tools.add_tool(
                read_infrastructure_data,
                read_health_metrics,
                read_equipment_life_expectancy,
                write_report,
            )
            analysis_agent = ClaudeAgent(
                _ANALYSIS_SYSTEM_PROMPT,
                analysis_tools,
                model=request.model,
                max_tokens=request.max_tokens,
                stream_id=workflow.info().workflow_id,
                continue_as_new_policy=ContinueAsNewPolicy(enabled=False),
            )
            analysis_result = await analysis_agent.run(
                "Perform a full DAPER analysis of the current infrastructure. "
                "Propose a repair plan and return a structured summary.",
                max_turns=request.max_turns,
            )
            self._plan = message_text(analysis_result.message)

            # Approval gate — auto-approve if model included AUTO-APPROVE marker
            # or if the request has auto_approve=True
            auto = request.auto_approve or AUTO_APPROVE_MARKER in self._plan
            if auto:
                self._approved = True
                self._approver = "auto-approve"
                self._status = "APPROVED"
            else:
                self._status = "PENDING-APPROVAL"
                workflow.set_current_details(
                    f"Iteration {self._iteration} — {self._status} (waiting up to 20h)"
                )
                try:
                    await workflow.wait_condition(
                        lambda: self._approved or self._rejected,
                        timeout=timedelta(hours=20),
                    )
                except asyncio.TimeoutError:
                    if self._status == "PENDING-APPROVAL" and not self._approved:
                        self._rejected = True

                if self._rejected:
                    self._status = "REJECTED"
                    continue  # Skip to next iteration

                self._status = "APPROVED"

            # Execution phase
            self._status = "EXECUTING"
            workflow.set_current_details(f"Iteration {self._iteration} — {self._status}")
            execution_tools = ToolSet(
                guard_policy=GuardPolicy(
                    required_pre=frozenset(),
                    required_post=frozenset(),
                )
            )
            execution_tools.add_tool(execute_repair_action, write_report)
            execution_agent = ClaudeAgent(
                _EXECUTION_SYSTEM_PROMPT,
                execution_tools,
                model=request.model,
                max_tokens=request.max_tokens,
                stream_id=workflow.info().workflow_id,
                continue_as_new_policy=ContinueAsNewPolicy(enabled=False),
            )
            execution_result = await execution_agent.run(
                f"Execute the following approved repair plan:\n\n{self._plan}",
                max_turns=request.max_turns,
            )
            self._repair_summary = message_text(execution_result.message)
            self._status = "COMPLETED"

        if self._exit_requested:
            return InfraRepairResult(status="EXITED", plan=self._plan, repair_summary=self._repair_summary)

        # Continue-as-new; wait for all pending handlers to finish first (BP guide)
        await workflow.wait_condition(lambda: workflow.all_handlers_finished())
        workflow.continue_as_new(request)
        # Unreachable — satisfies type checker
        return InfraRepairResult(status="CONTINUED-AS-NEW")
