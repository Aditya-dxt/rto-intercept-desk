import { useCallback, useEffect, useState } from "react";
import {
  fetchBrands,
  fetchEvalResults,
  fetchMetrics,
  fetchShipmentDetail,
  fetchShipments,
  fetchTmsHealth,
  handbackShipment,
  takeoverShipment
} from "./api";
import { BrandsView } from "./components/BrandsView";
import { EvalResultsView } from "./components/EvalResultsView";
import { MetricsView } from "./components/MetricsView";
import { QueueView } from "./components/QueueView";
import { ReliabilityPanel } from "./components/ReliabilityPanel";
import { ShipmentDetail } from "./components/ShipmentDetail";
import { WhatsAppSimulator } from "./components/WhatsAppSimulator";
import type {
  BrandConfigItem,
  EvalResultsResponse,
  MetricsSnapshot,
  ShipmentDetailResponse,
  ShipmentRow,
  TMSHealthResponse
} from "./types";

type TabId = "queue" | "metrics" | "reliability" | "brands" | "eval";

function readInitialFilters(): Record<string, string> {
  const sp = new URLSearchParams(window.location.search);
  const out: Record<string, string> = {};
  for (const key of ["q", "status", "reason_code", "brand", "language", "flagged", "outcome"]) {
    const val = sp.get(key);
    if (val) out[key] = val;
  }
  return out;
}

