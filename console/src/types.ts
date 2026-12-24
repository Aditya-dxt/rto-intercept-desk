export interface ShipmentRow {
  awb: string;
  tenant_key_hash: string;
  ndr_id: string;
  brand: string;
  reason_code: string;
  attempt_no: number;
  cod_amount: number;
  customer_first_name: string;
  phone_masked: string;
  preferred_language: string | null;
  city: string;
  pincode: string;
  items: Array<{ sku?: string; name?: string; qty?: number }>;
  status: string;
  state: string;
  conversation_id: string | null;
  outcome: string | null;
  opted_out: boolean;
  escalated: boolean;
  taken_over_by: string | null;
  is_seeded: boolean;
  ndr_attempted_at: string;
  first_contact_at: string | null;
  resolved_at: string | null;
}

export interface ChatMessage {
  id: number;
  direction: "in" | "out" | "ops";
  text: string;
  lang: string | null;
  llm_usage: {
    tokens_in?: number;
    tokens_out?: number;
    model?: string;
    cost_inr?: number;
  } | null;
  created_at: string;
}

export interface TimelineItem {
  id: number;
  ts: string;
  type: string;
  actor: string;
  payload: Record<string, unknown>;
  correlation_id: string | null;
}

export interface OutboxRow {
  id: number;
  action: string;
  canonical_params: Record<string, unknown>;
  idempotency_key: string;
  status: string;
  attempts: number;
  http_status: number | null;
  last_error: string | null;
  response_body: Record<string, unknown> | null;
  created_at: string;
  done_at: string | null;
}

export interface ShipmentDetailResponse {
  shipment: ShipmentRow;
  messages: ChatMessage[];
  timeline: TimelineItem[];
  outbox: OutboxRow[];
}

export interface MetricsSnapshot {
  total_shipments: number;
  contacted_count: number;
  contacted_rate_pct: number;
  within_30m_sla_count: number;
  within_30m_sla_pct: number;
  resolved_count: number;
  rescued_count: number;
  rescued_rate_pct: number;
  median_ttr_minutes: number | null;
  mean_ttr_minutes: number | null;
  outcome_breakdown: Record<string, number>;
  language_breakdown: Record<string, number>;
  total_llm_cost_inr: number;
  total_channel_cost_inr: number;
  cost_per_rescued_inr: number | null;
  estimated_savings_inr: number;
  rto_freight_midpoint_inr: number;
  clarifications_count: number;
  guardrail_blocked_count: number;
  definitions: Record<string, string>;
}

export interface TMSBucketHealth {
  capacity_rpm: number;
  tokens_available: number;
  paused_seconds_remaining: number;
  total_requests: number;
  count_429: number;
  count_5xx: number;
  count_retries: number;
}

export interface TMSHealthResponse {
  buckets: Record<string, TMSBucketHealth>;
  outbox_counts: Record<string, number>;
  oldest_pending_seconds: number | null;
  shadow_mode: boolean;
  chaos_enabled: boolean;
}

export interface BrandConfigItem {
  brand: string;
  tone: "casual" | "formal";
  allow_prepaid: boolean;
  allow_address_update: boolean;
  languages: string[];
  sender_name: string;
  updated_at: string;
}

export interface EvalResultsResponse {
  available: boolean;
  total?: number;
  passed?: number;
  accuracy_pct?: number;
  must_reject_pincode_passed?: number;
  must_reject_pincode_total?: number;
  total_tokens?: number;
  cost_per_rescued_inr?: number;
  by_action?: Record<string, { total: number; passed: number }>;
  by_language?: Record<string, { total: number; passed: number }>;
  failures?: Array<{ conversation_id: string; expected: string; actual: string; reason?: string }>;
}
