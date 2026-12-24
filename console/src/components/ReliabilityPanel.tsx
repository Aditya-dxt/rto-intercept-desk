import React, { useState } from "react";
import { updateModes } from "../api";
import type { TMSHealthResponse } from "../types";

interface ReliabilityPanelProps {
  health: TMSHealthResponse | null;
  loading: boolean;
  onRefresh: () => void;
}

export const ReliabilityPanel: React.FC<ReliabilityPanelProps> = ({
  health,
  loading,
  onRefresh
}) => {
  const [opsPass, setOpsPass] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (loading && !health) {
    return <div className="border border-rule bg-paper p-6 text-xs text-muted">Loading TMS health...</div>;
  }
  if (!health) {
    return <div className="border border-rule bg-paper p-6 text-xs text-muted">TMS health unavailable.</div>;
  }

  const toggle = async (patch: { shadow_mode?: boolean; chaos_enabled?: boolean }) => {
    setBusy(true);
    setErr(null);
    try {
      await updateModes(patch, opsPass || undefined);
      onRefresh();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to toggle mode");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 border border-rule bg-ledger px-3.5 py-2.5">
        <div>
          <h2 className="font-display text-base font-semibold text-ink">
            TMS Client Reliability & Outbox Health
          </h2>
          <p className="text-xs text-muted">
            Per-key 24-rpm token buckets (headroom under 30 rpm), 429/5xx retries, and outbox depth.
          </p>
        </div>
        <button
          type="button"
          onClick={onRefresh}
          className="h-8 border border-rule bg-paper px-3 text-xs font-medium hover:border-signal"
        >
          Refresh
        </button>
      </div>

      {/* Mode toggles */}
      <div className="flex flex-wrap items-center gap-3 border border-rule bg-paper p-3.5 text-xs">
        <button
          type="button"
          disabled={busy}
          onClick={() => toggle({ shadow_mode: !health.shadow_mode })}
          className={`border px-3 py-1.5 font-semibold ${
            health.shadow_mode
              ? "border-signal bg-signal-soft text-signal"
              : "border-rule bg-ledger text-ink"
          }`}
        >
          Shadow Mode: {health.shadow_mode ? "ON (ops approval required)" : "OFF (live write-back)"}
        </button>

        <button
          type="button"
          disabled={busy}
          onClick={() => toggle({ chaos_enabled: !health.chaos_enabled })}
          className={`border px-3 py-1.5 font-semibold ${
            health.chaos_enabled
              ? "border-brick bg-brick-soft text-brick"
              : "border-rule bg-ledger text-ink"
          }`}
        >
          Chaos Fault Switch: {health.chaos_enabled ? "ON" : "OFF"}
        </button>

        <input
          type="password"
          value={opsPass}
          onChange={(e) => setOpsPass(e.target.value)}
          placeholder="OPS_PASSWORD (if configured)"
          className="h-8 w-52 border border-rule bg-paper px-2 text-xs"
        />
        {err && <span className="text-brick">{err}</span>}
      </div>

      {/* Outbox depth */}
      <div className="border border-rule bg-paper p-3.5">
        <div className="mb-2 flex items-center justify-between">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-muted">
            Outbox Queue Depth
          </h3>
          <span className="font-mono text-xs text-muted">
            Oldest pending:{" "}
            {health.oldest_pending_seconds !== null ? `${health.oldest_pending_seconds}s` : "none"}
          </span>
        </div>
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-5">
          {Object.entries(health.outbox_counts).map(([status, count]) => (
            <div key={status} className="border border-rule bg-ledger p-2.5">
              <div className="font-mono text-[11px] text-muted">{status}</div>
              <div className="mt-1 font-display text-xl font-semibold text-ink">{count}</div>
            </div>
          ))}
        </div>
      </div>

      {/* Per-key token buckets */}
      <div className="border border-rule bg-paper p-3.5">
        <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted">
          Per-Key Token Buckets (Fingerprinted)
        </h3>
        {Object.keys(health.buckets).length === 0 ? (
          <div className="text-xs text-muted">
            No live TMS requests recorded since process start. Trigger an eval or chat call to inspect bucket telemetry.
          </div>
        ) : (
          <table className="w-full border-collapse text-left font-mono text-xs">
            <thead className="border-b border-rule bg-ledger text-[11px] text-muted">
              <tr>
                <th className="px-2.5 py-2">Key Fingerprint</th>
                <th className="px-2.5 py-2">Tokens / Cap</th>
                <th className="px-2.5 py-2">Paused</th>
                <th className="px-2.5 py-2">Requests</th>
                <th className="px-2.5 py-2">429</th>
                <th className="px-2.5 py-2">5xx</th>
                <th className="px-2.5 py-2">Retries</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-rule">
              {Object.entries(health.buckets).map(([fp, b]) => (
                <tr key={fp}>
                  <td className="px-2.5 py-2">{fp}</td>
                  <td className="px-2.5 py-2">
                    {b.tokens_available} / {b.capacity_rpm}
                  </td>
                  <td className="px-2.5 py-2">{b.paused_seconds_remaining}s</td>
                  <td className="px-2.5 py-2">{b.total_requests}</td>
                  <td className="px-2.5 py-2 text-signal">{b.count_429}</td>
                  <td className="px-2.5 py-2 text-brick">{b.count_5xx}</td>
                  <td className="px-2.5 py-2">{b.count_retries}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
};
