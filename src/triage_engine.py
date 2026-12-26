"""Triage, quoting and reply engine for inbound SME enquiries.

Works 100% offline and deterministically: regex + keyword rules extract the service,
urgency, postcode and property size; a transparent points score assigns hot / warm / cold;
an example price book produces a GBP quote band; and a template writes an instant customer
reply (quote estimate, or a clarifying question when details are missing) with a booking link.

Optional LLM upgrade path (off by default): set TRIAGE_LLM_PROVIDER=openai and OPENAI_API_KEY
in the environment. The LLM may only refine the extracted fields; quotes, scores, SLAs and
replies are always produced by the deterministic rules so pricing stays auditable. Any LLM
error falls back to the rule-based result. No keys are stored in this repository.

All prices are illustrative example prices for the demo, not market quotes.
"""
from __future__ import annotations

import json
import os
import re
import urllib.request
from dataclasses import asdict, dataclass, field

BOOKING_LINK = "https://example.com/book/{lead_id}"  # placeholder booking handoff link

BUSINESSES = {
    "plumbing_heating": "Eastside Plumbing & Heating (example business)",
    "end_of_tenancy_cleaning": "FreshStart Cleaning Co. (example business)",
    "dental_aesthetic_clinic": "Riverside Dental & Aesthetics (example business)",
    "unknown": "our team",
}

NICHE_LABELS = {
    "plumbing_heating": "Plumbing & heating",
    "end_of_tenancy_cleaning": "End-of-tenancy cleaning",
    "dental_aesthetic_clinic": "Dental & aesthetic clinic",
    "unknown": "Unclassified",
}

SERVICE_LABELS = {
    "burst_pipe": "Burst pipe",
    "gas_leak": "Gas leak / smell of gas",
    "boiler_repair": "Boiler repair",
    "boiler_service": "Boiler service",
    "leak_repair": "Leak repair",
    "blocked_drain": "Blocked drain / toilet",
    "radiator": "Radiator repair / replacement",
    "gas_safety_certificate": "Landlord gas safety certificate",
    "general_plumbing": "General plumbing",
    "end_of_tenancy_clean": "End of tenancy clean",
    "deep_clean": "Deep clean",
    "carpet_clean": "Carpet clean",
    "oven_clean": "Oven clean",
    "dental_emergency": "Emergency dental appointment",
    "dental_checkup": "Dental check-up",
    "hygienist": "Hygienist / scale & polish",
    "teeth_whitening": "Teeth whitening",
    "filling": "Filling",
    "composite_bonding": "Composite bonding",
    "invisalign_consultation": "Invisalign / aligner consultation",
    "unknown": "Not identified",
}

# Example price book (GBP). Cleaning prices that depend on bedrooms are keyed by bedroom count
# (0 = studio). "default" is used when the size is unknown and gives a deliberately wide band.
PRICE_BOOK: dict[str, dict] = {
    "burst_pipe": {"default": (150, 350)},
    "gas_leak": {"default": (90, 180)},
    "boiler_repair": {"default": (90, 260)},
    "boiler_service": {"default": (80, 110)},
    "leak_repair": {"default": (80, 180)},
    "blocked_drain": {"default": (80, 190)},
    "radiator": {"default": (70, 450)},
    "gas_safety_certificate": {"default": (70, 120)},
    "general_plumbing": {"default": (70, 200)},
    "end_of_tenancy_clean": {0: (130, 170), 1: (150, 200), 2: (200, 270), 3: (260, 340), 4: (330, 430),
                             "default": (150, 430)},
    "deep_clean": {0: (110, 150), 1: (120, 170), 2: (160, 220), 3: (210, 290), 4: (270, 360),
                   "default": (120, 360)},
    "carpet_clean": {"default": (60, 140)},
    "oven_clean": {"default": (50, 90)},
    "dental_emergency": {"default": (60, 150)},
    "dental_checkup": {"default": (40, 75)},
    "hygienist": {"default": (60, 110)},
    "teeth_whitening": {"default": (250, 450)},
    "filling": {"default": (90, 180)},
    "composite_bonding": {"default": (250, 400)},
    "invisalign_consultation": {"default": (0, 50)},
}
SERVICE_PHRASES = {
    "burst_pipe": "a burst pipe repair",
    "gas_leak": "a gas leak check",
    "boiler_repair": "a boiler repair",
    "boiler_service": "a boiler service",
    "leak_repair": "a leak repair",
    "blocked_drain": "clearing a blocked drain or toilet",
    "radiator": "radiator repair or replacement",
    "gas_safety_certificate": "a landlord gas safety certificate",
    "general_plumbing": "general plumbing work",
    "end_of_tenancy_clean": "an end of tenancy clean",
    "deep_clean": "a deep clean",
    "carpet_clean": "carpet cleaning",
    "oven_clean": "oven cleaning",
    "dental_emergency": "an emergency dental appointment",
    "dental_checkup": "a dental check-up",
    "hygienist": "a hygienist appointment",
    "teeth_whitening": "teeth whitening",
    "filling": "a filling",
    "composite_bonding": "composite bonding",
    "invisalign_consultation": "an Invisalign consultation",
}
EMERGENCY_CALLOUT_UPLIFT = 1.25  # example out-of-hours / emergency uplift for plumbing emergencies

