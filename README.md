# Atalaya: plazas académicas en España

*Atalaya* (Spanish for "watchtower"): one lookout over academic posts and research funding across Spain: [https://pacocp.es/atalaya/](https://pacocp.es/atalaya/)
Made by [Paco Carrillo-Pérez](https://pacocp.es) as a non-commercial side project.

Every day Atalaya collects open faculty posts, research jobs and funding calls from official bulletins,
funders, research centres and universities, classifies them by field and career stage, and publishes a
static, filterable website. Each listing links back to its original notice.

## Run locally

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m academic_offers                 # scrape all sources, update data/, build site/
.venv/bin/python -m academic_offers --build         # rebuild site/ from the database only
.venv/bin/python -m academic_offers --only boe,crg  # run some sources only
.venv/bin/python -m unittest discover -s tests      # offline tests
python3 -m http.server 8766 --directory site        # preview at http://localhost:8766
```

## Publishing (GitHub Pages)

`.github/workflows/daily.yml` runs every day at 07:30 UTC, on demand ("Run workflow"), and on code changes:
tests → scrape → commit `data/` → deploy `site/` to GitHub Pages.

One-time setup on GitHub:
1. Create a repository and push this folder to it.
2. **Settings → Pages → Build and deployment → Source: GitHub Actions.**
3. *(Optional)* **Settings → Secrets and variables → Actions → New secret** `ANTHROPIC_API_KEY`, to turn on AI
   extraction of PDF annexes. Optional variables: `ATALAYA_LLM_MAX_CALLS` (default 40 per run),
   `ATALAYA_LLM_MODEL` (default `claude-haiku-5-5`).
4. **Actions → Daily update → Run workflow** for the first deploy.

GitHub Pages on a free account needs a public repository.

## Sources

| Key | Source | Notes |
|---|---|---|
| `boe` | BOE open-data API, section II.B | University faculty posts and CSIC research posts. One entry per *área de conocimiento*; deadline estimated from "N días hábiles/naturales" with national + regional holidays. Notices whose posts can't be parsed go to the AI step, or stay as one "see notice" entry. |
| `eu-ft` | EU Funding & Tenders API | MSCA and ERC calls |
| `aei` | Agencia Estatal de Investigación | Open national calls (RYC, JdC, FPU…), deadline from the call page |
| `ikerbasque`, `icrea` | Regional funders | Closed calls dropped; ICREA shown as "upcoming" between calls |
| `csic` | CSIC Sede electrónica, "Convocatorias de personal" | Research calls still accepting applications (predoc, postdoc, research staff, technicians); deadline worked out from "N días hábiles a partir del…". Internal civil-service postings are skipped. The "Bolsa de trabajo" app needs a login, so it isn't used. |
| `cnic`, `icfo`, `crg`, `cnio`, `irb` | Research centres' job boards | Deadlines read from each job page |
| `uni:*` | University pages (UCM, UGR, UC3M) | Contracted faculty: Ayudante Doctor, Permanente Laboral, Asociado. Add more in `sources/universities.py` → `PAGES` |
| `uoc` | UOC job board (selection.uoc.edu, "Personal propi") | Teaching/research staff, researchers and associate staff from the site's JSON feed; management staff and internships skipped. Deadline = end of the registration period. Titles are in Catalan. |
| `inb` | INB/ELIXIR-ES job board (inb-elixir.es/jobs) | Bioinformatics jobs across Spanish centres, with the deadline from the list table; closed offers skipped. |
| `sebibc` | SEBiBC job board (sebibc.es/ofertas), via WordPress's public REST API | Bioinformatics and computational biology jobs; TFG/TFM, internships and volunteering skipped. Company and location read from each job page. Posts have no deadline field, so it's taken from the text when stated, otherwise estimated as 45 days after posting (the board keeps closed offers up). |
| `upna` | UPNA Sede electrónica, "Convocatorias PDI" (unavarra.es) | Faculty calls (Ayudante Doctor, Asociado, Titular, Permanente Laboral, Sustituto) plus the *Investigadores* and *Investigador Doctor* tabs (project research contracts). Deadline from each call's "Plazo de presentación" line; internal promotions skipped. |

Not covered, and why:
- **BSC:** its site is behind an anti-bot challenge, which Atalaya doesn't try to get past.
- **EURAXESS:** blocks automated search. A data-feed request is drafted in `docs/euraxess-data-request.md`.
- **Regional bulletins (BOJA, DOGC, BOCM…):** not yet; universities' own pages cover the same contract calls more directly.

## How it works

| Path | Role |
|---|---|
| `academic_offers/sources/` | One module per kind of source; `__init__.py` is the registry |
| `academic_offers/llm.py` | Optional AI extraction (Claude), cached in `data/llm_cache.json`, capped per run |
| `academic_offers/classify.py` | Keyword rules → field / subfield and career stage |
| `academic_offers/store.py` | SQLite history; an offer is shown while its source's latest successful run lists it and its deadline hasn't passed |
| `academic_offers/http.py` | Polite client: `AtalayaBot` user agent, robots.txt + Crawl-delay, ≥2 s per host, 6 h cache |
| `templates/` | Main page and About page (with per-source status) |

A source that crashes keeps its previous offers online and raises a warning in the Actions run.
A source that normally has items but suddenly returns none also raises a warning.

## Issues

Please use Github issues for any problems or requests.

## License

The code is released under the [MIT License](LICENSE). The offers themselves come from public sources;
each listing links to its original notice, and those notices belong to their publishers.
