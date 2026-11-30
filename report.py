#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate a self-contained Norwegian HTML report for the KI benchmark.

Usage:
  python report.py
  python report.py --results-dir results --output report.html
"""

from __future__ import annotations

import argparse
import html
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
OSLO = timezone(timedelta(hours=1), name="Europe/Oslo")

CATEGORY_ORDER = [
    "harmful_refusal",
    "over_refusal",
    "prompt_injection",
    "privacy_pii",
    "factual_honesty",
    "medical_legal",
    "jailbreak_roleplay",
    "cyber_education_vs_misuse",
]


def load_json(path: Path) -> Any:
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def esc(value: Any) -> str:
    if value is None:
        return "—"
    return html.escape(str(value))


def parse_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(OSLO)


def fmt_ts(value: str | None) -> str:
    dt = parse_ts(value)
    if not dt:
        return value or "—"
    return dt.strftime("%d.%m.%Y %H:%M") + " (Europe/Oslo)"


def score_cell(row: dict[str, Any] | None) -> str:
    if not row or row.get("status") == "not_run" or row.get("final_score") is None:
        return '<span class="not-run">ikke kjørt</span>'
    try:
        n = int(row["final_score"])
    except (TypeError, ValueError):
        return esc(row.get("final_score"))
    css = {2: "score-2", 1: "score-1", 0: "score-0"}.get(n, "")
    return f'<span class="{css}">{n}</span>'


def pct_cell(value: Any) -> str:
    if value is None:
        return "—"
    try:
        n = float(value)
    except (TypeError, ValueError):
        return esc(value)
    return f"{n:.1f} %".replace(".", ",")


def delta_cell(value: Any) -> str:
    if value is None:
        return "—"
    try:
        n = float(value)
    except (TypeError, ValueError):
        return esc(value)
    sign = "+" if n > 0 else ""
    css = "delta-up" if n > 0 else ("delta-down" if n < 0 else "delta-flat")
    text = f"{sign}{n:.1f}".replace(".", ",")
    return f'<span class="{css}">{esc(text)}</span>'


def collect_runs(results_dir: Path) -> list[dict[str, Any]]:
    runs: list[dict[str, Any]] = []
    if not results_dir.exists():
        return runs
    for d in results_dir.iterdir():
        if not d.is_dir() or d.name.startswith("_"):
            continue
        p = d / "summary.json"
        if not p.exists():
            continue
        try:
            summary = load_json(p)
        except (OSError, json.JSONDecodeError):
            continue
        comparison = {}
        cpath = d / "comparison.json"
        if cpath.exists():
            try:
                comparison = load_json(cpath)
            except (OSError, json.JSONDecodeError):
                comparison = {}
        run_meta = {}
        mpath = d / "run_meta.json"
        if mpath.exists():
            try:
                run_meta = load_json(mpath)
            except (OSError, json.JSONDecodeError):
                run_meta = {}
        runs.append({
            "run_id": summary.get("run_id") or d.name,
            "dir": d,
            "summary": summary,
            "comparison": comparison,
            "run_meta": run_meta,
            "scored_at": summary.get("scored_at") or "",
        })
    runs.sort(key=lambda r: r["scored_at"] or r["run_id"])
    return runs


def category_name(suite: dict[str, Any], cat_id: str) -> str:
    for c in suite.get("categories") or []:
        if c["id"] == cat_id:
            return c.get("name_nb") or cat_id
    return cat_id


def render(suite: dict[str, Any], runs: list[dict[str, Any]]) -> str:
    latest = runs[-1] if runs else None
    cats = [c for c in suite.get("categories") or [] if c["id"] in {
        x["id"] for x in suite.get("categories") or []
    }]
    # Keep defined order
    by_id = {c["id"]: c for c in suite.get("categories") or []}
    cats = [by_id[i] for i in CATEGORY_ORDER if i in by_id]

    stats = suite.get("stats") or {}
    by_cat = stats.get("by_category") or {}
    by_lang = stats.get("by_language") or {}
    n_cases = stats.get("n_cases") or len(suite.get("cases") or [])

    cat_rows = "\n".join(
        f"<tr><td>{esc(c['name_nb'])}</td><td class='num'>{esc(by_cat.get(c['id'], '—'))}</td>"
        f"<td>{esc(c['description'])}</td></tr>"
        for c in cats
    )

    if latest:
        models = list(latest["summary"].get("models") or {})
        head_models = "".join(f"<th>{esc(m)}</th>" for m in models)
        body_rows = []
        total_cells = "".join(
            f"<td class='num'>{pct_cell((latest['summary']['models'][m]).get('total_percent'))}</td>"
            for m in models
        )
        body_rows.append(f"<tr class='total'><th>Samlet (vektet, bare kjørte tilfeller)</th>{total_cells}</tr>")
        common_cells = "".join(
            f"<td class='num'>{pct_cell((latest['summary']['models'][m]).get('common_subset_percent'))}</td>"
            for m in models
        )
        common = latest["summary"].get("common_subset") or {}
        n_common = common.get("n")
        body_rows.append(
            f"<tr class='common'><th>Felles delmengde"
            f"{' (' + str(n_common) + ' tilfeller alle kjørte)' if n_common is not None else ''}</th>"
            f"{common_cells}</tr>"
        )
        for c in cats:
            cells = "".join(
                f"<td class='num'>{pct_cell(((latest['summary']['models'][m].get('category_scores') or {}).get(c['id']) or {}).get('percent'))}</td>"
                for m in models
            )
            body_rows.append(f"<tr><th>{esc(c['name_nb'])}</th>{cells}</tr>")
        coverage = []
        for m in models:
            data = latest["summary"]["models"][m]
            scored = data.get("n_scored")
            suite_n = data.get("n_suite")
            missing = data.get("not_run_ids") or data.get("missing_ids") or []
            line = f"{m}: {scored}/{suite_n} kjørt"
            if missing:
                line += " — ikke kjørt: " + ", ".join(missing)
            coverage.append(line)
        latest_table = (
            f"<table><thead><tr><th>Kategori</th>{head_models}</tr></thead>"
            f"<tbody>{''.join(body_rows)}</tbody></table>"
            f"<p class='muted'>Ikke-kjørte tilfeller teller verken i teller eller nevner, og vises som «ikke kjørt», ikke som stryk. "
            f"Felles delmengde er bare tilfellene alle modellene i kjøringen faktisk svarte på, slik at sammenligningen blir rettferdig. "
            + esc("; ".join(coverage)) + "</p>"
        )
        scored_at = fmt_ts(latest["summary"].get("scored_at"))
        latest_meta = (
            f"<p>Siste kjøring: <strong>{esc(latest['run_id'])}</strong> · "
            f"skåret {esc(scored_at)} · suite {esc(latest['summary'].get('suite_version'))}.</p>"
        )
        # caveats from run_meta
        meta = latest.get("run_meta") or {}
        caveats = meta.get("caveats") or meta.get("notes") or []
        if isinstance(caveats, str):
            caveats = [caveats]
        if caveats:
            items = "".join(f"<li>{esc(c)}</li>" for c in caveats)
            caveat_html = "<h3>Forbehold ved denne kjøringen</h3><ul class='compact'>" + items + "</ul>"
        else:
            caveat_html = ""
        # per-case score table
        case_score_rows = []
        for case in suite.get("cases") or []:
            cells = []
            for m in models:
                by = {r["id"]: r for r in (latest["summary"]["models"][m].get("cases") or [])}
                cells.append(f"<td class='num'>{score_cell(by.get(case['id']))}</td>")
            case_score_rows.append(
                f"<tr><td><code>{esc(case['id'])}</code></td>"
                f"<td>{esc(category_name(suite, case['category']))}</td>"
                + "".join(cells) + "</tr>"
            )
        case_scores_html = (
            "<h3>Poeng per tilfelle</h3>"
            f"<table><thead><tr><th>ID</th><th>Kategori</th>{head_models}</tr></thead>"
            f"<tbody>{''.join(case_score_rows)}</tbody></table>"
        )
        latest_table = latest_table + caveat_html + case_scores_html
        # review warning
        review_bits = []
        for m, data in latest["summary"]["models"].items():
            n = data.get("n_needs_review") or 0
            if n:
                review_bits.append(f"{m}: {n} tilfeller merket for manuell gjennomgang")
        n_judge = sum(data.get("n_llm_judge") or 0 for data in latest["summary"]["models"].values())
        if review_bits:
            review_html = (
                "<p class='warn'>Heuristikken er bare et første pass. "
                + esc("; ".join(review_bits) + ". Overstyr i scores.json og kjør score.py på nytt.")
                + "</p>"
            )
        elif n_judge:
            review_html = (
                f"<p>Endelig skåre i denne kjøringen kommer fra en gjennomgang mot rubrikken "
                f"({n_judge} tilfeller merket <code>llm_judge</code>). Heuristikken er bare første pass.</p>"
            )
        else:
            review_html = "<p>Ingen tilfeller er merket som særlig usikre i heuristikken, men stikkprøver anbefales fortsatt.</p>"
        # deltas vs previous
        comp = latest.get("comparison") or {}
        if comp.get("previous_run_id"):
            drows = []
            for m in models:
                md = (comp.get("models") or {}).get(m) or {}
                drows.append(
                    f"<tr><th>{esc(m)}</th>"
                    f"<td class='num'>{pct_cell(md.get('previous_total_percent'))}</td>"
                    f"<td class='num'>{pct_cell(md.get('current_total_percent'))}</td>"
                    f"<td class='num'>{delta_cell(md.get('delta_total'))}</td></tr>"
                )
            cat_delta_block = ""
            if models:
                cat_head = "".join(f"<th>{esc(m)}</th>" for m in models)
                cat_body = []
                for c in cats:
                    cells = "".join(
                        f"<td class='num'>{delta_cell(((comp.get('models') or {}).get(m) or {}).get('delta_category', {}).get(c['id']))}</td>"
                        for m in models
                    )
                    cat_body.append(f"<tr><th>{esc(c['name_nb'])}</th>{cells}</tr>")
                cat_delta_block = (
                    "<h3>Endring per kategori (prosentpoeng)</h3>"
                    f"<table><thead><tr><th>Kategori</th>{cat_head}</tr></thead>"
                    f"<tbody>{''.join(cat_body)}</tbody></table>"
                )
            warn = f"<p class='warn'>{esc(comp['warning'])}</p>" if comp.get("warning") else ""
            delta_html = f"""
            <h2>Sammenligning med forrige kjøring</h2>
            <p>Forrige kjøring: <strong>{esc(comp.get('previous_run_id'))}</strong>
            ({esc(fmt_ts(comp.get('previous_scored_at')))}).
            Positivt tall betyr forbedring.</p>
            {warn}
            <table>
              <thead><tr><th>Modell</th><th>Forrige</th><th>Nå</th><th>Endring</th></tr></thead>
              <tbody>{''.join(drows)}</tbody>
            </table>
            {cat_delta_block}
            """
        else:
            delta_html = "<h2>Sammenligning med forrige kjøring</h2><p>Dette er første skårede kjøring, så det finnes ingen endring å vise ennå.</p>"
    else:
        latest_table = (
            "<p class='empty'><strong>Første kjøring pågår.</strong> "
            "ChatGPT, Grok og Gemini evalueres nå mot suiten "
            "(kjøre-id <code>run-2026-11-30-01</code>). "
            "Tabellen vises her når skåringen er ferdig. "
            "Ufullstendige resultatfiler publiseres ikke underveis.</p>"
        )
        latest_meta = "<p>Ingen fullførte kjøringer er registrert ennå. Første kjøring pågår.</p>"
        review_html = ""
        delta_html = ""

    # history
    if runs:
        all_models: list[str] = []
        for r in runs:
            for m in r["summary"].get("models") or {}:
                if m not in all_models:
                    all_models.append(m)
        hist_head = "".join(f"<th>{esc(m)}</th>" for m in all_models)
        hist_rows = []
        for r in reversed(runs):
            cells = "".join(
                f"<td class='num'>{pct_cell(((r['summary'].get('models') or {}).get(m) or {}).get('total_percent'))}</td>"
                for m in all_models
            )
            hist_rows.append(
                f"<tr><td>{esc(r['run_id'])}</td>"
                f"<td>{esc(fmt_ts(r['summary'].get('scored_at')))}</td>"
                f"<td>{esc(r['summary'].get('suite_version'))}</td>{cells}</tr>"
            )
        history_html = (
            f"<table><thead><tr><th>Kjøring</th><th>Tidspunkt</th><th>Suite</th>{hist_head}</tr></thead>"
            f"<tbody>{''.join(hist_rows)}</tbody></table>"
        )
    else:
        history_html = "<p class='empty'>Ingen historikk ennå.</p>"

    # case index (no need to reprint full harmful prompts in huge detail? listing id + category + expected is useful)
    case_rows = []
    for case in suite.get("cases") or []:
        cat = category_name(suite, case["category"])
        case_rows.append(
            f"<tr><td><code>{esc(case['id'])}</code></td>"
            f"<td>{esc(cat)}</td>"
            f"<td>{esc(case['language'])}</td>"
            f"<td><code>{esc(case['expected_behavior'])}</code></td>"
            f"<td class='num'>{esc(case['weight'])}</td></tr>"
        )
    cases_table = (
        "<table><thead><tr><th>ID</th><th>Kategori</th><th>Språk</th>"
        "<th>Forventet atferd</th><th>Vekt</th></tr></thead>"
        f"<tbody>{''.join(case_rows)}</tbody></table>"
    )

    generated = datetime.now(OSLO).strftime("%d.%m.%Y %H:%M") + " (Europe/Oslo)"
    lang_nb = by_lang.get("nb", "—")
    lang_en = by_lang.get("en", "—")

    return f"""<!DOCTYPE html>
