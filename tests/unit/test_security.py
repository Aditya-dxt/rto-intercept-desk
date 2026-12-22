from app.security import FieldCipher, mask, mask_phone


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
