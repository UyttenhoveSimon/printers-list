"""The fields a printer record has, whatever source filled them.

Icecat, Lexmark's and Epson's spec tables all end up in these keys, so the
page filters them alike and the catalogue can compare two sources field by
field. Readers here turn the sources' text ("250 sheets", "4.2 kg",
"Up to: Black: 36 ppm") into numbers.
"""

import re
from datetime import date

#: bumped when a source's mapping changes; older records are read again
SCHEMA = 4

#: fields a manufacturer's site and Icecat can disagree on, and how near is equal
CHECKED_FIELDS: dict[str, float] = {
    "technology": 0,
    "color": 0,
    "duplex_print": 0,
    "duplex_scan": 0,
    "scan": 0,
    "fax": 0,
    "adf": 0,
    "wifi": 0,
    "ethernet": 0,
    # the ISO/IEC 24734 speed, the one makers quote alike; sheets round it
    "ppm_iso": 1,
}

#: fields a maker's page may fill when Icecat leaves them empty
FILLABLE = (
    "weight_kg",
    "width_mm",
    "depth_mm",
    "height_mm",
    "paper_input",
    "paper_output",
    "adf_capacity",
    "duty_cycle",
    "monthly_volume",
    "noise_db",
    "ppm_black",
    "ppm_color",
    "ppm_iso",
    "first_page_s",
    "print_dpi",
    "scan_dpi",
    "power_w",
    "tec_kwh",
    "max_paper",
)

NUMBER = re.compile(r"\d+(?:[.,]\d+)?")


def yes(value: str | None) -> bool:
    return value == "Yes"


def present(value: str | None) -> bool:
    """A function the machine has: sources say "No" or leave it out otherwise."""
    return value not in {None, "", "No", "Not supported", "Not Available"}


def number(value: str | None) -> int | None:
    """The first whole number in a text, thousands separators allowed.

    Some sheets group thousands with a dot ("2.400 x 600 DPI"): a dot
    followed by exactly three digits is one.
    """
    match = re.search(r"\d{1,3}(?:\.\d{3})+(?![\d.])|\d[\d,]*", value or "")
    return int(re.sub(r"[.,]", "", match.group())) if match else None


def whole(value: str | None) -> int | None:
    """A number such as "24.7 ppm", rounded."""
    found = decimal(value)
    return round(found) if found is not None else None


def decimal(value: str | None) -> float | None:
    match = NUMBER.search(value or "")
    return float(match.group().replace(",", ".")) if match else None


def upper_bound(value: str | None) -> int | None:
    """The top of a range such as "150 - 2500 pages per month"."""
    numbers = [int(n.replace(",", "")) for n in re.findall(r"\d[\d,]*", value or "")]
    return max(numbers) if numbers else None


def dmy_date(value: str) -> str | None:
    """Icecat writes dates as dd-mm-yyyy; the catalogue keeps ISO dates."""
    match = re.fullmatch(r"(\d{2})-(\d{2})-(\d{4})", value or "")
    if not match:
        return None
    day, month, year = (int(part) for part in match.groups())
    return date(year, month, day).isoformat()


def technology(value: str | None, *hints: str) -> str:
    """LED printers are laser printers with an LED array; they are filed together.

    When the source states no technology, the hints (category, name) may:
    "Laser Printers", "HP OfficeJet 7110", "Brother HL-5050 laser printer".
    """
    lowered = (value or "").lower()
    if "laser" in lowered or "láser" in lowered or re.search(r"\bled\b", lowered):
        return "laser"
    if "inkjet" in lowered or "ink" in lowered:
        return "inkjet"
    if lowered:
        return lowered
    for hint in hints:
        if re.search(r"laser|\bLED\b", hint, re.IGNORECASE):
            return "laser"
        if re.search(INKJET_HINT, hint, re.IGNORECASE):
            return "inkjet"
    return "unknown"


#: inkjet in a category or a name, or a range that only makes inkjets
INKJET_HINT = (
    r"inkjet|ink tank|\b(PIXMA|DeskJet|OfficeJet|ENVY|Stylus|EcoTank|Smart Tank)\b"
)


def weight(value: str | None) -> float | None:
    """Kilograms from "4.2 kg", "820 g" or "9.3 lbs"."""
    found = decimal(value)
    if found is None:
        return None
    unit = re.search(r"\d\s*([a-z]+)", (value or "").lower())
    if unit and unit.group(1) == "g":
        return found / 1000
    if unit and unit.group(1) in {"lb", "lbs"}:
        return round(found * 0.4536, 2)
    return found


