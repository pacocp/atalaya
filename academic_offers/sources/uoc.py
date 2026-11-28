"""UOC (Universitat Oberta de Catalunya) – "Personal propi" job board, https://selection.uoc.edu/web/offersjob/offers.aspx?y=PP

The list page is filled by JavaScript from a JSON handler (`/utils/joboffershandler.ashx`), paged with
`p=` and filtered by vacancy type with `v=`. We ask for the academic vacancy types only and skip
management staff and internships. Titles come in Catalan; the registration period
("Període d'Inscripció: 16/11/2026 - 30/11/2026") gives the publication date and the deadline.
"""
from __future__ import annotations

import json
import logging
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..http import fetch
from ..models import Offer

log = logging.getLogger(__name__)

BASE = "https://selection.uoc.edu"
LIST_PAGE = f"{BASE}/web/offersjob/offers.aspx?y=PP"
HANDLER = f"{BASE}/utils/joboffershandler.ashx?p={{page}}&v={{vacancy}}&y=PP"
INSTITUTION = "UOC – Universitat Oberta de Catalunya"
VACANCY_TYPES = {  # cmbVacancyType values on the list page
    "60399": "Personal docent investigador",
    "60400": "Personal investigador",
    "60398": "Personal associat",
}
MAX_PAGES = 20  # the handler returns ~6 offers a page; an empty page means the end

_PERIOD = re.compile(r"(\d{2})/(\d{2})/(20\d\d)\s*-\s*(\d{2})/(\d{2})/(20\d\d)")
_AREA = re.compile(r"[àa]mbit (?:de (?:la |les |l[’'])?|d[’'])(.+?)(?:,\s*(?:en|als|a|del)\s|\s*\(|$)", re.I)


def _iso(d: str, m: str, y: str) -> str:
    return f"{y}-{m}-{d}"


def parse(items: list[dict], vacancy: str) -> list[Offer]:
    offers = []
    for it in items:
        title = " ".join((it.get("Title") or "").split())
        href = it.get("MoreInfoUrl")
        if not title or not href:
            continue
        published = deadline = None
        if m := _PERIOD.search(it.get("Date") or ""):
            published, deadline = _iso(*m.groups()[:3]), _iso(*m.groups()[3:])
        area = _AREA.search(title)
        location = BeautifulSoup(it.get("Location") or "", "html.parser").get_text(" ", strip=True)
        offers.append(Offer(
            source="uoc", kind="position", title=title, url=urljoin(BASE, href),
            institution=INSTITUTION, region="Cataluña", position_type=VACANCY_TYPES[vacancy],
            area_raw=area.group(1).strip() if area else "", published=published, deadline=deadline,
            notes=" · ".join(x for x in (location.replace("\xa0", " ").strip(), "Online university") if x),
        ))
    return offers


def scrape() -> list[Offer]:
    offers, seen = [], set()
    for vacancy in VACANCY_TYPES:
        for page in range(1, MAX_PAGES + 1):
            items = json.loads(fetch(HANDLER.format(page=page, vacancy=vacancy)) or "[]")
            if not items:
                break
            for o in parse(items, vacancy):
                if o.url not in seen:
                    seen.add(o.url)
                    offers.append(o)
    return offers
