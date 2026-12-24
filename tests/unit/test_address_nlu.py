from app.agent.address_nlu import (
    extract_address_fields,
    extract_pincode_candidate,
    normalize_digits,
)


def test_normalizes_devanagari_and_tamil_digits_in_pincode() -> None:
    assert normalize_digits("पिनकोड ५६००३८") == "पिनकोड 560038"
    assert extract_pincode_candidate("पिनकोड ५६००३८") == "560038"
    assert extract_pincode_candidate("பின்கோடு ௬௪௧௦௧௨") == "641012"


def test_captures_five_digit_pincode_as_invalid_shape() -> None:
    ext = extract_address_fields(
        "Address galat hai. Flat 302, Shanti Apartments, SBI ATM ke paas, pincode 41102"
    )
    assert ext.pincode == "41102"
    assert ext.pincode_shape_valid is False
    assert ext.landmark == "SBI ATM"
    assert ext.line1 is not None and "Flat 302" in ext.line1


def test_extracts_all_address_fields_across_scripts() -> None:
    en = extract_address_fields(
        "The address is wrong. It is Flat 302, Shanti Apartments, Sector 21, near SBI ATM, pincode 560038"  # noqa: E501
    )
    assert en.pincode == "560038"
    assert en.pincode_shape_valid is True
    assert en.landmark == "SBI ATM"
    assert en.line1 == "Flat 302, Shanti Apartments, Sector 21"

    ta = extract_address_fields(
        "முகவரி தவறு. Plot 9, Lane 4, Shivaji Colony, Government school அருகில், பின்கோடு 641012"
    )
    assert ta.pincode == "641012"
    assert ta.pincode_shape_valid is True
    assert ta.landmark is not None and "Government school" in ta.landmark
    assert ta.line1 is not None and "Plot 9" in ta.line1

    house_missing = extract_address_fields(
        "House no is missing. Full address: B-17, Green Park Extension, landmark SBI ATM, 400021"
    )
    assert house_missing.line1 == "B-17, Green Park Extension"
    assert house_missing.landmark == "SBI ATM"
    assert house_missing.pincode == "400021"
