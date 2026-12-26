"""Offline tests: parsing rules on small, real-shaped snippets. No network."""
import datetime as dt
import json
import unittest
from unittest import mock

from academic_offers.classify import classify
from academic_offers.dates import date_after, first_date
from academic_offers.models import Offer
from academic_offers.sources import boe
from academic_offers.spain import add_days, easter, university

NOTICE = """<documento><texto><p>Resolución ... El plazo de presentación de solicitudes será de quince días hábiles,
contados a partir del día siguiente a la publicación.</p><p>ANEXO I Cuerpo de Profesores Titulares de Universidad
Plaza número: 152/2026. Área/especialidad de conocimiento: Física Aplicada. Departamento: Física.
Cuerpo: Catedrático/a de Universidad. Área de conocimiento: «Filología Inglesa». Departamento: Filología.</p>
<p>ANEXO II Comisión de Selección Área de conocimiento: Física Aplicada. Presidente Titular: Don X.</p></texto></documento>"""

ITEM = {"titulo": "Resolución de 6 de noviembre de 2026, de la Universidad de Murcia, por la que se convoca "
                  "concurso de acceso a plazas de cuerpos docentes universitarios.",
        "identificador": "BOE-A-TEST", "url_xml": "x", "url_html": "https://boe.es/x",
        "url_pdf": {"texto": "https://boe.es/x.pdf"}}


ITEM_HTML_URL = "https://www.boe.es/diario_boe/txt.php?id=BOE-A-TEST"


class BoeTests(unittest.TestCase):
    def test_splits_notice_into_areas_and_ignores_committee(self):
        with mock.patch.object(boe, "fetch", return_value=NOTICE):
            offers = boe.parse_notice(ITEM, dt.date(2026, 11, 16), "UNIVERSIDADES")
        got = {(o.area_raw, o.position_type, o.n_posts) for o in offers}
        self.assertEqual(got, {("Física Aplicada", "Profesor/a Titular de Universidad", 1),
                               ("Filología Inglesa", "Catedrático/a de Universidad", 1)})
        self.assertEqual(offers[0].region, "Región de Murcia")
        self.assertEqual(offers[0].deadline, "2026-12-07")  # 15 días hábiles, skipping 6 and 8 Dec
        self.assertTrue(offers[0].deadline_estimated)

    def test_title_filter(self):
        keep = "…por la que se convoca concurso de acceso a plazas de cuerpos docentes universitarios."
        drop = "…por la que se corrigen errores en la de 4 de noviembre, por la que se convoca concurso de acceso a plazas de cuerpos docentes universitarios."
        self.assertTrue(boe.KEEP.search(keep) and not boe.DROP.search(keep))
        self.assertTrue(boe.DROP.search(drop))

    def test_rejects_boilerplate_areas(self):
        for junk in ["y Departamento, así como su número", "Presidente Titular", "G032/D13262 Profesor",
                     "Universidad de Salamanca", "Área Asistencial Categoría"]:
            self.assertFalse(boe._looks_like_area(junk), junk)
        self.assertTrue(boe._looks_like_area("Ingeniería de Sistemas y Automática"))


class RobotsTests(unittest.TestCase):
    def test_boe_notice_url_is_allowed_by_boe_robots(self):
        """BOE disallows xml.php; we must read notices through txt.php (regression: 0 BOE items on GitHub)."""
        from urllib.robotparser import RobotFileParser
        rp = RobotFileParser()
        rp.parse(["User-agent: *", "Disallow: /diario_boe/xml.php?", "Disallow: /diario_boe/txt.php?*lang=en"])
        self.assertFalse(rp.can_fetch("AtalayaBot", "https://www.boe.es/diario_boe/xml.php?id=BOE-A-1"))
        self.assertTrue(rp.can_fetch("AtalayaBot", ITEM_HTML_URL))
        fetched = []
        with mock.patch.object(boe, "fetch", side_effect=lambda url, **k: fetched.append(url) or NOTICE):
            boe.parse_notice({**ITEM, "url_html": ITEM_HTML_URL}, dt.date(2026, 11, 16), "UNIVERSIDADES")
        self.assertEqual(fetched, [ITEM_HTML_URL])


class StoreTests(unittest.TestCase):
    def test_latest_run_wins_regardless_of_where_it_ran(self):
        """Regression: a laptop run stored in Madrid time looked 'newer' than a later GitHub run in UTC."""
        import sqlite3, tempfile, os
        from academic_offers import store
        with tempfile.TemporaryDirectory() as d:
            db = store.connect(os.path.join(d, "t.db"))
            a = Offer(source="crg", kind="position", title="Postdoc A", url="u1")
            b = Offer(source="crg", kind="position", title="Postdoc B", url="u2")
            with mock.patch("academic_offers.store.dt") as m:
                m.timezone, m.date = dt.timezone, dt.date
                m.datetime.now.return_value = dt.datetime(2026, 11, 27, 10, 17, tzinfo=dt.timezone.utc)
                store.save(db, {"crg": [a]}, dt.date(2026, 11, 27))
                m.datetime.now.return_value = dt.datetime(2026, 11, 27, 11, 1, tzinfo=dt.timezone.utc)
                store.save(db, {"crg": [a, b]}, dt.date(2026, 11, 27))
            titles = {o["title"] for o in store.current(db, dt.date(2026, 11, 27))}
            self.assertEqual(titles, {"Postdoc A", "Postdoc B"})


