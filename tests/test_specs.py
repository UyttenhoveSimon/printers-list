import pytest

from printers import specs


@pytest.mark.parametrize(
    ("value", "expected"),
    [("01-04-2024", "2024-04-01"), ("", None), ("2024", None)],
)
def test_dmy_date(value, expected):
    assert specs.dmy_date(value) == expected


def test_numbers():
    assert specs.number("50,000 pages per month") == 50000
    assert specs.number(None) is None
    assert specs.decimal("4.2 kg") == 4.2
    assert specs.decimal("0,13 kWh") == 0.13
    assert specs.whole("Black: 24.7 ppm") == 25
    assert specs.whole("") is None
    assert specs.upper_bound("150 - 2,500 pages per month") == 2500
    assert specs.upper_bound("none") is None


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("Laser", "laser"),
        ("LED", "laser"),
        ("Colour Laser", "laser"),
        ("Inkjet", "inkjet"),
        ("", "unknown"),
        ("Thermal", "thermal"),
    ],
)
def test_technology(value, expected):
    assert specs.technology(value) == expected


@pytest.mark.parametrize(
    ("name", "kind"),
    [
        ("TN-423BK toner", "toner"),
        ("DR-421CL drum unit", "drum"),
        ("103 EcoTank Black ink bottle", "ink"),
        ("Waste box", "supply"),
    ],
)
def test_consumable_kind(name, kind):
    assert specs.consumable_kind(name) == kind


def test_disagreements_allow_rounding_and_skip_unknowns():
    icecat = {"duplex_print": True, "ppm_iso": 20, "fax": False, "technology": "laser"}
    site = {"duplex_print": False, "ppm_iso": 21, "wifi": True, "technology": "laser"}
    assert specs.disagreements(icecat, site) == {"duplex_print": [True, False]}
    assert specs.disagreements(icecat, {"ppm_iso": 23}) == {"ppm_iso": [20, 23]}


def test_present():
    assert specs.present("Colour scanning")
    assert not specs.present("No")
    assert not specs.present("Not Available")
    assert not specs.present(None)


def test_out_of_scope():
    assert specs.out_of_scope({"workgroup": "Large Workgroup"})
    assert not specs.out_of_scope({"workgroup": "Small Workgroup"})
    assert not specs.out_of_scope({})


@pytest.mark.parametrize(
    ("record", "copier"),
    [
        ({"name": "Canon imageRUNNER ADVANCE DX C3826i"}, True),
        ({"name": "Kyocera TASKalfa 2554ci"}, True),
        ({"name": "Ricoh IM C3000"}, True),
        (
            {"name": "Brother MFC-L3740CDW", "market_positioning": "Home & office"},
            False,
        ),
        ({"name": "Some printer", "market_positioning": "Workgroup"}, True),
        (
            {
                "name": "A3 laser",
                "technology": "laser",
                "max_paper": "SRA3",
                "paper_input": 1200,
            },
            True,
        ),
        (
            {
                "name": "A3 inkjet",
                "technology": "inkjet",
                "max_paper": "A3",
                "paper_input": 1200,
            },
            False,
        ),
        (
            {
                "name": "A3 laser",
                "technology": "laser",
                "max_paper": "A3",
                "paper_input": 250,
            },
            True,
        ),
        ({"name": "Heavy", "weight_kg": 62.5}, True),
        ({"name": "Light", "weight_kg": 12}, False),
    ],
)
def test_office_copier(record, copier):
    assert specs.office_copier(record) is copier


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2.400 x 600 DPI", 2400),
        ("5.760 x 1.440 pixels", 5760),
        ("1,200 sheets", 1200),
        ("4800 x 1200 DPI", 4800),
        ("2.7 kg", 2),
    ],
)
def test_number_reads_dotted_thousands(text, expected):
    assert specs.number(text) == expected


def test_weight_in_grams_and_pounds():
    assert specs.weight("820 g") == pytest.approx(0.82)
    assert specs.weight("4.2 kg") == pytest.approx(4.2)
    assert specs.weight("10 lbs") == pytest.approx(4.54)
    assert specs.weight(None) is None


def test_technology_from_the_category_or_the_name():
    assert specs.technology(None, "Laser Printers", "") == "laser"
    assert (
        specs.technology(None, "Multifunction Printers", "HP OfficeJet 7110")
        == "inkjet"
    )
    assert specs.technology("Colour LED") == "laser"
    assert specs.technology("láser") == "laser"
    assert (
        specs.technology(None, "Multifunction Printers", "Ricoh SP 1200S") == "unknown"
    )


def test_tidy_mends_figures_in_the_wrong_unit():
    """Synthetic figures, each one seen on a real Icecat sheet."""
    record = specs.tidy(
        {
            "width_mm": 42.6,  # centimetres
            "depth_mm": 0.0,
            "height_mm": 5080.0,
            "noise_db": 5.4,  # bels
            "power_w": 0.7,  # standby
            "weight_kg": 635.0,
            "ppm_black": 0,
            "print_dpi": 2,
        }
    )
    assert record["width_mm"] == pytest.approx(426)
    assert specs.tidy({"height_mm": 61.0})["height_mm"] == pytest.approx(61)  # portable
    assert record["noise_db"] == pytest.approx(54)
    for key in (
        "depth_mm",
        "height_mm",
        "power_w",
        "weight_kg",
        "ppm_black",
        "print_dpi",
    ):
        assert record[key] is None, key
