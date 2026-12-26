"""UPNA (Universidad Pública de Navarra) – Sede electrónica, "Convocatorias PDI",
https://www.unavarra.es/sede/tablon-electronico/empleo-publico/convocatorias-pdi

The board has tabs chosen with `opcion=`: the default lists faculty calls (Ayudante Doctor, Asociado,
Titular, Permanente Laboral, Sustituto), `opcion=3` project research contracts and `opcion=4`
"Investigador Doctor". Each <li> carries the publication date (`span.fecha`), a link to the call and a
"Plazo de presentación…" line, e.g. "del 10 al 23 de diciembre (ambos incluidos)" (no year) or
"del 21/12/2026 al 05/01/2027". The deadline is the last date of that line. The first page of each tab
holds the ten newest calls, which is enough since application windows last a few weeks.
"""
from __future__ import annotations

import datetime as dt
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..dates import MONTHS, first_date
from ..http import fetch
from ..models import Offer

BASE = "https://www.unavarra.es/sede/tablon-electronico/empleo-publico/convocatorias-pdi"
INSTITUTION = "Universidad Pública de Navarra"
TABS = {"": "Profesorado", "?opcion=3": "Personal investigador de proyecto", "?opcion=4": "Investigador/a Doctor/a"}
SKIP = re.compile(r"promoci[óo]n interna|oferta p[úu]blica de empleo", re.I)  # internal promotion, staffing plans

_M = "|".join(MONTHS)
_DATE = re.compile(rf"(\d{{1,2}})/(\d{{1,2}})/(20\d\d)|(\d{{1,2}})\s+de\s+({_M})(?:\s+(?:de\s+)?(20\d\d))?", re.I)


def deadline_from(plazo: str, published: str | None) -> str | None:
    """Last date in a 'Plazo de presentación' line. A missing year is the next one stated in the line,
    else the publication year, moved on a year if that would put the deadline before publication."""
    found = list(_DATE.finditer(plazo))
    if not found:
        return None
    m = found[-1]
    try:
        if m[1]:
            return dt.date(int(m[3]), int(m[2]), int(m[1])).isoformat()
        year = m[6] or (published or "")[:4]
        if not year:
            return None
        d = dt.date(int(year), MONTHS[m[5].lower()], int(m[4]))
    except ValueError:
        return None
    if not m[6] and published and d.isoformat() < published:
        d = d.replace(year=d.year + 1)
    return d.isoformat()


def _stage(tab: str, title: str) -> str:
    if tab == "Profesorado":
        return ""  # classify.py reads Ayudante Doctor, Titular… from the title
    if re.search(r"doctor", title, re.I):
        return "Postdoc"
    return "Technical & research support"  # Ayudante / Colaborador/a de proyecto: graduates on a project


def parse(html: str, tab: str, today: dt.date) -> list[Offer]:
    soup = BeautifulSoup(html, "html.parser")
    offers = []
    for li in soup.find_all("li"):
        a = li.find("a", href=re.compile(r"contentId=\d+"))
        if not a:
            continue
        title = " ".join(a.get_text(" ").split())
        if not title or SKIP.search(title):
            continue
        fecha = li.find(class_="fecha")
        published = first_date(fecha.get_text(" ")) if fecha else None
        plazo = " ".join(p.get_text(" ") for p in li.find_all("p") if re.search(r"plazo", p.get_text(), re.I))
        deadline = deadline_from(" ".join(plazo.split()), published)
        if deadline and deadline < today.isoformat():
            continue
        if not deadline and published and published < (today - dt.timedelta(days=30)).isoformat():
            continue  # no deadline stated and too old to still be open
        offers.append(Offer(
            source="upna", kind="position", title=title, url=urljoin(BASE, a["href"]).replace("http://", "https://", 1),
            institution=INSTITUTION, region="Navarra", position_type=tab, stage=_stage(tab, title),
            published=published, deadline=deadline,
            notes="Varias áreas: ver convocatoria." if re.search(r"concurso|plazas", title, re.I) else "",
        ))
    return offers


def scrape(today: dt.date) -> list[Offer]:
    offers, seen = [], set()
    for query, tab in TABS.items():
        for o in parse(fetch(BASE + query), tab, today):
            if o.url not in seen:
                seen.add(o.url)
                offers.append(o)
    return offers
