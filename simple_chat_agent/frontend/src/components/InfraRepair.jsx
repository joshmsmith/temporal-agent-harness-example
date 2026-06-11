import { useState, useEffect, useCallback } from "react";

const STATUS_LABELS = {
  INITIALIZING: "Initializing",
  ANALYZING: "Analyzing infrastructure…",
  "PENDING-APPROVAL": "Awaiting approval",
  APPROVED: "Approved",
  EXECUTING: "Executing repairs…",
  COMPLETED: "Completed",
  REJECTED: "Rejected",
  EXITED: "Exited",
  "CONTINUED-AS-NEW": "Continuing…",
};

const STATUS_COLORS = {
  ANALYZING: "#f5a623",
  "PENDING-APPROVAL": "#d97706",
  APPROVED: "#16a34a",
  EXECUTING: "#2563eb",
  COMPLETED: "#16a34a",
  REJECTED: "#dc2626",
};

function StatusBadge({ status }) {
  const color = STATUS_COLORS[status] || "#6b7280";
  const label = STATUS_LABELS[status] || status;
  return (
    <span
      style={{
        display: "inline-block",
        padding: "2px 10px",
        borderRadius: 12,
        fontSize: 12,
        fontWeight: 600,
        background: color + "20",
        color,
        border: `1px solid ${color}40`,
      }}
    >
      {label}
    </span>
  );
}

function RunCard({ run, onApprove, onReject, onRefresh }) {
  const [expanded, setExpanded] = useState(false);
  const isPending = run.status === "PENDING-APPROVAL";

  return (
    <div
      style={{
        border: "1px solid #e5e7eb",
        borderRadius: 8,
        padding: "12px 16px",
        marginBottom: 12,
        background: "#fafafa",
      }}
    >
      <div
        style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}
      >
        <div style={{ flex: 1, minWidth: 0 }}>
          <code style={{ fontSize: 11, color: "#6b7280", wordBreak: "break-all" }}>
            {run.workflow_id}
          </code>
        </div>
        <StatusBadge status={run.status} />
        <button
          onClick={onRefresh}
          style={{ fontSize: 11, color: "#6b7280", background: "none", border: "none", cursor: "pointer" }}
          title="Refresh status"
        >
          ↻
        </button>
      </div>

      {run.plan && (
        <div style={{ marginTop: 8 }}>
          <button
            onClick={() => setExpanded((e) => !e)}
            style={{
              fontSize: 12,
              color: "#4b5563",
              background: "none",
              border: "none",
              cursor: "pointer",
              padding: 0,
            }}
          >
            {expanded ? "▾" : "▸"} Repair plan
          </button>
          {expanded && (
            <pre
              style={{
                marginTop: 6,
                padding: "8px 12px",
                background: "#f3f4f6",
                borderRadius: 6,
                fontSize: 12,
                whiteSpace: "pre-wrap",
                maxHeight: 300,
                overflow: "auto",
              }}
            >
              {run.plan}
            </pre>
          )}
        </div>
      )}

      {run.repair_summary && (
        <div style={{ marginTop: 6, fontSize: 12, color: "#374151" }}>
          <strong>Summary:</strong> {run.repair_summary.slice(0, 200)}
          {run.repair_summary.length > 200 ? "…" : ""}
        </div>
      )}

      {isPending && (
        <div style={{ display: "flex", gap: 8, marginTop: 10 }}>
          <button
            onClick={() => onApprove(run.workflow_id)}
            style={{
              padding: "6px 16px",
              borderRadius: 6,
              background: "#16a34a",
              color: "#fff",
              border: "none",
              cursor: "pointer",
              fontWeight: 600,
              fontSize: 13,
            }}
          >
            Approve
          </button>
          <button
            onClick={() => onReject(run.workflow_id)}
            style={{
              padding: "6px 16px",
              borderRadius: 6,
              background: "#fff",
              color: "#dc2626",
              border: "1px solid #dc2626",
              cursor: "pointer",
              fontSize: 13,
            }}
          >
            Reject
          </button>
        </div>
      )}
    </div>
  );
}