class SpainTests(unittest.TestCase):
    def test_easter(self):
        self.assertEqual(easter(2026), dt.date(2026, 4, 5))
        self.assertEqual(easter(2027), dt.date(2027, 3, 28))

    def test_business_days_with_regional_holidays(self):
        # 10 días hábiles from Thu 26 Feb 2026: Andalucía skips its 28 Feb (a Saturday anyway) → 12 Mar
        self.assertEqual(add_days(dt.date(2026, 2, 26), 10, True, "Andalucía"), dt.date(2026, 3, 12))
        # Catalonia: 24 June is a holiday there, not in Madrid
        self.assertEqual(add_days(dt.date(2026, 6, 22), 2, True, "Cataluña"), dt.date(2026, 6, 25))
        self.assertEqual(add_days(dt.date(2026, 6, 22), 2, True, "Madrid"), dt.date(2026, 6, 24))

    def test_natural_days_roll_to_next_working_day(self):
        self.assertEqual(add_days(dt.date(2026, 11, 26), 20, False), dt.date(2026, 12, 16))
        self.assertEqual(add_days(dt.date(2026, 11, 28), 8, False), dt.date(2026, 12, 7))  # 6 Dec is Sunday

    def test_university_lookup(self):
        self.assertEqual(university("de la Universitat Politècnica de València"),
                         ("Universitat Politècnica de València", "Comunitat Valenciana"))


class DateTests(unittest.TestCase):
    def test_formats(self):
        self.assertEqual(first_date("Fin de la oferta: 03/12/2026 23:59"), "2026-12-03")
        self.assertEqual(first_date("hasta el 3 de diciembre de 2026"), "2026-12-03")
        self.assertEqual(first_date("by December 3 rd , 2026."), "2026-12-03")
        self.assertEqual(first_date("Deadline: 10th September 2026."), "2026-09-10")
        self.assertEqual(date_after("Published 01/11/2026. Deadline for applications : 10/12/2026", "deadline"),
                         "2026-12-10")


class CsicTests(unittest.TestCase):
    def test_window_rule_becomes_deadline(self):
        from academic_offers.sources import csic
        # 10 días hábiles from 22 Oct 2026 in Madrid: 23,26,27,28,29,30 Oct, 2,3,4,5 Nov (1 Nov is a Sunday)
        self.assertEqual(csic._deadline("10 días hábiles a partir del siguiente al 22-10-2026"), "2026-11-05")
        self.assertEqual(csic._deadline("Hasta el 15/12/2026"), "2026-12-15")


class UocTests(unittest.TestCase):
    ITEMS = [{"Title": "Professor/a de l’àmbit de Personalitat, Avaluació i Tractaments Psicològics (PATRA), en els Estudis de Psicologia",
              "Location": "", "Date": "Període d'Inscripció: 16/11/2026 - 30/11/2026",
              "MoreInfoUrl": "/web/offersjob/offerdetails.aspx?offerID=7A6B"},
             {"Title": "Contracte predoctoral FPI. Projecte “ARISE” del grup de recerca AIWELL (4 anys)",
              "Location": "<span class='bi bi-geo-alt-fill'></span>&nbsp;Barcelona",
              "Date": "Període d'Inscripció: 17/11/2026 - 18/01/2027", "MoreInfoUrl": "/web/offersjob/offerdetails.aspx?offerID=7589"},
             {"Title": "", "MoreInfoUrl": "/x"}]

    def test_feed_to_offers(self):
        from academic_offers.sources import uoc
        pages = {1: json.dumps(self.ITEMS), 2: "[]"}
        with mock.patch.object(uoc, "fetch", side_effect=lambda url: pages[int(url.split("p=")[1].split("&")[0])]
                               if "v=60399" in url else "[]"):
            offers = [classify(o) for o in uoc.scrape()]
        self.assertEqual(len(offers), 2)
        prof, predoc = offers
        self.assertEqual(prof.url, "https://selection.uoc.edu/web/offersjob/offerdetails.aspx?offerID=7A6B")
        self.assertEqual((prof.published, prof.deadline), ("2026-11-16", "2026-11-30"))
        self.assertEqual(prof.area_raw, "Personalitat, Avaluació i Tractaments Psicològics")
        self.assertEqual(prof.subfield, "Psychology")
        self.assertEqual((predoc.deadline, predoc.stage), ("2027-01-18", "PhD / predoc"))
        self.assertTrue(predoc.notes.startswith("Barcelona"))


