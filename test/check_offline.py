"""Offline proof on real SEC filings (run get_samples.py first). No network, no SEC contact needed.

Each figure the server returns is compared with the filing's own document, read here by a
separate parser, so EdgarTools is not marking its own work.
"""
import asyncio
import json
import logging
import re
import socket
import sys
from html.parser import HTMLParser
from pathlib import Path
from types import SimpleNamespace
from xml.etree import ElementTree

HERE = Path(__file__).resolve().parent
S = HERE.parent / "samples"
sys.path.insert(0, str(HERE.parent))

_connect = socket.socket.connect
outside = []


def loopback_only(sock, address):
    if address[0] not in ("127.0.0.1", "::1"):
        outside.append(address)
        raise OSError(f"test blocks the network: {address}")
    return _connect(sock, address)


def no_lookups(host, *args, **kwargs):
    outside.append(host)
    raise socket.gaierror(f"test blocks the network: {host}")


socket.socket.connect = loopback_only
socket.getaddrinfo = no_lookups

import server  # noqa: E402
import edgar  # noqa: E402
from edgar import Filing  # noqa: E402
from edgar.ai.mcp.tools import base, ownership, reader  # noqa: E402
from edgar.xbrl.xbrl import XBRL  # noqa: E402

logging.disable(logging.CRITICAL)
passed = 0


def check(what, ok, detail=""):
    global passed
    if not ok:
        raise SystemExit(f"FAIL  {what}  {detail}")
    passed += 1
    print(f"ok    {what}  {detail}")


class InlineFigures(HTMLParser):
    """Every <ix:nonFraction> in a filing's HTML: id -> (tag, value), from the printed text."""

    def __init__(self):
        super().__init__()
        self.found, self.open = {}, []

    def handle_starttag(self, tag, attrs):
        if tag == "ix:nonfraction":
            self.open.append((dict(attrs), []))

    def handle_data(self, data):
        for _, text in self.open:
            text.append(data)

    def handle_endtag(self, tag):
        if tag == "ix:nonfraction" and self.open:
            a, text = self.open.pop()
            digits = re.sub(r"[^\d.]", "", "".join(text))
            if digits.strip("."):
                value = float(digits) * 10 ** int(a.get("scale") or 0) * (-1 if a.get("sign") == "-" else 1)
                self.found[a["id"]] = (a["name"], value)


def printed(html):
    parser = InlineFigures()
    parser.feed(html)
    return parser.found


def instance(path):
    return {e.get("id"): e.text for e in ElementTree.parse(path).iter() if e.get("contextRef")}


def same(a, b):
    return abs(a - b) <= 1e-9 * max(abs(a), abs(b), 1)


def test_contact_gate():
    real = server.read_contact
    server.read_contact = lambda: None
    for name in base.TOOLS:
        reply = json.loads(asyncio.run(server.call_with_contact(name, {"identifier": "NVDA"})).to_json())
        if reply.get("error_code") != "SEC_CONTACT_NOT_SET":
            raise SystemExit(f"FAIL  {name} ran without a contact: {reply}")
    check("no contact: every tool refuses", not outside, f"{len(base.TOOLS)} tools, nothing sent")
    server.read_contact = real


def test_folder(folder, search, expected_rows, html=None):
    xbrl = XBRL.from_directory(S / folder)
    rows = server.select_figures(xbrl, search, segments=True, document_url="doc")
    check(f"{folder}: figures found", len(rows) >= expected_rows, f"{len(rows)} rows for {search}")
    filed = instance(next((S / folder).glob("*_htm.xml")))
    wrong = [r for r in rows if not same(float(filed[r["xbrl_id"]]), r["value"])]
    check(f"{folder}: every value equals the filed XBRL", not wrong, str(wrong[:1]))
    unplaced = [r for r in rows if r["place"].startswith("not stated")]
    print(f"      placed {len(rows) - len(unplaced)} of {len(rows)}")
    if html:
        on_page = printed((S / folder / html).read_text(encoding="utf-8"))
        wrong = [r for r in rows if r["xbrl_id"] not in on_page or not same(on_page[r["xbrl_id"]][1], r["value"])]
        check(f"{folder}: every link lands on that printed figure", not wrong, str(wrong[:1]))
    return rows