export function InfraRepairPanel({ open, onClose }) {
  const [runs, setRuns] = useState([]);
  const [starting, setStarting] = useState(false);
  const [autoApprove, setAutoApprove] = useState(false);
  const [error, setError] = useState("");

  const fetchStatus = useCallback(async (workflowId) => {
    try {
      const res = await fetch(`/api/infra-repair/${workflowId}/status`);
      if (!res.ok) return null;
      return await res.json();
    } catch {
      return null;
    }
  }, []);

  const refreshRun = useCallback(
    async (workflowId) => {
      const ctx = await fetchStatus(workflowId);
      if (!ctx) return;
      setRuns((prev) =>
        prev.map((r) => (r.workflow_id === workflowId ? { ...r, ...ctx } : r))
      );
    },
    [fetchStatus]
  );

  // Poll active runs
  useEffect(() => {
    if (!open) return;
    const activeStatuses = new Set(["INITIALIZING", "ANALYZING", "PENDING-APPROVAL", "APPROVED", "EXECUTING"]);
    const interval = setInterval(() => {
      runs.forEach((run) => {
        if (activeStatuses.has(run.status)) {
          refreshRun(run.workflow_id);
        }
      });
    }, 3000);
    return () => clearInterval(interval);
  }, [open, runs, refreshRun]);

  const handleStart = async () => {
    setError("");
    setStarting(true);
    try {
      const res = await fetch("/api/infra-repair/start", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ auto_approve: autoApprove }),
      });
      if (!res.ok) {
        setError(`Failed to start: ${res.status} ${await res.text()}`);
        return;
      }
      const { workflow_id } = await res.json();
      setRuns((prev) => [{ workflow_id, status: "INITIALIZING", plan: "", repair_summary: "" }, ...prev]);
    } catch (e) {
      setError(String(e));
    } finally {
      setStarting(false);
    }
  };

  const handleApprove = async (workflowId) => {
    setError("");
    try {
      await fetch(`/api/infra-repair/${workflowId}/approve`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ approver: "web-ui" }),
      });
      await refreshRun(workflowId);
    } catch (e) {
      setError(String(e));
    }
  };

  const handleReject = async (workflowId) => {
    setError("");
    try {
      await fetch(`/api/infra-repair/${workflowId}/reject`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ rejecter: "web-ui" }),
      });
      await refreshRun(workflowId);
    } catch (e) {
      setError(String(e));
    }
  };

  if (!open) return null;

  return (
    <div
      style={{
        position: "fixed",
        inset: 0,
        zIndex: 200,
        background: "rgba(0,0,0,0.35)",
        display: "flex",
        alignItems: "flex-start",
        justifyContent: "flex-end",
      }}
      onClick={onClose}
    >
      <div
        style={{
          width: 480,
          maxWidth: "100vw",
          height: "100vh",
          background: "#fff",
          display: "flex",
          flexDirection: "column",
          boxShadow: "-4px 0 24px rgba(0,0,0,0.12)",
        }}
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div
          style={{
            padding: "16px 20px",
            borderBottom: "1px solid #e5e7eb",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
          }}
        >
          <h2 style={{ margin: 0, fontSize: 16, fontWeight: 700 }}>Infrastructure Repair</h2>
          <button
            onClick={onClose}
            style={{ background: "none", border: "none", cursor: "pointer", fontSize: 18, color: "#6b7280" }}
          >
            ✕
          </button>
        </div>

        {/* Start controls */}
        <div style={{ padding: "14px 20px", borderBottom: "1px solid #f3f4f6" }}>
          <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 8 }}>
            <label style={{ fontSize: 13, color: "#374151", display: "flex", alignItems: "center", gap: 6 }}>
              <input
                type="checkbox"
                checked={autoApprove}
                onChange={(e) => setAutoApprove(e.target.checked)}
              />
              Auto-approve routine repairs
            </label>
          </div>
          <button
            onClick={handleStart}
            disabled={starting}
            style={{
              padding: "8px 20px",
              borderRadius: 6,
              background: starting ? "#9ca3af" : "#2563eb",
              color: "#fff",
              border: "none",
              cursor: starting ? "not-allowed" : "pointer",
              fontWeight: 600,
              fontSize: 14,
            }}
          >
            {starting ? "Starting…" : "Run DAPER Analysis"}
          </button>
          {error && <p style={{ marginTop: 6, color: "#dc2626", fontSize: 12 }}>{error}</p>}
        </div>

        {/* Run list */}
        <div style={{ flex: 1, overflowY: "auto", padding: "14px 20px" }}>
          {runs.length === 0 ? (
            <p style={{ color: "#9ca3af", fontSize: 13 }}>No runs yet. Click "Run DAPER Analysis" to start.</p>
          ) : (
            runs.map((run) => (
              <RunCard
                key={run.workflow_id}
                run={run}
                onApprove={handleApprove}
                onReject={handleReject}
                onRefresh={() => refreshRun(run.workflow_id)}
              />
            ))
          )}
        </div>
      </div>
    </div>
  );
}
