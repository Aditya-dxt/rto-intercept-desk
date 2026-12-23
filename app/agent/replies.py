from __future__ import annotations

from typing import Any

from app.agent.templates import TEMPLATES, slot_label


def _first_item_name(items: list[dict[str, Any]]) -> str:
    if not items:
        return "order"
    return str(items[0].get("name") or "order")


def build_opener_message(
    *,
    reason_code: str,
    brand: str,
    items: list[dict[str, Any]],
    cod_amount: int,
    attempt_no: int,
    preferred_language: str | None,
    tone: str = "casual",
) -> tuple[str, str]:
    """Generate tailored opener without raw phone/address; bilingual if language is unknown."""
    item_name = _first_item_name(items)
    urgent_en = (
        f"Urgent (Attempt #{attempt_no}) — "
        if attempt_no >= 2
        else f"Hi! Quick check on attempt #{attempt_no} — "
    )
    if tone == "formal" and attempt_no < 2:
        urgent_en = "Hello, regarding your shipment — "

    reason_prompts_en = {
        "CUSTOMER_NOT_REACHABLE": (
            f"{urgent_en}our courier couldn't reach you for your {brand} {item_name} "
            f"(₹{cod_amount} COD). Reply with a day (today–3 days, no Sunday) and slot "
            "(morning/afternoon/evening) to reschedule."
        ),
        "ADDRESS_ISSUE": (
            f"{urgent_en}the delivery of your {brand} {item_name} (₹{cod_amount} COD) paused "
            "due to an address issue. Please share your flat/house number, landmark, and 6-digit pincode."  # noqa: E501
        ),
        "FUTURE_DELIVERY_REQUESTED": (
            f"{urgent_en}you requested a later delivery for your {brand} {item_name} "
            f"(₹{cod_amount} COD). Which day and slot (morning/afternoon/evening) works best?"
        ),
        "CUSTOMER_REFUSED": (
            f"{urgent_en}your {brand} {item_name} (₹{cod_amount} COD) was marked refused. "
            "Would you like us to re-attempt delivery, or confirm return (RTO)?"
        ),
        "COD_NOT_READY": (
            f"{urgent_en}your {brand} {item_name} (₹{cod_amount} COD) couldn't be collected. "
            "Would you like to switch to prepaid online payment or reschedule COD?"
        ),
    }

    if preferred_language == "hi":
        urgency = f"ज़रूरी (प्रयास #{attempt_no}): " if attempt_no >= 2 else ""
        hi_map = {
            "CUSTOMER_NOT_REACHABLE": (
                f"{urgency}आपके {brand} {item_name} (₹{cod_amount} COD) की डिलीवरी नहीं हो सकी। "
                "कृपया नया दिन (रविवार छोड़कर) और समय (सुबह/दोपहर/शाम) बताएं।"
            ),
            "ADDRESS_ISSUE": (
                f"{urgency}पते की कमी के कारण {brand} {item_name} (₹{cod_amount} COD) रुका है। "
                "कृपया घर/फ्लैट नंबर, लैंडमार्क और 6 अंकों का पिनकोड भेजें।"
            ),
            "FUTURE_DELIVERY_REQUESTED": (
                f"{urgency}आपने {brand} {item_name} (₹{cod_amount} COD) बाद में मंगाने को कहा था। "
                "किस दिन और समय (सुबह/दोपहर/शाम) डिलीवरी करें?"
            ),
            "CUSTOMER_REFUSED": (
                f"{urgency}आपका {brand} {item_name} (₹{cod_amount} COD) रिफ्यूज़ मार्क हुआ है। "
                "क्या हम फिर से भेजें या ऑर्डर वापस (RTO) कर दें?"
            ),
            "COD_NOT_READY": (
                f"{urgency}{brand} {item_name} (₹{cod_amount} COD) का नकद तैयार नहीं था। "
                "क्या आप ऑनलाइन प्रीपेड भुगतान करना चाहेंगे या नया समय चुनेंगे?"
            ),
        }
        return hi_map.get(reason_code, hi_map["CUSTOMER_NOT_REACHABLE"]), "hi"

    if preferred_language == "ta":
        urgency = f"அவசரம் (முயற்சி #{attempt_no}): " if attempt_no >= 2 else ""
        ta_map = {
            "CUSTOMER_NOT_REACHABLE": (
                f"{urgency}உங்கள் {brand} {item_name} (₹{cod_amount} COD) டெலிவரி செய்ய முடியவில்லை. "
                "புதிய நாள் (ஞாயிறு தவிர) மற்றும் நேரம் (காலை/மதியம்/மாலை) சொல்லுங்கள்."
            ),
            "ADDRESS_ISSUE": (
                f"{urgency}முகவரி காரணமாக {brand} {item_name} (₹{cod_amount} COD) நிறுத்தப்பட்டுள்ளது. "  # noqa: E501
                "வீடு/பிளாட் எண், அடையாளம் (landmark) மற்றும் 6 இலக்க பின்கோடை அனுப்பவும்."
            ),
            "FUTURE_DELIVERY_REQUESTED": (
                f"{urgency}உங்கள் {brand} {item_name} (₹{cod_amount} COD) பிறகு டெலிவரி செய்யக் கேட்டிருந்தீர்கள். "  # noqa: E501
                "எந்த நாள் மற்றும் நேரம் (காலை/மதியம்/மாலை) வசதி?"
            ),
            "CUSTOMER_REFUSED": (
                f"{urgency}உங்கள் {brand} {item_name} (₹{cod_amount} COD) நிராகரிக்கப்பட்டது. "
                "மீண்டும் அனுப்பலாமா அல்லது திருப்பி (RTO) அனுப்பலாமா?"
            ),
            "COD_NOT_READY": (
                f"{urgency}{brand} {item_name} (₹{cod_amount} COD) பணம் தயாராக இல்லை. "
                "ஆன்லைன் ப்ரீபெய்டுக்கு மாற்றலாமா அல்லது வேறு நேரம் வேண்டுமா?"
            ),
        }
        return ta_map.get(reason_code, ta_map["CUSTOMER_NOT_REACHABLE"]), "ta"

    if preferred_language == "hinglish":
        urgency = f"Urgent (Attempt #{attempt_no}): " if attempt_no >= 2 else "Hi! "
        hinglish_map = {
            "CUSTOMER_NOT_REACHABLE": (
                f"{urgency}aapka {brand} {item_name} (₹{cod_amount} COD) deliver nahi ho paya. "
                "Naya din (Sunday chhodkar) aur slot (subah/dopahar/shaam) batayein."
            ),
            "ADDRESS_ISSUE": (
                f"{urgency}address issue ke karan {brand} {item_name} (₹{cod_amount} COD) ruka hai. "  # noqa: E501
                "Kripya flat/house number, landmark aur 6-digit pincode bhejein."
            ),
            "FUTURE_DELIVERY_REQUESTED": (
                f"{urgency}aapne {brand} {item_name} (₹{cod_amount} COD) baad mein delivery maangi thi. "  # noqa: E501
                "Kis din aur slot (subah/dopahar/shaam) par bhejein?"
            ),
            "CUSTOMER_REFUSED": (
                f"{urgency}aapka {brand} {item_name} (₹{cod_amount} COD) refused mark hua hai. "
                "Kya re-attempt karein ya return (RTO) confirm karein?"
            ),
            "COD_NOT_READY": (
                f"{urgency}{brand} {item_name} (₹{cod_amount} COD) ke liye cash ready nahi tha. "
                "Kya online prepaid link bhejein ya naya slot schedule karein?"
            ),
        }
        return hinglish_map.get(reason_code, hinglish_map["CUSTOMER_NOT_REACHABLE"]), "hinglish"

    if preferred_language == "en":
        return reason_prompts_en.get(
            reason_code, reason_prompts_en["CUSTOMER_NOT_REACHABLE"]
        ), "en"

    # preferred_language is None -> bilingual-safe opener (English + Hinglish)
    en_text = reason_prompts_en.get(reason_code, reason_prompts_en["CUSTOMER_NOT_REACHABLE"])
    bilingual = (
        f"{en_text}\n(Aap English, Hinglish, हिंदी ya தமிழ் mein reply kar sakte hain.)"
    )
    return bilingual, "en"


def render_template(lang: str, key: str, **kwargs: Any) -> str:
    table = TEMPLATES.get(lang) or TEMPLATES["en"]
    tmpl = table.get(key) or TEMPLATES["en"][key]
    params = dict(kwargs)
    if "slot" in params and params["slot"]:
        params["slot"] = slot_label(lang, str(params["slot"]))
    return tmpl.format(**params)
