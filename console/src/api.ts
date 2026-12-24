import type {
  BrandConfigItem,
  EvalResultsResponse,
  MetricsSnapshot,
  ShipmentDetailResponse,
  ShipmentRow,
  TMSHealthResponse
} from "./types";

async function reqJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
    ...init
  });
  if (!res.ok) {
    const body = await res.text();
    throw new Error(`${res.status} ${body || res.statusText}`);
  }
  return (await res.json()) as T;
}

export function fetchShipments(params: URLSearchParams): Promise<{ total: number; items: ShipmentRow[] }> {
  const qs = params.toString();
  return reqJson(`/api/ops/shipments${qs ? `?${qs}` : ""}`);
}

export function fetchShipmentDetail(awb: string): Promise<ShipmentDetailResponse> {
  return reqJson(`/api/ops/shipments/${encodeURIComponent(awb)}`);
}

export function takeoverShipment(awb: string, agentName = "Gurugram Desk"): Promise<{ ok: boolean }> {
  return reqJson(`/api/ops/shipments/${encodeURIComponent(awb)}/takeover`, {
    method: "POST",
    body: JSON.stringify({ agent_name: agentName })
  });
}

export function handbackShipment(awb: string): Promise<{ ok: boolean }> {
  return reqJson(`/api/ops/shipments/${encodeURIComponent(awb)}/handback`, { method: "POST" });
}

export function sendOpsReply(awb: string, text: string, agentName = "Gurugram Desk"): Promise<{ ok: boolean }> {
  return reqJson(`/api/ops/shipments/${encodeURIComponent(awb)}/reply`, {
    method: "POST",
    body: JSON.stringify({ text, agent_name: agentName })
  });
}

export function startChat(awb: string): Promise<{ conversation_id: string; awb: string; messages: string[] }> {
  return reqJson(`/api/chat/shipments/${encodeURIComponent(awb)}/start`, { method: "POST" });
}

export function sendCustomerSimMessage(conversationId: string, text: string): Promise<{ messages: string[] }> {
  return reqJson(`/api/chat/conversations/${encodeURIComponent(conversationId)}/messages`, {
    method: "POST",
    body: JSON.stringify({ text })
  });
}

export function fastForwardNoReply(conversationId: string): Promise<{ message: string | null; escalated: boolean }> {
  return reqJson(`/api/chat/conversations/${encodeURIComponent(conversationId)}/no-reply-tick`, {
    method: "POST"
  });
}

export function sendVoiceSimTurn(conversationId: string, text: string): Promise<{ messages: string[] }> {
  return reqJson(`/api/chat/conversations/${encodeURIComponent(conversationId)}/voice-turn`, {
    method: "POST",
    body: JSON.stringify({ text })
  });
}

export function replayOutbox(outboxId: number): Promise<Record<string, unknown>> {
  return reqJson(`/api/ops/outbox/${outboxId}/replay`, { method: "POST" });
}

export function approveOutbox(outboxId: number): Promise<Record<string, unknown>> {
  return reqJson(`/api/ops/outbox/${outboxId}/approve`, { method: "POST" });
}

export function fetchMetrics(): Promise<MetricsSnapshot> {
  return reqJson("/api/ops/metrics");
}

export function fetchTmsHealth(): Promise<TMSHealthResponse> {
  return reqJson("/api/ops/tms/health");
}

export function updateModes(
  payload: { shadow_mode?: boolean; chaos_enabled?: boolean },
  opsPassword?: string
): Promise<{ shadow_mode: boolean; chaos_enabled: boolean }> {
  const headers: Record<string, string> = {};
  if (opsPassword) headers["X-Ops-Password"] = opsPassword;
  return reqJson("/api/ops/settings/modes", {
    method: "POST",
    headers,
    body: JSON.stringify(payload)
  });
}

export function fetchBrands(): Promise<{ items: BrandConfigItem[] }> {
  return reqJson("/api/brands");
}

export function saveBrandConfig(
  brand: string,
  payload: Omit<BrandConfigItem, "brand" | "updated_at">
): Promise<BrandConfigItem> {
  return reqJson(`/api/brands/${encodeURIComponent(brand)}`, {
    method: "PUT",
    body: JSON.stringify(payload)
  });
}

export function fetchEvalResults(): Promise<EvalResultsResponse> {
  return reqJson("/api/ops/eval-results");
}
