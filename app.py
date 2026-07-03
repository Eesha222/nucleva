# © 2026 Eesha Joshi. All rights reserved.
"""
NUCLEVA — Biotech Pipeline Dashboard — Beta
-------------------------------------------
Drop your existing fetch / analysis functions into the marked sections
below (search for "PLUG IN YOUR SCRIPT HERE"). Everything else — layout,
styling, state management, results display — is already wired up.

Run with:
    pip install -r requirements.txt
    streamlit run app.py
"""

import time
from datetime import datetime

import pandas as pd
import streamlit as st

# ──────────────────────────────────────────────────────────────────────────
# PAGE CONFIG
# ──────────────────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="NUCLEVA Pipeline Dashboard",
    page_icon="🧬",
    layout="wide",
    initial_sidebar_state="expanded",
)


# ──────────────────────────────────────────────────────────────────────────
# THEME / CSS
# A calm, clinical palette (deep teal + slate + off-white) reads as
# trustworthy without feeling cold. Avoid neon/gimmicky colors for a
# biotech audience — clarity and restraint build credibility.
# ──────────────────────────────────────────────────────────────────────────
CUSTOM_CSS = """
<style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=IBM+Plex+Mono:wght@400;500&display=swap');

    html, body, [class*="css"] {
        font-family: 'Inter', -apple-system, sans-serif;
    }

    :root {
        --teal-900: #0d3b3e;
        --teal-700: #14595e;
        --teal-500: #1c7c82;
        --slate-900: #1a2332;
        --slate-600: #4a5568;
        --slate-400: #94a3b8;
        --bg-canvas: #f7f9fa;
        --bg-card: #ffffff;
        --border-soft: #e2e8ee;
        --success: #1c8c5c;
        --warning: #b8791a;
    }

    .stApp {
        background-color: var(--bg-canvas);
    }

    /* Header */
    .app-header {
        display: flex;
        align-items: center;
        justify-content: space-between;
        padding: 1.25rem 1.75rem;
        background: linear-gradient(135deg, var(--teal-900) 0%, var(--teal-700) 100%);
        border-radius: 14px;
        margin-bottom: 1.5rem;
        color: white;
    }
    .app-header h1 {
        font-size: 1.4rem;
        font-weight: 600;
        margin: 0;
        color: white;
    }
    .app-header p {
        margin: 0.15rem 0 0 0;
        font-size: 0.85rem;
        color: #cfe8e6;
    }
    .status-pill {
        font-family: 'IBM Plex Mono', monospace;
        font-size: 0.72rem;
        padding: 0.3rem 0.7rem;
        border-radius: 999px;
        background: rgba(255,255,255,0.12);
        border: 1px solid rgba(255,255,255,0.25);
        color: #eafffb;
    }

    /* Cards */
    .card {
        background: var(--bg-card);
        border: 1px solid var(--border-soft);
        border-radius: 12px;
        padding: 1.25rem 1.4rem;
        box-shadow: 0 1px 2px rgba(16,24,40,0.04);
        margin-bottom: 1rem;
    }
    .card h3 {
        font-size: 0.95rem;
        font-weight: 600;
        color: var(--slate-900);
        margin: 0 0 0.6rem 0;
    }
    .card p.meta {
        font-size: 0.78rem;
        color: var(--slate-400);
        font-family: 'IBM Plex Mono', monospace;
        margin: 0.2rem 0 0 0;
    }

    /* Trust strip */
    .trust-strip {
        display: flex;
        gap: 1.5rem;
        padding: 0.6rem 0;
        font-size: 0.78rem;
        color: var(--slate-600);
        border-top: 1px solid var(--border-soft);
        margin-top: 2rem;
    }
    .trust-strip span { display: flex; align-items: center; gap: 0.35rem; }

    /* Buttons */
    div.stButton > button {
        background-color: var(--teal-700);
        color: white;
        border: none;
        border-radius: 8px;
        padding: 0.55rem 1.2rem;
        font-weight: 500;
        transition: background-color 0.15s ease;
    }
    div.stButton > button:hover {
        background-color: var(--teal-900);
        color: white;
    }

    /* Metric cards */
    [data-testid="stMetric"] {
        background: var(--bg-card);
        border: 1px solid var(--border-soft);
        border-radius: 10px;
        padding: 0.9rem 1rem;
    }

    section[data-testid="stSidebar"] {
        background-color: var(--slate-900);
    }
    section[data-testid="stSidebar"] * {
        color: #e6ebf2 !important;
    }
</style>
"""
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)

# ──────────────────────────────────────────────────────────────────────────
# SESSION STATE
# ──────────────────────────────────────────────────────────────────────────
if "raw_data" not in st.session_state:
    st.session_state.raw_data = None
if "results" not in st.session_state:
    st.session_state.results = None
if "last_fetch_time" not in st.session_state:
    st.session_state.last_fetch_time = None
if "last_run_time" not in st.session_state:
    st.session_state.last_run_time = None


# ──────────────────────────────────────────────────────────────────────────
# PLUG IN YOUR SCRIPT HERE — 1 of 2
# Replace the body of these two functions with calls into your own
# existing fetch/analysis code. Keep the function signatures the same
# so the rest of the app keeps working.
# ──────────────────────────────────────────────────────────────────────────
def fetch_data():
    """
    Replace this with your real data-fetching logic.
    Must return a pandas DataFrame (or None if it fails).
    """
    # from your_module import fetch_data as real_fetch
    # return real_fetch()

    time.sleep(1.2)  # simulated latency — remove once wired to real fetch
    return pd.DataFrame(
        {
            "sample_id": [f"S{i:03d}" for i in range(1, 11)],
            "value": [12.4, 9.8, 15.1, 11.0, 14.2, 8.7, 13.9, 10.5, 12.9, 11.7],
            "flag": ["ok"] * 8 + ["review"] * 2,
        }
    )


