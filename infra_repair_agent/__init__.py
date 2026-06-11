import os

TASK_QUEUE = os.environ.get("INFRA_REPAIR_TASK_QUEUE", "infra-repair-agent")
