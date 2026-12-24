import logging

from app.security import FieldCipher, PIIMaskingFilter, mask, mask_phone


def test_mask_strips_phone_and_addresses_from_strings_and_dicts() -> None:
    sample = {
        "customer_name": "Kavya",
        "phone": "+91 9167021521",
        "address": {"line1": "108, Civil Lines", "city": "Mumbai", "pincode": "400013"},
        "note": "Call me on 9876543210 please",
        "tms_api_key": "dummy-token-for-mask-test",  # pragma: allowlist secret
    }
    cleaned = mask(sample)
    serialized = str(cleaned)
    assert "9167021521" not in serialized
    assert "9876543210" not in serialized
    assert "108, Civil Lines" not in serialized
    assert "dummy-token-for-mask-test" not in serialized
    assert cleaned["phone"] == "91******21"
    assert cleaned["address"]["city"] == "Mumbai"
    assert cleaned["address"]["pincode"] == "400013"
    assert mask_phone("9167021521") == "91******21"


def test_field_cipher_round_trip() -> None:
    cipher = FieldCipher("local-dev-passphrase")
    enc = cipher.encrypt("9167021521")
    assert enc != "9167021521"
    assert cipher.decrypt(enc) == "9167021521"


def test_pii_masking_filter_strips_phone_from_log_records() -> None:
    flt = PIIMaskingFilter()
    rec = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Sending message to +91 9876543210 with %s",
        args=("Bearer my-secret-token-xyz",),
        exc_info=None,
    )
    assert flt.filter(rec) is True
    rendered = rec.getMessage()
    assert "9876543210" not in rendered
    assert "my-secret-token-xyz" not in rendered
    assert "98******10" in rendered
    assert "[REDACTED]" in rendered
