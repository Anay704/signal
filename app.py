"""Signal — startup intelligence dashboard.

Run with:  streamlit run app.py
"""
from __future__ import annotations

import pandas as pd
import streamlit as st
import yaml

from signalapp import db
from signalapp.config import SEEDS_PATH
from signalapp.export import cohort_csv, company_pdf
from signalapp.models import Company
from signalapp.pipeline import collect, trend_series
from signalapp.scoring import DEFAULT_WEIGHTS, SIGNAL_LABELS, SIGNALS, Thesis, score_cohort
from signalapp.sources import build_sources
from signalapp.summarize import summarize_company

st.set_page_config(page_title="Signal", page_icon="📡", layout="wide")
db.init_db()


# ---------------------------------------------------------------- helpers

def load_seed_companies() -> list[Company]:
    if not SEEDS_PATH.exists():
        return []
    data = yaml.safe_load(SEEDS_PATH.read_text()) or {}
    return [Company.from_dict(d) for d in data.get("companies", [])]


def get_state(key, default):
    if key not in st.session_state:
        st.session_state[key] = default
    return st.session_state[key]


# ---------------------------------------------------------------- sidebar

with st.sidebar:
    st.title("📡 Signal")

    st.subheader("Companies")
    input_mode = st.radio("Source", ["Seed list (seeds.yaml)", "Paste list"],
                          label_visibility="collapsed")
    if input_mode == "Paste list":
        pasted = st.text_area(
            "One per line: `Name, domain.com, org/repo`",
            height=120,
            placeholder="LangChain, langchain.com, langchain-ai/langchain",
        )
        companies = Company.parse_lines(pasted or "")
    else:
        companies = load_seed_companies()
    st.caption(f"{len(companies)} companies loaded")

    col_a, col_b = st.columns(2)
    fetch_clicked = col_a.button("Fetch signals", type="primary", width="stretch")
    refresh_clicked = col_b.button("Force refresh", width="stretch",
                                   help="Bypass the 24h cache")

    st.divider()
    st.subheader("Thesis weights")
    weights = {}
    for signal in SIGNALS:
        weights[signal] = st.slider(SIGNAL_LABELS[signal], 0, 100,
                                    DEFAULT_WEIGHTS[signal], key=f"w_{signal}")
    total_w = sum(weights.values())
    if total_w == 0:
        st.warning("All weights are zero — set at least one.")
    else:
        st.caption("Weights are normalized: " + ", ".join(
            f"{SIGNAL_LABELS[s]} {100 * w / total_w:.0f}%" for s, w in weights.items() if w > 0))

    st.divider()
    st.subheader("Filters")
    known_stages = sorted({c.stage for c in companies if c.stage})
    known_sectors = sorted({c.sector for c in companies if c.sector})
    stages = st.multiselect("Stage", known_stages or ["pre-seed", "seed", "series-a", "series-b"])
    sectors = st.multiselect("Sector", known_sectors)
    headcount = st.slider("Headcount", 0, 500, (0, 500))

    st.divider()
    with st.expander("Data sources"):
        for src in build_sources():
            status = "✅" if src.available() else f"⚪ {src.unavailable_reason()}"
            st.caption(f"**{src.label}** — {status}")

thesis = Thesis(
    weights={k: float(v) for k, v in weights.items()},
    stages=stages,
    sectors=sectors,
    headcount_range=(headcount[0], headcount[1] if headcount[1] < 500 else 100_000),
)

# ---------------------------------------------------------------- fetch

results = get_state("results", {})
tracked: list[Company] = get_state("tracked", [])

if fetch_clicked or refresh_clicked:
    if not companies:
        st.warning("Add companies first (seed list or pasted).")
    else:
        with st.spinner(f"Fetching signals for {len(companies)} companies…"):
            st.session_state["results"] = collect(companies, force=refresh_clicked)
            st.session_state["tracked"] = companies
        results = st.session_state["results"]
        tracked = companies

# ---------------------------------------------------------------- main

if not results:
    st.title("Signal")
    st.markdown(
        "Track early-stage startups across hiring, GitHub, funding, launches and press — "
        "scored against your thesis.\n\n"
        "**←  Load a company list and hit *Fetch signals* to start.**"
    )
    st.stop()

visible = [c for c in tracked if thesis.passes_filters(c, results.get(c.id, {}))]
filtered_out = len(tracked) - len(visible)
scores = score_cohort(visible, results, thesis)

st.title("Signal")
if filtered_out:
    st.caption(f"{filtered_out} companies hidden by filters")

