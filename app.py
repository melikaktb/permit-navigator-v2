"""Permit Navigator - Streamlit UI.  Run:  streamlit run app.py"""

from __future__ import annotations

import hashlib
import json
import pathlib

import streamlit as st
from dotenv import load_dotenv

from agent import navigate

load_dotenv()
CACHE = pathlib.Path(__file__).parent / "cache"
CACHE.mkdir(exist_ok=True)

DEMOS = {
    "ADU in Huntington Beach": ("2000 Main St, Huntington Beach, CA 92648", "New 600 sq ft detached ADU in the backyard of a single-family home"),
    "ADU in Irvine": ("4 Sandpiper, Irvine, CA 92604", "New 600 sq ft detached ADU in the backyard of a single-family home"),
    "Re-roof in Costa Mesa": ("1950 Orange Ave, Costa Mesa, CA 92627", "Full tear-off and re-roof of a 2,000 sq ft single-family home, asphalt shingles"),
}

st.set_page_config(page_title="Permit Navigator", page_icon="🏗️", layout="wide")
st.markdown("""
<style>
.block-container {padding-top: 1.2rem;}
.pn-banner {background:#1F2328; border-radius:10px; overflow:hidden; margin-bottom:1rem;
  box-shadow:0 4px 14px rgba(0,0,0,.25);}
.pn-stripe {height:14px; background:repeating-linear-gradient(-45deg,#F5B800 0 18px,#1F2328 18px 36px);}
.pn-inner {padding:18px 24px;}
.pn-inner h1 {color:#F5B800; margin:0; font-size:2.3rem; font-weight:800; letter-spacing:.5px;}
.pn-inner p {color:#E8E2D4; margin:.3rem 0 0 0; font-size:1rem;}
.pn-tag {display:inline-block; background:#F5B800; color:#1F2328; font-weight:700; font-size:.75rem;
  padding:2px 10px; border-radius:4px; margin-right:6px; text-transform:uppercase; letter-spacing:1px;}
h2, h3 {color:#1F2328 !important; border-left:6px solid #F5B800; padding-left:10px;}
div[data-testid="stMetric"] {background:#1E3A5F; border-radius:8px; padding:12px 16px;
  background-image:linear-gradient(rgba(255,255,255,.07) 1px,transparent 1px),linear-gradient(90deg,rgba(255,255,255,.07) 1px,transparent 1px);
  background-size:18px 18px; border:2px solid #F5B800;}
div[data-testid="stMetric"] * {color:#FFFFFF !important;}
div[data-testid="stExpander"] {border:2px solid #1E3A5F; border-radius:8px; background:#FFFFFF;}
div[data-testid="stExpander"] summary {font-weight:600;}
.stButton > button {border:2px solid #1F2328; font-weight:700;}
.stButton > button[kind="primary"] {background:#F5B800; color:#1F2328; border-color:#1F2328;}
.stButton > button[kind="primary"]:hover {background:#1F2328; color:#F5B800;}
</style>
<div class="pn-banner">
  <div class="pn-stripe"></div>
  <div class="pn-inner">
    <h1>🏗️ PERMIT NAVIGATOR</h1>
    <p>Your AI permit expediter for Orange County. Enter a job address and scope; Claude reads the city's own pages live with Tavily and builds a sourced permit plan.</p>
    <p style="margin-top:10px"><span class="pn-tag">ADU</span><span class="pn-tag">Re-roof</span><span class="pn-tag">Remodel</span><span class="pn-tag">Solar</span></p>
  </div>
  <div class="pn-stripe"></div>
</div>
""", unsafe_allow_html=True)


def key(addr: str, scope: str) -> pathlib.Path:
    return CACHE / (hashlib.sha1(f"{addr.strip().lower()}|{scope.strip().lower()}".encode()).hexdigest()[:12] + ".json")


cols = st.columns(len(DEMOS))
for c, (label, (a, s)) in zip(cols, DEMOS.items()):
    if c.button(label, use_container_width=True):
        st.session_state["addr"], st.session_state["scope"] = a, s

