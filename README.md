# 🏗️ Permit Navigator

**An AI permit expediter for Orange County, built with Claude + Tavily.**

In Southern California every city has its own permit rules, portal, checklist and review times. Homeowners and small contractors pay expediters $150–$250/hour (or $1,500–$4,000 for a simple ADU) mostly to learn *what to submit, where, and how long it takes*. Permit Navigator does that research live: enter a job address and a scope of work, and Claude uses Tavily to find the jurisdiction, search and read the city's own building-division pages, and return a sourced permit plan.

## What you get
- Jurisdiction, issuing agency, portal link and contact
- Permits needed and their path (over-the-counter / express / plan check)
- Document checklist
- City's published review time + the California state-law deadline that applies
- Fees, inspection sequence
- **Red flags an expediter would catch** (coastal permit, HOA approval first, cool-roof rules…)
- Every line linked to the official source; anything not confirmed is listed separately

## How it uses Claude + Tavily
A Claude tool loop (`agent.py`) with four tools:
1. **Tavily Search** – confirm the jurisdiction, then search restricted to the city's official domain
2. **Tavily Extract** – read the checklist, turnaround and fee pages
3. **Tavily Map** – discover handouts on the building-division site when facts are missing
4. `submit_permit_plan` – Claude returns a structured, sourced plan

Demo jurisdictions: Huntington Beach, Irvine, Costa Mesa, unincorporated Orange County. Project types: detached ADU, re-roof (others work too).

## Run it
```bash
pip install -r requirements.txt
cp .env.example .env   # add ANTHROPIC_API_KEY and TAVILY_API_KEY
streamlit run app.py
```
CLI: `python agent.py "2000 Main St, Huntington Beach, CA" "600 sq ft detached ADU"`

Successful runs are saved in `cache/`; tick "Use saved run" for a network-proof demo.

Built at the Claude x Tavily hackathon, Irvine (EvoNexus), Dec 12 2026.
