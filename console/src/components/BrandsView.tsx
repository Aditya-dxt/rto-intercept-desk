import React, { useState } from "react";
import { saveBrandConfig } from "../api";
import { formatIST } from "../format";
import type { BrandConfigItem } from "../types";

interface BrandsViewProps {
  brands: BrandConfigItem[];
  loading: boolean;
  onRefresh: () => void;
}

export const BrandsView: React.FC<BrandsViewProps> = ({ brands, loading, onRefresh }) => {
  const [savingBrand, setSavingBrand] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const handleToggle = async (
    item: BrandConfigItem,
    patch: Partial<Omit<BrandConfigItem, "brand" | "updated_at">>
  ) => {
    setSavingBrand(item.brand);
    setStatusMsg(null);
    try {
      await saveBrandConfig(item.brand, {
        tone: patch.tone ?? item.tone,
        allow_prepaid: patch.allow_prepaid ?? item.allow_prepaid,
        allow_address_update: patch.allow_address_update ?? item.allow_address_update,
        languages: patch.languages ?? item.languages,
        sender_name: patch.sender_name ?? item.sender_name
      });
      setStatusMsg(`Updated ${item.brand} — active immediately on next agent turn.`);
      onRefresh();
    } catch (e) {
      setStatusMsg(e instanceof Error ? e.message : "Failed to save brand config");
    } finally {
      setSavingBrand(null);
    }
  };

  if (loading && brands.length === 0) {
    return <div className="border border-rule bg-paper p-6 text-xs text-muted">Loading brand configs...</div>;
  }

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between border border-rule bg-ledger px-3.5 py-2.5">
        <div>
          <h2 className="font-display text-base font-semibold text-ink">Per-Brand Policy Config</h2>
          <p className="text-xs text-muted">
            Edit tone and allowed actions per D2C brand; changes apply immediately without a deploy.
          </p>
        </div>
        {statusMsg && <span className="font-mono text-xs text-rescue">{statusMsg}</span>}
      </div>

      {brands.length === 0 ? (
        <div className="border border-rule bg-paper p-6 text-xs text-muted">
          No brands ingested yet. Seed sample NDRs or start an eval conversation to populate brand policies.
        </div>
      ) : (
        <div className="overflow-x-auto border border-rule bg-paper">
          <table className="w-full border-collapse text-left text-xs">
            <thead className="border-b border-rule bg-ledger text-[11px] uppercase tracking-wide text-muted">
              <tr>
                <th className="px-3 py-2">Brand</th>
                <th className="px-3 py-2">Tone</th>
                <th className="px-3 py-2">Prepaid Switch</th>
                <th className="px-3 py-2">Address Update</th>
                <th className="px-3 py-2">Languages</th>
                <th className="px-3 py-2">Updated</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-rule">
              {brands.map((b) => (
                <tr key={b.brand}>
                  <td className="px-3 py-2.5 font-semibold text-ink">{b.brand}</td>
                  <td className="px-3 py-2.5">
                    <select
                      aria-label={`Tone for ${b.brand}`}
                      disabled={savingBrand === b.brand}
                      value={b.tone}
                      onChange={(e) =>
                        handleToggle(b, { tone: e.target.value as "casual" | "formal" })
                      }
                      className="h-7 border border-rule bg-paper px-2 font-mono text-xs"
                    >
                      <option value="casual">casual</option>
                      <option value="formal">formal</option>
                    </select>
                  </td>
                  <td className="px-3 py-2.5">
                    <button
                      type="button"
                      disabled={savingBrand === b.brand}
                      onClick={() => handleToggle(b, { allow_prepaid: !b.allow_prepaid })}
                      className={`border px-2 py-0.5 font-mono text-[11px] ${
                        b.allow_prepaid
                          ? "border-rescue/40 bg-rescue-soft text-rescue"
                          : "border-brick/40 bg-brick-soft text-brick"
                      }`}
                    >
                      {b.allow_prepaid ? "allowed" : "blocked"}
                    </button>
                  </td>
                  <td className="px-3 py-2.5">
                    <button
                      type="button"
                      disabled={savingBrand === b.brand}
                      onClick={() =>
                        handleToggle(b, { allow_address_update: !b.allow_address_update })
                      }
                      className={`border px-2 py-0.5 font-mono text-[11px] ${
                        b.allow_address_update
                          ? "border-rescue/40 bg-rescue-soft text-rescue"
                          : "border-brick/40 bg-brick-soft text-brick"
                      }`}
                    >
                      {b.allow_address_update ? "allowed" : "blocked"}
                    </button>
                  </td>
                  <td className="px-3 py-2.5 font-mono text-muted">{b.languages.join(", ")}</td>
                  <td className="px-3 py-2.5 font-mono text-muted">{formatIST(b.updated_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};
