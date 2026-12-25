import React from "react";
import { formatAge, formatINR } from "../format";
import type { ShipmentRow } from "../types";

interface QueueViewProps {
  items: ShipmentRow[];
  loading: boolean;
  error: string | null;
  selectedAwb: string | null;
  onSelect: (awb: string) => void;
  filters: Record<string, string>;
  onFilterChange: (key: string, value: string) => void;
  onClearFilters: () => void;
}

const REASONS = [
  "CUSTOMER_NOT_REACHABLE",
  "ADDRESS_ISSUE",
  "FUTURE_DELIVERY_REQUESTED",
  "CUSTOMER_REFUSED",
  "COD_NOT_READY"
];

function StatusBadge({ status, outcome }: { status: string; outcome: string | null }) {
  const label = outcome ? `${status} · ${outcome}` : status;
  if (status === "resolved") {
    return (
      <span className="inline-block border border-rescue/40 bg-rescue-soft px-2 py-0.5 font-mono text-[11px] font-medium text-rescue">
        {label}
      </span>
    );
  }
  if (status === "opted_out" || status === "closed_abuse" || outcome === "rto") {
    return (
      <span className="inline-block border border-brick/40 bg-brick-soft px-2 py-0.5 font-mono text-[11px] font-medium text-brick">
        {label}
      </span>
    );
  }
  if (status === "escalated") {
    return (
      <span className="inline-block border border-signal/50 bg-signal-soft px-2 py-0.5 font-mono text-[11px] font-medium text-signal">
        {label}
      </span>
    );
  }
  return (
    <span className="inline-block border border-rule bg-ledger px-2 py-0.5 font-mono text-[11px] text-ink">
      {label}
    </span>
  );
}

