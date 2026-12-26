"""Generate 60 SYNTHETIC inbound customer enquiries for the triage demo.

All enquiries are made up (fictional customers, fictional businesses, fixed random seed).
They imitate the messy free text a small East London service business receives over
WhatsApp, web forms and email, across three niches:

  * plumbing_heating          - plumbing & heating engineer
  * end_of_tenancy_cleaning   - end-of-tenancy / deep cleaning company
  * dental_aesthetic_clinic   - local dental & aesthetic clinic

Each enquiry carries hidden "true_*" labels (what the customer meant). The triage engine
never reads them; they are only used afterwards to measure extraction accuracy.

Usage:  python src/generate_enquiries.py
Output: data/enquiries_synthetic.csv
"""
from __future__ import annotations

import random
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

SEED = 42
N_ENQUIRIES = 60
ROOT = Path(__file__).resolve().parents[1]
OUT_PATH = ROOT / "data" / "enquiries_synthetic.csv"

FIRST_NAMES = [
    "Aisha", "Tom", "Priya", "Daniel", "Chloe", "Mohammed", "Sarah", "Kwame", "Lucy", "Omar",
    "Hannah", "Raj", "Emily", "Jamal", "Sophie", "Ibrahim", "Grace", "Liam", "Fatima", "Ben",
    "Nadia", "Callum", "Zara", "Marcus", "Leah", "Yusuf", "Amara", "Josh", "Mei", "Kofi",
]

# Real East London outward codes with plausible inward parts (addresses are not real).
POSTCODES = [
    "E6 1AA", "E6 3BB", "E15 1XY", "E15 4QZ", "E14 5AB", "E14 9GH", "IG1 1BA", "IG1 4LT",
    "RM6 5NP", "RM6 6RT", "E7 8PQ", "E13 9JD", "E12 6AB", "E16 2QT", "IG11 7QX", "RM8 1HT",
]
OUTWARD_ONLY = ["E6", "E15", "E14", "IG1", "RM6", "E13", "E7"]

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]

