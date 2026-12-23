"""Fetch the real SEC filings the offline tests read, about 23 MB, into samples/.

They come from EdgarTools' own test files on GitHub, at the version installed here,
so nothing is asked of the SEC and no contact is needed.
"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import urlopen

BASE = "https://raw.githubusercontent.com/dgunning/edgartools/v6.7.0/"
SAMPLES = Path(__file__).resolve().parent.parent / "samples"
XBRL = [".xsd", "_cal.xml", "_def.xml", "_htm.xml", "_lab.xml", "_pre.xml"]

SETS = {
    "nvda-10k-2026": [f"tests/fixtures/xbrl/nvda/10k_2026/nvda-20260125{s}" for s in XBRL]
                     + ["tests/fixtures/xbrl/nvda/10k_2026/metadata.json"],
    "amzn-10q-2026q2": [f"tests/fixtures/xbrl/amzn/10q_2026q2/amzn-20260630{s}" for s in XBRL]
                       + ["tests/fixtures/xbrl/amzn/10q_2026q2/manifest.json"],
    "aapl-10q-2025q2": [f"tests/fixtures/attachments/aapl/20250329/aapl-20250329{s}" for s in XBRL + [".htm"]],
    "aapl-10k-2024": ["data/sgml/0000320193-24-000123.txt"],
    "lng-10k-2025": ["tests/fixtures/html/lng/10k/lng-10-k-2026-02-26.html"],
    "form4-snow": ["data/form4.snow.xml"],
    "13f-kahn": ["tests/fixtures/13f/kahn-0001039565-22-000009/holdings.xml"],
}


def fetch(job):
    folder, path = job
    target = SAMPLES / folder / path.rsplit("/", 1)[1]
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        with urlopen(BASE + path, timeout=90) as response:
            data = response.read()
        target.write_bytes(data)
    return f"{target.stat().st_size:>12,}  {folder}/{target.name}"


if __name__ == "__main__":
    jobs = [(folder, path) for folder, paths in SETS.items() for path in paths]
    with ThreadPoolExecutor(8) as pool:
        for line in pool.map(fetch, jobs):
            print(line)
