"""Fictional companies for the reader data. No split shares one, and none is in the pilot."""

import random

from benchmarks.generator.world import PRODUCERS, RECYCLERS, Party

PRODUCER_COUNT = {"train": 24, "validation": 6, "test_a": 6, "test_b": 6}
RECYCLER_COUNT = {"train": 10, "validation": 4, "test_a": 4, "test_b": 4}
FIRST_SERIAL = 101  # the pilot catalogue uses serials below 100
STEMS = (
    "Arka Belora Cavri Dhruva Elumi Farnex Gharana Helix Indra Jalora Kavix Lumora Mirav Nilgi "
    "Orbita Pravah Quoria Rovane Satori Tarang Umbra Vayu Wrenta Xylo Yantra Zephra Akasha Brivo "
    "Chandra Delvo Ekora Fluxo Girnar Havana Ishani Jivana Kelvo Lahari Mandara Nirvo Ojasa "
    "Pulsar Quilon Ravi Sarita Trivo Udaya Velora Wardha Xenia Yamuna Zorba Anvaya Bodhi Citra "
    "Daksha Eshana Falgun Gagan Hriday Ilora Jhelum Kosha Lekha"
).split()
PLACES = (
    ("Gujarat", "GJ", "24", "79", "GIDC Estate, Naroda", "Ahmedabad, Gujarat - 382330"),
    ("Telangana", "TS", "36", "40", "IDA Phase III, Cherlapally", "Hyderabad, Telangana - 500051"),
    ("West Bengal", "WB", "19", "33", "Kalyani Industrial Area", "Nadia, West Bengal - 741235"),
    ("Rajasthan", "RJ", "08", "141", "RIICO Area, Sitapura", "Jaipur, Rajasthan - 302022"),
    ("Kerala", "KL", "32", "484", "KINFRA Park, Kalamassery", "Ernakulam, Kerala - 683104"),
    ("Punjab", "PB", "03", "172", "Phase VIII, Industrial Area", "Mohali, Punjab - 160071"),
    ("Odisha", "OD", "21", "674", "Mancheswar Industrial Estate", "Bhubaneswar, Odisha - 751010"),
    ("Madhya Pradesh", "MP", "23", "731", "Sector III, Pithampur", "Dhar, Madhya Pradesh - 454774"),
)
GOODS = (
    ("26400", ("CEEW1", "CEEW2"), "CEEW", "Televisions and home audio"),
    ("27500", ("CEEW2", "CEEW7"), "CEEW", "Washing machines, geysers and fans"),
    ("26200", ("ITEW1", "ITEW2"), "ITEW", "Laptops, printers and accessories"),
    ("26300", ("ITEW15", "ITEW16"), "ITEW", "Phones, routers and chargers"),
)
INITIALS, SURNAMES = (
    "ABDGHJKLMNPRSTV",
    (
        "Achar Bora Chettri Dogra Easwaran Fernandes Gokhale Hazra Iyengar Jadeja Kulkarni Lamba "
        "Mohanty Naidu Oberoi Pillai Rathore Saikia Tandel Upadhyay Varghese Wagh Yadav Zutshi"
    ).split(),
)


def _party(role: str, stem: str, serial: int, rng: random.Random) -> Party:
    state, abbr, code, std, area, city = rng.choice(PLACES)
    nic, codes, category, goods = rng.choice(GOODS)
    recycler = role == "RECYCLER"
    kind, ending = rng.choice((("PTC", "Private Limited"), ("PLC", "Limited"), ("LLP", "LLP")))
    business = ("Metals Recovery", "E-Recycling") if recycler else ("Appliances", "Electronics")
    return Party(
        key=f"{role.lower()}_{serial}" if recycler else "producer",
        legal_name=f"Synth{stem.lower()} {rng.choice(business)} {ending}",
        short_name=f"Synth{stem.lower()}",
        role=role,
        kind=kind,
        state=state,
        state_abbr=abbr,
        gst_state_code=code,
        address=(f"Plot No. {rng.randint(11, 480)}, {area}", city),
        std_code=std,
        nic_code="38300" if recycler else nic,
        incorporated=rng.randint(2006, 2020),
        domain=f"synth{stem.lower()}.example",
        eee_codes=("ITEW", "CEEW") if recycler else codes,
        category=category,
        tagline="Authorised e-waste recycler" if recycler else goods,
        signatory=f"{rng.choice(INITIALS)}. {rng.choice(SURNAMES)}",
        serial=serial,
        capacity_tonnes_per_year=str(rng.randint(4, 15) * 1000) if recycler else None,
    )


def _build() -> dict[str, dict[str, list[Party]]]:
    rng = random.Random("rl1-parties")
    stems, serial, out = iter(STEMS), FIRST_SERIAL, {}
    for split in PRODUCER_COUNT:
        out[split] = {}
        for role, count in (("PRODUCER", PRODUCER_COUNT), ("RECYCLER", RECYCLER_COUNT)):
            out[split][role] = []
            for _ in range(count[split]):
                out[split][role].append(_party(role, next(stems), serial, rng))
                serial += 1
    pilot = {party.short_name.lower() for party in (*PRODUCERS, *RECYCLERS)}
    new = [p.short_name.lower() for roles in out.values() for ps in roles.values() for p in ps]
    if len(set(new)) != len(new) or pilot & set(new):
        raise ValueError("a company name is used twice")
    return out


PARTIES = _build()