# --------------------------------------------------------------------------------------
# Scenario catalogue. Each scenario lists message templates with placeholders:
#   {name} {pc} {out} {beds} {day} {greet} {sign}
# "pc" controls the postcode form: full | outward | none | ask (customer asks about area)
# --------------------------------------------------------------------------------------
SCENARIOS: dict[str, list[dict]] = {
    "plumbing_heating": [
        dict(service="burst_pipe", urgency="emergency", pc="full",
             templates=[
                 "{greet}EMERGENCY!! pipe burst under the kitchen sink and water is going everywhere, pls send someone asap. {pc}. {name}",
                 "Hi, we've got a burst pipe in the bathroom and can't turn the water off properly. Need an emergency plumber today please. Postcode {pc}",
                 "burst pipe flooding the hallway!! can anyone come out now?? {out} area",
             ]),
        dict(service="burst_pipe", urgency="emergency", pc="none",
             templates=[
                 "Water pouring through my ceiling from the flat above, think a pipe has burst!! please help asap",
                 "urgent - pipe burst in the loft and water is coming thru the light fitting. how quickly can u get here?",
             ]),
        dict(service="gas_leak", urgency="emergency", pc="full",
             templates=[
                 "{greet}I can smell gas near the boiler in the kitchen, is this something you can check urgently? {pc}",
                 "Hi there, strong smell of gas by the meter cupboard since this morning. Please can someone come today. {pc} {name}",
             ]),
        dict(service="boiler_repair", urgency="emergency", pc="full",
             templates=[
                 "{greet}boiler has stopped working and we've got no heating or hot water, 2 young kids in the house. can someone come today? {pc}",
                 "Hi, our boiler is showing an error code and there's no hot water. Need it fixed asap please. {pc}. Thanks {name}",
             ]),
        dict(service="boiler_repair", urgency="emergency", pc="none",
             templates=[
                 "no heating and no hot water since last night, boiler keeps locking out. need someone urgent",
                 "Boiler broken, house freezing and baby at home. Can you come out today??",
             ]),
        dict(service="boiler_repair", urgency="standard", pc="full",
             templates=[
                 "Hi, my boiler is making a banging noise when the heating comes on. Could someone have a look next week? {pc}",
                 "Hello, boiler pressure keeps dropping every few days. I'd like to book a repair, I'm in {pc}.",
             ]),
        dict(service="boiler_service", urgency="flexible", pc="full",
             templates=[
                 "Hi, looking to get my annual boiler service done at some point, no rush. How much do you charge? {pc}",
                 "Hello, could I get a quote for a boiler service? Whenever suits, I'm flexible. {pc} {name}",
             ]),
        dict(service="boiler_service", urgency="flexible", pc="none",
             templates=[
                 "hi how much for a boiler service? no rush just want an idea of price",
             ]),
        dict(service="leak_repair", urgency="standard", pc="full",
             templates=[
                 "{greet}there's a leak under the bathroom basin, dripping into the cupboard. Can someone come this week? {pc}",
                 "Hi, dripping tap in the kitchen and a small leak from the pipe underneath. Would like it sorted. {pc}",
             ]),
        dict(service="leak_repair", urgency="standard", pc="none",
             templates=[
                 "Hello, I have a leak from the pipe behind the toilet, it's slowly getting worse. Can you give me a quote?",
             ]),
        dict(service="blocked_drain", urgency="standard", pc="full",
             templates=[
                 "Hi, kitchen sink is blocked and draining really slowly. Can you unblock it? {pc} thanks",
                 "blocked drain outside, water sitting in the yard. how much to clear it? {pc}",
             ]),
        dict(service="blocked_drain", urgency="emergency", pc="outward",
             templates=[
                 "Toilet blocked and overflowing!! sewage coming up, need someone urgently. We're in {out}",
             ]),
        dict(service="radiator", urgency="standard", pc="full",
             templates=[
                 "Hi, two radiators upstairs aren't heating up properly. Could an engineer come and bleed or fix them? {pc}",
             ]),
        dict(service="radiator", urgency="flexible", pc="outward",
             templates=[
                 "Hello, I'd like a quote to replace 3 old radiators, no hurry, maybe in the new year. {out} area",
             ]),
        dict(service="gas_safety_certificate", urgency="standard", pc="full",
             templates=[
                 "Hi, I'm a landlord and need a gas safety certificate (CP12) for a flat before the new tenant moves in on {day}. {pc}",
                 "Need a landlord gas safety check done this week please, I'm in {pc}. How much?",
             ]),
        dict(service="general_plumbing", urgency="flexible", pc="ask",
             templates=[
                 "Hi do you cover {out}? Looking for a plumber for a few small jobs around the flat, whenever you're free",
             ]),
        dict(service="general_plumbing", urgency="standard", pc="none",
             templates=[
                 "Hello, I need a plumber to fit a new outside tap and fix a loose toilet. Can you give me a price?",
             ]),
    ],
    "end_of_tenancy_cleaning": [
        dict(service="end_of_tenancy_clean", urgency="standard", pc="full", beds=True,
             templates=[
                 "{greet}I need an end of tenancy clean for my {beds} bed flat, I'm moving out on {day}. {pc}. How much?",
                 "Hi, looking to book an end of tenancy cleaning for a {beds}-bedroom flat. Move out date is {day}. Postcode {pc}. Thanks {name}",
                 "end of tenancy clean needed, {beds} bed, keys handed back {day}. {pc}. pls quote",
             ]),
        dict(service="end_of_tenancy_clean", urgency="standard", pc="none", beds=True,
             templates=[
                 "Hello, could I get a price for an end of tenancy clean on a {beds} bed house? Need it done before {day}.",
                 "Hiya need end of tenancy cleaning for {beds} bedroom flat, landlord inspection {day}. what's the cost?",
             ]),
        dict(service="end_of_tenancy_clean", urgency="standard", pc="full", beds=False,
             templates=[
                 "Hi, I need an end of tenancy clean before I move out on {day}. Property is in {pc}. Can you quote?",
                 "Moving out {day} and need a move out clean to get my deposit back. {pc}. Thanks",
             ]),
        dict(service="end_of_tenancy_clean", urgency="standard", pc="none", beds=False,
             templates=[
                 "Hi, how much is an end of tenancy clean? Moving out soon and need it done properly for the landlord.",
                 "Hello, looking for a tenancy clean quote please. Thanks",
             ]),
        dict(service="end_of_tenancy_clean", urgency="emergency", pc="full", beds=True,
             templates=[
                 "URGENT end of tenancy clean needed tomorrow!! {beds} bed flat, checkout is tomorrow morning. {pc}. can you do it??",
                 "Hi, emergency - my cleaners cancelled and I hand back keys tomorrow. Need an end of tenancy clean for {beds} bed asap. {pc}",
             ]),
        dict(service="end_of_tenancy_clean", urgency="flexible", pc="full", beds=True,
             templates=[
                 "Hi, just planning ahead - will need an end of tenancy clean for my {beds} bed flat sometime next month, no rush. {pc}",
             ]),
        dict(service="deep_clean", urgency="standard", pc="full", beds=True,
             templates=[
                 "Hello, I'd like to book a deep clean for my {beds} bedroom house this weekend. {pc}",
                 "Hi, looking for a one off deep clean, {beds} bed, before family visit on {day}. {pc} thanks",
             ]),
        dict(service="deep_clean", urgency="flexible", pc="none", beds=True,
             templates=[
                 "hi how much for a deep clean of a {beds} bed flat? flexible on dates",
             ]),
        dict(service="deep_clean", urgency="standard", pc="none", beds=False,
             templates=[
                 "Hello, I'm interested in a deep clean for my flat. Could you let me know prices and availability?",
             ]),
        dict(service="carpet_clean", urgency="standard", pc="full",
             templates=[
                 "Hi, need carpets cleaned in 2 rooms and the stairs, part of moving out. {pc}. Price?",
                 "Hello, carpet cleaning for the living room please, there are some stains. {pc}",
             ]),
        dict(service="oven_clean", urgency="flexible", pc="outward",
             templates=[
                 "Hi, do you do oven cleaning? Would like it done at some point, no rush. I'm in {out}",
             ]),
        dict(service="oven_clean", urgency="standard", pc="none",
             templates=[
                 "Hello, how much to clean a double oven? It's quite greasy.",
             ]),
    ],
    "dental_aesthetic_clinic": [
        dict(service="dental_emergency", urgency="emergency", pc="full",
             templates=[
                 "{greet}I have really bad toothache since last night, can't sleep. Do you have an emergency appointment today? {pc}",
                 "Hi, my filling fell out and I'm in a lot of pain. Need to see a dentist asap please. {pc} {name}",
             ]),
        dict(service="dental_emergency", urgency="emergency", pc="none",
             templates=[
                 "urgent - swelling on my gum and severe tooth pain, can I be seen today??",
                 "Tooth knocked loose playing football, in pain. Is there an emergency slot?",
             ]),
        dict(service="dental_checkup", urgency="standard", pc="full",
             templates=[
                 "Hi, I'd like to book a check-up, I'm a new patient. Are you taking NHS patients? {pc}",
                 "Hello, could I book a dental check up for next week please? {pc} thanks {name}",
             ]),
        dict(service="dental_checkup", urgency="flexible", pc="none",
             templates=[
                 "Hi, how much is a check-up? Haven't been to the dentist in a while, no rush",
             ]),
        dict(service="hygienist", urgency="standard", pc="full",
             templates=[
                 "Hello, I'd like to book a hygienist appointment for a scale and polish. {pc}",
             ]),
        dict(service="hygienist", urgency="flexible", pc="outward",
             templates=[
                 "hi whats the price for a scale and polish? whenever you have space. {out}",
             ]),
        dict(service="teeth_whitening", urgency="standard", pc="full",
             templates=[
                 "Hi, I'm interested in teeth whitening before my wedding. How much is it and can I book a consultation? {pc}",
                 "Hello, do you offer home teeth whitening kits? I'd like to start soon. {pc}",
             ]),
        dict(service="teeth_whitening", urgency="flexible", pc="none",
             templates=[
                 "Hi, how much does teeth whitening cost? Just looking into it for now",
                 "hello price for whitening pls?",
             ]),
        dict(service="filling", urgency="standard", pc="full",
             templates=[
                 "Hi, I think I need a filling, there's a small hole in a back tooth but no pain. Can I book in? {pc}",
             ]),
        dict(service="composite_bonding", urgency="flexible", pc="full",
             templates=[
                 "Hello, interested in composite bonding on my front teeth, just enquiring about prices for now. {pc}",
             ]),
        dict(service="composite_bonding", urgency="standard", pc="none",
             templates=[
                 "Hi, I'd like a quote for composite bonding please, and how soon could I get an appointment?",
             ]),
        dict(service="invisalign_consultation", urgency="standard", pc="full",
             templates=[
                 "Hi, I'd like to book an Invisalign consultation. How much is the treatment roughly? {pc} thanks",
             ]),
        dict(service="invisalign_consultation", urgency="flexible", pc="none",
             templates=[
                 "Hello, thinking about clear aligners, could you tell me the price and if there's a consultation fee? No rush",
             ]),
    ],
}

