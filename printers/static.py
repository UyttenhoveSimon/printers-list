"""What search engines and language models read without running the script.

The list itself is empty until the script has loaded ``printers.json``.

``printers build`` adds a canonical link, Open Graph tags, structured data and
links to the brand pages to ``index.html``; one static page per brand listing
its models, and one per model with its specifications, cartridges and
countries, so a search for a model name can land on it; ``sitemap.xml``; and
``llms.txt``, which points language models at the JSON.

The brand and model pages exist in every language of the page: English at
the root, the others under ``fr/``, ``nl/``... Their strings are the page's
own, from ``i18n.js``; country names, lists and numbers come from Babel.
"""

import json
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from functools import cache
from html import escape
from pathlib import Path
from typing import Any
from urllib.parse import quote

from babel import Locale
from babel.dates import format_date
from babel.lists import format_list
from babel.numbers import format_decimal

SITE_URL = "https://uyttenhovesimon.github.io/printers-list/"
REPO_URL = "https://github.com/UyttenhoveSimon/printers-list"
NAME = "Printers List"
DESCRIPTION = (
    "Every home and small-office printer on sale, filterable by two-sided "
    "printing and scanning, technology, functions, connectivity, speed, size, "
    "year and country, with their cartridges. Refreshed every week."
)
#: brands in the catalogue that are Icecat's test entries, not makers
NOT_BRANDS = re.compile(r"test", re.IGNORECASE)
SITE = Path(__file__).resolve().parent.parent / "site"
#: Open Graph wants a territory
OG_LOCALES = {
    "en": "en_GB",
    "fr": "fr_FR",
    "nl": "nl_NL",
    "de": "de_DE",
    "it": "it_IT",
    "es": "es_ES",
}
#: supply codes in a model page's description; the page lists them all
SUPPLIES_SHOWN = 5
#: countries named in a description; more are counted
COUNTRIES_NAMED = 4


def i18n_source() -> str:
    return (SITE / "i18n.js").read_text(encoding="utf-8")


def languages() -> dict[str, str]:
    """The page's languages, code -> own name, in its order (``LANGUAGES``)."""
    block = re.search(r"LANGUAGES = \{(.*?)\};", i18n_source())
    if not block:
        msg = "LANGUAGES not found in i18n.js"
        raise ValueError(msg)
    return dict(re.findall(r'(\w+): "([^"]+)"', block.group(1)))


def strings(lang: str) -> dict[str, str]:
    """One language's strings in i18n.js, English filling what it lacks."""
    text = i18n_source()

    def block(code: str) -> dict[str, str]:
        start = text.index(f"\n  {code}: {{")
        end = text.index("\n  },", start)
        pairs = re.finditer(
            r'^    (\w+): ("(?:[^"\\]|\\.)*"),?$', text[start:end], re.MULTILINE
        )
        return {m.group(1): json.loads(m.group(2)) for m in pairs}

    english = block("en")
    return english if lang == "en" else english | block(lang)


def spec_rows() -> list[str]:
    """The detail view's rows, in its order (``SPEC_ROWS`` in logic.js)."""
    text = (SITE / "logic.js").read_text(encoding="utf-8")
    block = re.search(r"SPEC_ROWS = \[(.*?)\];", text, re.DOTALL)
    if not block:
        msg = "SPEC_ROWS not found in logic.js"
        raise ValueError(msg)
    return re.findall(r'"(\w+)"', block.group(1))


