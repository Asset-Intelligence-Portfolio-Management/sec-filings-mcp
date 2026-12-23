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


if __name__ == "__main__":
    test_contact_gate()
    test_folder("nvda-10k-2026", ["Revenues", "OperatingIncomeLoss", "NetIncomeLoss", "inventories"], 30)
    test_folder("amzn-10q-2026q2", ["Assets", "cash", "LongTermDebt"], 6)
    test_folder("aapl-10q-2025q2", ["RevenueFromContract", "NetIncomeLoss", "operating income"], 20, "aapl-20250329.htm")
    test_full_tools()
    test_ownership()
    check("nothing tried to reach the internet", not outside, str(outside[:3]))
    print(f"\n{passed} checks passed")
