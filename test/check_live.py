"""Asks the SEC for Nvidia's latest quarterly revenue, the way an assistant would. Needs contact.txt."""
import asyncio
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import server  # noqa: E402

logging.disable(logging.CRITICAL)
question = {"identifier": "NVDA", "form": "10-Q", "search": ["Revenues"], "limit": 1}
reply = json.loads(asyncio.run(server.call_with_contact("edgar_reported_figures", question)).to_json())
if not reply["success"]:
    sys.exit(f"FAIL  {reply.get('error_code')}: {reply.get('error')}")
filing, figure = reply["data"]["filing"], reply["data"]["figures"][0]
print(f"ok    Nvidia revenue ${figure['value'] / 1e6:,.0f}m, {figure['period']}")
print(f"      {filing['form']} filed {filing['filed']}, {figure['place']}")
print(f"      {figure['link']}")