# How many enquiries per niche (totals 60).
NICHE_COUNTS = {
    "plumbing_heating": 22,
    "end_of_tenancy_cleaning": 20,
    "dental_aesthetic_clinic": 18,
}

GREETINGS = ["", "", "Hi, ", "Hello ", "hiya ", "Good morning, ", "Hey "]
SIGNOFFS_EMAIL = ["\n\nKind regards,\n{name}", "\n\nThanks,\n{name}", "\n\nBest wishes\n{name}", "\n\nMany thanks\n{name}"]
EMAIL_SUBJECTS = {
    "plumbing_heating": "Plumbing enquiry", "end_of_tenancy_cleaning": "Cleaning quote request",
    "dental_aesthetic_clinic": "Appointment enquiry",
}
TYPOS = {"please": "pls", "you": "u", "your": "ur", "thanks": "thx", "appointment": "appoitment",
         "because": "bc", "tomorrow": "tmrw"}


def _messify(text: str, rng: random.Random, channel: str) -> str:
    """Add light, realistic noise: casing, typos, missing punctuation."""
    if channel == "whatsapp":
        if rng.random() < 0.45:
            text = text.lower()
        for good, bad in TYPOS.items():
            if good in text.lower() and rng.random() < 0.35:
                idx = text.lower().find(good)
                text = text[:idx] + bad + text[idx + len(good):]
        if rng.random() < 0.3:
            text = text.rstrip(".")
    return text


