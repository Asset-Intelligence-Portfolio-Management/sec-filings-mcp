"""SEC filings for Claude Code, and any other assistant that uses MCP.

Runs the MCP server that ships inside EdgarTools (13 read-only tools) and adds three things:

1. The SEC contact is read from contact.txt beside this file on every call. While it is
   missing, every tool says so at once and nothing is sent to the SEC. EdgarTools' own
   behaviour on some paths is to prompt on stdin, which is the channel the MCP client
   talks on, so an unset contact could hang the server.
2. Downloads are kept in cache/ beside this file instead of the user profile.
3. edgar_reported_figures: figures exactly as tagged in one filing, each with its filing,
   filing date, place in the filing, XBRL tag, period and a link to the figure.
   EdgarTools' own financial tables and trends carry none of that.
"""
from __future__ import annotations

import functools
import os
import re
import sys
from pathlib import Path
from typing import Any, Optional

HERE = Path(__file__).resolve().parent
CONTACT_FILE = HERE / "contact.txt"

# Set before edgar is imported: it creates its cache at import.
os.environ["EDGAR_LOCAL_DATA_DIR"] = str(HERE / "cache" / "data")
os.environ["EDGAR_CACHE_DIR"] = str(HERE / "cache" / "index")
os.environ.pop("EDGAR_IDENTITY", None)  # contact.txt is the only source
# numpy reserves memory for every processor core, and each open chat runs its own copy of this server.
os.environ["OPENBLAS_NUM_THREADS"] = "1"

from edgar.ai.mcp import server as upstream  # noqa: E402
from edgar.ai.mcp.tools import base  # noqa: E402
from edgar.xbrl.core import element_catalog_key  # noqa: E402

CONTACT_MESSAGE = (
    "The SEC contact is not set, so nothing was sent to the SEC. The SEC asks automated programs to "
    "give a contact name and email with each request (no account, key or fee). Ask the user which name "
    f"and email to use, then save them as one line in {CONTACT_FILE}, for example: "
    "Jane Smith jane.smith@example.com. Never choose them yourself."
)

EXTRA_INSTRUCTIONS = """

SOURCING RULE for this installation: a figure described as reported must carry its filing, filing date and
place in the filing. Use edgar_reported_figures for that. The financial tables in edgar_company, edgar_trends
and edgar_compare are standardised from the SEC's company-facts feed, may be derived (Q4, trailing twelve
months, gross profit) and carry no filing reference: use them to explore, not to cite."""

STATEMENT_ORDER = {"IncomeStatement": 0, "BalanceSheet": 1, "CashFlowStatement": 2, "ComprehensiveIncome": 3,
                   "StatementOfEquity": 4}


def read_contact() -> Optional[str]:
    """The contact line, or None when it is missing or has no email address in it."""
    try:
        contact = CONTACT_FILE.read_text(encoding="utf-8-sig").strip()
    except FileNotFoundError:
        return None
    return contact if "@" in contact and "\n" not in contact else None


_call_tool = base.call_tool_handler


async def call_with_contact(name: str, arguments: dict[str, Any]) -> base.ToolResponse:
    contact = read_contact()
    if contact is None:
        return base.error(CONTACT_MESSAGE, error_code="SEC_CONTACT_NOT_SET")
    if os.environ.get("EDGAR_IDENTITY") != contact:
        from edgar import set_identity
        set_identity(contact)
    return await _call_tool(name, arguments)


def find_place(xbrl, fact: dict[str, Any]) -> Optional[str]:
    """The section of the filing (its XBRL role) that presents this figure.

    EdgarTools gives a figure the first statement its tag appears in, so revenue by region came out as
    "Consolidated Statements of Income" when it is in the segment note. A split figure belongs to the
    section that also presents the split it is made on.
    """
    if not fact["is_dimensioned"]:
        return fact.get("statement_role")
    needed = {element_catalog_key(fact["concept"])}
    for key, member in fact.items():
        if key.startswith("dim_"):
            needed |= {key[4:], element_catalog_key(member)}
    return next((role for role, tree in xbrl.presentation_trees.items() if needed <= tree.all_nodes.keys()), None)


def select_figures(xbrl, search: list[str], segments: bool = False, period_end: Optional[str] = None,
                   document_url: Optional[str] = None) -> list[dict[str, Any]]:
    """Every numeric figure in the filing whose XBRL tag or label matches one of the search terms."""
    # Definitions read "9952151 - Statement - Consolidated Statements of Income"; drop the number.
    place_names = {s["role"]: re.sub(r"^\d+ - ", "", s.get("definition") or "") for s in xbrl.get_all_statements()}
    terms = [t.lower().replace(" ", "") for t in search]
    rows, seen = [], set()
    for fact in xbrl.facts.get_facts():
        if fact.get("numeric_value") is None or fact.get("is_nil") or (fact["is_dimensioned"] and not segments):
            continue
        end = fact.get("period_end") or fact.get("period_instant")
        if period_end and str(end) != period_end:
            continue
        tag = fact["concept"]
        label = fact.get("original_label") or fact.get("label") or ""
        names = (tag.split(":")[-1].lower(), label.lower().replace(" ", ""))
        ranks = [0 if t in names else 1 for t in terms if any(t in n for n in names)]
        if not ranks:
            continue
        # A filing tags the same figure again wherever it repeats it; keep the first.
        identity = (tag, fact.get("context_ref"), fact.get("value"), fact.get("decimals"), fact.get("unit_ref"))
        if identity in seen:
            continue
        seen.add(identity)
        row = {
            "label": label,
            "value": fact["numeric_value"],
            "unit": fact.get("currency") or fact.get("unit_ref"),
            "period": f"{fact['period_start']} to {end}" if fact.get("period_start") else f"at {end}",
            "place": place_names.get(find_place(xbrl, fact)) or "not stated by the filing's tags: follow the link",
            "xbrl_tag": tag,
            "xbrl_id": fact.get("fact_id"),
        }
        if fact.get("preferred_sign") == -1:
            row["sign"] = "the filing's statement shows this with the opposite sign"
        if fact.get("full_dimension_label"):
            row["segment"] = fact["full_dimension_label"]
        if document_url and fact.get("fact_id"):
            row["link"] = f"{document_url}#{fact['fact_id']}"
        order = (min(ranks), fact["is_dimensioned"], STATEMENT_ORDER.get(fact.get("statement_type"), 9))
        rows.append((order, str(end), str(fact.get("period_start") or ""), row))
    rows.sort(key=lambda r: r[2], reverse=True)  # the quarter before the year to date
    rows.sort(key=lambda r: r[1], reverse=True)  # latest period first
    rows.sort(key=lambda r: r[0])                # exact name, company total, then statement order
    return [r[3] for r in rows]