@dataclass(frozen=True)
class Lang:
    """One language's strings and formats, and where its pages live."""

    code: str
    labels: dict[str, str]

    @classmethod
    def load(cls, code: str) -> Lang:
        return cls(code, strings(code))

    @property
    def prefix(self) -> str:
        """Its folder under the site: English is at the root."""
        return "" if self.code == "en" else f"{self.code}/"

    @property
    def root(self) -> str:
        """The site's root seen from a brand or model page."""
        return "../" + ("../" if self.prefix else "")

    @property
    def app(self) -> str:
        """The list, opening in this language."""
        return self.root + ("" if self.code == "en" else f"?lang={self.code}")

    def t(self, key: str, **values: object) -> str:
        text = self.labels.get(key, key)
        return re.sub(r"\{(\w+)\}", lambda m: str(values.get(m.group(1), "")), text)

    def number(self, value: float) -> str:
        return format_decimal(value, locale=self.code)

    def join(self, items: list[str]) -> str:
        return format_list(items, locale=self.code) if items else ""

    def country(self, code: str) -> str:
        return territories(self.code).get(code, code)

    def date(self, iso: str | None) -> str:
        if not iso:
            return ""
        return format_date(date.fromisoformat(iso[:10]), "long", locale=self.code)


@cache
def territories(code: str) -> dict[str, str]:
    return dict(Locale(code).territories)


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def brands(printers: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    by_brand: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for printer in printers:
        if printer.get("brand") and not NOT_BRANDS.search(printer["brand"]):
            by_brand[printer["brand"]].append(printer)
    return dict(sorted(by_brand.items(), key=lambda item: item[0].lower()))


def functions(p: dict[str, Any], lang: Lang) -> str:
    names = [lang.t("static_print")] + [
        lang.t(f) for f in ("scan", "copy", "fax") if p.get(f)
    ]
    return ", ".join(names)


def two_sided(p: dict[str, Any], lang: Lang) -> str:
    sides = [
        lang.t(w)
        for w, k in (("static_print", "duplex_print"), ("scan", "duplex_scan"))
        if p.get(k)
    ]
    return ", ".join(sides) or lang.t("no")


def connectivity(p: dict[str, Any]) -> str:
    links = (
        ("Wi-Fi", "wifi"),
        ("Ethernet", "ethernet"),
        ("USB", "usb"),
        ("AirPrint", "airprint"),
    )
    return ", ".join(name for name, key in links if p.get(key))


def speed(p: dict[str, Any], lang: Lang) -> str:
    ppm = [
        lang.t(key, n=lang.number(p[field]))
        for key, field in (
            ("static_ppm_black", "ppm_black"),
            ("static_ppm_colour", "ppm_color"),
        )
        if p.get(field)
    ]
    return ", ".join(ppm)


def row(p: dict[str, Any], paths: dict[str, str], lang: Lang) -> str:
    link = f"../{paths[p['id']]}"
    tech = p.get("technology")
    cells = [
        f'<th scope="row"><a href="{link}">{escape(p["name"])}</a></th>',
        escape(lang.t(tech) if tech else ""),
        escape(lang.t("colour_yes" if p.get("color") else "colour_no")),
        escape(functions(p, lang)),
        escape(two_sided(p, lang)),
        escape(p.get("max_paper") or ""),
        escape(speed(p, lang)),
        connectivity(p),
        escape(", ".join(p.get("markets") or [])),
    ]
    return (
        "<tr>"
        + "".join(c if c.startswith("<th") else f"<td>{c}</td>" for c in cells)
        + "</tr>"
    )


#: the brand table's columns, as keys of i18n.js
COLUMNS = (
    "static_model",
    "technology",
    "g_colour",
    "g_functions",
    "g_two_sided",
    "max_paper",
    "g_speed",
    "g_connectivity",
    "g_markets",
)


@dataclass(frozen=True)
class Head:
    """What a page's head says about it."""

    title: str
    description: str
    path: str  # under a language's folder: "brands/hp.html"
    ld: dict
    image: str | None = None


def alternates(path: str, langs: list[Lang]) -> str:
    """Links to the same page in every language, for search engines."""
    links = [
        f'<link rel="alternate" hreflang="{other.code}" '
        f'href="{SITE_URL}{other.prefix}{path}">'
        for other in langs
    ]
    links.append(f'<link rel="alternate" hreflang="x-default" href="{SITE_URL}{path}">')
    return "\n".join(links)


def language_links(path: str, lang: Lang, langs: list[Lang], names: dict) -> str:
    """The same page in the other languages, for people."""
    links = ", ".join(
        f'<a href="{lang.root}{other.prefix}{path}" hreflang="{other.code}" '
        f'lang="{other.code}">{escape(names[other.code])}</a>'
        for other in langs
        if other != lang
    )
    return f'<p class="muted">{escape(lang.t("static_languages"))} {links}</p>'


def page(head: Head, body: str, lang: Lang, langs: list[Lang]) -> str:
    canonical = f"{SITE_URL}{lang.prefix}{head.path}"
    og_image = (
        f'<meta property="og:image" content="{escape(head.image, quote=True)}">\n'
        if head.image
        else ""
    )
    return f"""<!doctype html>
<html lang="{lang.code}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(head.title)}</title>
<meta name="description" content="{escape(head.description, quote=True)}">
<link rel="canonical" href="{canonical}">
{alternates(head.path, langs)}
<meta property="og:type" content="website">
<meta property="og:locale" content="{OG_LOCALES.get(lang.code, lang.code)}">
<meta property="og:title" content="{escape(head.title, quote=True)}">
<meta property="og:description" content="{escape(head.description, quote=True)}">
<meta property="og:url" content="{canonical}">
{og_image}<link rel="stylesheet" href="{lang.root}style.css">
<script type="application/ld+json">{json.dumps(head.ld, ensure_ascii=False)}</script>
</head>
<body>
{body}
</body>
</html>
"""


@dataclass(frozen=True)
class Catalogue:
    """What every page needs to know of the whole site."""

    by_brand: dict[str, list[dict[str, Any]]]
    paths: dict[str, str]
    updated: str | None
    langs: list[Lang]
    names: dict[str, str]


def refreshed(lang: Lang, updated: str | None) -> str:
    return f" {lang.t('static_last', date=lang.date(updated))}" if updated else ""


def brand_page(
    brand: str, printers: list[dict[str, Any]], site: Catalogue, lang: Lang
) -> str:
    path = f"brands/{slug(brand)}.html"
    title = f"{lang.t('static_brand_title', brand=brand)} | {NAME}"
    description = lang.t("static_brand_desc", n=len(printers), brand=brand)
    ld = {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "name": lang.t("static_brand_h1", brand=brand),
        "description": description,
        "url": f"{SITE_URL}{lang.prefix}{path}",
        "inLanguage": lang.code,
        "isPartOf": {"@type": "WebSite", "name": NAME, "url": SITE_URL},
        "about": {"@type": "Brand", "name": brand},
        "dateModified": site.updated,
    }
    rows = "\n".join(row(p, site.paths, lang) for p in printers)
    others = brand_links(site.by_brand, "")
    head = "".join(f'<th scope="col">{escape(lang.t(c))}</th>' for c in COLUMNS)
    link = (
        f'<a href="{lang.app}#brand={quote(brand)}&amp;year=all">'
        f"{escape(lang.t('static_interactive_list'))}</a>"
    )
    data = lang.t("static_brand_data") + refreshed(lang, site.updated)
    opening = escape(lang.t("static_brand_open", list="\0")).replace("\0", link)
    body = f"""<main class="wrap static">
<p><a href="{lang.app}">&larr; {NAME}</a></p>
<h1>{escape(lang.t("static_brand_h1", brand=brand))}</h1>
<p>{escape(description)} {escape(data)}
{opening}</p>
<div class="table-scroll"><table class="specs listing">
<thead><tr>{head}</tr></thead>
<tbody>
{rows}
</tbody>
</table></div>
<p class="muted">{escape(lang.t("static_other_brands"))} {others}</p>
{language_links(path, lang, site.langs, site.names)}
</main>"""
    return page(Head(title, description, path, ld), body, lang, site.langs)


def brand_links(by_brand: dict[str, list], prefix: str) -> str:
    return ", ".join(
        f'<a href="{prefix}{slug(b)}.html">{escape(b)}</a> ({len(ps)})'
        for b, ps in by_brand.items()
    )


def website_ld(updated: str | None, total: int, codes: list[str]) -> dict:
    return {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "WebSite",
                "name": NAME,
                "url": SITE_URL,
                "description": DESCRIPTION,
                "inLanguage": codes,
            },
            {
                "@type": "Dataset",
                "name": "Home and small-office printer catalogue",
                "description": (
                    "Specifications, cartridges and countries of sale of "
                    f"{total} printers. {DESCRIPTION}"
                ),
                "url": SITE_URL,
                "license": f"{REPO_URL}/blob/main/LICENSE",
                "isAccessibleForFree": True,
                "dateModified": updated,
                "keywords": [
                    "printer",
                    "duplex scanning",
                    "multifunction printer",
                    "ink tank",
                    "laser printer",
                    "cartridges",
                ],
                "creator": {"@type": "Person", "name": "Simon Uyttenhove"},
                "distribution": [
                    {
                        "@type": "DataDownload",
                        "encodingFormat": "application/json",
                        "contentUrl": f"{SITE_URL}printers.json",
                    }
                ],
            },
        ],
    }