export default function App() {
  const [tab, setTab] = useState<TabId>("queue");
  const [filters, setFilters] = useState<Record<string, string>>(readInitialFilters);
  const [items, setItems] = useState<ShipmentRow[]>([]);
  const [queueLoading, setQueueLoading] = useState(true);
  const [queueError, setQueueError] = useState<string | null>(null);
  const [selectedAwb, setSelectedAwb] = useState<string | null>(() =>
    new URLSearchParams(window.location.search).get("awb")
  );
  const [detail, setDetail] = useState<ShipmentDetailResponse | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  const [metrics, setMetrics] = useState<MetricsSnapshot | null>(null);
  const [health, setHealth] = useState<TMSHealthResponse | null>(null);
  const [brands, setBrands] = useState<BrandConfigItem[]>([]);
  const [evalData, setEvalData] = useState<EvalResultsResponse | null>(null);
  const [sseLive, setSseLive] = useState(false);

  const syncUrl = useCallback((nextFilters: Record<string, string>, awb: string | null) => {
    const sp = new URLSearchParams();
    for (const [k, v] of Object.entries(nextFilters)) {
      if (v) sp.set(k, v);
    }
    if (awb) sp.set("awb", awb);
    const qs = sp.toString();
    window.history.replaceState(null, "", qs ? `?${qs}` : window.location.pathname);
  }, []);

  const loadQueue = useCallback(async () => {
    setQueueLoading(true);
    setQueueError(null);
    try {
      const sp = new URLSearchParams();
      for (const [k, v] of Object.entries(filters)) {
        if (v) sp.set(k, v);
      }
      const res = await fetchShipments(sp);
      setItems(res.items);
      if (res.items.length > 0 && (!selectedAwb || !res.items.some((i) => i.awb === selectedAwb))) {
        setSelectedAwb(res.items[0].awb);
      }
    } catch (e) {
      setQueueError(e instanceof Error ? e.message : "Failed to load queue");
    } finally {
      setQueueLoading(false);
    }
  }, [filters, selectedAwb]);

  const loadDetail = useCallback(async (awb: string | null) => {
    if (!awb) {
      setDetail(null);
      return;
    }
    setDetailLoading(true);
    try {
      const d = await fetchShipmentDetail(awb);
      setDetail(d);
    } catch {
      setDetail(null);
    } finally {
      setDetailLoading(false);
    }
  }, []);

  const loadSecondary = useCallback(async () => {
    try {
      const [m, h, b, ev] = await Promise.all([
        fetchMetrics(),
        fetchTmsHealth(),
        fetchBrands(),
        fetchEvalResults()
      ]);
      setMetrics(m);
      setHealth(h);
      setBrands(b.items);
      setEvalData(ev);
    } catch {
      // Secondary panels retry on refresh or tab switch
    }
  }, []);

  useEffect(() => {
    void loadQueue();
  }, [loadQueue]);

  useEffect(() => {
    void loadDetail(selectedAwb);
    syncUrl(filters, selectedAwb);
  }, [selectedAwb, filters, loadDetail, syncUrl]);

  useEffect(() => {
    void loadSecondary();
  }, [loadSecondary]);

  useEffect(() => {
    const es = new EventSource("/api/ops/stream");
    es.onopen = () => setSseLive(true);
    es.onerror = () => setSseLive(false);
    es.onmessage = (ev) => {
      try {
        const parsed = JSON.parse(ev.data) as { type?: string };
        if (parsed.type && parsed.type !== "ping" && parsed.type !== "connected") {
          void loadQueue();
          void loadDetail(selectedAwb);
          void loadSecondary();
        }
      } catch {
        // Ignore malformed SSE lines
      }
    };
    return () => es.close();
  }, [loadQueue, loadDetail, loadSecondary, selectedAwb]);

  // Keyboard shortcuts: j/k move queue selection, t toggles takeover.
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if (tab !== "queue" || items.length === 0) return;

      const idx = items.findIndex((i) => i.awb === selectedAwb);
      if (e.key === "j") {
        e.preventDefault();
        const next = items[Math.min(items.length - 1, Math.max(0, idx + 1))];
        if (next) setSelectedAwb(next.awb);
      } else if (e.key === "k") {
        e.preventDefault();
        const prev = items[Math.max(0, idx - 1)];
        if (prev) setSelectedAwb(prev.awb);
      } else if (e.key === "t" && detail) {
        e.preventDefault();
        const act = detail.shipment.taken_over_by
          ? handbackShipment(detail.shipment.awb)
          : takeoverShipment(detail.shipment.awb);
        void act.then(() => {
          void loadQueue();
          void loadDetail(detail.shipment.awb);
        });
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [tab, items, selectedAwb, detail, loadQueue, loadDetail]);

  const handleFilterChange = (key: string, value: string) => {
    setFilters((prev) => {
      const next = { ...prev };
      if (value) next[key] = value;
      else delete next[key];
      return next;
    });
  };

  return (
    <div className="min-h-screen bg-paper text-ink">
      <header className="border-b border-rule bg-ledger">
        <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-3 px-4 py-3">
          <div>
            <h1 className="font-display text-xl font-bold tracking-tight text-ink">Rescue Desk</h1>
            <p className="text-xs text-muted">NDR recovery for Dellivery · Gurugram Ops Console</p>
          </div>

          <nav className="flex flex-wrap items-center gap-1.5" aria-label="Primary sections">
            {(
              [
                ["queue", "Queue & Chat"],
                ["metrics", "Metrics"],
                ["reliability", "Reliability"],
                ["brands", "Brand Config"],
                ["eval", "Eval Results"]
              ] as Array<[TabId, string]>
            ).map(([id, label]) => (
              <button
                key={id}
                type="button"
                onClick={() => setTab(id)}
                className={`border px-3 py-1.5 text-xs font-medium ${
                  tab === id
                    ? "border-ink bg-ink text-paper"
                    : "border-rule bg-paper text-ink hover:border-signal"
                }`}
              >
                {label}
              </button>
            ))}

            <span className="ml-2 flex items-center gap-1.5 border border-rule bg-paper px-2 py-1 font-mono text-[11px]">
              <span
                className={`inline-block h-2 w-2 rounded-full ${
                  sseLive ? "bg-rescue" : "bg-signal"
                }`}
              />
              {sseLive ? "live" : "reconnecting"}
            </span>
          </nav>
        </div>
      </header>

      <main className="mx-auto max-w-[1440px] space-y-4 p-4">
        {tab === "queue" && (
          <>
            <QueueView
              items={items}
              loading={queueLoading}
              error={queueError}
              selectedAwb={selectedAwb}
              onSelect={(awb) => setSelectedAwb(awb)}
              filters={filters}
              onFilterChange={handleFilterChange}
              onClearFilters={() => setFilters({})}
            />

            <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
              <div className="xl:col-span-8">
                <ShipmentDetail
                  detail={detail}
                  loading={detailLoading}
                  onRefresh={() => {
                    void loadQueue();
                    void loadDetail(selectedAwb);
                    void loadSecondary();
                  }}
                />
              </div>
              <div className="xl:col-span-4">
                <WhatsAppSimulator
                  detail={detail}
                  onRefresh={() => {
                    void loadQueue();
                    void loadDetail(selectedAwb);
                    void loadSecondary();
                  }}
                />
              </div>
            </div>
          </>
        )}

        {tab === "metrics" && (
          <MetricsView metrics={metrics} loading={false} onRefresh={() => void loadSecondary()} />
        )}

        {tab === "reliability" && (
          <ReliabilityPanel health={health} loading={false} onRefresh={() => void loadSecondary()} />
        )}

        {tab === "brands" && (
          <BrandsView brands={brands} loading={false} onRefresh={() => void loadSecondary()} />
        )}

        {tab === "eval" && <EvalResultsView data={evalData} />}
      </main>
    </div>
  );
}