def test_full_tools():
    """The tools end to end on Apple's complete FY2024 10-K submission."""
    path = S / "aapl-10k-2024" / "0000320193-24-000123.txt"
    filing = Filing.from_sgml(path)
    edgar.find = reader.find = lambda search_id: filing
    server.read_contact = lambda: "Offline Test test@example.com"  # never sent: the network is blocked

    def call(name, **arguments):
        return json.loads(asyncio.run(server.call_with_contact(name, arguments)).to_json())

    reply = call("edgar_reported_figures", accession_number="0000320193-24-000123",
                 search=["NetIncomeLoss", "PaymentsToAcquirePropertyPlantAndEquipment"])
    check("edgar_reported_figures end to end", reply["success"])
    data = reply["data"]
    print("     ", json.dumps(data["filing"]))
    for row in data["figures"][:2] + data["figures"][-1:]:
        print("     ", json.dumps(row))
    on_page = printed(filing.html())
    wrong = [r for r in data["figures"] if not same(on_page[r["xbrl_id"]][1], r["value"])]
    check("  values and links match the printed 10-K", not wrong, str(wrong[:1]))
    check("  no match is said plainly",
          call("edgar_reported_figures", accession_number="x", search=["zzzz"])["error_code"] == "NO_MATCH")

    reply = call("edgar_read", accession_number="0000320193-24-000123", sections=["risk_factors"], max_chars=20000)
    text = reply["data"]["sections"]["risk_factors"]
    sample = " ".join(text[4000:].split()[:12])
    page = " ".join(re.sub(r"<[^>]+>", " ", filing.html()).split())
    check("edgar_read returns Item 1A", "risk" in text.lower() and len(text) > 15000, f"{len(text):,} characters")
    print("      passage:", sample, "| on the page:", sample.replace("’", "&#8217;") in page or sample in page)


def test_ownership():
    from edgar.ownership import Form4, Ownership, owners
    owners.Entity = lambda cik: None  # live, EdgarTools asks the SEC whether each insider is a person or a company
    xml = (S / "form4-snow" / "form4.snow.xml").read_text(encoding="utf-8")
    form4 = Form4(**Ownership.parse_xml(xml))
    entry = ownership._insider_entry(SimpleNamespace(form="4", filing_date="sample", accession_number="sample",
                                                     obj=lambda: form4))
    root = ElementTree.fromstring(xml)
    filed = [float(e.find("transactionAmounts/transactionShares/value").text)
             for e in root.iter("nonDerivativeTransaction")]
    got = [t["shares"] for t in entry["transactions"] if not t["is_derivative"]]
    check("Form 4: shares traded match the filed XML", sum(filed) == sum(got),
          f"{entry['insider_name']}, {entry['title']}: {sum(got):,.0f} shares in {len(got)} of {len(filed)} lines")

    from edgar.thirteenf.parsers.infotable_xml import parse_infotable_xml
    xml = (S / "13f-kahn" / "holdings.xml").read_text(encoding="utf-8")
    values = [int(e.text) for e in ElementTree.fromstring(xml).iter() if e.tag.endswith("}value")]
    table = parse_infotable_xml(xml)
    rows = base._holding_rows(table, len(table))
    check("13F: holdings match the filed XML", len(rows) == len(values), f"{len(rows)} lines")
    print("      top line:", rows[0], "| filed values sum", f"{sum(values):,}", "| read", f"{int(table['Value'].sum()):,}")