HEAD = """<link rel="canonical" href="{url}">
<meta property="og:type" content="website">
<meta property="og:title" content="{name}">
<meta property="og:description" content="{description}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{url}preview.png">
<meta name="twitter:card" content="summary_large_image">
<script type="application/ld+json">{ld}</script>
"""


def llms_txt(site: Catalogue, total: int) -> str:
    brand_lines = "\n".join(
        f"- [{b} printers]({SITE_URL}brands/{slug(b)}.html): {len(ps)} models"
        for b, ps in site.by_brand.items()
    )
    others = ", ".join(
        f"{site.names[lang.code]} ({SITE_URL}{lang.prefix})"
        for lang in site.langs
        if lang.prefix
    )
    return f"""# {NAME}

> {DESCRIPTION}

A catalogue of {total} home and small-office printers, last refreshed
{site.updated or "weekly"}. The page is a single-page app; its data is plain
JSON. Brand and model pages also exist in {others}: same paths under each
language's folder.

## Data

- [printers.json]({SITE_URL}printers.json): every printer, one record each
  (brand, name, technology, color, scan, copy, fax, duplex_print, duplex_scan,
  adf, max_paper, ppm_black, ppm_color, connectivity flags, dimensions,
  markets as ISO country codes, available)
- [details.json]({SITE_URL}details.json): per printer id, its consumables
  (cartridges, yields) and which maker sites confirm the specifications

## Printers by brand

{brand_lines}

## Source

- [GitHub repository]({REPO_URL}): code, README and the committed catalogue
"""