class BioinfoTests(unittest.TestCase):
    INB_ROW = """<tr><td class="views-field views-field-title"><p><a href="/jobs/{slug}">{title}</a></p></td>
      <td class="views-field views-field-field-job-institution">{inst}   </td>
      <td class="views-field views-field-field-job-tags">{tags}</td>
      <td class="views-field views-field-field-job-date-limit is-active">{dl}   </td></tr>"""

    def test_inb_rows(self):
        from academic_offers.sources import bioinfo
        rows = [dict(slug="predoc", title="Predoctoral research position at the Cardiac Epigenetics Group",
                     inst="Institute of Biomedicine and Biotechnology of Cantabria (IBBTEC)", tags=" ", dl="31-12-2026"),
                dict(slug="rdm", title="Research Data Manager", inst="Barcelona Supercomputing Center (BSC)",
                     tags="INB\n,\nELIXIR", dl="31-10-2026")]
        page = "<table><tbody>" + "".join(self.INB_ROW.format(**r) for r in rows) + "</tbody></table>"
        offers, any_open = bioinfo.inb_parse(page, dt.date(2026, 12, 5))
        self.assertTrue(any_open)
        self.assertEqual(len(offers), 1)  # the BSC one has closed
        o = classify(offers[0])
        self.assertEqual(o.url, "https://inb-elixir.es/jobs/predoc")
        self.assertEqual((o.deadline, o.region, o.stage), ("2026-12-31", "Cantabria", "PhD / predoc"))
        _, any_open = bioinfo.inb_parse(page.replace("31-12-2026", "01-12-2026"), dt.date(2026, 12, 5))
        self.assertFalse(any_open)

    def test_sebibc(self):
        from academic_offers.sources import bioinfo
        items = [{"title": {"rendered": "Postdoc position &#8211; Cancer genomics"}, "status": "publish",
                  "date": "2026-11-30T12:40:35", "link": "https://www.sebibc.es/job/postdoc/",
                  "class_list": ["post-1", "jb-job", "jb-job-type-postdoc", "jb-job-category-presencial"]},
                 {"title": {"rendered": "Old offer"}, "status": "publish", "date": "2026-09-01T10:00:00",
                  "link": "https://www.sebibc.es/job/old/", "class_list": ["jb-job-type-temporal"]},
                 {"title": {"rendered": "TFM en genómica"}, "status": "publish", "date": "2026-11-30T10:00:00",
                  "link": "https://www.sebibc.es/job/tfm/", "class_list": ["jb-job-type-tfm"]}]
        detail = """<div class="jb-job-location">Barcelona, Spain</div><div class="jb-job-cat">Híbrida</div>
          <div class="jb-job-company-name">Barcelona Supercomputing Center (BSC)</div>
          <div class="jb-job-content">We are hiring. Deadline: 15 January 2027.</div>"""
        pages = {bioinfo.SEBIBC_API.format(page=1): json.dumps(items)}
        with mock.patch.object(bioinfo, "fetch", side_effect=lambda url: pages.get(url, detail.replace(
                "Deadline: 15 January 2027.", "") if "old" in url else detail)):
            offers = [classify(o) for o in bioinfo.sebibc(dt.date(2026, 12, 5))]
        self.assertEqual(len(offers), 1)  # old one past its estimated deadline, TFM skipped
        o = offers[0]
        self.assertEqual(o.title, "Postdoc position – Cancer genomics")
        self.assertEqual((o.institution, o.region, o.stage), ("Barcelona Supercomputing Center (BSC)", "Cataluña", "Postdoc"))
        self.assertEqual((o.published, o.deadline, o.deadline_estimated), ("2026-11-30", "2027-01-15", False))

    def test_sebibc_estimated_deadline(self):
        from academic_offers.sources import bioinfo
        items = [{"title": {"rendered": "Bioinformatician"}, "date": "2026-11-16T10:00:00",
                  "link": "https://www.sebibc.es/job/b/", "class_list": ["jb-job-type-doctorando"]}]
        with mock.patch.object(bioinfo, "fetch", side_effect=lambda url: json.dumps(items) if "wp-json" in url
                               else '<div class="jb-job-location">Salamanca</div>'):
            o = classify(bioinfo.sebibc(dt.date(2026, 12, 5))[0])
        self.assertEqual((o.deadline, o.deadline_estimated, o.region, o.stage),
                         ("2026-12-31", True, "Castilla y León", "PhD / predoc"))


