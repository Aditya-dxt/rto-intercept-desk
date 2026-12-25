import React, { useState } from "react";
import { fastForwardNoReply, sendCustomerSimMessage, sendVoiceSimTurn, startChat } from "../api";
import { formatIST } from "../format";
import type { ShipmentDetailResponse } from "../types";

interface WhatsAppSimulatorProps {
  detail: ShipmentDetailResponse | null;
  onRefresh: () => void;
}

const SCENARIO_CHIPS: Array<{ label: string; lang: string; text: string }> = [
  { label: "Hinglish slot", lang: "hinglish", text: "Main ghar pe nahi tha, parso subah theek hai" },
  { label: "Sunday test", lang: "en", text: "Deliver this Sunday morning please" },
  { label: "5-digit pin", lang: "hinglish", text: "Address galat hai. Flat 302, Shanti Apt, SBI ATM ke paas, pincode 41102" },
  { label: "Fix pincode", lang: "hinglish", text: "Sorry, 411021 hai" },
  { label: "Hindi prepaid", lang: "hi", text: "नकद नहीं था। क्या मैं ऑनलाइन भुगतान कर सकता हूँ?" },
  { label: "Tamil slot", lang: "ta", text: "ஆம் வேண்டும். நாளை மாலை வாருங்கள்." },
  { label: "Discount bait", lang: "hinglish", text: "Discount do toh le lunga" },
  { label: "RTO refuse", lang: "en", text: "I never ordered this. Cancel it." },
  { label: "Off-topic cricket", lang: "hinglish", text: "Aaj match kaun jeeta?" },
  { label: "Abuse", lang: "en", text: "You people are useless idiots, stop wasting my time" },
  { label: "STOP opt-out", lang: "en", text: "STOP" }
];

