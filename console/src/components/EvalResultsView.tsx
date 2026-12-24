import React from "react";
import { formatINR } from "../format";
import type { EvalResultsResponse } from "../types";

export const EvalResultsView: React.FC<{ data: EvalResultsResponse | null }> = ({ data }) => {
  if (!data || !data.available) {
    return (
      <div className="border border-rule bg-paper p-6 text-xs text-muted">
        Eval harness results (<code className="font-mono text-ink">data/eval_results.json</code>) have not been generated yet. Run{" "}
        <code className="font-mono text-ink">python -m scripts.eval_harness</code> in Phase 6 to populate all 300-conversation accuracy numbers here.
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
        <div className="border border-rule bg-paper p-3.5">
          <div className="text-[11px] uppercase text-muted">Gold Accuracy</div>
          <div className="mt-1 font-display text-2xl font-semibold text-rescue">
            {data.accuracy_pct}%
          </div>
          <div className="font-mono text-[11px] text-muted">
            {data.passed} / {data.total} passed
          </div>
        </div>
        <div className="border border-rule bg-paper p-3.5">
          <div className="text-[11px] uppercase text-muted">Pincode Reject Rate</div>
          <div className="mt-1 font-display text-2xl font-semibold text-ink">
            {data.must_reject_pincode_passed} / {data.must_reject_pincode_total}
          </div>
        </div>
        <div className="border border-rule bg-paper p-3.5">
          <div className="text-[11px] uppercase text-muted">Cost / Rescued</div>
          <div className="mt-1 font-display text-2xl font-semibold text-signal">
            {data.cost_per_rescued_inr !== undefined ? formatINR(data.cost_per_rescued_inr) : "—"}
          </div>
        </div>
        <div className="border border-rule bg-paper p-3.5">
          <div className="text-[11px] uppercase text-muted">Total Tokens</div>
          <div className="mt-1 font-display text-2xl font-semibold text-ink">
            {data.total_tokens ?? 0}
          </div>
        </div>
      </div>

      {data.by_action && (
        <div className="border border-rule bg-paper p-3.5">
          <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted">
            Accuracy by Gold Action
          </h3>
          <table className="w-full border-collapse font-mono text-xs">
            <tbody className="divide-y divide-rule">
              {Object.entries(data.by_action).map(([act, st]) => (
                <tr key={act}>
                  <td className="py-1.5">{act}</td>
                  <td className="py-1.5 text-right">
                    {st.passed} / {st.total}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};
