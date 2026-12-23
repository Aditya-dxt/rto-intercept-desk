from __future__ import annotations

from enum import StrEnum


class ConvState(StrEnum):
    OPENED = "opened"
    COLLECTING = "collecting"
    CONFIRMING = "confirming"
    EXECUTING = "executing"
    DONE = "done"
    CLOSED_ABUSE = "closed_abuse"
    RTO = "rto"
    OPTED_OUT = "opted_out"
    ESCALATED = "escalated"
    REMINDER_SENT = "reminder_sent"


TERMINAL_STATES = frozenset(
    {
        ConvState.DONE,
        ConvState.CLOSED_ABUSE,
        ConvState.RTO,
        ConvState.OPTED_OUT,
        ConvState.ESCALATED,
    }
)

ALLOWED_TRANSITIONS: dict[ConvState, frozenset[ConvState]] = {
    ConvState.OPENED: frozenset(
        {
            ConvState.OPENED,
            ConvState.COLLECTING,
            ConvState.CONFIRMING,
            ConvState.EXECUTING,
            ConvState.DONE,
            ConvState.CLOSED_ABUSE,
            ConvState.RTO,
            ConvState.OPTED_OUT,
            ConvState.ESCALATED,
            ConvState.REMINDER_SENT,
        }
    ),
    ConvState.REMINDER_SENT: frozenset(
        {
            ConvState.REMINDER_SENT,
            ConvState.COLLECTING,
            ConvState.CONFIRMING,
            ConvState.EXECUTING,
            ConvState.DONE,
            ConvState.CLOSED_ABUSE,
            ConvState.RTO,
            ConvState.OPTED_OUT,
            ConvState.ESCALATED,
        }
    ),
    ConvState.COLLECTING: frozenset(
        {
            ConvState.COLLECTING,
            ConvState.CONFIRMING,
            ConvState.EXECUTING,
            ConvState.DONE,
            ConvState.CLOSED_ABUSE,
            ConvState.RTO,
            ConvState.OPTED_OUT,
            ConvState.ESCALATED,
        }
    ),
    ConvState.CONFIRMING: frozenset(
        {
            ConvState.CONFIRMING,
            ConvState.COLLECTING,
            ConvState.EXECUTING,
            ConvState.DONE,
            ConvState.CLOSED_ABUSE,
            ConvState.RTO,
            ConvState.OPTED_OUT,
            ConvState.ESCALATED,
        }
    ),
    ConvState.EXECUTING: frozenset(
        {
            ConvState.DONE,
            ConvState.RTO,
            ConvState.OPTED_OUT,
            ConvState.ESCALATED,
            ConvState.COLLECTING,
        }
    ),
    ConvState.DONE: frozenset({ConvState.DONE, ConvState.OPTED_OUT}),
    ConvState.CLOSED_ABUSE: frozenset({ConvState.CLOSED_ABUSE, ConvState.OPTED_OUT}),
    ConvState.RTO: frozenset({ConvState.RTO, ConvState.OPTED_OUT}),
    ConvState.OPTED_OUT: frozenset({ConvState.OPTED_OUT}),
    ConvState.ESCALATED: frozenset({ConvState.ESCALATED, ConvState.OPTED_OUT}),
}


class InvalidStateTransitionError(RuntimeError):
    pass


def transition_state(current: ConvState | str, target: ConvState | str) -> ConvState:
    cur = ConvState(current)
    nxt = ConvState(target)
    if nxt not in ALLOWED_TRANSITIONS[cur]:
        raise InvalidStateTransitionError(f"Transition {cur.value} -> {nxt.value} is not allowed")
    return nxt
