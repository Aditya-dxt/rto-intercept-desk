import React, { useState } from "react";
import { approveOutbox, handbackShipment, replayOutbox, sendOpsReply, takeoverShipment } from "../api";
import { formatINR, formatIST } from "../format";
import type { ShipmentDetailResponse } from "../types";

interface ShipmentDetailProps {
  detail: ShipmentDetailResponse | null;
  loading: boolean;
  onRefresh: () => void;
}

export const ShipmentDetail: React.FC<ShipmentDetailProps> = ({ detail, loading, onRefresh }) => {
  const [replyText, setReplyText] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const [expandedTimeline, setExpandedTimeline] = useState<Record<number, boolean>>({});

  if (loading && !detail) {
    return (
      <div className="border border-rule bg-paper p-6 text-xs text-muted">
        Loading shipment ledger...
      </div>
    );
  }
  if (!detail) {
    return (
      <div className="border border-rule bg-paper p-6 text-xs text-muted">
        Select an AWB from the queue above to inspect chat history, timeline, and TMS outbox state.
      </div>
    );
  }

  const { shipment, messages, timeline, outbox } = detail;

  const handleTakeoverToggle = async () => {
    setBusy(true);
    setNotice(null);
    try {
      if (shipment.taken_over_by) {
        await handbackShipment(shipment.awb);
        setNotice("Handed back to automated agent.");
      } else {
        await takeoverShipment(shipment.awb, "Gurugram Desk");
        setNotice("Human takeover active — automated AI replies paused.");
      }
      onRefresh();
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "Action failed");
    } finally {
      setBusy(false);
    }
  };

  const handleOpsReply = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!replyText.trim()) return;
    setBusy(true);
    setNotice(null);
    try {
      await sendOpsReply(shipment.awb, replyText.trim());
      setReplyText("");
      onRefresh();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Failed to send ops reply");
    } finally {
      setBusy(false);
    }
  };

  const handleCopyKey = async (key: string) => {
    try {
      await navigator.clipboard.writeText(key);
      setCopiedKey(key);
      setTimeout(() => setCopiedKey(null), 1500);
    } catch {
      setCopiedKey(null);
    }
  };

  const handleReplay = async (id: number) => {
    setBusy(true);
    setNotice(null);
    try {
      const res = await replayOutbox(id);
      setNotice(`Replayed with identical Idempotency-Key -> status=${String(res.status)}`);
      onRefresh();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Replay failed");
    } finally {
      setBusy(false);
    }
  };

  const handleApprove = async (id: number) => {
    setBusy(true);
    setNotice(null);
    try {
      const res = await approveOutbox(id);
      setNotice(`Approved proposed write -> status=${String(res.status)}`);
      onRefresh();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Approve failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="border border-rule bg-paper">
      {/* Header strip */}
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-rule bg-ledger p-3.5">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-sm font-semibold text-ink">{shipment.awb}</span>
            <span className="border border-rule bg-paper px-2 py-0.5 text-xs font-medium">
              {shipment.brand}
            </span>
            <span className="font-mono text-xs text-muted">
              Attempt #{shipment.attempt_no} · {formatINR(shipment.cod_amount)} COD
            </span>
          </div>
          <div className="mt-1 text-xs text-muted">
            Customer: <strong className="text-ink">{shipment.customer_first_name}</strong>{" "}
            <span className="font-mono">({shipment.phone_masked})</span> · {shipment.city}{" "}
            <span className="font-mono">{shipment.pincode}</span> · Items:{" "}
            {shipment.items.map((i) => `${i.name || "Item"}×${i.qty || 1}`).join(", ")}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={busy}
            onClick={handleTakeoverToggle}
            className={`border px-3 py-1.5 text-xs font-semibold transition-colors ${
              shipment.taken_over_by
                ? "border-rescue bg-rescue-soft text-rescue"
                : "border-signal bg-signal text-paper hover:bg-signal/90"
            }`}
          >
            {shipment.taken_over_by ? "Hand back to agent" : "Take over (t)"}
          </button>
        </div>
      </div>

      {/* Outbox write chips */}
      {outbox.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 border-b border-rule bg-paper px-3.5 py-2 text-xs">
          <span className="font-semibold text-muted">TMS Outbox:</span>
          {outbox.map((o) => (
            <div
              key={o.id}
              className="flex flex-wrap items-center gap-1.5 border border-rule bg-ledger px-2 py-1"
            >
              <span className="font-mono font-semibold text-ink">{o.action}</span>
              <span
                className={`font-mono text-[11px] ${
                  o.status === "done"
                    ? "text-rescue"
                    : o.status === "failed"
                      ? "text-brick"
                      : "text-signal"
                }`}
              >
                [{o.status} · {o.attempts}x]
              </span>
              <button
                type="button"
                onClick={() => handleCopyKey(o.idempotency_key)}
                title="Copy Idempotency-Key"
                className="border border-rule bg-paper px-1.5 py-0.5 font-mono text-[10px] text-muted hover:text-ink"
              >
                {copiedKey === o.idempotency_key ? "Copied!" : o.idempotency_key}
              </button>
              {o.status === "proposed" && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => handleApprove(o.id)}
                  className="border border-rescue bg-rescue px-1.5 py-0.5 text-[10px] font-semibold text-paper"
                >
                  Approve write
                </button>
              )}
              <button
                type="button"
                disabled={busy}
                onClick={() => handleReplay(o.id)}
                className="border border-rule bg-paper px-1.5 py-0.5 text-[10px] font-medium text-ink hover:border-signal"
              >
                Replay last write
              </button>
            </div>
          ))}
        </div>
      )}

      {notice && (
        <div className="border-b border-signal/30 bg-signal-soft px-3.5 py-1.5 text-xs text-signal">
          {notice}
        </div>
      )}

      {/* Split body: left transcript + manual reply, right append-only timeline */}
      <div className="grid grid-cols-1 divide-y divide-rule lg:grid-cols-2 lg:divide-x lg:divide-y-0">
        {/* Chat Transcript */}
        <div className="flex flex-col p-3.5">
          <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted">
            Conversation Transcript
          </h3>
          <div className="chat-lang flex max-h-[320px] min-h-[200px] flex-col gap-2 overflow-y-auto border border-rule bg-ledger/60 p-3 text-xs">
            {messages.length === 0 ? (
              <div className="text-muted">
                No chat messages yet. Use the WhatsApp Simulator to send the opener.
              </div>
            ) : (
              messages.map((m) => (
                <div
                  key={m.id}
                  className={`max-w-[85%] border p-2 ${
                    m.direction === "in"
                      ? "self-start border-rule bg-paper text-ink"
                      : m.direction === "ops"
                        ? "self-end border-signal/50 bg-signal-soft text-ink"
                        : "self-end border-rescue/40 bg-rescue-soft text-ink"
                  }`}
                >
                  <div className="mb-0.5 flex items-center justify-between gap-3 font-mono text-[10px] text-muted">
                    <span>
                      {m.direction === "in" ? "CUSTOMER" : m.direction === "ops" ? "OPS AGENT" : "AI AGENT"}
                    </span>
                    <span>{formatIST(m.created_at)}</span>
                  </div>
                  <p className="whitespace-pre-wrap leading-relaxed">{m.text}</p>
                </div>
              ))
            )}
          </div>

          <form onSubmit={handleOpsReply} className="mt-2.5 flex gap-2">
            <input
              type="text"
              value={replyText}
              onChange={(e) => setReplyText(e.target.value)}
              placeholder={
                shipment.opted_out
                  ? "Customer opted out (STOP)"
                  : "Send manual ops reply (auto-enables takeover)..."
              }
              disabled={shipment.opted_out || busy}
              className="h-9 flex-1 border border-rule bg-paper px-2.5 text-xs disabled:opacity-50"
            />
            <button
              type="submit"
              disabled={shipment.opted_out || busy || !replyText.trim()}
              className="h-9 border border-ink bg-ink px-3 text-xs font-medium text-paper disabled:opacity-40"
            >
              Send as Ops
            </button>
          </form>
        </div>

        {/* Append-only Timeline */}
        <div className="flex flex-col p-3.5">
          <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted">
            Per-Shipment Timeline ({timeline.length} events)
          </h3>
          <div className="max-h-[370px] space-y-1.5 overflow-y-auto pr-1 text-xs">
            {timeline.map((ev) => {
              const open = Boolean(expandedTimeline[ev.id]);
              return (
                <div key={ev.id} className="border border-rule bg-ledger/50 px-2.5 py-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="font-mono font-semibold text-ink">{ev.type}</span>
                      <span className="border border-rule bg-paper px-1 py-0.5 font-mono text-[10px] text-muted">
                        {ev.actor}
                      </span>
                    </div>
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-[10px] text-muted">{formatIST(ev.ts)}</span>
                      <button
                        type="button"
                        onClick={() =>
                          setExpandedTimeline((prev) => ({ ...prev, [ev.id]: !prev[ev.id] }))
                        }
                        className="font-mono text-[10px] text-signal underline"
                      >
                        {open ? "hide" : "json"}
                      </button>
                    </div>
                  </div>
                  {open && (
                    <pre className="mt-1.5 overflow-x-auto border-t border-rule pt-1.5 font-mono text-[10px] text-muted">
                      {JSON.stringify(ev.payload, null, 2)}
                    </pre>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
};