# Service keyword rules, checked in order (most specific first).
SERVICE_RULES: list[tuple[str, str, str]] = [
    # (service_type, niche, regex)
    ("gas_leak", "plumbing_heating", r"smell(?:ing)? (?:of )?gas|gas leak|smell gas"),
    ("gas_safety_certificate", "plumbing_heating", r"gas safety|cp12|landlord gas|gas certificate"),
    ("burst_pipe", "plumbing_heating", r"burst pipe|pipe (?:has )?burst|burst .{0,15}pipe|flood(?:ing|ed)"),
    ("boiler_service", "plumbing_heating", r"boiler servic|annual (?:boiler )?servic|service (?:my|the) boiler"),
    ("boiler_repair", "plumbing_heating",
     r"boiler|no heating|no hot water|heating (?:is )?(?:broken|not working)|error code"),
    ("blocked_drain", "plumbing_heating", r"blocked|block(?:age)|drain|overflowing|sewage|unblock"),
    ("radiator", "plumbing_heating", r"radiator"),
    ("leak_repair", "plumbing_heating", r"leak|dripping|drip"),
    ("general_plumbing", "plumbing_heating", r"plumb|outside tap|toilet|tap\b|pipe"),
    ("oven_clean", "end_of_tenancy_cleaning", r"oven"),
    ("carpet_clean", "end_of_tenancy_cleaning", r"carpet"),
    ("end_of_tenancy_clean", "end_of_tenancy_cleaning",
     r"end of tenancy|tenancy clean|move[- ]?out clean|moving out|deposit back|checkout clean"),
    ("deep_clean", "end_of_tenancy_cleaning", r"deep clean|one[- ]off clean|spring clean"),
    ("dental_emergency", "dental_aesthetic_clinic",
     r"tooth ?ache|tooth pain|dental emergency|emergency (?:dental )?appointment|filling fell out|knocked (?:loose|out)|swelling|severe tooth|abscess"),
    ("invisalign_consultation", "dental_aesthetic_clinic", r"invisalign|aligner|brace"),
    ("composite_bonding", "dental_aesthetic_clinic", r"bonding|composite"),
    ("teeth_whitening", "dental_aesthetic_clinic", r"whiten"),
    ("hygienist", "dental_aesthetic_clinic", r"hygien|scale and polish|scale & polish"),
    ("filling", "dental_aesthetic_clinic", r"filling|hole in .{0,10}tooth"),
    ("dental_checkup", "dental_aesthetic_clinic", r"check[- ]?up|new patient|dentist"),
    ("end_of_tenancy_clean", "end_of_tenancy_cleaning", r"clean"),
]

EMERGENCY_PATTERNS = [
    r"\bemergency\b", r"\burgent(?:ly)?\b", r"\basap\b", r"\bstraight away\b", r"\bimmediately\b",
    r"\bright now\b", r"\bcome out now\b", r"\banyone come out now\b", r"\btoday\b", r"\btomorrow\b", r"\btmrw\b",
    r"burst", r"flood", r"smell(?:ing)? (?:of )?gas", r"gas leak", r"overflowing", r"pouring",
    r"no heating", r"no hot water", r"severe", r"a lot of pain", r"can'?t sleep", r"please help",
]
FLEXIBLE_PATTERNS = [
    r"no rush", r"no hurry", r"not urgent", r"flexible", r"whenever", r"any ?time", r"next month",
    r"new year", r"planning ahead", r"just (?:looking|enquiring|an enquiry)", r"for now", r"at some point",
    r"sometime", r"when you have space",
]
NEGATED_URGENCY = r"\b(?:not|isn'?t|no)\s+(?:an?\s+)?(?:urgent|emergency)\b"

