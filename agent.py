"""Permit Navigator agent: Claude + Tavily tool loop that acts like a permit expediter.

Give it a job address and a scope of work. It finds the jurisdiction, searches and reads
the city's own building-division pages with Tavily, and returns a sourced permit plan.
"""

from __future__ import annotations

import json
import os
import time
from typing import Callable

from anthropic import Anthropic
from tavily import TavilyClient

MODEL = os.getenv("PERMIT_MODEL", "claude-sonnet-5-5")

# Official domains for the demo jurisdictions. The agent restricts searches to these.
JURISDICTIONS = {
    "Huntington Beach": {
        "domain": "huntingtonbeachca.gov",
        "building_page": "https://www.huntingtonbeachca.gov/departments/community_development/building_inspection/index.php",
    },
    "Irvine": {
        "domain": "cityofirvine.gov",
        "building_page": "https://cityofirvine.gov/building-permits-and-inspections",
    },
    "Costa Mesa": {
        "domain": "costamesaca.gov",
        "building_page": "https://www.costamesaca.gov/government/departments-and-divisions/community-development/building-safety",
    },
    "Unincorporated Orange County": {
        "domain": "pwds.oc.gov",
        "building_page": "https://pwds.oc.gov/service-areas/oc-development-services/permitting-services/faqs",
    },
}

STATE_LAW = """California state rules that apply in every city (cite these when relevant):
- ADU/JADU: city must approve or deny a complete application within 60 days, ministerial, no hearing (Gov. Code 66317).
- SB 1211 (2025): up to 8 detached ADUs on an existing multifamily lot; no replacement parking.
- AB 2533 (2025): amnesty path to legalize unpermitted ADUs built before 2020.
- SB 9 + SB 450: duplex / lot split on single-family lots; decision within 60 days.
- AB 2234 / AB 1114: post-entitlement permits - completeness in 15 business days, decision in 30 business days (<=25 units).
- SB 379: instant online permits for home solar up to 38.4 kW.
- Title 24 Part 6: cool roof rules apply when more than 50% of a roof is replaced; Class A roof in Very High Fire Hazard Severity Zones.
"""

TOOLS = [
    {
        "name": "tavily_search",
        "description": "Search the web. Use include_domains to restrict to a city's official site.",
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "include_domains": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["query"],
        },
    },
    {
        "name": "tavily_extract",
        "description": "Read the full content of up to 3 official URLs (checklists, fee schedules, turnaround tables).",
        "input_schema": {
            "type": "object",
            "properties": {
                "urls": {"type": "array", "items": {"type": "string"}, "maxItems": 3},
                "query": {"type": "string", "description": "What you are looking for on the pages."},
            },
            "required": ["urls"],
        },
    },
    {
        "name": "tavily_map",
        "description": "List the pages under a building-division URL to discover handouts and checklists.",
        "input_schema": {
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "instructions": {"type": "string"},
            },
            "required": ["url"],
        },
    },
    {
        "name": "submit_permit_plan",
        "description": "Submit the final permit plan. Call this exactly once, at the end.",
        "input_schema": {
            "type": "object",
            "properties": {
                "jurisdiction": {"type": "string"},
                "agency": {"type": "string", "description": "Department that issues the permit"},
                "portal": {"type": "object", "properties": {"name": {"type": "string"}, "url": {"type": "string"}}},
                "contact": {"type": "string", "description": "Phone and/or email from the city page"},
                "summary": {"type": "string", "description": "2 sentence plain-English answer"},
                "permits": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string"},
                            "path": {"type": "string", "description": "Over-the-counter / express / plan check"},
                            "source": {"type": "string"},
                            "duration": {"type": "string", "description": "How long this permit/review takes, e.g. '20 business days (1st review)'"},
                            "duration_days": {"type": "integer", "description": "Best estimate in business days"},
                            "step": {"type": "integer", "description": "Order in the process. Permits with the SAME step number can run at the same time"},
                            "depends_on": {"type": "array", "items": {"type": "string"}, "description": "Names of permits that must be approved first"},
                            "concurrency_note": {"type": "string", "description": "One line: can it run alongside others, and why"},
                        },
                        "required": ["name", "path", "duration", "duration_days", "step"],
                    },
                },
                "documents": {
                    "type": "array",
                    "items": {"type": "object", "properties": {"item": {"type": "string"}, "source": {"type": "string"}}, "required": ["item"]},
                },
                "fees": {"type": "string"},
                "fees_source": {"type": "string"},
                "timeline": {"type": "string", "description": "City's published review time"},
                "timeline_source": {"type": "string"},
                "state_deadline": {"type": "string", "description": "State law clock that applies, if any"},
                "inspections": {"type": "array", "items": {"type": "string"}},
                "red_flags": {
                    "type": "array",
                    "items": {"type": "object", "properties": {"flag": {"type": "string"}, "source": {"type": "string"}}, "required": ["flag"]},
                    "description": "Things an experienced expediter would warn about",
                },
                "not_confirmed": {"type": "array", "items": {"type": "string"}, "description": "What you could not confirm from official pages"},
                "sources": {"type": "array", "items": {"type": "object", "properties": {"title": {"type": "string"}, "url": {"type": "string"}}}},
            },
            "required": ["jurisdiction", "agency", "summary", "permits", "documents", "timeline", "red_flags", "sources"],
        },
    },
]


