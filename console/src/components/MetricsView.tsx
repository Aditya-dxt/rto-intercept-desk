import React from "react";
import { formatINR } from "../format";
import type { MetricsSnapshot } from "../types";

interface MetricsViewProps {
  metrics: MetricsSnapshot | null;
  loading: boolean;
  onRefresh: () => void;
}

function MetricCard({
  label,
  value,
  sub,
  tooltip,
  tone = "default"
}: {
  label: string;
  value: string;
  sub?: string;
  tooltip?: string;
  tone?: "default" | "rescue" | "signal";
}) {
  const accent =
    tone === "rescue"
      ? "text-rescue"
      : tone === "signal"
        ? "text-signal"
        : "text-ink";
  return (
    <div className="border border-rule bg-paper p-3.5">
      <div className="flex items-center justify-between gap-2 text-[11px] uppercase tracking-wide text-muted">
        <span>{label}</span>
        {tooltip && (
          <span
            title={tooltip}
            aria-label={tooltip}
            className="cursor-help border border-rule bg-ledger px-1.5 py-0.5 font-mono text-[10px] text-ink"
          >
            i
          </span>
        )}
      </div>
      <div className={`mt-1.5 font-display text-2xl font-semibold ${accent}`}>{value}</div>
      {sub && <div className="mt-1 font-mono text-[11px] text-muted">{sub}</div>}
    </div>
  );
}

export const MetricsView: React.FC<MetricsViewProps> = ({ metrics, loading, onRefresh }) => {
  if (loading && !metrics) {
    return <div className="border border-rule bg-paper p-6 text-xs text-muted">Computing metrics...</div>;
  }
  if (!metrics) {
    return <div className="border border-rule bg-paper p-6 text-xs text-muted">No metrics available yet.</div>;
  }

  const defs = metrics.definitions || {};

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between border border-rule bg-ledger px-3.5 py-2.5">
        <div>
          <h2 className="font-display text-base font-semibold text-ink">Pilot Recovery Metrics</h2>
          <p className="text-xs text-muted">
            Hover any <span className="font-mono">[i]</span> badge for the exact SQL/Python definition from{" "}
            <code className="font-mono">app/metrics.py</code>.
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

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
        <MetricCard
          label="Contacted"
          value={`${metrics.contacted_count} / ${metrics.total_shipments}`}
          sub={`${metrics.contacted_rate_pct}% reached`}
          tooltip={defs.contacted_rate}
        />
        <MetricCard
          label="Within 30m SLA"
          value={`${metrics.within_30m_sla_pct}%`}
          sub={`${metrics.within_30m_sla_count} contacted <= 30m`}
          tooltip={defs.within_30m_sla}
        />
        <MetricCard
          label="Rescued (TMS Done)"
          value={`${metrics.rescued_rate_pct}%`}
          sub={`${metrics.rescued_count} rescued · ${metrics.resolved_count} resolved`}
          tooltip={defs.rescued_rate}
          tone="rescue"
        />
        <MetricCard
          label="Median Time to Resolve"
          value={metrics.median_ttr_minutes !== null ? `${metrics.median_ttr_minutes} min` : "—"}
          sub={
            metrics.mean_ttr_minutes !== null
              ? `Mean: ${metrics.mean_ttr_minutes} min (target < 120 min)`
              : "No resolved shipments yet"
          }
          tooltip={defs.median_ttr_minutes}
        />
        <MetricCard
          label="Cost / Rescued Shipment"
          value={metrics.cost_per_rescued_inr !== null ? formatINR(metrics.cost_per_rescued_inr) : "—"}
          sub={`LLM: ${formatINR(metrics.total_llm_cost_inr)} · WA: ${formatINR(metrics.total_channel_cost_inr)}`}
          tooltip={defs.cost_per_rescued_inr}
          tone="signal"
        />
        <MetricCard
          label="Est. RTO Freight Saved"
          value={formatINR(metrics.estimated_savings_inr)}
          sub={`At ${formatINR(metrics.rto_freight_midpoint_inr)} midpoint / rescued`}
          tooltip={defs.estimated_savings_inr}
          tone="rescue"
        />
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="border border-rule bg-paper p-3.5">
          <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted">
            Outcome Breakdown
          </h3>
          <table className="w-full border-collapse text-xs">
            <tbody className="divide-y divide-rule">
              {Object.entries(metrics.outcome_breakdown).map(([k, v]) => (
                <tr key={k}>
                  <td className="py-1.5 font-mono text-ink">{k}</td>
                  <td className="py-1.5 text-right font-mono font-semibold">{v}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="border border-rule bg-paper p-3.5">
          <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted">
            Language & Safety Counters
          </h3>
          <table className="w-full border-collapse text-xs">
            <tbody className="divide-y divide-rule">
              {Object.entries(metrics.language_breakdown).map(([k, v]) => (
                <tr key={k}>
                  <td className="py-1.5 font-mono text-ink">lang: {k}</td>
                  <td className="py-1.5 text-right font-mono font-semibold">{v}</td>
                </tr>
              ))}
              <tr>
                <td className="py-1.5 font-mono text-muted">clarifications</td>
                <td className="py-1.5 text-right font-mono">{metrics.clarifications_count}</td>
              </tr>
              <tr>
                <td className="py-1.5 font-mono text-muted">guardrail_blocked</td>
                <td className="py-1.5 text-right font-mono">{metrics.guardrail_blocked_count}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