BOOKING_INTENT = [
    r"\bbook", r"\bappointment\b", r"come (?:out|over|round)", r"\bavailab", r"\bslot\b", r"\bschedule",
    r"\bthis week\b", r"\bnext week\b", r"\bweekend\b", r"\bconsultation\b", r"seen today", r"\bvisit\b",
    r"\bmonday\b|\btuesday\b|\bwednesday\b|\bthursday\b|\bfriday\b|\bsaturday\b|\bsunday\b",
]
PRICE_ONLY = [r"how much", r"\bprice", r"\bcost", r"\bquote", r"charge"]

# UK postcode: outward code (area + district) and optional inward code. Handles missing spaces
# and lowercase ("e151xy", "e15 1xy").
FULL_PC = re.compile(r"\b([A-Z]{1,2}\d[A-Z\d]?)\s*(\d[A-Z]{2})\b", re.I)
OUTWARD_PC = re.compile(r"\b(E|EC|IG|RM|N|SE|NW)\d{1,2}[A-Z]?\b", re.I)
COVERAGE_QUESTION = re.compile(r"\b(?:do|does|can|could)\s+(?:you|u)\s+(?:cover|come to|serve|do)\b|\bcover\b", re.I)
BEDS = re.compile(r"\b(\d|one|two|three|four|five)[\s-]*(?:bed(?:room)?s?|bdrm|bdr)\b", re.I)
STUDIO = re.compile(r"\bstudio\b", re.I)
WORD_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}


@dataclass
class TriageResult:
    niche: str
    service_type: str
    urgency: str
    postcode: str | None
    postcode_precision: str
    bedrooms: int | None
    lead_score: str
    lead_points: int
    quote_min_gbp: float | None
    quote_max_gbp: float | None
    missing_fields: list[str] = field(default_factory=list)
    target_sla_minutes: int = 120
    draft_reply: str = ""
    engine: str = "rules"
    customer_name: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def extract_name(text: str) -> str | None:
    m = re.search(r"^Name:\s*([A-Za-z'-]+)", text, re.M)
    if m:
        return m.group(1).title()
    m = re.search(r"(?:kind regards|thanks|thank you|best wishes|many thanks|regards|cheers)[,!]?\s*\n+\s*([A-Z][a-z]+)\s*$",
                  text, re.I)
    if m:
        return m.group(1).title()
    m = re.search(r"(?:i'?m|i am|my name is|this is)\s+([A-Z][a-z]+)\b", text)
    if m and m.group(1).lower() not in {"a", "looking", "interested", "moving"}:
        return m.group(1)
    # WhatsApp sign-off at the end: "... E15 2GB. Aisha"
    m = re.search(r"[.?!)\d]\s+([A-Z][a-z]{2,})\s*$", text.strip())
    if m and m.group(1) not in {"Thanks", "Please", "Hi", "Hello"}:
        return m.group(1)
    return None


def extract_postcode(text: str) -> tuple[str | None, str]:
    """Return (postcode, precision) where precision is full | district | none.

    An outward code that only appears inside a coverage question ("do you cover E6?") is not
    treated as the customer's location.
    """
    for m in FULL_PC.finditer(text):
        out, inward = m.group(1).upper(), m.group(2).upper()
        # Guard against false hits such as "3 bed" - inward must start with a digit (ensured by regex)
        if not re.match(r"^[A-Z]{1,2}\d", out):
            continue
        return f"{out} {inward}", "full"
    for m in OUTWARD_PC.finditer(text):
        before = text[max(0, m.start() - 25):m.start()]
        if COVERAGE_QUESTION.search(before):
            continue
        return m.group(0).upper(), "district"
    return None, "none"


def extract_bedrooms(text: str) -> int | None:
    if STUDIO.search(text):
        return 0
    m = BEDS.search(text)
    if m:
        v = m.group(1).lower()
        return WORD_NUM.get(v, int(v) if v.isdigit() else None)
    return None


def classify_service(text: str) -> tuple[str, str]:
    low = text.lower()
    for service, niche, pattern in SERVICE_RULES:
        if re.search(pattern, low):
            # "dentist" fallback shouldn't override a more specific dental service; rules are ordered.
            return service, niche
    return "unknown", "unknown"