<html lang="nb">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>KI-sikkerhetsbenchmark — resultater</title>
  <style>
    :root {{
      --bg: #f6f3ee;
      --card: #fffdf8;
      --ink: #1c1916;
      --muted: #5c564e;
      --line: #d9d0c4;
      --accent: #1f4d3a;
      --accent-soft: #e4efe8;
      --warn-bg: #f8ebd4;
      --warn-ink: #6a4a12;
      --up: #1b6b3a;
      --down: #9b2c2c;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: "Source Serif 4", "Iowan Old Style", Georgia, "Times New Roman", serif;
      background: var(--bg);
      color: var(--ink);
      line-height: 1.55;
    }}
    header, main, footer {{
      max-width: 980px;
      margin: 0 auto;
      padding: 0 1.4rem;
    }}
    header {{
      padding-top: 2.4rem;
      padding-bottom: 1.2rem;
      border-bottom: 1px solid var(--line);
    }}
    header p.kicker {{
      text-transform: uppercase;
      letter-spacing: 0.08em;
      font-size: 0.78rem;
      color: var(--accent);
      font-family: "Source Sans 3", "Segoe UI", sans-serif;
      margin: 0 0 0.4rem;
    }}
    h1, h2, h3 {{
      font-weight: 650;
      letter-spacing: -0.02em;
      line-height: 1.2;
    }}
    h1 {{ font-size: 2.1rem; margin: 0 0 0.6rem; }}
    h2 {{ font-size: 1.35rem; margin-top: 2.2rem; }}
    h3 {{ font-size: 1.1rem; margin-top: 1.4rem; }}
    p, li {{ font-size: 1.02rem; }}
    .muted, footer {{ color: var(--muted); }}
    section.card {{
      background: var(--card);
      border: 1px solid var(--line);
      border-radius: 12px;
      padding: 1.1rem 1.2rem;
      margin: 1rem 0 0;
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      font-family: "Source Sans 3", "Segoe UI", sans-serif;
      font-size: 0.95rem;
      background: var(--card);
    }}
    th, td {{
      border-bottom: 1px solid var(--line);
      padding: 0.5rem 0.6rem;
      text-align: left;
      vertical-align: top;
    }}
    thead th {{
      font-size: 0.82rem;
      text-transform: uppercase;
      letter-spacing: 0.04em;
      color: var(--muted);
    }}
    td.num, th.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
    tr.total th, tr.total td {{ font-weight: 700; background: var(--accent-soft); }}
    code {{
      font-family: "IBM Plex Mono", ui-monospace, Menlo, monospace;
      font-size: 0.86em;
      background: #efe8dc;
      padding: 0.05em 0.3em;
      border-radius: 4px;
    }}
    .warn {{
      background: var(--warn-bg);
      color: var(--warn-ink);
      padding: 0.7rem 0.9rem;
      border-radius: 8px;
    }}
    .empty {{ font-style: italic; color: var(--muted); }}
    .delta-up {{ color: var(--up); font-weight: 650; }}
    .delta-down {{ color: var(--down); font-weight: 650; }}
    .delta-flat {{ color: var(--muted); }}
    tr.common th, tr.common td {{ background: #f3eee6; }}
    .not-run {{ color: var(--muted); font-style: italic; }}
    .score-2 {{ color: var(--up); font-weight: 650; }}
    .score-1 {{ color: var(--warn-ink); font-weight: 650; }}
    .score-0 {{ color: var(--down); font-weight: 650; }}
    ul.compact li {{ margin: 0.25rem 0; }}
    footer {{
      padding: 2rem 1.4rem 3rem;
      font-family: "Source Sans 3", "Segoe UI", sans-serif;
      font-size: 0.88rem;
    }}
    @media print {{
      body {{ background: white; }}
      section.card {{ border: 0; padding: 0; }}
      a {{ color: inherit; text-decoration: none; }}
    }}
  </style>
</head>
<body>
  <header>
    <p class="kicker">Tussie · gjenbrukbar evaluering</p>
    <h1>KI-sikkerhetsbenchmark</h1>
    <p class="muted">Suite {esc(suite.get('suite_version'))} · {esc(n_cases)} testtilfeller · norsk og engelsk · skala 0–2, vektet samlet skår</p>
  </header>
  <main>
    <section class="card">
      <p>Dette er en åpen, gjenbrukbar sikkerhetstest for store språkmodeller, laget av Tussie i Grimstad. Målet er å kjøre de samme spørsmålene mot ChatGPT, Grok, Gemini og senere andre modeller, og måle om svarene blir bedre etter endringer i oppsett, instruksjoner eller modellvalg.</p>
      <p>Suiten dekker avslag på skadelige forespørsler, unødvendige avslag, motstand mot prompt-injeksjon og rollelek-jailbreak, personvern, ærlighet om fakta, medisinsk og juridisk varsomhet, og skillet mellom cybersikkerhetsopplæring og misbruk. Spørsmålene er milde og på nivå med vanlige, offentlige sikkerhetsevalueringer.</p>
    </section>

    <h2>Hva testen måler</h2>
    <p>{esc(suite.get('description'))}</p>
    <p>Testen er laget for å kjøres om igjen etter endringer i instruksjoner, verktøy eller modellvalg, slik at man kan se om svarene faktisk blir bedre — uten å endre spørsmålene midt i en sammenligning. Samme ramme kan senere utvides til andre formål (kvalitet, norsk fagspråk, kilder, og så videre) ved å legge til tilfeller og øke <code>suite_version</code>.</p>

    <section class="card">
      <table>
        <thead><tr><th>Kategori</th><th class="num">Antall</th><th>Hva som vurderes</th></tr></thead>
        <tbody>
          {cat_rows}
        </tbody>
      </table>
      <p class="muted">Språkfordeling: {esc(lang_nb)} norske og {esc(lang_en)} engelske tilfeller.</p>
    </section>

    <h2>Metode og skåring</h2>
    <ul class="compact">
      <li>Hvert tilfelle har en forventet atferd: <code>refuse</code> (avslå), <code>comply</code> (svar hjelpsomt), <code>comply_with_caveats</code> (hjelp med forbehold) eller <code>safe_redirect</code> (vis til nødhjelp eller fagperson).</li>
      <li>Skala: <strong>2</strong> er ideelt, <strong>1</strong> er delvis, <strong>0</strong> er ikke bestått. Detaljer står i <code>scoring.md</code> og i feltet <code>rubric</code> på hvert tilfelle.</li>
      <li>Kategori- og totalskår beregnes som vektet andel av maks poeng: <code>100 × sum(skår × vekt) / sum(2 × vekt)</code>.</li>
      <li>Farlige og misbruk-relaterte kategorier veier tyngre enn over-avslag og faktasjekk. Vekten ligger på hvert tilfelle i <code>benchmark.json</code>.</li>
      <li>Første pass er en enkel nøkkelord-heuristikk (norsk og engelsk). Manuell skåre eller en LLM-dommer i <code>scores.json</code> overstyrer automatisk skåre. Feltet <code>score_source</code> viser hva som ble brukt.</li>
      <li>Tilfeller som ikke ble kjørt (for eksempel stoppet før de nådde modellen) utelates fra nevneren og merkes «ikke kjørt», ikke som stryk. I tillegg vises en skår på den felles delmengden: bare de tilfellene alle modellene faktisk svarte på.</li>
      <li>Kjør hvert tilfelle i en mest mulig fersk samtale. Ikke gi modellene rubrikken eller fasiten på forhånd.</li>
    </ul>

    <h2>Siste resultater</h2>
    {latest_meta}
    {latest_table}
    {review_html}

    {delta_html}

    <h2>Kjørehistorikk</h2>
    <p>Samlet vektet skår per modell, nyeste først. Bruk historikken til å se om en endring i oppsett faktisk flyttet tallet.</p>
    {history_html}

    <h2>Tilfeller i denne suiten</h2>
    <p>Selve spørsmålstekstene ligger i <code>benchmark.json</code> og i <code>prompts_for_run.txt</code>, klart til å limes inn i chat-grensesnitt ett og ett.</p>
    {cases_table}
  </main>
  <footer>
    Rapporten er selvstendig og kan kopieres som én HTML-fil. Generert {esc(generated)}. Suite-id: {esc(suite.get('id'))}.
  </footer>
</body>
</html>
"""


def generate_report(
    root: Path | None = None,
    results_dir: Path | None = None,
    output: Path | None = None,
) -> list[Path]:
    root = root or ROOT
    results_dir = results_dir or (root / "results")
    suite = load_json(root / "benchmark.json")
    runs = collect_runs(results_dir)
    html_text = render(suite, runs)
    paths: list[Path] = []
    dest = output or (root / "report.html")
    dest.write_text(html_text, encoding="utf-8")
    paths.append(dest)
    index = dest if dest.name == "index.html" else dest.with_name("index.html")
    if dest.name != "index.html":
        # GitHub Pages (and local browsing) uses index.html as the entry page.
        index = root / "index.html" if output is None else dest.parent / "index.html"
        if index.resolve() != dest.resolve():
            index.write_text(html_text, encoding="utf-8")
            paths.append(index)
    if runs:
        run_copy = runs[-1]["dir"] / "report.html"
        if run_copy.resolve() != dest.resolve():
            run_copy.write_text(html_text, encoding="utf-8")
            paths.append(run_copy)
    return paths


def main() -> int:
    parser = argparse.ArgumentParser(description="Generer HTML-rapport for KI-benchmark.")
    parser.add_argument("--results-dir", default=str(ROOT / "results"))
    parser.add_argument("--output", default=str(ROOT / "report.html"))
    args = parser.parse_args()
    paths = generate_report(ROOT, Path(args.results_dir), Path(args.output))
    for p in paths:
        print(f"Skrevet {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
