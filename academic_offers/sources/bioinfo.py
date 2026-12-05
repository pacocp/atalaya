"""Bioinformatics job boards: INB/ELIXIR-ES and SEBiBC.

INB (https://inb-elixir.es/jobs) is a Drupal table (job, institution, tags, deadline) sorted by
deadline, newest first, and paged with `?page=N`. We stop at the first page whose rows have all
closed.

SEBiBC (https://www.sebibc.es/ofertas/) runs the JobBoardWP plugin. The list page is filled by
JavaScript, but WordPress publishes the same posts through its public REST API
(`/wp-json/wp/v2/jb-job`), with title, date and job-type terms. Company and location only appear on
each job's page. Posts carry no deadline field and the board keeps closed offers published, so we
look for a deadline in the text and otherwise estimate one ASSUMED_OPEN_DAYS after posting.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import logging
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..dates import date_after
from ..http import fetch
from ..models import Offer
from ..spain import university
from .centres import DEADLINE_WORDS

log = logging.getLogger(__name__)

INB_LIST = "https://inb-elixir.es/jobs"
INB_MAX_PAGES = 10

SEBIBC_BASE = "https://www.sebibc.es"
SEBIBC_API = f"{SEBIBC_BASE}/wp-json/wp/v2/jb-job?per_page=100&page={{page}}"
SEBIBC_TYPES = {  # jb-job-type term slug (from class_list) → label shown on the site
    "part-time": "A tiempo parcial", "doctorando": "Doctorando", "graduado": "Graduado",
    "indefinido": "Indefinido", "postdoc": "Postdoc", "practicas": "Prácticas", "tecnico": "Técnico",
    "temporal": "Temporal", "tfg": "TFG", "tfm": "TFM", "voluntariado": "Voluntariado",
}
SEBIBC_SKIP_TYPES = {"tfg", "tfm", "voluntariado", "practicas"}  # student projects, not jobs
ASSUMED_OPEN_DAYS = 45

CITIES = {  # location keyword → Comunidad autónoma, when the institution name doesn't give it
    "Madrid": "Madrid", "Barcelona": "Cataluña", "Girona": "Cataluña", "Tarragona": "Cataluña",
    "Lleida": "Cataluña", "Sabadell": "Cataluña", "Valencia": "Comunitat Valenciana",
    "València": "Comunitat Valenciana", "Alicante": "Comunitat Valenciana", "Sevilla": "Andalucía",
    "Granada": "Andalucía", "Málaga": "Andalucía", "Córdoba": "Andalucía", "Bilbao": "País Vasco",
    "San Sebastián": "País Vasco", "Donostia": "País Vasco", "Santiago de Compostela": "Galicia",
    "Vigo": "Galicia", "A Coruña": "Galicia", "Zaragoza": "Aragón", "Santander": "Cantabria",
    "Oviedo": "Asturias", "Salamanca": "Castilla y León", "Valladolid": "Castilla y León",
    "Pamplona": "Navarra", "Murcia": "Región de Murcia", "Palma": "Illes Balears",
    "Logroño": "La Rioja", "Las Palmas": "Canarias", "Tenerife": "Canarias", "Catalunya": "Cataluña",
}

_DMY = re.compile(r"(\d{2})-(\d{2})-(20\d\d)")


def _region(*texts: str) -> str:
    for text in filter(None, texts):
        if region := university(text)[1]:
            return region
        if city := next((c for c in CITIES if c in text), None):
            return CITIES[city]
    return ""


# ---------- INB / ELIXIR-ES ----------

def inb_parse(page_html: str, today: dt.date) -> tuple[list[Offer], bool]:
    """Offers still open on one list page, and whether the page had any open row."""
    soup = BeautifulSoup(page_html, "html.parser")
    offers, any_open = [], False
    for tr in soup.select("table tbody tr"):
        a = tr.select_one("td.views-field-title a[href]")
        if not a:
            continue
        cell = lambda name: (tr.select_one(f"td.views-field-field-job-{name}") or BeautifulSoup("", "html.parser")
                             ).get_text(" ", strip=True)
        deadline = None
        if m := _DMY.search(cell("date-limit")):
            deadline = f"{m[3]}-{m[2]}-{m[1]}"
        if deadline and deadline < today.isoformat():
            continue
        any_open = True
        institution = cell("institution")
        tags = " ".join(cell("tags").replace(" ,", ",").split())
        offers.append(Offer(
            source="inb", kind="position", title=" ".join(a.get_text(" ", strip=True).split()),
            url=urljoin(INB_LIST, a["href"]), institution=institution, region=_region(institution),
            area_raw="Bioinformatics", deadline=deadline,
            notes=" · ".join(x for x in ("Via INB/ELIXIR-ES", tags and f"Tags: {tags}") if x),
        ))
    return offers, any_open


def inb(today: dt.date) -> list[Offer]:
    offers, seen = [], set()
    for page in range(INB_MAX_PAGES):
        found, any_open = inb_parse(fetch(f"{INB_LIST}?page={page}" if page else INB_LIST), today)
        for o in found:
            if o.url not in seen:
                seen.add(o.url)
                offers.append(o)
        if not any_open:
            break  # sorted by deadline: everything after this has closed
    return offers


# ---------- SEBiBC ----------

def sebibc_detail(page_html: str) -> dict:
    soup = BeautifulSoup(page_html, "html.parser")
    text = lambda sel: (el.get_text(" ", strip=True) if (el := soup.select_one(sel)) else "")
    content = text(".jb-job-content") + " " + text(".jb-job-footer")
    return {"company": text(".jb-job-company-name"), "location": text(".jb-job-location"),
            "mode": text(".jb-job-cat"), "deadline": date_after(content, DEADLINE_WORDS)}


def sebibc_parse(items: list[dict]) -> list[dict]:
    """Job-like posts from the REST feed (student projects skipped), before the detail-page lookup."""
    out = []
    for it in items:
        title = " ".join(html.unescape(BeautifulSoup((it.get("title") or {}).get("rendered", ""),
                                                     "html.parser").get_text(" ")).split())
        link, published = it.get("link"), (it.get("date") or "")[:10] or None
        if not title or not link or it.get("status", "publish") != "publish":
            continue
        types = [c.removeprefix("jb-job-type-") for c in it.get("class_list", []) if c.startswith("jb-job-type-")]
        if types and all(t in SEBIBC_SKIP_TYPES for t in types):
            continue
        out.append({"title": title, "url": link, "published": published,
                    "types": [SEBIBC_TYPES.get(t, t) for t in types]})
    return out


def sebibc(today: dt.date) -> list[Offer]:
    items = []
    for page in range(1, 6):
        batch = json.loads(fetch(SEBIBC_API.format(page=page)) or "[]")
        items.extend(batch)
        if len(batch) < 100:
            break
    offers = []
    for it in sebibc_parse(items):
        try:
            d = sebibc_detail(fetch(it["url"]))
        except Exception as e:
            log.info("sebibc detail %s: %s", it["url"], e)
            d = {"company": "", "location": "", "mode": "", "deadline": None}
        deadline, estimated = d["deadline"], False
        if not deadline and it["published"]:
            deadline = (dt.date.fromisoformat(it["published"]) + dt.timedelta(days=ASSUMED_OPEN_DAYS)).isoformat()
            estimated = True
        if deadline and deadline < today.isoformat():
            continue
        offers.append(Offer(
            source="sebibc", kind="position", title=it["title"], url=it["url"],
            institution=d["company"], region=_region(d["company"], d["location"]),
            position_type=", ".join(it["types"]), area_raw="Bioinformatics", published=it["published"],
            deadline=deadline, deadline_estimated=estimated,
            notes=" · ".join(x for x in (d["location"], d["mode"], "Via SEBiBC") if x),
        ))
    return offers
