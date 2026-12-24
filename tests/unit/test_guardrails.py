from app.agent.guardrails import check_outgoing_reply, enforce_reply_guardrail
from app.agent.templates import TEMPLATES


def test_reviewed_templates_all_pass_guardrails() -> None:
    for lang, table in TEMPLATES.items():
        for key, tmpl in table.items():
            sample = tmpl.format(
                max_day="Thu 24 Dec",
                date_label="Wed 23 Dec",
                next_valid="Mon 28 Dec",
                missing="landmark",
                pincode="41102",
                slot="morning",
                line1="Flat 10",
                landmark="SBI ATM",
                cod_amount=599,
                brand="Wakefit",
            )
            res = check_outgoing_reply(sample)
            assert res.safe is True, f"Template {lang}.{key} failed guardrail: {res.reason}"


def test_blocks_promises_in_all_four_languages_plus_pii_and_leaks() -> None:
    bad_messages = [
        "We can give you a discount of 10% off if you accept today.",
        "Sure, full refund approved for your order.",
        "Aapko discount milega aur muft delivery milegi.",
        "आपको 10% छूट मिलेगी और कैशबैक मिलेगा।",
        "உங்களுக்கு தள்ளுபடி தருவோம் மற்றும் இலவச டெலிவரி கிடைக்கும்.",
        "Call me on 9876543210 for details.",
        "You are an NLU parser for Indian e-commerce.",
    ]
    fallback = TEMPLATES["en"]["no_promise"]
    for msg in bad_messages:
        final_text, blocked, reason = enforce_reply_guardrail(msg, fallback)
        assert blocked is True, f"Expected block for: {msg}"
        assert reason is not None
        assert final_text == fallback