def model_paths(by_brand: dict[str, list]) -> dict[str, str]:
    """Each printer's page, named by its name: the name is what people search."""
    paths: dict[str, str] = {}
    taken: set[str] = set()
    for models in by_brand.values():
        for p in models:
            name = slug(p["name"]) or p["id"]
            if name in taken:
                name = f"{name}-{p['id']}"
            taken.add(name)
            paths[p["id"]] = f"models/{name}.html"
    return paths


def spec_value(key: str, value: object, lang: Lang) -> str:
    if key == "color":
        return lang.t("colour_yes" if value else "colour_no")
    if key == "technology":
        return lang.labels.get(str(value), str(value).capitalize())
    if isinstance(value, bool):
        return lang.t("yes" if value else "no")
    return lang.number(value) if isinstance(value, (int, float)) else str(value)


def supply_line(c: dict[str, Any], lang: Lang) -> str:
    kind = lang.labels.get(f"kind_{c.get('kind')}", "")
    parts = [
        f"<strong>{escape(c.get('code') or '')}</strong>",
        escape(c.get("name") or ""),
    ]
    return f"<li>{escape(kind)}: " + " · ".join(p for p in parts if p) + "</li>"


def summary(p: dict[str, Any], lang: Lang) -> str:
    """One sentence a search result can quote."""
    kind = (
        "static_kind_mfp" if p.get("scan") or p.get("copy") else "static_kind_printer"
    )
    tech = {"laser": "static_laser", "inkjet": "static_inkjet"}.get(
        p.get("technology") or ""
    )
    if p.get("ink_tank"):
        tech = "static_ink_tank"
    features = [
        lang.t(f"static_{field}")
        for field in ("duplex_print", "duplex_scan")
        if p.get(field)
    ]
    if p.get("ppm_black"):
        features.append(lang.t("static_ppm", n=lang.number(p["ppm_black"])))
    if p.get("max_paper"):
        features.append(lang.t("static_paper", size=p["max_paper"]))
    features += [
        n for n, k in (("Wi-Fi", "wifi"), ("Ethernet", "ethernet")) if p.get(k)
    ]
    text = lang.t(
        "static_summary",
        model=f"{p['brand']} {p['code']}" if p.get("code") else p["name"],
        colour=lang.t("static_colour" if p.get("color") else "static_mono"),
        tech=lang.t(tech) if tech else "",
        kind=lang.t(kind),
        features=lang.t("static_features", list=lang.join(features))
        if features
        else "",
    )
    # an unknown technology leaves a gap in the sentence
    return re.sub(r"\s+([,.])", r"\1", re.sub(r",\s*,", ",", re.sub(r"\s+", " ", text)))