def test_only_what_is_used():
    """A company's filing list comes in pages, newest first. The tools read past the first only when they need to,
    and every answer is the one the whole list gives."""
    from collections import defaultdict
    from datetime import date, timedelta
    from edgar.entity import data, submissions
    from edgar.entity.filings import EntityFiling
    from edgar.ownership import Form4, Ownership
    form4 = Form4(**Ownership.parse_xml((S / "form4-snow" / "form4.snow.xml").read_text(encoding="utf-8")))
    EntityFiling.obj, EntityFiling.xbrl = lambda self: form4, lambda self: None  # the list is on test, not the filings
    asked = []

    def quarter_before(day):
        return max(end for year in (int(day[:4]) - 1, int(day[:4])) for end in
                   (f"{year}-{last}" for last in ("03-31", "06-30", "09-30", "12-31")) if end < day)

    def page(first_day, count, forms):
        """One filing a day going back in time, numbered by the day. `forms` go in turn, by the day's last digit."""
        days = [(date.today() - timedelta(days=first_day + i)).isoformat() for i in range(count)]
        blank = dict.fromkeys(("act", "fileNumber", "items", "size", "isXBRL", "isInlineXBRL", "primaryDocument",
                               "primaryDocDescription"), [""] * count)
        return {"accessionNumber": [f"0000000001-26-{first_day + i:06}" for i in range(count)], "filingDate": days,
                "reportDate": [quarter_before(d) for d in days], "acceptanceDateTime": [d + "T12:00:00.000Z" for d in days],
                "form": [forms.get(i % 10, "8-K") for i in range(count)], **blank}

    def answer(url):
        asked.append(url)
        if "older" in url:
            return page(100, 300, {9: "10-K", 4: "4", 2: "10-Q", 5: "13F-HR", 7: "DEF 14A"})
        recent = page(0, 100, {9: "10-K", 4: "4"})
        return defaultdict(lambda: None, cik="1", name="Long List Inc", tickers=["LONG"], exchanges=["NYSE"], addresses={
            "mailing": defaultdict(str), "business": defaultdict(str)}, filings={"recent": recent, "files": [{"name": "older"}]})

    submissions.download_json = data._IMPORT_CACHE["edgar.httprequests.download_json"] = answer
    server.read_contact = lambda: "Offline Test test@example.com"
    rows_shown = server.rows_shown

    def reads_on(name, shows="", identifier="1", **arguments):
        """Whether the call reads the older page, having checked its answer against the whole list's."""
        answers = []
        for rule in (lambda query: None, rows_shown):
            server.rows_shown, asked[:] = rule, []
            answers.append(asyncio.run(server.call_with_contact(name, {"identifier": identifier, **arguments})).to_json())
        if answers[0] != answers[1] or shows not in answers[1]:
            raise SystemExit(f"FAIL  {name} {arguments} differs from the whole list, or lacks {shows}: {answers[1][:300]}")
        return any("older" in url for url in asked)

    enough = [reads_on("edgar_reported_figures", "26-000009", search=["x"]),
              reads_on("edgar_read", "26-000009", form="10-K"),
              reads_on("edgar_filing", "26-000009", form="10-K"),
              reads_on("edgar_notes", form="10-K"),
              reads_on("edgar_search", "26-000019", search_type="filings"),
              reads_on("edgar_search", "26-000099", search_type="filings", form="10-K", limit=10),
              reads_on("edgar_ownership", "26-000054", analysis_type="insiders", days=60, limit=50),
              reads_on("edgar_ownership", "26-000014", analysis_type="insiders", days=300, limit=2),
              reads_on("edgar_company", "26-000009", include=["filings"])]
    check("filing list: the first page is enough when it holds all the tool shows", not any(enough), f"{len(enough)} calls")
    needed = [reads_on("edgar_reported_figures", "26-000102", search=["x"], form="10-Q"),
              reads_on("edgar_read", "26-000102", form="10-Q"),
              reads_on("edgar_filing", "26-000102", form="10-Q"),
              reads_on("edgar_notes", form="10-Q"),
              reads_on("edgar_search", "26-000102", search_type="filings", form="10-Q"),
              reads_on("edgar_search", "26-000109", search_type="filings", form="10-K", limit=11),
              reads_on("edgar_ownership", "26-000144", analysis_type="insiders", days=150, limit=50),
              reads_on("edgar_ownership", "26-000105", analysis_type="fund_portfolio"),
              reads_on("edgar_ownership", analysis_type="portfolio_diff"),
              reads_on("edgar_company", '"insider_filing_count": 40', include=["ownership"]),
              reads_on("edgar_proxy", filing_index=1),
              reads_on("edgar_search", identifier="2115436", search_type="filings")]  # ExxonMobil, which succeeded another
    check("filing list: a filing further back is still found", all(needed), f"{len(needed)} calls")

    index_page = SimpleNamespace(primary_html_document=SimpleNamespace(document="report.htm"), period_of_report="2025-12-27")
    light = SimpleNamespace(_sgml=None, base_dir="folder", homepage=index_page)
    whole = SimpleNamespace(_sgml="read", filing_url="folder/whole.htm", period_of_report="2025-12-31")
    check("link and period: from the index page when the submission was not downloaded",
          server.document_and_period(light) == ("folder/report.htm", "2025-12-27")
          and server.document_and_period(whole) == ("folder/whole.htm", "2025-12-31"))