def find_filing(identifier: Optional[str], form: str, accession_number: Optional[str]):
    if accession_number:
        from edgar import find
        return find(search_id=accession_number)
    # Original filings only: an amendment often carries part of the report.
    filings = base.resolve_company(identifier).get_filings(form=form, amendments=False)
    return filings[0] if filings else None


@base.tool(
    name="edgar_reported_figures",
    read_only=True,
    description="""Figures exactly as the company tagged them in ONE filing, each with its filing, filing date, place in the filing, XBRL tag, period and a link to the figure. Use this whenever a figure will be quoted as reported. Nothing is derived or standardised.

A 10-Q usually tags the quarter and the year to date, so check the period on each row.

Examples:
- Latest annual revenue and net income: identifier="NVDA", search=["Revenues", "NetIncomeLoss"]
- Latest quarter by segment: identifier="AMZN", form="10-Q", search=["OperatingIncomeLoss"], segments=true
- One known filing: accession_number="0000320193-24-000123", search=["total net sales"]""",
    params={
        "search": {
            "type": "array", "items": {"type": "string"},
            "description": "Words to find in the XBRL tag or the filing's own line label, e.g. ['Revenues', 'operating income']",
        },
        "identifier": {"type": "string", "description": "Ticker, CIK or company name (uses the latest filing of the form)"},
        "form": {"type": "string", "description": "10-K (default), 10-Q, 20-F or 40-F", "default": "10-K"},
        "accession_number": {"type": "string", "description": "A specific filing instead of the latest one"},
        "segments": {
            "type": "boolean", "default": False,
            "description": "Include figures split by segment, product, geography and so on",
        },
        "period_end": {"type": "string", "description": "Only figures for the period ending on this date, YYYY-MM-DD"},
        "limit": {"type": "integer", "description": "Max figures (default 25, max 200)", "default": 25,
                  "minimum": 1, "maximum": 200},
    },
    required=["search"],
)
async def edgar_reported_figures(search: list[str], identifier: Optional[str] = None, form: str = "10-K",
                                 accession_number: Optional[str] = None, segments: bool = False,
                                 period_end: Optional[str] = None, limit: int = 25) -> Any:
    search = [t for t in ([search] if isinstance(search, str) else search) if t.strip()]
    if not search or not (identifier or accession_number):
        return base.error("Give search words, and either identifier or accession_number.",
                          error_code="INVALID_ARGUMENTS")
    filing = find_filing(identifier, form, accession_number)
    if filing is None:
        return base.error(
            f"No {form} found for {accession_number or identifier}.",
            suggestions=["Foreign companies that report to the SEC file 20-F or 40-F instead of 10-K",
                         "Many non-US companies file nothing with the SEC: use the company's own report"],
            error_code="FILING_NOT_FOUND")
    xbrl = filing.xbrl()
    if xbrl is None:
        return base.error(
            f"The {filing.form} filed {filing.filing_date} ({filing.accession_number}) has no tagged figures.",
            suggestions=["Read the statements as text with edgar_read"], error_code="NO_XBRL_DATA")
    rows = select_figures(xbrl, search, segments, period_end, filing.filing_url)
    if not rows:
        return base.error(
            f"Nothing in the {filing.form} filed {filing.filing_date} ({filing.accession_number}) matches {search}.",
            suggestions=["Try the words the company uses on the statement, or a shorter word",
                         "Set segments=true if the figure is only given by segment",
                         "Drop period_end to see which periods the filing covers"],
            error_code="NO_MATCH")
    figures = rows[:min(max(int(limit), 1), 200)]
    return base.success({
        "company": filing.company,
        "cik": str(filing.cik),
        "filing": {"form": filing.form, "accession_number": filing.accession_number,
                   "filed": str(filing.filing_date), "period_of_report": str(filing.period_of_report),
                   "document": filing.filing_url},
        "matched": len(rows),
        "returned": len(figures),
        "figures": figures,
    })


base.call_tool_handler = call_with_contact
upstream.setup_edgar_identity = lambda: None  # its log message points to a setting this server ignores

upstream._import_tools()
for _name in ("edgar_company", "edgar_trends", "edgar_compare"):
    base.TOOLS[_name]["description"] += (
        "\n\nFigures here are standardised, may be derived and carry no filing reference. "
        "To quote a figure as reported, use edgar_reported_figures.")

# EdgarTools writes instructions for the assistant but does not pass them on over stdio.
upstream.InitializationOptions = functools.partial(
    upstream.InitializationOptions, instructions=upstream.SERVER_INSTRUCTIONS + EXTRA_INSTRUCTIONS)

if __name__ == "__main__":
    upstream.main(sys.argv[1:])