export const QueueView: React.FC<QueueViewProps> = ({
  items,
  loading,
  error,
  selectedAwb,
  onSelect,
  filters,
  onFilterChange,
  onClearFilters
}) => {
  const brands = Array.from(new Set(items.map((i) => i.brand))).sort();

  return (
    <section className="flex flex-col border border-rule bg-paper">
      <div className="flex flex-wrap items-center gap-2 border-b border-rule bg-ledger px-3 py-2.5">
        <input
          type="search"
          aria-label="Search AWB or brand"
          placeholder="Search AWB, brand, name..."
          value={filters.q || ""}
          onChange={(e) => onFilterChange("q", e.target.value)}
          className="h-8 w-48 border border-rule bg-paper px-2.5 text-xs text-ink placeholder:text-muted"
        />

        <select
          aria-label="Filter by status"
          value={filters.status || ""}
          onChange={(e) => onFilterChange("status", e.target.value)}
          className="h-8 border border-rule bg-paper px-2 text-xs"
        >
          <option value="">All statuses</option>
          <option value="open">open</option>
          <option value="resolved">resolved</option>
          <option value="escalated">escalated</option>
          <option value="opted_out">opted_out</option>
          <option value="closed_abuse">closed_abuse</option>
        </select>

        <select
          aria-label="Filter by reason"
          value={filters.reason_code || ""}
          onChange={(e) => onFilterChange("reason_code", e.target.value)}
          className="h-8 border border-rule bg-paper px-2 text-xs"
        >
          <option value="">All reasons</option>
          {REASONS.map((r) => (
            <option key={r} value={r}>
              {r}
            </option>
          ))}
        </select>

        <select
          aria-label="Filter by brand"
          value={filters.brand || ""}
          onChange={(e) => onFilterChange("brand", e.target.value)}
          className="h-8 border border-rule bg-paper px-2 text-xs"
        >
          <option value="">All brands</option>
          {brands.map((b) => (
            <option key={b} value={b}>
              {b}
            </option>
          ))}
        </select>

        <select
          aria-label="Filter by language"
          value={filters.language || ""}
          onChange={(e) => onFilterChange("language", e.target.value)}
          className="h-8 border border-rule bg-paper px-2 text-xs"
        >
          <option value="">All languages</option>
          <option value="en">en</option>
          <option value="hinglish">hinglish</option>
          <option value="hi">hi</option>
          <option value="ta">ta</option>
        </select>

        <select
          aria-label="Filter by flag"
          value={filters.flagged || ""}
          onChange={(e) => onFilterChange("flagged", e.target.value)}
          className="h-8 border border-rule bg-paper px-2 text-xs"
        >
          <option value="">All flags</option>
          <option value="taken_over">Human Takeover</option>
          <option value="escalated">Escalated</option>
          <option value="opted_out">Opted Out</option>
        </select>

        <select
          aria-label="Filter by outcome"
          value={filters.outcome || ""}
          onChange={(e) => onFilterChange("outcome", e.target.value)}
          className="h-8 border border-rule bg-paper px-2 text-xs"
        >
          <option value="">All outcomes</option>
          <option value="reattempt">reattempt</option>
          <option value="address_update">address_update</option>
          <option value="prepaid">prepaid</option>
          <option value="rto">rto</option>
          <option value="no_reply">no_reply</option>
          <option value="close_politely">close_politely</option>
          <option value="opt_out">opt_out</option>
        </select>

        <button
          type="button"
          onClick={onClearFilters}
          className="h-8 border border-rule bg-paper px-2.5 text-xs text-muted hover:text-ink"
        >
          Reset
        </button>

        <span className="ml-auto font-mono text-[11px] text-muted">
          Keys: j/k move · t takeover · {items.length} shown
        </span>
      </div>

      {error && (
        <div className="border-b border-brick/40 bg-brick-soft px-3 py-2 text-xs text-brick">
          Could not load shipments: {error}
        </div>
      )}

      {loading && items.length === 0 ? (
        <div className="p-6 text-xs text-muted">Loading NDR dispatch queue...</div>
      ) : items.length === 0 ? (
        <div className="p-8 text-center text-xs text-muted">
          No shipments match these filters. Clear filters or seed demo NDRs via{" "}
          <code className="font-mono text-ink">scripts.seed</code>.
        </div>
      ) : (
        <div className="max-h-[430px] overflow-auto">
          <table className="w-full border-collapse text-left text-xs">
            <thead className="sticky top-0 border-b border-rule bg-ledger text-[11px] uppercase tracking-wide text-muted">
              <tr>
                <th className="px-3 py-2 font-semibold">AWB</th>
                <th className="px-3 py-2 font-semibold">Brand</th>
                <th className="px-3 py-2 font-semibold">Reason</th>
                <th className="px-3 py-2 font-semibold">Lang</th>
                <th className="px-3 py-2 font-semibold">State / Outcome</th>
                <th className="px-3 py-2 font-semibold">COD</th>
                <th className="px-3 py-2 font-semibold">Age</th>
                <th className="px-3 py-2 font-semibold">Flags</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-rule">
              {items.map((row) => {
                const active = row.awb === selectedAwb;
                return (
                  <tr
                    key={`${row.tenant_key_hash}-${row.awb}`}
                    onClick={() => onSelect(row.awb)}
                    className={`cursor-pointer transition-colors ${
                      active ? "bg-signal-soft/70" : "hover:bg-ledger/70"
                    }`}
                  >
                    <td className="px-3 py-2 font-mono font-medium text-ink">
                      {row.awb}
                      {row.is_seeded && (
                        <span className="ml-1.5 border border-rule bg-paper px-1 py-0.5 text-[10px] text-muted">
                          seed
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-2 text-ink">{row.brand}</td>
                    <td className="px-3 py-2 font-mono text-[11px] text-muted">
                      {row.reason_code}
                    </td>
                    <td className="px-3 py-2 font-mono text-[11px]">
                      {row.preferred_language || "auto"}
                    </td>
                    <td className="px-3 py-2">
                      <StatusBadge status={row.status} outcome={row.outcome} />
                    </td>
                    <td className="px-3 py-2 font-mono">{formatINR(row.cod_amount)}</td>
                    <td className="px-3 py-2 font-mono text-muted">
                      {formatAge(row.ndr_attempted_at)}
                    </td>
                    <td className="px-3 py-2">
                      <div className="flex flex-wrap gap-1">
                        {row.taken_over_by && (
                          <span className="border border-signal bg-signal-soft px-1.5 py-0.5 text-[10px] font-semibold text-signal">
                            OPS: {row.taken_over_by}
                          </span>
                        )}
                        {row.escalated && (
                          <span className="border border-signal/60 bg-signal-soft px-1.5 py-0.5 text-[10px] text-signal">
                            escalated
                          </span>
                        )}
                        {row.opted_out && (
                          <span className="border border-brick/50 bg-brick-soft px-1.5 py-0.5 text-[10px] font-semibold text-brick">
                            STOP
                          </span>
                        )}
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
};