def system_prompt() -> str:
    juris = "\n".join(
        f"- {name}: search domain {j['domain']}, building page {j['building_page']}"
        for name, j in JURISDICTIONS.items()
    )
    return f"""Today is {time.strftime('%Y-%m-%d')}. You are Permit Navigator, an experienced Southern California permit expediter.
A contractor or homeowner gives you a job address and scope. Produce the permit plan an expediter would.

Steps (be efficient - about 5 to 7 tool calls total):
1. Confirm the jurisdiction for the address with one tavily_search (city vs unincorporated Orange County; note coastal zone or fire hazard zone if relevant).
2. tavily_search restricted (include_domains) to that city's official domain for the scope, e.g. "detached ADU submittal requirements" or "re-roof permit".
3. tavily_extract the 2-3 most useful official pages (submittal checklist, turnaround times, fees). Always include the building page.
4. Only if key facts are missing, tavily_map the building page and extract one more page.
5. Call submit_permit_plan.

Rules:
- Use only facts from pages you retrieved, plus the state-law list below. Put the source URL on every permit, document, fee, timeline and red flag.
- If a fact is not on an official page, put it in not_confirmed instead of guessing.
- Keep items short (one line each). Write for a busy contractor.
- For each permit give duration, duration_days, step and depends_on. Use the SAME step number for permits/reviews that run in parallel
  (e.g. Fire and Public Works clearances alongside Building plan check) and a higher step for ones that must wait (e.g. Planning approval
  before Building submittal, fees and issuance after all clearances). Base durations on the city's published times when available.

Known jurisdictions:
{juris}

{STATE_LAW}"""


def _trim(result: dict, name: str) -> dict:
    """Keep tool results small so the loop stays fast and cheap."""
    if name == "tavily_search":
        return {"results": [
            {"title": r.get("title"), "url": r.get("url"), "content": (r.get("content") or "")[:600]}
            for r in result.get("results", [])[:5]
        ]}
    if name == "tavily_extract":
        return {"results": [
            {"url": r.get("url"), "content": (r.get("raw_content") or "")[:7000]}
            for r in result.get("results", [])
        ], "failed": [f.get("url") for f in result.get("failed_results", [])]}
    if name == "tavily_map":
        return {"urls": result.get("results", [])[:60]}
    return result


def run_tool(tavily: TavilyClient, name: str, args: dict) -> dict:
    if name == "tavily_search":
        kw = {"query": args["query"], "search_depth": "advanced", "max_results": 5}
        if args.get("include_domains"):
            kw["include_domains"] = args["include_domains"]
        return tavily.search(**kw)
    if name == "tavily_extract":
        urls = args["urls"][:3]
        kw = {"urls": urls}
        if args.get("query"):
            kw["query"] = args["query"]
            kw["chunks_per_source"] = 5
        try:
            return tavily.extract(**kw)
        except TypeError:  # older tavily-python without query support
            return tavily.extract(urls=urls)
    if name == "tavily_map":
        kw = {"url": args["url"], "max_depth": 2, "limit": 60}
        if args.get("instructions"):
            kw["instructions"] = args["instructions"]
        return tavily.map(**kw)
    return {"error": f"unknown tool {name}"}


def describe(name: str, args: dict) -> str:
    if name == "tavily_search":
        dom = f" on {', '.join(args['include_domains'])}" if args.get("include_domains") else ""
        return f"Searching{dom}: \"{args['query']}\""
    if name == "tavily_extract":
        return "Reading official pages: " + ", ".join(args["urls"][:3])
    if name == "tavily_map":
        return f"Mapping site: {args['url']}"
    return name


def navigate(address: str, scope: str, on_event: Callable[[str, str], None] = lambda kind, msg: None,
             max_turns: int = 10) -> dict:
    client = Anthropic()
    tavily = TavilyClient()
    messages: list = [{"role": "user", "content": f"Job address: {address}\nScope of work: {scope}"}]
    calls = 0
    started = time.time()

    for turn in range(max_turns):
        force = turn == max_turns - 1
        resp = client.messages.create(
            model=MODEL,
            max_tokens=4096,
            system=system_prompt(),
            tools=TOOLS,
            tool_choice={"type": "tool", "name": "submit_permit_plan"} if force else {"type": "auto"},
            messages=messages,
        )
        messages.append({"role": "assistant", "content": resp.content})
        for b in resp.content:
            if b.type == "text" and b.text.strip():
                on_event("thought", b.text.strip())

        uses = [b for b in resp.content if b.type == "tool_use"]
        if not uses:
            messages.append({"role": "user", "content": "Now call submit_permit_plan with the plan."})
            continue

        results = []
        for b in uses:
            if b.name == "submit_permit_plan":
                plan = dict(b.input)
                plan["_meta"] = {"address": address, "scope": scope, "tool_calls": calls,
                                 "seconds": round(time.time() - started, 1), "model": MODEL}
                on_event("done", f"Permit plan ready ({calls} Tavily calls, {plan['_meta']['seconds']}s)")
                return plan
            calls += 1
            on_event("tool", describe(b.name, b.input))
            try:
                out = _trim(run_tool(tavily, b.name, b.input), b.name)
            except Exception as exc:  # keep going; the model can recover
                out = {"error": str(exc)}
                on_event("error", f"{b.name} failed: {exc}")
            results.append({"type": "tool_result", "tool_use_id": b.id, "content": json.dumps(out)[:30000]})
        messages.append({"role": "user", "content": results})

    raise RuntimeError("Agent did not produce a permit plan")


if __name__ == "__main__":
    import sys
    from dotenv import load_dotenv

    load_dotenv()
    addr = sys.argv[1] if len(sys.argv) > 1 else "2000 Main St, Huntington Beach, CA 92648"
    sc = sys.argv[2] if len(sys.argv) > 2 else "New 600 sq ft detached ADU in the backyard"
    plan = navigate(addr, sc, on_event=lambda k, m: print(f"[{k}] {m}"))
    print(json.dumps(plan, indent=2))