# --- overview table with sparklines ---
rows = []
for c in visible:
    r = results.get(c.id, {})
    s = scores.get(c.id)
    trends = trend_series(c, r)
    part_scores = {p.signal: p.score for p in s.parts} if s else {}
    rows.append({
        "Company": c.name,
        "Score": round(s.total, 1) if s and s.total is not None else None,
        "Hiring": part_scores.get("hiring"),
        "GitHub": part_scores.get("github"),
        "Funding": part_scores.get("funding"),
        "Launch": part_scores.get("launch"),
        "News": part_scores.get("news"),
        "Commits/wk": trends.get("commits_per_week"),
        "Mentions/day": trends.get("mentions_per_day"),
        "Stage": c.stage,
        "Sector": c.sector,
    })

df = pd.DataFrame(rows).sort_values("Score", ascending=False, na_position="last")

selection = st.dataframe(
    df,
    width="stretch",
    hide_index=True,
    on_select="rerun",
    selection_mode="single-row",
    column_config={
        "Score": st.column_config.ProgressColumn("Score", min_value=0, max_value=100, format="%.0f"),
        "Hiring": st.column_config.NumberColumn(format="%.0f"),
        "GitHub": st.column_config.NumberColumn(format="%.0f"),
        "Funding": st.column_config.NumberColumn(format="%.0f"),
        "Launch": st.column_config.NumberColumn(format="%.0f"),
        "News": st.column_config.NumberColumn(format="%.0f"),
        "Commits/wk": st.column_config.LineChartColumn("Commits/wk", width="small"),
        "Mentions/day": st.column_config.LineChartColumn("Mentions/day", width="small"),
    },
)

st.download_button(
    "⬇️ Export cohort CSV",
    data=cohort_csv(visible, results, scores),
    file_name="signal_cohort.csv",
    mime="text/csv",
)

# --- company detail ---
selected_rows = selection.selection.rows if selection and selection.selection else []
if selected_rows:
    company_name = df.iloc[selected_rows[0]]["Company"]
else:
    picked = st.selectbox("Company detail", ["— select a company —"] + df["Company"].tolist(),
                          help="Click a row above or pick here")
    if picked == "— select a company —":
        st.stop()
    company_name = picked

company = next(c for c in visible if c.name == company_name)
c_results = results.get(company.id, {})
c_score = scores.get(company.id)

st.divider()
head_l, head_r = st.columns([3, 1])
with head_l:
    st.header(company.name)
    meta = " · ".join(filter(None, [company.domain, company.sector, company.stage,
                                    f"~{company.headcount} people" if company.headcount else None]))
    if meta:
        st.caption(meta)
with head_r:
    if c_score and c_score.total is not None:
        st.metric("Composite score", f"{c_score.total:.0f} / 100")

# breakdown
if c_score:
    cols = st.columns(len(SIGNALS))
    for col, part in zip(cols, c_score.parts):
        with col:
            label = SIGNAL_LABELS[part.signal]
            if part.score is not None:
                st.metric(label, f"{part.score:.0f}", help=part.detail or None)
                st.caption(f"weight {part.weight:.0f}%")
            else:
                st.metric(label, "—")
                st.caption("no data")

# trends
trends = trend_series(company, c_results)
if trends:
    trend_cols = st.columns(min(len(trends), 4))
    titles = {
        "commits_per_week": "Commits / week (26w)",
        "mentions_per_day": "Press mentions / day (30d)",
        "stars_history": "Stars (snapshots)",
        "jobs_history": "Open roles (snapshots)",
    }
    for col, (key, series) in zip(trend_cols, trends.items()):
        with col:
            st.caption(titles.get(key, key))
            st.line_chart(series, height=140)

# AI summary
st.subheader("AI assessment")
summary_key = f"summary_{company.id}"
if st.button("Generate summary", key=f"gen_{company.id}"):
    with st.spinner("Asking Claude…"):
        st.session_state[summary_key] = summarize_company(company, c_results, c_score)
if summary_key in st.session_state:
    st.write(st.session_state[summary_key])

# raw signals
st.subheader("Raw signals")
tabs = st.tabs([src.label for src in build_sources()])
for tab, src in zip(tabs, build_sources()):
    with tab:
        r = c_results.get(src.name)
        if r is None:
            st.caption("not fetched")
        elif not r.ok:
            st.warning(r.error)
        else:
            badge = "cached" if r.from_cache else "fresh"
            st.caption(f"fetched {r.fetched_at} ({badge})")
            st.json({"metrics": r.metrics, "raw": r.raw})

# PDF export
st.download_button(
    f"⬇️ One-pager PDF — {company.name}",
    data=company_pdf(company, c_results, c_score, st.session_state.get(summary_key)),
    file_name=f"signal_{company.id}.pdf",
    mime="application/pdf",
)
