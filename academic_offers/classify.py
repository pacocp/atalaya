"""Rule-based classification into broad field / subfield and career stage.

Fields follow the three ERC domains (plus Social Sciences and Humanities split in two) so the
site reads naturally for international researchers; the original Spanish *área de conocimiento*
is always kept in `area_raw`.

Rules are matched in order against "area + title", so put specific keywords before general ones.
Unmatched offers fall into "Multidisciplinary / other" — the place for a later LLM classifier.
"""
from __future__ import annotations

import re

from .models import Offer

PE, LS, SS, HU = "Physical Sciences & Engineering", "Life & Health Sciences", "Social Sciences", "Humanities"

FIELD_RULES: list[tuple[str, str, str]] = [
    # (regex, field, subfield)
    (r"did[áa]ctica|educaci[óo]n f[íi]sica|deport", SS, "Education"),
    (r"bioinform|computational biology|biolog[íi]a computacional", LS, "Biology & Biomedicine"),
    (r"computaci|inteligencia artificial|inform[áàa]tic|lenguajes y sistemas|computer|software|data scien|telem[áa]tic|arquitectura y tecnolog[íi]a de computadores", PE, "Computer Science & AI"),
    (r"veterinari|producci[óo]n animal|sanidad animal|medicina y cirug[íi]a animal|anatom[íi]a.*comparadas|agr[íi]col|agronom|edafolog|forestal|tecnolog[íi]a de alimentos|nutrici[óo]n y bromatolog", LS, "Agriculture, Food & Veterinary"),
    (r"fisioterapia|anatom[íi]a|embriolog|otorrino|traumatolog|ortoped|dermatolog|urolog|enfermer|medicina|cirug[íi]a|cardiolog|cardiovascular|cardi|pediatr|psiquiatr|radiolog|farmacolog|farmacia|odontolog|estomatolog|obstetricia|oftalmolog|salud|cl[íi]nic|m[ée]dic|hematol|patolog|inmunolog|nursing", LS, "Health & Medicine"),
    (r"neuro", LS, "Neuroscience"),
    (r"bioqu[íi]mica|biolog[íi]a|gen[ée]tica|microbiolog|fisiolog|bot[áa]nica|zoolog|ecolog|parasitolog|biomed|protein|\bcell|linfocit|biolog[íi]a molecular|biotecnolog", LS, "Biology & Biomedicine"),
    (r"estad[íi]stica|matem[áàa]tic|[áa]lgebra|an[áa]lisis matem|geometr|mathemat", PE, "Mathematics & Statistics"),
    (r"qu[íi]mica|chemi|cristalograf", PE, "Chemistry"),
    (r"photon|f[íi]sica|optic|[óo]ptica|quantum|cu[áa]ntic|astronom|astrof[íi]s|electromagnet|fermi|cold atom|nanotub", PE, "Physics & Photonics"),
    (r"geolog|geodin[áa]mica|estratigraf|paleontolog|petrolog|geograf[íi]a f[íi]sica|clim|oceano|medio ambiente|environment|meteorolog", PE, "Earth & Environment"),
    (r"ingenier|minas|m[áa]quinas|motores|naval|aeroesp|tecnolog[íi]a electr[óo]nica|electr[óo]nic|el[ée]ctric|mec[áa]nica|automática|sistemas y autom|estructuras|construcci|arquitect|expresi[óo]n gr[áa]fica|materiales|engineering|energ", PE, "Engineering & Architecture"),
    (r"econ[óo]m|contabilidad|organizaci[óo]n de empresas|comercializaci[óo]n|finan|empresa|business|marketing|m[ée]todos cuantitativos", SS, "Economics & Business"),
    (r"derecho|law|jur[íi]dic", SS, "Law"),
    (r"psicolog|psychol|personalidad, evaluaci", SS, "Psychology"),
    (r"did[áa]ctica|educaci[óo]n|pedagog|teor[íi]a e historia de la educaci|education", SS, "Education"),
    (r"sociolog|ci[eè]ncia pol[íi]tica|antropolog|trabajo social|geograf[íi]a humana|an[áa]lisis geogr|comunicaci|periodismo|biblioteconom|documentaci", SS, "Sociology, Politics & Communication"),
    (r"filolog|ling[üu][íi]stic|lengua|llengu|literatur|traducci|language", HU, "Languages & Literature"),
    (r"hist[oò]ria|\barte\b|arqueolog|m[úu]sica|patrimonio|prehistoria", HU, "History, Art & Archaeology"),
    (r"filosof|[ée]tica|l[óo]gica", HU, "Philosophy"),
]
_COMPILED = [(re.compile(p, re.I), f, s) for p, f, s in FIELD_RULES]

STAGE_RULES: list[tuple[str, str]] = [
    (r"catedr[áa]tic|full professor|profesor/a de investigaci", "Senior faculty / research professor"),
    (r"titular de universidad|permanente laboral|cient[íi]fico/a titular|investigador/a cient|permanent position|group leader|tenure", "Permanent faculty / researcher"),
    (r"ayudante doctor|ram[óo]n y cajal|tenure.track|erc (starting|consolidator)|consolidator grant|research fellows|icrea", "Tenure-track & independent fellowships"),
    (r"postdoc|post-doc|posdoc|juan de la cierva|postdoctoral", "Postdoc"),
    (r"predoc|phd|doctoral|fpu|fpi|doctorado|doctorand|student research", "PhD / predoc"),
    (r"t[ée]cnic|technician|manager|gesti[óo]n|ingeniero de|operations|ajudant de recerca|research assistant", "Technical & research support"),
]
_STAGES = [(re.compile(p, re.I), s) for p, s in STAGE_RULES]


def classify(o: Offer) -> Offer:
    text = f"{o.area_raw} {o.title}"
    for pat, field, sub in _COMPILED:
        if pat.search(text):
            o.field, o.subfield = field, sub
            break
    else:
        o.field, o.subfield = "Multidisciplinary / other", ("Funding calls" if o.kind == "call" else "")

    stage_text = f"{o.position_type} {o.title}"
    o.stage = o.stage or next((s for pat, s in _STAGES if pat.search(stage_text)), "")  # keep a stage the source gave
    if not o.stage:
        o.stage = "Funding call (various stages)" if o.kind == "call" else "Other"
    return o