def test_latest_13f():
    """A fund's portfolio is its latest quarter's, whatever was filed last, and the answer says what it rests on.
    The first case is Berkshire Hathaway's list as it stood on 14th August 2025, with made-up holdings."""
    import pandas as pd
    from collections import defaultdict
    from datetime import datetime
    from edgar.entity import data, submissions
    from edgar.entity.filings import EntityFiling
    from edgar.thirteenf import ThirteenF
    server.read_contact = lambda: "Offline Test test@example.com"
    MARCH, JUNE = "2025-03-31", "2025-06-30"
    #       number       form        quarter filed         kind of correction  shares held
    march = ("25-005701", "13F-HR", MARCH, "2025-05-15", None, {"APPLE": 300, "VISA": 80})
    june = ("25-008343", "13F-HR", JUNE, "2025-08-14", None, {"APPLE": 280, "VISA": 80, "NUCOR": 6})
    added = ("25-008361", "13F-HR/A", MARCH, "2025-08-14", "NEW HOLDINGS", {"NUCOR": 1})
    filed, asked = {}, []

    def page(rows):
        blank = dict.fromkeys(("act", "fileNumber", "items", "size", "isXBRL", "isInlineXBRL", "primaryDocument",
                               "primaryDocDescription"), [""] * len(rows))
        return {"accessionNumber": [f"0000950123-{r[0]}" for r in rows], "filingDate": [r[3] for r in rows],
                "reportDate": [r[2] for r in rows], "acceptanceDateTime": [r[3] + "T20:00:00.000Z" for r in rows],
                "form": [r[1] for r in rows], **blank}

    def report(self):
        """EdgarTools' own 13F, so its comparison is what runs, holding what the case gives it."""
        _, form, quarter, _, kind, shares, *own = filed[self.accession_number]
        quarter = own[0] if own else quarter
        thirteenf = object.__new__(ThirteenF)
        thirteenf.filing = thirteenf._actual_filing = self
        thirteenf._previous_holding_report_cached = False
        thirteenf.primary_form_information = SimpleNamespace(
            report_period=datetime.fromisoformat(quarter or "1900-01-01"), signature=SimpleNamespace(name="", title=""),
            summary_page=SimpleNamespace(total_value=1, total_holdings=len(shares), other_managers=[]),
            cover_page=SimpleNamespace(is_amendment=kind is not None, amendment_number=None,
                                       amendment_info=SimpleNamespace(amendment_type=kind or None),
                                       filing_manager=SimpleNamespace(name="Fund")))
        thirteenf.__dict__["holdings"] = pd.DataFrame(
            [{"Issuer": n, "Cusip": n, "Ticker": n, "SharesPrnAmount": s, "Value": s} for n, s in shares.items()])
        return thirteenf

    def ask(name, rows, older=(), **arguments):
        filed.clear(), asked.clear()
        filed.update({f"0000950123-{r[0]}": r for r in [*rows, *older]})

        def answer(url):
            asked.append(url)
            if "older" in url:
                return page(older)
            return defaultdict(lambda: None, cik="1", name="Fund", tickers=[], exchanges=[], addresses={
                "mailing": defaultdict(str), "business": defaultdict(str)},
                filings={"recent": page(rows), "files": [{"name": "older"}] if older else []})

        submissions.download_json = data._IMPORT_CACHE["edgar.httprequests.download_json"] = answer
        return json.loads(asyncio.run(server.call_with_contact(name, {"identifier": "1", **arguments})).to_json())

    def portfolio(rows, older=()):
        reply = ask("edgar_ownership", rows, older, analysis_type="fund_portfolio")
        got = reply.get("data", {})
        return ({h["company"]: h["shares"] for h in got.get("holdings", [])}, got.get("report_used", {}), reply)

    def changes(rows, older=()):
        got = ask("edgar_ownership", rows, older, analysis_type="portfolio_diff")["data"]
        return got, {c["ticker"]: c["status"] for c in got["changes"]}

    real, EntityFiling.obj = EntityFiling.obj, report
    try:
        berkshire = [added, june, march]
        held, used, reply = portfolio(berkshire)
        check("13F: a late correction to an earlier quarter does not displace the latest quarter",
              held == june[5] and used["quarter_ended"] == JUNE and used["accession_number"].endswith(june[0])
              and reply["data"]["accession_number"].endswith(june[0]) and not used["notes"], str(used["notes"]))
        got, status = changes(berkshire)
        check("13F: the change is June against March, and the extra March holdings are named",
              (got["current_period"], got["previous_period"]) == (JUNE, MARCH)
              and status == {"APPLE": "DECREASED", "VISA": "UNCHANGED", "NUCOR": "NEW"}
              and added[0] in got["compared_with"]["notes"][0] and "NOT included" in got["compared_with"]["notes"][0]
              and "NEW may have been held before" in got["caution"] and list(got)[0] == "report_used")

        whole = ("25-009001", "13F-HR/A", JUNE, "2025-09-01", "RESTATEMENT", {"APPLE": 290, "VISA": 80})
        held, used, _ = portfolio([whole, june, march])
        got, status = changes([whole, june, march])
        check("13F: a full correction replaces the report, in the comparison too",
              held == whole[5] and used["form"] == "13F-HR/A" and "replaces" in used["notes"][0]
              and got["previous_period"] == MARCH and status == {"APPLE": "DECREASED", "VISA": "UNCHANGED"}, str(status))

        more = ("25-009002", "13F-HR/A", JUNE, "2025-09-02", "NEW HOLDINGS", {"SECRET": 5})
        held, used, _ = portfolio([more, whole, june, march])
        check("13F: extra holdings are named, not shown as the portfolio",
              held == whole[5] and more[0] in used["notes"][0] and len(used["notes"]) == 2)
        unknown = (more[0], "13F-HR/A", JUNE, more[3], "", more[5])
        held, used, _ = portfolio([unknown, june])
        check("13F: a correction of no stated kind is named and not used",
              held == june[5] and "does not say" in used["notes"][0])
        _, _, reply = portfolio([more, march])
        check("13F: only extra holdings for the latest quarter: no portfolio is given",
              not reply["success"] and JUNE in reply["error"], reply["error"][:60])
        for wrong in ("2052-06-30", "2025-02-09", ""):
            shown = f"'{wrong}'"
            slip = ("25-009003", "13F-HR", wrong, "2025-09-03", None, {"WRONG": 1})
            held, used, _ = portfolio([slip, june])
            check(f"13F: a filing with {shown} for its quarter, inside too, is named and not used",
                  held == june[5] and slip[0] in used["notes"][0] and "check it" in used["notes"][0])
            # The list is wrong and the filing itself is right: a later quarter, then corrections to March.
            held, used, _ = portfolio([(*slip[:3], "2025-10-03", None, {"RIGHT": 1}, "2025-09-30"), june])
            right = held == {"RIGHT": 1} and used["quarter_ended"] == "2025-09-30"
            for day in ("2025-05-30", "2025-08-20"):  # before the latest quarter ended, and after
                full = ("25-006001", "13F-HR/A", wrong, day, "RESTATEMENT", {"APPLE": 250, "VISA": 80, "NUCOR": 6})
                extra = (*full[:4], "NEW HOLDINGS", {"NUCOR": 6})
                order = (lambda c: [june, c, march]) if day < JUNE else (lambda c: [c, june, march])
                got, status = changes(order((*full, MARCH)))
                right &= (status == {"APPLE": "INCREASED", "VISA": "UNCHANGED", "NUCOR": "UNCHANGED"}
                          and got["compared_with"]["form"] == "13F-HR/A" and "caution" not in got)
                got, _ = changes(order((*extra, MARCH)))
                right &= full[0] in got["compared_with"]["notes"][0] and "caution" in got
                for lost in (full, extra):  # the filing does not say either
                    got, _ = changes(order((*lost, "")))
                    right &= full[0] in got["report_used"]["notes"][0] and "could alter any change" in got["caution"]
            check(f"13F: with {shown} in the list, the filing's own quarter is used, or the doubt is stated", right)
        held, used, _ = portfolio([june, (*full[:3], "2025-05-30", *full[4:], ""), march])
        check("13F: an unclear filing from before the quarter ended does not qualify its holdings",
              held == june[5] and not used["notes"])

        december = ("25-001701", "13F-HR", "2024-12-31", "2025-02-14", None, {"APPLE": 240})
        said = []
        for missing in ([june, december], [june, added, december], [june]):
            reply = ask("edgar_ownership", missing, analysis_type="portfolio_diff")
            said.append(not reply["success"] and MARCH in reply["error"])
        check("13F: no whole report for the quarter before: no comparison is given", all(said), reply["error"][:75])
        got, _ = changes([june, march, december])
        check("13F: a comparison with both corrections absent carries no caution", "caution" not in got)

        old = ("25-000001", "8-K", "", "2025-06-01", None, {})
        held, _, _ = portfolio([added], [june, march])
        check("13F: the report is looked for further back when the first page has only a correction",
              held == june[5] and any("older" in url for url in asked))
        held, _, _ = portfolio([june, old], [march])
        first = held == june[5] and not any("older" in url for url in asked)
        got, _ = changes([june, old], [march])
        check("13F: a first page that goes back past the quarter is enough, and the comparison reads on",
              first and got["previous_period"] == MARCH and any("older" in url for url in asked))
        # Berkshire filed its report for 1998 a day after the one for 1999. Here the two are on different pages.
        late = ("00-000118", "13F-HR", "1998-12-31", "2000-02-15", None, {"LATE": 1})
        right = ("00-000102", "13F-HR", "1999-12-31", "2000-02-14", None, {"RIGHT": 1})
        used = [portfolio([late], [right])[1], *(ask(name, [late], [right], form="13F-HR")["data"]["report_used"]
                                                for name in ("edgar_read", "edgar_filing"))]
        check("13F: a late report for an old quarter does not hide the latest one on the next page",
              all(u["accession_number"].endswith(right[0]) for u in used))
        held, used, _ = portfolio([june], [whole])
        check("13F: a full correction on the next page is still found", held == whole[5] and used["form"] == "13F-HR/A")

        reply = ask("edgar_read", berkshire, form="13F-HR", sections=["holdings"])
        listed = ask("edgar_filing", berkshire, form="13F-HR")
        check("13F: edgar_read and edgar_filing open the same report",
              "NUCOR | 6 shares" in json.dumps(reply) and reply["data"]["report_used"]["quarter_ended"] == JUNE
              and listed["data"]["report_used"]["accession_number"].endswith(june[0]))
    finally:
        EntityFiling.obj = real


if __name__ == "__main__":
    test_contact_gate()
    test_folder("nvda-10k-2026", ["Revenues", "OperatingIncomeLoss", "NetIncomeLoss", "inventories"], 30)
    test_folder("amzn-10q-2026q2", ["Assets", "cash", "LongTermDebt"], 6)
    test_folder("aapl-10q-2025q2", ["RevenueFromContract", "NetIncomeLoss", "operating income"], 20, "aapl-20250329.htm")
    test_full_tools()
    test_ownership()
    test_latest_13f()
    test_only_what_is_used()
    check("nothing tried to reach the internet", not outside, str(outside[:3]))
    print(f"\n{passed} checks passed")