def sold_in(countries: list[str], lang: Lang) -> str:
    if not countries:
        return ""
    if len(countries) <= COUNTRIES_NAMED:
        return " " + lang.t("static_sold_in", list=lang.join(countries))
    return " " + lang.t("static_sold_in_n", n=len(countries))


def model_page(
    p: dict[str, Any],
    detail: dict[str, Any],
    site: Catalogue,
    lang: Lang,
    rows: list[str],
) -> str:
    path = site.paths[p["id"]]
    brand = p["brand"]
    countries = sorted(lang.country(m) for m in p.get("markets") or [])
    own = [c for c in detail.get("consumables", []) if c.get("own") is not False]
    title = lang.t("static_model_title", name=p["name"])
    description = summary(p, lang) + sold_in(countries, lang)
    codes = list(dict.fromkeys(c["code"] for c in own if c.get("code")))
    if codes:
        shown = codes[:SUPPLIES_SHOWN]
        if len(codes) > SUPPLIES_SHOWN:
            shown.append(lang.t("static_more", n=len(codes) - SUPPLIES_SHOWN))
        description += " " + lang.t("static_supplies", codes=lang.join(shown))
    ld: dict[str, Any] = {
        "@context": "https://schema.org",
        "@type": "Product",
        "name": p["name"],
        "brand": {"@type": "Brand", "name": brand},
        "mpn": p.get("code"),
        "category": "Printers",
        "description": summary(p, lang),
        "url": f"{SITE_URL}{lang.prefix}{path}",
    }
    if p.get("image"):
        ld["image"] = p["image"]
    specs = "".join(
        f'<tr><th scope="row">{escape(lang.t(k))}</th>'
        f"<td>{escape(spec_value(k, p[k], lang))}</td></tr>"
        for k in rows
        if p.get(k) is not None
    )
    supplies = (
        "<ul>" + "".join(supply_line(c, lang) for c in own) + "</ul>"
        if own
        else f'<p class="muted">{escape(lang.t("supplies_none"))}</p>'
    )
    checked = lang.t("static_model_data") + refreshed(lang, site.updated)
    alt = escape(p["name"], quote=True)
    image = (
        f'<img src="{escape(p["image"], quote=True)}" alt="{alt}"'
        ' width="240" height="180" loading="lazy">'
        if p.get("image")
        else ""
    )
    links = [
        (
            f'<a href="{lang.app}#q={quote(p.get("code") or p["name"])}&amp;year=all">'
            f"{escape(lang.t('static_compare'))}</a>"
        )
    ]
    if p.get("url"):
        url = escape(p["url"], quote=True)
        links.append(
            f'<a href="{url}" rel="nofollow">{escape(lang.t("static_data_sheet"))}</a>'
        )
    crumbs = (
        f'<a href="{lang.app}">{NAME}</a> &rsaquo; '
        f'<a href="../brands/{slug(brand)}.html">'
        f"{escape(lang.t('static_brand_h1', brand=brand))}</a>"
    )
    body = f"""<main class="wrap static">
<p>{crumbs}</p>
<div class="detail-head">{image}<div>
<h1>{escape(p["name"])}</h1>
<p>{escape(description)}</p>
<p>{" · ".join(links)}</p>
</div></div>
<h2>{escape(lang.t("supplies"))}</h2>
{supplies}
<h2>{escape(lang.t("sold_in"))}</h2>
<p>{escape(", ".join(countries)) or "—"}</p>
<h2>{escape(lang.t("static_specs"))}</h2>
<table class="specs">{specs}</table>
<p class="muted">{escape(checked)}</p>
{language_links(path, lang, site.langs, site.names)}
</main>"""
    head = Head(title, description, path, ld, p.get("image"))
    return page(head, body, lang, site.langs)


