from app.tms.idempotency import build_idempotency_key, canonical_json


def test_idempotency_key_is_deterministic_across_dict_key_orders() -> None:
    k1 = build_idempotency_key(
        "tenant123",
        "DLV100",
        "reattempt",
        {"date": "2026-12-23", "slot": "morning", "note": "gate 2"},
    )
    k2 = build_idempotency_key(
        "tenant123",
        "DLV100",
        "reattempt",
        {"note": "gate 2", "slot": "morning", "date": "2026-12-23"},
    )
    assert k1 == k2
    assert k1.startswith("reattempt-")


def test_idempotency_key_changes_when_params_or_awb_change() -> None:
    k1 = build_idempotency_key(
        "tenant123", "DLV100", "reattempt", {"date": "2026-12-23", "slot": "morning"}
    )
    k2 = build_idempotency_key(
        "tenant123", "DLV100", "reattempt", {"date": "2026-12-24", "slot": "morning"}
    )
    k3 = build_idempotency_key(
        "tenant123", "DLV101", "reattempt", {"date": "2026-12-23", "slot": "morning"}
    )
    assert k1 != k2
    assert k1 != k3
    assert canonical_json({"b": 1, "a": 2}) == '{"a":2,"b":1}'