def run_analysis(df: pd.DataFrame):
    """
    Replace this with your real analysis logic.
    Must return a pandas DataFrame of results (or None if it fails).
    """
    # from your_module import run_analysis as real_analysis
    # return real_analysis(df)

    time.sleep(1.5)  # simulated processing — remove once wired to real analysis
    out = df.copy()
    out["z_score"] = (out["value"] - out["value"].mean()) / out["value"].std()
    return out


# ──────────────────────────────────────────────────────────────────────────
# HEADER
# ──────────────────────────────────────────────────────────────────────────
st.markdown(
    f"""
    <div class="app-header">
        <div>
            <h1>🧬 NUCLEVA Pipeline Dashboard</h1>
            <p>Beta build · data fetch &amp; analysis pipeline</p>
        </div>
        <div class="status-pill">● system nominal</div>
    </div>
    """,
    unsafe_allow_html=True,
)

# ──────────────────────────────────────────────────────────────────────────
# SIDEBAR
# ──────────────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("### Pipeline Controls")
    st.caption("Run steps in order. Each step depends on the one before it.")
    st.divider()

    st.markdown("**Step 1 — Fetch Data**")
    fetch_clicked = st.button("Fetch Data", use_container_width=True)

    st.markdown("**Step 2 — Run Analysis**")
    analyze_clicked = st.button(
        "Run Analysis",
        use_container_width=True,
        disabled=st.session_state.raw_data is None,
    )
    if st.session_state.raw_data is None:
        st.caption("Fetch data first to unlock this step.")

    st.divider()
    st.markdown("**Session Info**")
    st.caption(f"Last fetch: {st.session_state.last_fetch_time or '—'}")
    st.caption(f"Last analysis: {st.session_state.last_run_time or '—'}")

# ──────────────────────────────────────────────────────────────────────────
# ACTIONS
# ──────────────────────────────────────────────────────────────────────────
if fetch_clicked:
    with st.spinner("Fetching data..."):
        data = fetch_data()
    if data is not None:
        st.session_state.raw_data = data
        st.session_state.last_fetch_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        st.session_state.results = None  # invalidate stale results
        st.toast("Data fetched successfully", icon="✅")
    else:
        st.toast("Fetch failed — check your data source", icon="⚠️")

if analyze_clicked and st.session_state.raw_data is not None:
    with st.spinner("Running analysis..."):
        results = run_analysis(st.session_state.raw_data)
    if results is not None:
        st.session_state.results = results
        st.session_state.last_run_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        st.toast("Analysis complete", icon="✅")
    else:
        st.toast("Analysis failed", icon="⚠️")

# ──────────────────────────────────────────────────────────────────────────
# MAIN CONTENT
# ──────────────────────────────────────────────────────────────────────────
if st.session_state.raw_data is None:
    st.markdown(
        """
        <div class="card">
            <h3>Get started</h3>
            <p style="color:#4a5568; font-size:0.9rem;">
                Click <b>Fetch Data</b> in the sidebar to pull in your dataset.
                Once fetched, you can run the analysis pipeline.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )
else:
    col1, col2, col3, col4 = st.columns(4)
    df = st.session_state.raw_data
    col1.metric("Samples", len(df))
    col2.metric("Flagged for review", int((df["flag"] == "review").sum()) if "flag" in df else "—")
    col3.metric("Mean value", f"{df['value'].mean():.2f}" if "value" in df else "—")
    col4.metric("Fetched", st.session_state.last_fetch_time.split(" ")[1] if st.session_state.last_fetch_time else "—")

    tab1, tab2 = st.tabs(["📥 Raw Data", "📊 Analysis Results"])

    with tab1:
        st.markdown(
            f"""<div class="card"><h3>Raw Data</h3>
            <p class="meta">fetched {st.session_state.last_fetch_time}</p></div>""",
            unsafe_allow_html=True,
        )
        st.dataframe(df, use_container_width=True, hide_index=True)

    with tab2:
        if st.session_state.results is None:
            st.info("Run the analysis step in the sidebar to see results here.")
        else:
            res = st.session_state.results
            st.markdown(
                f"""<div class="card"><h3>Analysis Results</h3>
                <p class="meta">run {st.session_state.last_run_time}</p></div>""",
                unsafe_allow_html=True,
            )
            st.dataframe(res, use_container_width=True, hide_index=True)

            # PLUG IN YOUR SCRIPT HERE — 2 of 2
            # Add charts specific to your analysis output below.
            if "z_score" in res.columns:
                st.line_chart(res.set_index("sample_id")["z_score"])

            csv = res.to_csv(index=False).encode("utf-8")
            st.download_button(
                "Download results (CSV)",
                csv,
                file_name="analysis_results.csv",
                mime="text/csv",
            )

# ──────────────────────────────────────────────────────────────────────────
# FOOTER / TRUST STRIP
# ──────────────────────────────────────────────────────────────────────────
st.markdown(
    """
    <div class="trust-strip">
        <span>🔒 Data processed locally, not shared with third parties</span>
        <span>🧪 Beta build — verify critical results independently</span>
        <span>v0.1.0</span>
    </div>
    """,
    unsafe_allow_html=True,
)