class ClassifyTests(unittest.TestCase):
    def check(self, area, field, sub):
        o = classify(Offer(source="t", kind="position", title=f"Plaza – {area}", url="u", area_raw=area))
        self.assertEqual((o.field, o.subfield), (field, sub), area)

    def test_overlapping_keywords(self):
        self.check("Educación Física y Deportiva", "Social Sciences", "Education")
        self.check("Bioinformatics", "Life & Health Sciences", "Biology & Biomedicine")
        self.check("Biología Computacional", "Life & Health Sciences", "Biology & Biomedicine")
        self.check("Ciencias de la Computación e Inteligencia Artificial", "Physical Sciences & Engineering", "Computer Science & AI")
        self.check("Química Física", "Physical Sciences & Engineering", "Chemistry")
        self.check("Física Atómica, Molecular y Nuclear", "Physical Sciences & Engineering", "Physics & Photonics")
        self.check("Fundamentos del Análisis Económico", "Social Sciences", "Economics & Business")
        self.check("Psicología Evolutiva y de la Educación", "Social Sciences", "Psychology")
        self.check("Medicina y Cirugía Animal", "Life & Health Sciences", "Agriculture, Food & Veterinary")
        self.check("Lenguajes y Sistemas Informáticos", "Physical Sciences & Engineering", "Computer Science & AI")

    def test_stage(self):
        o = classify(Offer(source="t", kind="position", title="Postdoctoral researcher in Molecular Biology", url="u"))
        self.assertEqual(o.stage, "Postdoc")


class UpnaTests(unittest.TestCase):
    LI = """<li><span class="fecha">{fecha}</span>
        <a href="http://www.unavarra.es/sede/tablon-electronico/empleo-publico/convocatorias-pdi?contentId={cid}">{title}</a>
        <p>Plazo de presentaci&oacute;n de solicitudes: {plazo}</p></li>"""

    def _page(self, *rows):
        return "<ul>" + "".join(self.LI.format(fecha=f, cid=i, title=t, plazo=p) for i, (f, t, p) in enumerate(rows)) + "</ul>"

    def test_deadlines_with_and_without_year(self):
        from academic_offers.sources.upna import deadline_from
        self.assertEqual(deadline_from("del 10 al 23 de diciembre (ambos incluidos)", "2026-12-09"), "2026-12-23")
        self.assertEqual(deadline_from("del 28 de diciembre al 8 de enero", "2026-12-27"), "2027-01-08")
        self.assertEqual(deadline_from("desde el día 23 de noviembre de 2026 hasta el día 8 de enero de 2027", "2026-11-23"), "2027-01-08")
        self.assertEqual(deadline_from("del 10 al 23 de septiembre de 2026 (ambos inclusive)", "2026-09-09"), "2026-09-23")
        self.assertEqual(deadline_from("del 21/12/2026 al 05/01/2027", "2026-12-18"), "2027-01-05")

    def test_list_to_offers(self):
        from academic_offers.sources import upna
        page = self._page(
            ("Lunes 23 de noviembre de 2026", "Concurso de acceso de 4 plazas de Profesor Titular de Universidad",
             "desde el día 23 de noviembre de 2026 hasta el día 8 de enero de 2027"),
            ("Martes 20 de octubre de 2026", "Concurso de acceso de 2 plazas de Profesor/a Permanente Laboral",
             "del 21 de octubre al 02 de diciembre de 2026 (incluidos)"),
            ("Martes 12 de mayo de 2026", "Convocatoria de concurso de méritos para la promoción interna a 19 plazas de CU",
             "desde el día 13 de mayo al 23 de junio de 2027"))
        offers = [classify(o) for o in upna.parse(page, "Profesorado", dt.date(2026, 12, 26))]
        self.assertEqual(len(offers), 1)  # closed call and internal promotion skipped
        o = offers[0]
        self.assertEqual((o.published, o.deadline, o.region), ("2026-11-23", "2027-01-08", "Navarra"))
        self.assertEqual(o.stage, "Permanent faculty / researcher")
        self.assertTrue(o.url.startswith("https://www.unavarra.es/"))

    def test_research_tab_stages(self):
        from academic_offers.sources import upna
        page = self._page(
            ("Viernes 18 de diciembre de 2026", "Convocatoria proceso selectivo para la contratación de Ayudante de Proyecto. Resol.2950/2026",
             "del 21/12/2026 al 05/01/2027"),
            ("Viernes 18 de diciembre de 2026", "Contratación de Colaborador/a doctor/a de proyecto Tipo I. Resol. 2449/2026",
             "del 21/12/2026 al 05/01/2027"))
        support, postdoc = [classify(o) for o in upna.parse(page, "Personal investigador de proyecto", dt.date(2026, 12, 26))]
        self.assertEqual(support.stage, "Technical & research support")
        self.assertEqual(postdoc.stage, "Postdoc")


if __name__ == "__main__":
    unittest.main()
