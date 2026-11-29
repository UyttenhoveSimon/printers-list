import json

import pytest

from printers import cli, static
from printers.catalog import save


def test_build_writes_the_site_with_compact_records(tmp_path):
    data = tmp_path / "data"
    save(
        data / "products.json",
        {
            "7": {
                "icecat_id": 7,
                "brand": "HP",
                "name": "HP Color LaserJet Pro 3202dw Printer",
                "title": "HP Color LaserJet Pro 3202dw",
                "category": "Laser Printers",
                "gtin": None,
                "duplex_print": True,
                "fax": False,
                "ppm_black": 25,
                "first_seen": "2026-11-15",
                "sightings": {
                    "icecat:ALL": {"date": "2026-11-15", "markets": ["BE"], "url": ""}
                },
            }
        },
    )
    save(
        data / "state.json",
        {
            "lookups": {},
            "caches": {},
            "runs": {"icecat:ALL": "2026-11-15"},
            "started": "2026-11-15",
            "report": {"date": "2026-11-15"},
        },
    )
    out = tmp_path / "site"
    cli.main(["--data", str(data), "build", "--out", str(out)])
    page = (out / "index.html").read_text()
    assert 'href="style.css?v=' in page
    assert 'src="app.js?v=' in page
    assert 'href="printers.json?v=' in page
    assert 'fetch("printers.json?v=' in (out / "app.js").read_text()
    site = json.loads((out / "printers.json").read_text())
    (printer,) = site["printers"]
    assert printer["available"] is True
    assert printer["markets"] == ["BE"]
    assert "fax" not in printer  # false flags are left out
    assert printer["url"].endswith("desc-7.html")
    assert site["updated"] == "2026-11-15"
    # what crawlers read without running the script
    assert '<link rel="canonical"' in page
    assert '"@type": "Dataset"' in page
    assert 'href="brands/hp.html"' in page
    brand = (out / "brands" / "hp.html").read_text()
    assert "HP Color LaserJet Pro 3202dw Printer" in brand
    assert 'href="../style.css?v=' in brand
    model = "models/hp-color-laserjet-pro-3202dw-printer.html"
    assert f'href="../{model}"' in brand
    detail = (out / model).read_text()
    assert "The HP" in detail
    assert '"@type": "Product"' in detail
    assert "Two-sided printing</th><td>Yes" in detail  # label from i18n.js
    assert 'href="../style.css?v=' in detail
    assert "sitemap-fr.xml" in (out / "sitemap.xml").read_text()
    sitemap = (out / "sitemap-en.xml").read_text()
    assert "brands/hp.html" in sitemap
    assert model in sitemap
    assert f"printers-list/fr/{model}" in (out / "sitemap-fr.xml").read_text()
    # the same pages in every language of the page, each pointing at the others
    french = (out / "fr" / model).read_text()
    assert '<html lang="fr">' in french
    assert "Impression recto verso</th><td>Oui" in french
    assert 'href="../../style.css?v=' in french
    assert 'href="../../?lang=fr#q=' in french
    assert f'hreflang="es" href="{static.SITE_URL}es/{model}"' in french
    assert f'hreflang="x-default" href="{static.SITE_URL}{model}"' in french
    assert "Recto verso" in (out / "fr" / "brands" / "hp.html").read_text()
    assert (out / "es" / model).exists()
    assert 'property="og:image"' in page
    assert "printers.json" in (out / "llms.txt").read_text()


def test_update_with_no_source_selected(tmp_path, capsys):
    cli.main(["--data", str(tmp_path), "update", "--source", "none"])
    assert "0 Icecat lookups" in capsys.readouterr().out
    assert (tmp_path / "state.json").exists()


def state_with(tmp_path, sources):
    save(
        tmp_path / "state.json",
        {
            "lookups": {},
            "caches": {},
            "runs": {},
            "started": None,
            "report": {"sources": sources},
        },
    )


def test_check_passes_with_known_walls(tmp_path, capsys):
    state_with(
        tmp_path,
        {
            "icecat:ALL": {"status": "ok", "found": 10990},
            "brother:GB": {"status": "walled", "detail": "403"},
        },
    )
    cli.main(["--data", str(tmp_path), "check"])
    assert "walled" in capsys.readouterr().out


def test_check_fails_when_a_working_source_breaks(tmp_path):
    state_with(tmp_path, {"epson:GB": {"status": "empty", "detail": ""}})
    with pytest.raises(SystemExit, match="epson:GB"):
        cli.main(["--data", str(tmp_path), "check"])
