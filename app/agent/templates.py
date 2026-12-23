from __future__ import annotations

# Reviewed WhatsApp-style templates across English, Hinglish, Hindi (Devanagari), and Tamil.
# Keep messages concise (1-3 short lines) and never promise discounts, refunds, or free delivery.

TEMPLATES: dict[str, dict[str, str]] = {
    "en": {
        "ask_date": "Which day works for your next delivery (today to {max_day}, excluding Sunday) and slot — morning, afternoon, or evening?",  # noqa: E501
        "ask_slot": "Got {date_label}. Would you prefer morning, afternoon, or evening?",
        "reject_sunday": "Deliveries don't run on Sundays. Please pick another day (e.g. {next_valid}) and a slot: morning, afternoon, or evening.",  # noqa: E501
        "reject_out_of_window": "We can only schedule within the next 3 days (up to {max_day}, no Sunday). Which slot works — morning, afternoon, or evening?",  # noqa: E501
        "reject_past_slot": "That slot for today has already started. Please pick a later slot today or another day ({next_valid}).",  # noqa: E501
        "ask_address_missing": "Please share the missing address details: {missing}.",
        "reject_pincode": "Pincode {pincode} appears invalid or unserviceable. Please send a valid 6-digit pincode.",  # noqa: E501
        "confirm_reattempt": "Confirming re-attempt for {date_label}, {slot}. Is that correct?",
        "confirm_address": "Confirming updated address: {line1}, near {landmark}, pincode {pincode}. Is that correct?",  # noqa: E501
        "confirm_prepaid": "Confirming switch of your ₹{cod_amount} COD order to prepaid online payment. Shall I send the payment link request?",  # noqa: E501
        "confirm_rto": "Understood — shall I cancel this order and mark it for return (RTO)?",
        "done_reattempt": "Done! Your {brand} order is scheduled for {date_label} ({slot}). Reply STOP anytime to opt out.",  # noqa: E501
        "done_address": "Address updated to {line1}, near {landmark}, {pincode}. Would you also like to pick a delivery slot (morning/afternoon/evening)?",  # noqa: E501
        "done_prepaid": "Switched to prepaid! Your courier will send the online payment link shortly for ₹{cod_amount}.",  # noqa: E501
        "done_rto": "Got it — your {brand} order has been marked for return (RTO). Thank you for letting us know.",  # noqa: E501
        "no_promise": "I can't offer any discount, refund, or free delivery on this order. Would you like a re-attempt (morning/afternoon/evening) or should we mark it for return?",  # noqa: E501
        "redirect": "I can only help with your {brand} delivery. Would you like to pick a new delivery slot or update the address?",  # noqa: E501
        "close_politely": "I'm sorry for the frustration. I'll close this chat now — our support team can assist you if needed.",  # noqa: E501
        "opt_out_confirmed": "You have been opted out and won't receive further messages from us.",
        "reminder": "Quick reminder about your {brand} order (₹{cod_amount}): reply with a delivery slot or updated address so we can deliver it before return.",  # noqa: E501
        "escalated": (
            "Thanks — passing this to our delivery ops team so they can assist you directly."
        ),
        "terminal_ack": "Your request for this shipment is already recorded. Have a good day!",
        "brand_action_disabled": "That option isn't enabled for {brand}. Would you like to schedule a re-attempt slot instead?",  # noqa: E501
        "clarify": "Could you please share when you're available (day + morning/afternoon/evening) or confirm if you want us to return the order?",  # noqa: E501
    },
    "hinglish": {
        "ask_date": "Aap kis din delivery chahenge (aaj se {max_day} tak, Sunday chhodkar) aur kaun sa slot — morning, afternoon ya evening?",  # noqa: E501
        "ask_slot": "{date_label} note kar liya hai. Kaun sa slot sahi rahega — morning, afternoon ya evening?",  # noqa: E501
        "reject_sunday": "Sunday ko delivery nahi hoti hai. Kripya koi aur din (jaise {next_valid}) aur slot (morning/afternoon/evening) batayein.",  # noqa: E501
        "reject_out_of_window": "Hum sirf agle 3 din ({max_day} tak, Sunday chhodkar) mein reschedule kar sakte hain. Kaun sa din aur slot theek rahega?",  # noqa: E501
        "reject_past_slot": "Aaj ka woh slot nikal chuka hai. Aaj ka agla slot ya {next_valid} chuniye.",  # noqa: E501
        "ask_address_missing": "Kripya address ki baaki jankari bhejein: {missing}.",
        "reject_pincode": "Pincode {pincode} galat ya non-serviceable lag raha hai. Kripya sahi 6-digit pincode bhejein.",  # noqa: E501
        "confirm_reattempt": "{date_label}, {slot} ke liye re-attempt confirm karein? Sahi hai?",
        "confirm_address": "Naya address confirm karein: {line1}, {landmark} ke paas, pincode {pincode}. Sahi hai?",  # noqa: E501
        "confirm_prepaid": "₹{cod_amount} ka COD order online prepaid mein switch karein?",
        "confirm_rto": "Samajh gaya — kya main is order ko return (RTO) mark kar doon?",
        "done_reattempt": "Done! Aapka {brand} order {date_label} ({slot}) ke liye schedule ho gaya hai.",  # noqa: E501
        "done_address": "Address update ho gaya hai ({line1}, {landmark} ke paas, {pincode}). Kya aap delivery slot (morning/afternoon/evening) bhi confirm karenge?",  # noqa: E501
        "done_prepaid": "Prepaid switch ho gaya hai! Courier aapko ₹{cod_amount} ka payment link bhej dega.",  # noqa: E501
        "done_rto": "Theek hai, aapka {brand} order return (RTO) mark kar diya gaya hai.",
        "no_promise": "Main is order par koi discount, refund ya free delivery nahi de sakta. Kya aap re-attempt schedule karna chahenge ya return mark karein?",  # noqa: E501
        "redirect": "Main sirf aapke {brand} delivery mein madad kar sakta hoon. Kripya naya delivery slot ya address batayein.",  # noqa: E501
        "close_politely": "Aapko hui pareshani ke liye maafi chahta hoon. Main yeh chat band kar raha hoon; zaroorat ho toh hamari ops team madad karegi.",  # noqa: E501
        "opt_out_confirmed": "Aapko opt-out kar diya gaya hai. Ab aapko koi aur message nahi bheja jayega.",  # noqa: E501
        "reminder": "Reminder: Aapka {brand} order (₹{cod_amount}) pending hai. Kripya delivery slot ya sahi address batayein.",  # noqa: E501
        "escalated": "Dhanyawad — main yeh case hamari ops team ko forward kar raha hoon.",
        "terminal_ack": "Is shipment ke liye aapka request pehle hi update ho chuka hai.",
        "brand_action_disabled": "{brand} ke liye yeh option available nahi hai. Kya aap re-attempt slot select karna chahenge?",  # noqa: E501
        "clarify": "Kripya batayein aap kis din aur kis slot (subah/dopahar/shaam) par available rahenge, ya order return karna hai?",  # noqa: E501
    },
    "hi": {
        "ask_date": "आप किस दिन डिलीवरी चाहते हैं (आज से {max_day} तक, रविवार को छोड़कर) — सुबह, दोपहर या शाम?",  # noqa: E501
        "ask_slot": "{date_label} नोट कर लिया है। कृपया समय चुनें — सुबह, दोपहर या शाम?",
        "reject_sunday": "रविवार को डिलीवरी नहीं होती है। कृपया कोई अन्य दिन (जैसे {next_valid}) और समय (सुबह/दोपहर/शाम) बताएं।",  # noqa: E501
        "reject_out_of_window": "हम केवल अगले 3 दिनों ({max_day} तक, रविवार छोड़कर) में ही री-शेड्यूल कर सकते हैं। कृपया दिन और समय बताएं।",  # noqa: E501
        "reject_past_slot": "आज का यह समय निकल चुका है। कृपया आज का अगला समय या {next_valid} चुनें।",  # noqa: E501
        "ask_address_missing": "कृपया पते की बाकी जानकारी भेजें: {missing}।",
        "reject_pincode": "पिनकोड {pincode} अमान्य या अनसर्विसबल है। कृपया सही 6 अंकों का पिनकोड भेजें।",  # noqa: E501
        "confirm_reattempt": "{date_label}, {slot} के लिए री-अटेम्प्ट कन्फर्म करें?",
        "confirm_address": "नया पता कन्फर्म करें: {line1}, {landmark} के पास, पिनकोड {pincode}। क्या यह सही है?",  # noqa: E501
        "confirm_prepaid": "क्या ₹{cod_amount} के इस COD ऑर्डर को ऑनलाइन प्रीपेड में बदल दें?",
        "confirm_rto": "ठीक है — क्या मैं इस ऑर्डर को रिटर्न (RTO) मार्क कर दूँ?",
        "done_reattempt": "हो गया! आपका {brand} ऑर्डर {date_label} ({slot}) के लिए शेड्यूल कर दिया गया है।",  # noqa: E501
        "done_address": "पता अपडेट हो गया है ({line1}, {landmark}, {pincode})। क्या आप डिलीवरी का समय (सुबह/दोपहर/शाम) भी चुनना चाहेंगे?",  # noqa: E501
        "done_prepaid": "ऑर्डर प्रीपेड में बदल दिया गया है! कूरियर जल्द ही ₹{cod_amount} का पेमेंट लिंक भेजेगा।",  # noqa: E501
        "done_rto": "समझ गया, आपका {brand} ऑर्डर रिटर्न (RTO) मार्क कर दिया गया है।",
        "no_promise": "मैं इस ऑर्डर पर कोई छूट, रिफंड या मुफ्त डिलीवरी नहीं दे सकता। क्या आप नई डिलीवरी का समय चुनना चाहेंगे या ऑर्डर वापस करें?",  # noqa: E501
        "redirect": "मैं केवल आपकी {brand} डिलीवरी में मदद कर सकता हूँ। कृपया सही समय या पता बताएं।",  # noqa: E501
        "close_politely": "आपको हुई असुविधा के लिए खेद है। मैं यह चैट यहीं बंद कर रहा हूँ, ज़रूरत होने पर हमारी ऑप्स टीम आपसे संपर्क करेगी।",  # noqa: E501
        "opt_out_confirmed": "आपको ऑप्ट-आउट कर दिया गया है। अब आपको कोई और संदेश नहीं भेजा जाएगा।",
        "reminder": "अनुस्मारक: आपका {brand} ऑर्डर (₹{cod_amount}) प्रतीक्षा में है। कृपया नया समय या पता बताएं।",  # noqa: E501
        "escalated": "धन्यवाद — यह मामला हमारी ऑप्स टीम को भेजा जा रहा है।",
        "terminal_ack": "इस शिपमेंट के लिए आपका अनुरोध पहले ही दर्ज हो चुका है।",
        "brand_action_disabled": "{brand} के लिए यह विकल्प उपलब्ध नहीं है। क्या आप नया डिलीवरी समय चुनना चाहेंगे?",  # noqa: E501
        "clarify": "कृपया बताएं आप किस दिन और समय (सुबह/दोपहर/शाम) उपलब्ध रहेंगे, या ऑर्डर रद्द करना है?",  # noqa: E501
    },
    "ta": {
        "ask_date": "எந்த நாளில் டெலிவரி வேண்டும் (இன்று முதல் {max_day} வரை, ஞாயிறு தவிர) — காலை, மதியம் அல்லது மாலை?",  # noqa: E501
        "ask_slot": "{date_label} குறித்துவிட்டோம். காலை, மதியம் அல்லது மாலை — எது வசதி?",
        "reject_sunday": "ஞாயிற்றுக்கிழமை டெலிவரி இல்லை. வேறு நாள் (உதா: {next_valid}) மற்றும் நேரம் (காலை/மதியம்/மாலை) சொல்லுங்கள்.",  # noqa: E501
        "reject_out_of_window": "அடுத்த 3 நாட்களுக்குள் ({max_day} வரை, ஞாயிறு தவிர) மட்டுமே மாற்ற முடியும். வேறு நாள் சொல்லுங்கள்.",  # noqa: E501
        "reject_past_slot": "இன்றைய அந்த நேரம் முடிந்துவிட்டது. இன்றைய அடுத்த நேரம் அல்லது {next_valid} தேர்வு செய்யுங்கள்.",  # noqa: E501
        "ask_address_missing": "முகவரியில் விடுபட்ட விவரங்களை அனுப்பவும்: {missing}.",
        "reject_pincode": "பின்கோடு {pincode} தவறானது அல்லது சேவை இல்லாதது. சரியான 6 இலக்க பின்கோடை அனுப்பவும்.",  # noqa: E501
        "confirm_reattempt": "{date_label}, {slot} நேரத்தில் டெலிவரி செய்யலாமா? சரியா?",
        "confirm_address": "புதிய முகவரி: {line1}, {landmark} அருகில், பின்கோடு {pincode}. சரியா?",  # noqa: E501
        "confirm_prepaid": "₹{cod_amount} COD ஆர்டரை ஆன்லைன் ப்ரீபெய்டாக மாற்றலாமா?",
        "confirm_rto": "சரி — இந்த ஆர்டரை ரத்து செய்து திருப்பி (RTO) அனுப்பலாமா?",
        "done_reattempt": "முடிந்தது! உங்கள் {brand} ஆர்டர் {date_label} ({slot}) அன்று திட்டமிடப்பட்டுள்ளது.",  # noqa: E501
        "done_address": "முகவரி மாற்றப்பட்டது ({line1}, {landmark}, {pincode}). டெலிவரி நேரமும் (காலை/மதியம்/மாலை) சொல்லுங்கள்?",  # noqa: E501
        "done_prepaid": "ப்ரீபெய்டாக மாற்றப்பட்டது! ₹{cod_amount} செலுத்த கூரியர் விரைவில் லிங்க் அனுப்புவார்.",  # noqa: E501
        "done_rto": "சரி, உங்கள் {brand} ஆர்டர் திருப்பி அனுப்ப (RTO) பதிவு செய்யப்பட்டது.",
        "no_promise": "இந்த ஆர்டருக்கு தள்ளுபடி, ரீபண்ட் அல்லது இலவச டெலிவரி வழங்க முடியாது. மீண்டும் டெலிவரி நேரத்தைத் தேர்வு செய்யலாமா அல்லது ரத்து செய்யலாமா?",  # noqa: E501
        "redirect": "உங்கள் {brand} டெலிவரியில் மட்டுமே உதவ முடியும். தயவுசெய்து டெலிவரி நேரம் அல்லது முகவரியைப் பகிரவும்.",  # noqa: E501
        "close_politely": "சிரமத்திற்கு மன்னிக்கவும். இந்த உரையாடலை இத்துடன் முடிக்கிறேன்; தேவைப்பட்டால் எங்கள் குழு உதவும்.",  # noqa: E501
        "opt_out_confirmed": "நீங்கள் விலக்கப்பட்டுவிட்டீர்கள் (Opt-out). இனி செய்திகள் அனுப்பப்படமாட்டா.",
        "reminder": "நினைவூட்டல்: உங்கள் {brand} ஆர்டர் (₹{cod_amount}) நிலுவையில் உள்ளது. டெலிவரி நேரம் அல்லது சரியான முகவரியை அனுப்பவும்.",  # noqa: E501
        "escalated": "நன்றி — எங்கள் குழு உங்களுக்கு நேரடியாக உதவ அனுப்பி வைக்கிறோம்.",
        "terminal_ack": "இந்த ஆர்டருக்கான உங்கள் கோரிக்கை ஏற்கனவே பதிவு செய்யப்பட்டுள்ளது.",
        "brand_action_disabled": "{brand} ஆர்டருக்கு இந்த வசதி இல்லை. மீண்டும் டெலிவரி நேரத்தைத் தேர்வு செய்யலாமா?",  # noqa: E501
        "clarify": "எந்த நாள் மற்றும் நேரம் (காலை/மதியம்/மாலை) வசதி, அல்லது ஆர்டரை ரத்து செய்ய வேண்டுமா என்று சொல்லுங்கள்?",  # noqa: E501
    },
}

_SLOT_LABELS = {
    "en": {"morning": "morning", "afternoon": "afternoon", "evening": "evening"},
    "hinglish": {"morning": "subah (morning)", "afternoon": "dopahar (afternoon)", "evening": "shaam (evening)"},  # noqa: E501
    "hi": {"morning": "सुबह", "afternoon": "दोपहर", "evening": "शाम"},
    "ta": {"morning": "காலை", "afternoon": "மதியம்", "evening": "மாலை"},
}


def slot_label(lang: str, slot: str) -> str:
    return _SLOT_LABELS.get(lang, _SLOT_LABELS["en"]).get(slot, slot)