addr = st.text_input("Job address", key="addr", placeholder="123 Main St, Huntington Beach, CA")
scope = st.text_area("Scope of work", key="scope", height=70, placeholder="e.g. 600 sq ft detached ADU")
c1, c2 = st.columns([1, 3])
go = c1.button("Build permit plan", type="primary", use_container_width=True)
use_cache = c2.checkbox("Use saved run if available (safe for live demos)", value=False)


def link(url: str | None, text: str = "source") -> str:
    return f" [[{text}]]({url})" if url else ""


def _t(x, k):
    if isinstance(x, dict):
        return str(x.get(k) or next(iter(x.values()), ""))
    return str(x)


def _s(x):
    return x.get("source") if isinstance(x, dict) else None


def _steps(permits):
    """Group permits by step. Old saved runs without steps are shown one after another."""
    groups = {}
    for i, x in enumerate(permits, 1):
        n = x.get("step") if isinstance(x, dict) else None
        try:
            n = int(n)
        except (TypeError, ValueError):
            n = i
        groups.setdefault(n, []).append(x)
    return sorted(groups.items())


def _q(text):
    return str(text).replace('"', "'")[:60]


def flow_diagram(plan):
    steps = _steps(plan.get("permits", []))
    if not steps:
        return
    total = 0
    lines = ['digraph G {', 'rankdir=LR; nodesep=0.3; ranksep=0.5;',
             'node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=11, fillcolor="#EEF2FF", color="#6366F1"];',
             'start [label="Start", shape=circle, fillcolor="#D1FAE5", color="#10B981"];']
    prev = "start"
    for idx, (n, group) in enumerate(steps):
        days = [g.get("duration_days") for g in group if isinstance(g, dict) and isinstance(g.get("duration_days"), (int, float))]
        longest = max(days) if days else None
        total += longest or 0
        par = " · in parallel" if len(group) > 1 else ""
        label = f"Step {n}{par}" + (f" · ~{longest} days" if longest else "")
        lines.append(f'subgraph cluster_{idx} {{ label="{_q(label)}"; style="rounded,dashed"; color="#94A3B8"; fontname="Helvetica"; fontsize=10;')
        ids = []
        for j, x in enumerate(group):
            nid = f"p{idx}_{j}"
            ids.append(nid)
            d = x if isinstance(x, dict) else {}
            sub = d.get("duration_days")
            lab = _q(_t(x, "name"))[:45] + (f"\\n{sub} business days" if sub else "")
            lines.append(f'{nid} [label="{lab}"];')
        lines.append("}")
        join = f"j{idx}"
        lines.append(f'{join} [shape=point, width=0.08];')
        for nid in ids:
            lines.append(f"{prev} -> {nid};")
            lines.append(f'{nid} -> {join} [arrowhead=none];')
        prev = join
    end = "Permit issued" + (f"\\n~{total} business days total" if total else "")
    lines.append(f'issued [label="{end}", fillcolor="#FEF3C7", color="#F59E0B"];')
    lines.append(f"{prev} -> issued;")
    if plan.get("inspections"):
        lines.append('insp [label="Inspections\\n' + _q(str(len(plan["inspections"]))) + ' stages", fillcolor="#FCE7F3", color="#EC4899"];')
        lines.append('final [label="Final / Done", shape=doublecircle, fillcolor="#D1FAE5", color="#10B981"];')
        lines.append("issued -> insp -> final;")
    lines.append("}")
    st.subheader("Permit roadmap")
    st.caption("Boxes in the same dashed group can run at the same time. Each group waits for the one before it.")
    st.graphviz_chart("\n".join(lines), use_container_width=True)