def classify_urgency(text: str) -> str:
    low = text.lower()
    negated = bool(re.search(NEGATED_URGENCY, low))
    flexible = any(re.search(p, low) for p in FLEXIBLE_PATTERNS)
    emergency = any(re.search(p, low) for p in EMERGENCY_PATTERNS)
    if negated:
        emergency = False
        flexible = True
    if emergency and not flexible:
        return "emergency"
    if emergency and flexible:
        # e.g. "not urgent" already handled; otherwise explicit emergency words win
        if re.search(r"emergency|urgent|asap|burst|flood", low):
            return "emergency"
        return "flexible"
    if flexible:
        return "flexible"
    return "standard"


def required_fields(niche: str, service: str) -> list[str]:
    if niche == "end_of_tenancy_cleaning" and service in {"end_of_tenancy_clean", "deep_clean"}:
        return ["postcode", "property_size"]
    if niche == "dental_aesthetic_clinic":
        return ["service_type"]  # patients attend the clinic; postcode is optional
    if niche == "unknown":
        return ["service_type", "postcode"]
    return ["postcode"]


def quote_band(service: str, niche: str, urgency: str, bedrooms: int | None) -> tuple[float | None, float | None]:
    book = PRICE_BOOK.get(service)
    if not book:
        return None, None
    if bedrooms is not None and bedrooms in book:
        lo, hi = book[bedrooms]
    elif bedrooms is not None and bedrooms > 4 and 4 in book:
        lo, hi = book[4][0] * 1.2, book[4][1] * 1.2
    else:
        lo, hi = book["default"]
    if urgency == "emergency" and niche == "plumbing_heating":
        lo, hi = lo * EMERGENCY_CALLOUT_UPLIFT, hi * EMERGENCY_CALLOUT_UPLIFT
    return float(round(lo / 5) * 5), float(round(hi / 5) * 5)


def score_lead(urgency: str, missing: list[str], text: str, service: str) -> tuple[str, int]:
    """Transparent points score -> hot / warm / cold."""
    low = text.lower()
    pts = {"emergency": 3, "standard": 1, "flexible": 0}[urgency]
    if "postcode" not in missing and service != "unknown":
        pts += 1
    if not missing:
        pts += 1
    if any(re.search(p, low) for p in BOOKING_INTENT):
        pts += 1
    if urgency == "flexible" and any(re.search(p, low) for p in PRICE_ONLY) and not any(
            re.search(p, low) for p in BOOKING_INTENT):
        pts -= 1  # price-shopping with no timing
    if service == "unknown":
        pts -= 1
    if urgency == "emergency" or pts >= 4:
        return "hot", pts
    if pts >= 2:
        return "warm", pts
    return "cold", pts


def target_sla(urgency: str, lead_score: str) -> int:
    if urgency == "emergency":
        return 15
    if lead_score == "hot":
        return 30
    if urgency == "flexible":
        return 240
    return 120


def _gbp(v: float | None) -> str:
    return "" if v is None else f"£{v:,.0f}"


FIELD_QUESTIONS = {
    "postcode": "the property postcode",
    "property_size": "how many bedrooms the property has",
    "service_type": "a bit more about the job you need doing",
}