def _format_channel(text: str, channel: str, niche: str, name: str, rng: random.Random) -> str:
    if channel == "email":
        body = text
        if not body.lower().startswith(("hi", "hello", "good", "dear")):
            body = f"Hello,\n\n{body}"
        body += rng.choice(SIGNOFFS_EMAIL).format(name=name)
        return f"Subject: {EMAIL_SUBJECTS[niche]}\n\n{body}"
    if channel == "webform":
        return f"Name: {name}\nMessage: {text}"
    return text


def generate(seed: int = SEED) -> pd.DataFrame:
    rng = random.Random(seed)
    rows = []
    start = datetime(2026, 12, 7, 7, 0)  # synthetic two-week window starting Mon 7 Dec 2026

    plan: list[tuple[str, dict]] = []
    for niche, n in NICHE_COUNTS.items():
        scenarios = SCENARIOS[niche]
        # cycle through scenarios so every edge case appears, then fill randomly
        picks = [scenarios[i % len(scenarios)] for i in range(n)]
        rng.shuffle(picks)
        plan += [(niche, s) for s in picks]
    rng.shuffle(plan)

    t = start
    for i, (niche, sc) in enumerate(plan, start=1):
        channel = rng.choices(["whatsapp", "webform", "email"], weights=[0.45, 0.30, 0.25])[0]
        name = rng.choice(FIRST_NAMES)
        template = rng.choice(sc["templates"])

        pc_mode = sc["pc"]
        full_pc = rng.choice(POSTCODES)
        outward = rng.choice(OUTWARD_ONLY)
        if pc_mode == "full":
            pc_text, true_pc, true_precision = full_pc, full_pc, "full"
            if rng.random() < 0.25:  # messy spacing / lowercase
                pc_text = rng.choice([full_pc.replace(" ", ""), full_pc.lower(), full_pc.lower().replace(" ", "")])
        elif pc_mode == "outward":
            pc_text, true_pc, true_precision = outward, outward, "district"
        elif pc_mode == "ask":
            pc_text, true_pc, true_precision = outward, "", "none"  # area mentioned only as a coverage question
        else:
            pc_text, true_pc, true_precision = "", "", "none"

        beds = ""
        true_beds = ""
        if sc.get("beds"):
            true_beds = rng.choice([1, 1, 2, 2, 2, 3, 3, 4])
            beds = "studio" if (true_beds == 1 and rng.random() < 0.3) else str(true_beds)
            if beds == "studio":
                true_beds = 0

        greet = "" if "{greet}" not in template else rng.choice(GREETINGS)
        text = template.format(
            name=name, pc=pc_text, out=outward if pc_mode == "ask" else (pc_text or outward),
            beds=beds, day=rng.choice(DAYS), greet=greet, sign="",
        )
        if pc_mode == "full" and pc_text and pc_text != full_pc:
            pass
        text = text.replace("  ", " ").strip()
        text = _messify(text, rng, channel)
        message = _format_channel(text, channel, niche, name, rng)

        # arrival time: spread over 14 days, business-heavy hours plus evenings
        t = t + timedelta(minutes=rng.randint(60, 560))
        if t.hour >= 21:  # late evening: roll to the next morning
            t = (t + timedelta(days=1)).replace(hour=rng.randint(7, 10), minute=rng.randint(0, 59))
        elif t.hour < 7:
            t = t.replace(hour=rng.randint(7, 10), minute=rng.randint(0, 59))

        rows.append({
            "enquiry_id": f"ENQ-{i:03d}",
            "received_at": t.strftime("%Y-%m-%d %H:%M"),
            "channel": channel,
            "message": message,
            "data_label": "SYNTHETIC - example enquiry, not a real customer",
            "true_niche": niche,
            "true_service": sc["service"],
            "true_urgency": sc["urgency"],
            "true_postcode": true_pc,
            "true_postcode_precision": true_precision,
            "true_bedrooms": true_beds if sc.get("beds") else "",
        })
    return pd.DataFrame(rows)


def main() -> None:
    df = generate()
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT_PATH, index=False)
    print(f"Wrote {len(df)} synthetic enquiries to {OUT_PATH.relative_to(ROOT)}")
    print(df["true_niche"].value_counts().to_string())
    print(df["channel"].value_counts().to_string())
    print(df["true_urgency"].value_counts().to_string())


if __name__ == "__main__":
    main()