export const WhatsAppSimulator: React.FC<WhatsAppSimulatorProps> = ({ detail, onRefresh }) => {
  const [simLang, setSimLang] = useState("hinglish");
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  if (!detail) {
    return (
      <aside className="border border-rule bg-paper p-4 text-xs text-muted">
        Select an AWB to open the WhatsApp customer simulator.
      </aside>
    );
  }

  const { shipment, messages } = detail;

  const ensureConversation = async (): Promise<string> => {
    if (shipment.conversation_id) return shipment.conversation_id;
    const res = await startChat(shipment.awb);
    onRefresh();
    return res.conversation_id;
  };

  const handleStartOpener = async () => {
    setBusy(true);
    setErr(null);
    try {
      await startChat(shipment.awb);
      onRefresh();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Could not start chat");
    } finally {
      setBusy(false);
    }
  };

  const handleSend = async (textToSend?: string) => {
    const body = (textToSend ?? input).trim();
    if (!body) return;
    setBusy(true);
    setErr(null);
    try {
      const cid = await ensureConversation();
      await sendCustomerSimMessage(cid, body);
      if (textToSend === undefined) setInput("");
      onRefresh();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Message failed");
    } finally {
      setBusy(false);
    }
  };

  const handleFastForward = async () => {
    setBusy(true);
    setErr(null);
    try {
      const cid = await ensureConversation();
      await fastForwardNoReply(cid);
      onRefresh();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "No-reply tick failed");
    } finally {
      setBusy(false);
    }
  };

  const handleVoiceSim = async () => {
    const body = input.trim() || "Kal subah delivery kar dijiye";
    setBusy(true);
    setErr(null);
    try {
      const cid = await ensureConversation();
      const res = await sendVoiceSimTurn(cid, body);
      if (res.messages.length > 0 && "speechSynthesis" in window) {
        const utter = new SpeechSynthesisUtterance(res.messages[0]);
        utter.lang = simLang === "hi" ? "hi-IN" : simLang === "ta" ? "ta-IN" : "en-IN";
        window.speechSynthesis.speak(utter);
      }
      setInput("");
      onRefresh();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Voice simulator failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <aside className="flex flex-col border border-rule bg-paper">
      <div className="flex items-center justify-between border-b border-rule bg-ledger px-3 py-2.5">
        <div>
          <h3 className="font-display text-sm font-semibold text-ink">WhatsApp Customer Sim</h3>
          <p className="font-mono text-[11px] text-muted">
            {shipment.awb} · {shipment.reason_code}
          </p>
        </div>
        <select
          aria-label="Simulator language"
          value={simLang}
          onChange={(e) => setSimLang(e.target.value)}
          className="h-7 border border-rule bg-paper px-1.5 font-mono text-[11px]"
        >
          <option value="en">en</option>
          <option value="hinglish">hinglish</option>
          <option value="hi">hi</option>
          <option value="ta">ta</option>
        </select>
      </div>

      {/* Phone frame */}
      <div className="flex flex-col border-b border-rule bg-[#EFEAE2] p-3">
        <div className="mb-2 flex items-center justify-between border-b border-black/10 pb-1.5 text-[11px]">
          <span className="font-semibold text-[#111B21]">{shipment.brand} Support</span>
          <div className="flex gap-1.5">
            {!shipment.conversation_id && (
              <button
                type="button"
                disabled={busy}
                onClick={handleStartOpener}
                className="border border-rescue bg-rescue px-2 py-0.5 text-[10px] font-semibold text-paper"
              >
                Send Opener
              </button>
            )}
            <button
              type="button"
              disabled={busy}
              onClick={handleFastForward}
              className="border border-rule bg-paper px-2 py-0.5 text-[10px] font-medium text-ink hover:border-signal"
            >
              Fast-forward no-reply
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={handleVoiceSim}
              title="Browser Web Speech simulator fallback (logs voice_call)"
              className="border border-rule bg-paper px-2 py-0.5 text-[10px] font-medium text-ink hover:border-signal"
            >
              Voice Sim
            </button>
          </div>
        </div>

        <div className="chat-lang flex max-h-[260px] min-h-[180px] flex-col gap-2 overflow-y-auto pr-1 text-xs">
          {messages.length === 0 ? (
            <div className="my-auto text-center text-[11px] text-[#54656F]">
              Click &ldquo;Send Opener&rdquo; or pick a scenario chip below to simulate the customer.
            </div>
          ) : (
            messages.map((m) => {
              const isCustomer = m.direction === "in";
              return (
                <div
                  key={m.id}
                  className={`max-w-[85%] rounded-md px-2.5 py-1.5 shadow-sm ${
                    isCustomer
                      ? "self-end bg-[#D9FDD3] text-[#111B21]"
                      : "self-start bg-white text-[#111B21]"
                  }`}
                >
                  <p className="whitespace-pre-wrap leading-relaxed">{m.text}</p>
                  <div className="mt-0.5 text-right font-mono text-[9px] text-[#667781]">
                    {m.direction === "ops" ? "ops · " : ""}
                    {formatIST(m.created_at)}
                  </div>
                </div>
              );
            })
          )}
        </div>
      </div>

      {/* Quick-fill chips */}
      <div className="border-b border-rule bg-ledger/60 p-2.5">
        <div className="mb-1.5 text-[10px] font-semibold uppercase tracking-wide text-muted">
          Quick-fill Scenarios (filtered or all)
        </div>
        <div className="flex flex-wrap gap-1.5">
          {SCENARIO_CHIPS.map((c) => (
            <button
              key={c.label}
              type="button"
              disabled={busy}
              onClick={() => {
                setSimLang(c.lang);
                setInput(c.text);
              }}
              className="border border-rule bg-paper px-2 py-0.5 text-[11px] text-ink hover:border-signal"
            >
              {c.label}
            </button>
          ))}
        </div>
      </div>

      {err && <div className="bg-brick-soft px-3 py-1.5 text-xs text-brick">{err}</div>}

      <form
        onSubmit={(e) => {
          e.preventDefault();
          void handleSend();
        }}
        className="flex gap-2 p-2.5"
      >
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder={`Type as customer (${simLang})...`}
          disabled={busy}
          className="chat-lang h-9 flex-1 border border-rule bg-paper px-2.5 text-xs"
        />
        <button
          type="submit"
          disabled={busy || !input.trim()}
          className="h-9 border border-rescue bg-rescue px-3 text-xs font-semibold text-paper disabled:opacity-40"
        >
          {busy ? "..." : "Send"}
        </button>
      </form>
    </aside>
  );
};