def urlset(urls: list[str], updated: str | None) -> str:
    lastmod = f"<lastmod>{updated}</lastmod>" if updated else ""
    entries = "\n".join(f"  <url><loc>{u}</loc>{lastmod}</url>" for u in urls)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{entries}\n</urlset>\n"
    )


def sitemaps(site: Catalogue) -> dict[str, str]:
    """One sitemap per language (a file holds 50,000 URLs at most), and the index."""
    files: dict[str, str] = {}
    for lang in site.langs:
        base = f"{SITE_URL}{lang.prefix}"
        urls = (
            ([SITE_URL] if lang.code == "en" else [])
            + [f"{base}brands/{slug(b)}.html" for b in site.by_brand]
            + [f"{base}{path}" for path in site.paths.values()]
        )
        files[f"sitemap-{lang.code}.xml"] = urlset(urls, site.updated)
    lastmod = f"<lastmod>{site.updated}</lastmod>" if site.updated else ""
    entries = "\n".join(
        f"  <sitemap><loc>{SITE_URL}{name}</loc>{lastmod}</sitemap>" for name in files
    )
    files["sitemap.xml"] = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{entries}\n</sitemapindex>\n"
    )
    return files


def write(out: Path, site: dict[str, Any], details: dict[str, dict]) -> None:
    """Write the crawlers' files; ``site`` holds the full records, not the lean."""
    printers = site["printers"]
    names = languages()
    by_brand = brands(printers)
    catalogue = Catalogue(
        by_brand=by_brand,
        paths=model_paths(by_brand),
        updated=site.get("updated"),
        langs=[Lang.load(code) for code in names],
        names=names,
    )
    rows = spec_rows()
    total = len(printers)

    index = out / "index.html"
    text = index.read_text(encoding="utf-8")
    head = HEAD.format(
        url=SITE_URL,
        name=NAME,
        description=escape(DESCRIPTION, quote=True),
        ld=json.dumps(
            website_ld(catalogue.updated, total, list(names)), ensure_ascii=False
        ),
    )
    text = text.replace("</head>", head + "</head>", 1)
    text = text.replace(
        '<p id="brand-pages"></p>',
        f'<p id="brand-pages">{brand_links(by_brand, "brands/")}</p>',
        1,
    )
    index.write_text(text, encoding="utf-8")

    for lang in catalogue.langs:
        folder = out / lang.prefix
        (folder / "brands").mkdir(parents=True, exist_ok=True)
        (folder / "models").mkdir(exist_ok=True)
        for brand, models in by_brand.items():
            (folder / "brands" / f"{slug(brand)}.html").write_text(
                brand_page(brand, models, catalogue, lang), encoding="utf-8"
            )
            for p in models:
                html = model_page(p, details.get(p["id"], {}), catalogue, lang, rows)
                (folder / catalogue.paths[p["id"]]).write_text(html, encoding="utf-8")
    for name, xml in sitemaps(catalogue).items():
        (out / name).write_text(xml, encoding="utf-8")
    (out / "llms.txt").write_text(llms_txt(catalogue, total), encoding="utf-8")