def render(plan: dict) -> None:
    st.success(plan.get("summary", ""))
    m = plan.get("_meta", {})
    a, b, c = st.columns(3)
    a.metric("Jurisdiction", plan.get("jurisdiction", "?"))
    b.metric("City review time", str(plan.get("timeline") or "Not published")[:40])
    c.metric("Tavily calls", m.get("tool_calls", "-"))
    flow_diagram(plan)

    left, right = st.columns(2)
    with left:
        st.subheader("Who handles it")
        st.markdown(f"**{plan.get('agency','')}**")
        p = plan.get("portal") or {}
        if p.get("name"):
            st.markdown(f"Portal: [{p['name']}]({p.get('url','')})" if p.get("url") else f"Portal: {p['name']}")
        if plan.get("contact"):
            st.markdown(f"Contact: {plan['contact']}")

        st.subheader("Permits needed")
        st.caption("Click a permit to see how long it takes and what can run at the same time.")
        steps = _steps(plan.get("permits", []))
        for stepno, group in steps:
            for x in group:
                name = _t(x, "name")
                d = x if isinstance(x, dict) else {}
                dur = d.get("duration") or (f"~{d['duration_days']} business days" if d.get("duration_days") else "Timing not published")
                with st.expander(f"Step {stepno} · {name} · ⏱ {dur}"):
                    if d.get("path"):
                        st.markdown(f"**Path:** {d['path']}")
                    st.markdown(f"**How long:** {dur}")
                    others = [_t(o, "name") for o in group if o is not x]
                    if others:
                        st.markdown("**Runs at the same time as:** " + ", ".join(others))
                    else:
                        st.markdown("**Runs at the same time as:** nothing; this step runs on its own")
                    deps = d.get("depends_on") or []
                    if deps:
                        st.markdown("**Must wait for:** " + ", ".join(map(str, deps)))
                    if d.get("concurrency_note"):
                        st.info(d["concurrency_note"])
                    if _s(x):
                        st.markdown(f"[Official source]({_s(x)})")

        st.subheader("Documents to submit")
        for d in plan.get("documents", []):
            st.markdown(f"- [ ] {_t(d, 'item')}{link(_s(d))}")

    with right:
        st.subheader("⚠️ Red flags an expediter would catch")
        for f in plan.get("red_flags", []):
            st.warning(_t(f, "flag") + link(_s(f)))

        st.subheader("Time and money")
        st.markdown(f"**City timeline:** {plan.get('timeline','')}{link(plan.get('timeline_source'))}")
        if plan.get("state_deadline"):
            st.markdown(f"**State law clock:** {plan['state_deadline']}")
        if plan.get("fees"):
            st.markdown(f"**Fees:** {plan['fees']}{link(plan.get('fees_source'))}")

        if plan.get("inspections"):
            st.subheader("Inspection sequence")
            st.markdown("\n".join(f"{i}. {s}" for i, s in enumerate(plan["inspections"], 1)))

    if plan.get("not_confirmed"):
        with st.expander("Not confirmed on official pages - call the city"):
            for n in plan["not_confirmed"]:
                st.markdown(f"- {n}")
    st.subheader("Sources")
    for s in plan.get("sources", []):
        if isinstance(s, dict):
            st.markdown(f"- [{s.get('title') or s.get('url')}]({s.get('url')})")
        else:
            st.markdown(f"- {s}")


if go and addr and scope:
    path = key(addr, scope)
    if use_cache and path.exists():
        st.info("Loaded saved run")
        render(json.loads(path.read_text()))
    else:
        with st.status("Researching like an expediter…", expanded=True) as status:
            icons = {"tool": "🔎", "thought": "💭", "error": "⚠️", "done": "✅"}

            def on_event(kind: str, msg: str) -> None:
                if kind == "thought":
                    msg = msg[:220]
                st.write(f"{icons.get(kind, '•')} {msg}")

            try:
                plan = navigate(addr, scope, on_event=on_event)
                path.write_text(json.dumps(plan, indent=2))
                status.update(label="Permit plan ready", state="complete", expanded=False)
            except Exception as exc:
                status.update(label="Something went wrong", state="error")
                st.error(str(exc))
                st.stop()
        render(plan)