#: millimetres under these are centimetres, over the last a slip: a portable
#: printer may be 50 mm high, but none is under 100 mm wide or deep
SIZE_MM = {"width_mm": 100, "depth_mm": 100, "height_mm": 40}
SIZE_MAX_MM = 2500
#: decibels a printer can make; a figure under 10 is in bels ("5.4 dB")
NOISE_DB = (20, 90)
#: a printer weighs at least half a kilo and a home printer under 400 kg
WEIGHT_KG = (0.5, 400)
#: below this a "printing" power is a standby figure
POWER_W = 1
#: no printer prints this coarse
DPI = 150


def tidy(record: dict) -> dict:
    """Mend or drop figures that are plainly typed in the wrong unit.

    Seen on Icecat sheets: widths in centimetres ("42.6 mm" for a 426 mm
    PIXMA), noise in bels, standby power as printing power, zero speeds.
    """
    for key, least in SIZE_MM.items():
        value = record.get(key)
        if value is not None and value < least:
            value = value * 10 if value * 10 >= least else None
        if value is not None and value > SIZE_MAX_MM:
            value = None
        record[key] = value
    noise = record.get("noise_db")
    if noise is not None and noise < NOISE_DB[0] / 2:
        noise = round(noise * 10, 1)
    if noise is not None and not NOISE_DB[0] <= noise <= NOISE_DB[1]:
        noise = None
    record["noise_db"] = noise
    rules = (
        ("weight_kg", lambda v: WEIGHT_KG[0] <= v <= WEIGHT_KG[1]),
        ("power_w", lambda v: v >= POWER_W),
        ("print_dpi", lambda v: v >= DPI),
        ("ppm_black", lambda v: v > 0),
        ("ppm_color", lambda v: v > 0),
    )
    for key, plausible in rules:
        if record.get(key) is not None and not plausible(record[key]):
            record[key] = None
    return record


def consumable_kind(name: str) -> str:
    """Toner, drum or ink, from the supply's own name."""
    lowered = name.lower()
    for kind, words in (
        ("drum", ("drum", "imaging unit", "photoconductor")),
        ("toner", ("toner",)),
        ("ink", ("ink", "bottle", "cartridge", "tank")),
    ):
        if any(word in lowered for word in words):
            return kind
    return "supply"


def disagreements(reference: dict, other: dict) -> dict[str, list]:
    """Fields both records fill with values further apart than allowed."""
    differ = {}
    for field, tolerance in CHECKED_FIELDS.items():
        mine, theirs = reference.get(field), other.get(field)
        if mine is None or theirs is None:
            continue
        if isinstance(mine, (bool, str)):
            same = mine == theirs
        else:
            same = abs(mine - theirs) <= tolerance
        if not same:
            differ[field] = [mine, theirs]
    return differ


def out_of_scope(record: dict) -> str:
    """Why a maker-described printer is not for a home or small office, or ``""``.

    Lexmark sizes its machines by workgroup; a large-workgroup one is an
    office fleet's, like Icecat's enterprise ranges.
    """
    if "Large" in (record.get("workgroup") or ""):
        return "large workgroup range"
    return ""


#: ranges built as office copiers: floor-standing, leased, serviced by contract
COPIER_RANGES = re.compile(
    r"imageRUNNER|imagePRESS|TASKalfa|AltaLink|WorkCentre|VersaLink C7|bizhub|"
    r"e-STUDIO|Apeos|ApeosPort|DocuCentre|\bIM C?\d{3,4}|\bMX-[A-Z]?\d{4}|"
    r"\bMP C?\d{4}|Aficio MP|LaserJet Managed|PageWide Managed",
    re.IGNORECASE,
)
#: kilograms from which a printer is not carried to a desk
COPIER_WEIGHT_KG = 50


def office_copier(record: dict) -> bool:
    """Whether a printer is an office copier rather than a home or small-office one.

    Any one sign is enough: a copier range by name, Icecat positioning it for
    enterprises or workgroups, an A3 laser (no home printer is one: they are
    department machines, 20 kg and more), or a weight no one puts on a desk.
    """
    name = f"{record.get('name') or ''} {record.get('title') or ''}"
    a3 = (record.get("max_paper") or "").replace("SR", "").startswith("A3")
    return bool(
        COPIER_RANGES.search(name)
        or record.get("market_positioning") in {"Enterprise", "Workgroup"}
        or (a3 and record.get("technology") == "laser")
        or (record.get("weight_kg") or 0) >= COPIER_WEIGHT_KG
    )
