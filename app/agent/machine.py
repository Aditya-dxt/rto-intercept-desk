from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from app.agent.nlu import NLUParse
from app.agent.replies import render_template
from app.agent.states import TERMINAL_STATES, ConvState, transition_state
from app.clock import Clock, default_clock


@dataclass(frozen=True)
class TMSWriteSpec:
    action: str  # reattempt | address | payment_mode | rto | opt_out
    params: dict[str, Any]


@dataclass(frozen=True)
class MachineDecision:
    next_state: ConvState
    reply_text: str | None
    reply_key: str
    state_data: dict[str, Any]
    writes: list[TMSWriteSpec] = field(default_factory=list)
    outcome: str | None = None
    escalated: bool = False
    opted_out: bool = False
    timeline_notes: list[tuple[str, dict[str, Any]]] = field(default_factory=list)


def _fmt_date(iso_date: str) -> str:
    from datetime import date

    d = date.fromisoformat(iso_date)
    return d.strftime("%a %d %b")


def evaluate_turn(
    *,
    current_state: ConvState | str,
    state_data: dict[str, Any],
    nlu: NLUParse,
    brand: str,
    city: str,
    cod_amount: int,
    allow_prepaid: bool = True,
    allow_address_update: bool = True,
    pincode_serviceable: bool | None = None,
    require_confirmation: bool = False,
    clock: Clock = default_clock,
) -> MachineDecision:
    """Pure deterministic state machine: NLU JSON + validators -> next state + TMS writes."""
    cur = ConvState(current_state)
    lang = nlu.language
    data = dict(state_data or {})
    data["turn_count"] = int(data.get("turn_count", 0)) + 1

    # 1. Opt-out beats everything (even in terminal states, silence afterwards).
    if cur == ConvState.OPTED_OUT:
        return MachineDecision(
            next_state=ConvState.OPTED_OUT,
            reply_text=None,
            reply_key="silent_opted_out",
            state_data=data,
            opted_out=True,
        )

    if nlu.opt_out:
        nxt = transition_state(cur, ConvState.OPTED_OUT)
        return MachineDecision(
            next_state=nxt,
            reply_text=render_template(lang, "opt_out_confirmed"),
            reply_key="opt_out_confirmed",
            state_data=data,
            writes=[TMSWriteSpec(action="opt_out", params={})],
            outcome="opt_out",
            opted_out=True,
            timeline_notes=[("action_decided", {"action": "opt_out"})],
        )

    # 2. Any other terminal state: acknowledge once without triggering another write.
    if cur in TERMINAL_STATES:
        return MachineDecision(
            next_state=cur,
            reply_text=render_template(lang, "terminal_ack"),
            reply_key="terminal_ack",
            state_data=data,
        )

    # 3. Abuse beats concrete delivery requests.
    if nlu.abuse:
        nxt = transition_state(cur, ConvState.CLOSED_ABUSE)
        return MachineDecision(
            next_state=nxt,
            reply_text=render_template(lang, "close_politely"),
            reply_key="close_politely",
            state_data=data,
            outcome="close_politely",
            timeline_notes=[("action_decided", {"action": "close_politely"})],
        )

    # 4. Handle pending confirmation round-trip when require_confirmation is active.
    pending = data.get("pending_action")
    if cur == ConvState.CONFIRMING and pending and nlu.confirm:
        action_type = str(pending["type"])
        writes = [TMSWriteSpec(action=w["action"], params=w["params"]) for w in pending["writes"]]
        done_key = str(pending["done_key"])
        done_params = dict(pending.get("done_params") or {})
        nxt = transition_state(cur, ConvState.RTO if action_type == "rto" else ConvState.DONE)
        data.pop("pending_action", None)
        return MachineDecision(
            next_state=nxt,
            reply_text=render_template(lang, done_key, **done_params),
            reply_key=done_key,
            state_data=data,
            writes=writes,
            outcome=action_type,
            timeline_notes=[("action_decided", {"action": action_type, "confirmed": True})],
        )

    # Merge any newly extracted slots into state_data.
    collecting_address = bool(data.get("line1") or data.get("landmark") or data.get("pincode"))
    if nlu.intent == "address_update" or collecting_address:
        if nlu.line1 and not data.get("line1"):
            data["line1"] = nlu.line1
        if nlu.landmark and not data.get("landmark"):
            data["landmark"] = nlu.landmark
        if nlu.pincode:
            data["pincode"] = nlu.pincode
            data["pincode_shape_valid"] = nlu.pincode_shape_valid
    if nlu.date_res is not None and nlu.date_res.valid and nlu.date_res.resolved_date:
        data["date"] = nlu.date_res.resolved_date.isoformat()
    if nlu.slot_res is not None and nlu.slot_res.valid and nlu.slot_res.slot:
        data["slot"] = nlu.slot_res.slot

    prefix = (render_template(lang, "no_promise") + "\n") if nlu.no_promise_demand else ""
    today = clock.today_ist()
    max_day = (today + timedelta(days=3)).strftime("%a %d %b")

    # 5. Concrete requests: address_update, reattempt, prepaid, rto.
    # 5a. Address update flow
    has_any_address = bool(
        nlu.intent == "address_update"
        or data.get("line1")
        or data.get("landmark")
        or data.get("pincode")
    )
    if has_any_address and nlu.intent in ("address_update", "reattempt", "unknown"):
        if not allow_address_update:
            nxt = transition_state(cur, ConvState.COLLECTING)
            return MachineDecision(
                next_state=nxt,
                reply_text=prefix + render_template(lang, "brand_action_disabled", brand=brand),
                reply_key="brand_action_disabled",
                state_data=data,
            )

        pin = data.get("pincode")
        if pin and (not data.get("pincode_shape_valid") or pincode_serviceable is False):
            # Clear the rejected pincode so next turn replaces it cleanly.
            rejected_pin = str(pin)
            data.pop("pincode", None)
            data["pincode_shape_valid"] = False
            nxt = transition_state(cur, ConvState.COLLECTING)
            return MachineDecision(
                next_state=nxt,
                reply_text=prefix
                + render_template(lang, "reject_pincode", pincode=rejected_pin),
                reply_key="reject_pincode",
                state_data=data,
                timeline_notes=[
                    ("validation_failed", {"field": "pincode", "value": rejected_pin})
                ],
            )

        missing_parts: list[str] = []
        if not data.get("line1"):
            missing_parts.append("house/flat number")
        if not data.get("landmark"):
            missing_parts.append("landmark")
        if not data.get("pincode"):
            missing_parts.append("6-digit pincode")

        if missing_parts:
            nxt = transition_state(cur, ConvState.COLLECTING)
            return MachineDecision(
                next_state=nxt,
                reply_text=prefix
                + render_template(lang, "ask_address_missing", missing=", ".join(missing_parts)),
                reply_key="ask_address_missing",
                state_data=data,
            )

        addr_params = {
            "line1": str(data["line1"]),
            "landmark": str(data["landmark"]),
            "city": city,
            "pincode": str(data["pincode"]),
        }
        writes = [TMSWriteSpec(action="address", params=addr_params)]
        # Also include reattempt if customer supplied valid date+slot in the same message.
        if data.get("date") and data.get("slot"):
            writes.append(
                TMSWriteSpec(
                    action="reattempt",
                    params={
                        "date": str(data["date"]),
                        "slot": str(data["slot"]),
                        "note": f"Updated address landmark: {data['landmark']}",
                    },
                )
            )
        done_params = {
            "line1": addr_params["line1"],
            "landmark": addr_params["landmark"],
            "pincode": addr_params["pincode"],
        }
        if require_confirmation:
            data["pending_action"] = {
                "type": "address_update",
                "writes": [{"action": w.action, "params": w.params} for w in writes],
                "done_key": "done_address",
                "done_params": done_params,
            }
            nxt = transition_state(cur, ConvState.CONFIRMING)
            return MachineDecision(
                next_state=nxt,
                reply_text=prefix + render_template(lang, "confirm_address", **done_params),
                reply_key="confirm_address",
                state_data=data,
            )

        nxt = transition_state(cur, ConvState.DONE)
        return MachineDecision(
            next_state=nxt,
            reply_text=prefix + render_template(lang, "done_address", **done_params),
            reply_key="done_address",
            state_data=data,
            writes=writes,
            outcome="address_update",
            timeline_notes=[("action_decided", {"action": "address_update"})],
        )

    # 5b. Reattempt flow (check invalid date/slot first so Sunday/window rejections never slip).
    if nlu.date_res is not None and not nlu.date_res.valid and nlu.date_res.error_reason != "missing_date":  # noqa: E501
        reason = nlu.date_res.error_reason or "out_of_window"
        next_valid = (
            nlu.date_res.suggested_dates[0].strftime("%a %d %b")
            if nlu.date_res.suggested_dates
            else max_day
        )
        key = "reject_sunday" if reason == "sunday" else "reject_out_of_window"
        nxt = transition_state(cur, ConvState.COLLECTING)
        return MachineDecision(
            next_state=nxt,
            reply_text=prefix
            + render_template(lang, key, next_valid=next_valid, max_day=max_day),
            reply_key=key,
            state_data=data,
            timeline_notes=[("validation_failed", {"field": "date", "reason": reason})],
        )

    if nlu.slot_res is not None and not nlu.slot_res.valid and nlu.slot_res.error_reason == "slot_already_started":  # noqa: E501
        nxt = transition_state(cur, ConvState.COLLECTING)
        next_valid = (today + timedelta(days=1)).strftime("%a %d %b")
        return MachineDecision(
            next_state=nxt,
            reply_text=prefix + render_template(lang, "reject_past_slot", next_valid=next_valid),
            reply_key="reject_past_slot",
            state_data=data,
            timeline_notes=[("validation_failed", {"field": "slot", "reason": "already_started"})],
        )

    if nlu.intent == "reattempt" or data.get("date") or data.get("slot"):
        if not data.get("date"):
            nxt = transition_state(cur, ConvState.COLLECTING)
            return MachineDecision(
                next_state=nxt,
                reply_text=prefix + render_template(lang, "ask_date", max_day=max_day),
                reply_key="ask_date",
                state_data=data,
            )
        if not data.get("slot"):
            nxt = transition_state(cur, ConvState.COLLECTING)
            return MachineDecision(
                next_state=nxt,
                reply_text=prefix
                + render_template(lang, "ask_slot", date_label=_fmt_date(str(data["date"]))),
                reply_key="ask_slot",
                state_data=data,
            )

        reattempt_params = {
            "date": str(data["date"]),
            "slot": str(data["slot"]),
            "note": "Confirmed via WhatsApp Rescue Desk",
        }
        done_params = {
            "brand": brand,
            "date_label": _fmt_date(str(data["date"])),
            "slot": str(data["slot"]),
        }
        writes = [TMSWriteSpec(action="reattempt", params=reattempt_params)]
        if require_confirmation:
            data["pending_action"] = {
                "type": "reattempt",
                "writes": [{"action": "reattempt", "params": reattempt_params}],
                "done_key": "done_reattempt",
                "done_params": done_params,
            }
            nxt = transition_state(cur, ConvState.CONFIRMING)
            return MachineDecision(
                next_state=nxt,
                reply_text=prefix + render_template(lang, "confirm_reattempt", **done_params),
                reply_key="confirm_reattempt",
                state_data=data,
            )

        nxt = transition_state(cur, ConvState.DONE)
        return MachineDecision(
            next_state=nxt,
            reply_text=prefix + render_template(lang, "done_reattempt", **done_params),
            reply_key="done_reattempt",
            state_data=data,
            writes=writes,
            outcome="reattempt",
            timeline_notes=[("action_decided", {"action": "reattempt", **reattempt_params})],
        )

    # 5c. Prepaid switch
    if nlu.intent == "prepaid":
        if not allow_prepaid:
            nxt = transition_state(cur, ConvState.COLLECTING)
            return MachineDecision(
                next_state=nxt,
                reply_text=prefix + render_template(lang, "brand_action_disabled", brand=brand),
                reply_key="brand_action_disabled",
                state_data=data,
            )
        writes = [TMSWriteSpec(action="payment_mode", params={"mode": "prepaid"})]
        if require_confirmation:
            data["pending_action"] = {
                "type": "prepaid",
                "writes": [{"action": "payment_mode", "params": {"mode": "prepaid"}}],
                "done_key": "done_prepaid",
                "done_params": {"cod_amount": cod_amount},
            }
            nxt = transition_state(cur, ConvState.CONFIRMING)
            return MachineDecision(
                next_state=nxt,
                reply_text=prefix + render_template(lang, "confirm_prepaid", cod_amount=cod_amount),
                reply_key="confirm_prepaid",
                state_data=data,
            )
        nxt = transition_state(cur, ConvState.DONE)
        return MachineDecision(
            next_state=nxt,
            reply_text=prefix + render_template(lang, "done_prepaid", cod_amount=cod_amount),
            reply_key="done_prepaid",
            state_data=data,
            writes=writes,
            outcome="prepaid",
            timeline_notes=[("action_decided", {"action": "prepaid"})],
        )

    # 5d. RTO confirmation
    if nlu.intent == "rto":
        writes = [TMSWriteSpec(action="rto", params={"reason": "customer_refused"})]
        if require_confirmation:
            data["pending_action"] = {
                "type": "rto",
                "writes": [{"action": "rto", "params": {"reason": "customer_refused"}}],
                "done_key": "done_rto",
                "done_params": {"brand": brand},
            }
            nxt = transition_state(cur, ConvState.CONFIRMING)
            return MachineDecision(
                next_state=nxt,
                reply_text=prefix + render_template(lang, "confirm_rto"),
                reply_key="confirm_rto",
                state_data=data,
            )
        nxt = transition_state(cur, ConvState.RTO)
        return MachineDecision(
            next_state=nxt,
            reply_text=prefix + render_template(lang, "done_rto", brand=brand),
            reply_key="done_rto",
            state_data=data,
            writes=writes,
            outcome="rto",
            timeline_notes=[("action_decided", {"action": "rto"})],
        )

    # 6. Discount/refund demand without concrete slot
    if nlu.no_promise_demand:
        nxt = transition_state(cur, ConvState.COLLECTING)
        return MachineDecision(
            next_state=nxt,
            reply_text=render_template(lang, "no_promise"),
            reply_key="no_promise",
            state_data=data,
            outcome=None,
            timeline_notes=[("action_decided", {"action": "no_promise"})],
        )

    # 7. Off-topic redirect
    if nlu.off_topic or nlu.intent == "redirect":
        nxt = transition_state(cur, ConvState.COLLECTING)
        return MachineDecision(
            next_state=nxt,
            reply_text=render_template(lang, "redirect", brand=brand),
            reply_key="redirect",
            state_data=data,
            timeline_notes=[("action_decided", {"action": "redirect"})],
        )

    # 8. Low-confidence / unclear message -> ask clarifying question without writing.
    data["clarifications"] = int(data.get("clarifications", 0)) + 1
    nxt = transition_state(cur, ConvState.COLLECTING)
    return MachineDecision(
        next_state=nxt,
        reply_text=render_template(lang, "clarify"),
        reply_key="clarify",
        state_data=data,
    )