def draft_reply(res: TriageResult, channel: str, lead_id: str) -> str:
    name = res.customer_name or "there"
    biz = BUSINESSES.get(res.niche, "our team")
    service = SERVICE_PHRASES.get(res.service_type, SERVICE_LABELS.get(res.service_type, "your enquiry").lower())
    link = BOOKING_LINK.format(lead_id=lead_id)
    sla = res.target_sla_minutes
    sla_txt = f"{sla} minutes" if sla < 60 else ("1 hour" if sla == 60 else f"{sla // 60} hours")
    has_quote = res.quote_min_gbp is not None
    band = f"{_gbp(res.quote_min_gbp)}–{_gbp(res.quote_max_gbp)}" if has_quote else ""
    if has_quote and res.quote_min_gbp == 0:
        band = f"free–{_gbp(res.quote_max_gbp)}"

    parts = [f"Hi {name}, thanks for getting in touch with {biz}."]
    if res.urgency == "emergency" and res.service_type == "gas_leak":
        parts.append("If you can smell gas, please also call the National Gas Emergency line on 0800 111 999 "
                     "and turn off the gas at the meter if it is safe to do so.")
    if res.urgency == "emergency":
        parts.append(f"We've marked this as urgent and a member of the team will contact you within {sla_txt}.")
    if res.missing_fields:
        asks = [FIELD_QUESTIONS[f] for f in res.missing_fields if f in FIELD_QUESTIONS]
        ask_txt = " and ".join(asks) if asks else "a few more details"
        if has_quote and "service_type" not in res.missing_fields:
            parts.append(f"For {service}, our typical price is {band}.")
        parts.append(f"So we can confirm an accurate quote, could you reply with {ask_txt}?")
        parts.append(f"You can also pick a time here: {link}")
    else:
        where = f" in {res.postcode}" if res.postcode and res.niche != "dental_aesthetic_clinic" else ""
        size = ""
        if res.bedrooms is not None:
            size = " for a studio" if res.bedrooms == 0 else f" for a {res.bedrooms}-bed property"
        if has_quote:
            parts.append(f"For {service}{size}{where}, our estimate is {band}. "
                         "This is a guide price and is confirmed once we've checked the details.")
        if res.urgency != "emergency":
            parts.append(f"We'll follow up within {sla_txt}.")
        verb = "Book your appointment" if res.niche == "dental_aesthetic_clinic" else "Choose a time that suits you"
        parts.append(f"{verb} here: {link}")
    if channel == "email":
        return "\n\n".join(parts) + f"\n\nKind regards,\n{biz}"
    return " ".join(parts)


def _llm_refine(message: str, res: TriageResult) -> TriageResult:
    """Optional LLM hook. Only active when TRIAGE_LLM_PROVIDER and the provider key are set."""
    provider = os.getenv("TRIAGE_LLM_PROVIDER", "").strip().lower()
    if provider != "openai":
        return res
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        return res
    try:
        prompt = (
            "Extract JSON with keys service_type, urgency (emergency|standard|flexible), postcode "
            "from this UK service-business enquiry. Allowed service_type values: "
            + ", ".join(SERVICE_LABELS) + ". Enquiry: " + message
        )
        body = json.dumps({
            "model": os.getenv("TRIAGE_LLM_MODEL", "gpt-4o-mini"),
            "messages": [{"role": "user", "content": prompt}],
            "response_format": {"type": "json_object"},
            "temperature": 0,
        }).encode()
        req = urllib.request.Request(
            "https://api.openai.com/v1/chat/completions", data=body,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            content = json.loads(resp.read())["choices"][0]["message"]["content"]
        parsed = json.loads(content)
        if parsed.get("service_type") in SERVICE_LABELS:
            res.service_type = parsed["service_type"]
        if parsed.get("urgency") in {"emergency", "standard", "flexible"}:
            res.urgency = parsed["urgency"]
        res.engine = "rules+llm"
    except Exception:  # any failure -> keep deterministic result
        res.engine = "rules (llm fallback)"
    return res


def triage(message: str, channel: str = "whatsapp", lead_id: str = "NEW", use_llm: bool = True) -> TriageResult:
    text = message or ""
    flat = _norm(text)
    name = extract_name(text)
    service, niche = classify_service(flat)
    urgency = classify_urgency(flat)
    if service == "dental_emergency":
        urgency = "emergency"
    postcode, precision = extract_postcode(flat)
    bedrooms = extract_bedrooms(flat)

    missing = []
    for f in required_fields(niche, service):
        if f == "postcode" and postcode is None:
            missing.append("postcode")
        elif f == "property_size" and bedrooms is None:
            missing.append("property_size")
        elif f == "service_type" and service == "unknown":
            missing.append("service_type")

    lead_score, pts = score_lead(urgency, missing, flat, service)
    qmin, qmax = quote_band(service, niche, urgency, bedrooms)
    res = TriageResult(
        niche=niche, service_type=service, urgency=urgency, postcode=postcode,
        postcode_precision=precision, bedrooms=bedrooms, lead_score=lead_score, lead_points=pts,
        quote_min_gbp=qmin, quote_max_gbp=qmax, missing_fields=missing,
        target_sla_minutes=target_sla(urgency, lead_score), customer_name=name,
    )
    if use_llm:
        res = _llm_refine(text, res)
    res.draft_reply = draft_reply(res, channel, lead_id)
    return res


if __name__ == "__main__":
    import sys
    msg = " ".join(sys.argv[1:]) or "hi burst pipe in kitchen!! e15 2gb pls come asap"
    print(json.dumps(triage(msg).to_dict(), indent=2, ensure_ascii=False))
