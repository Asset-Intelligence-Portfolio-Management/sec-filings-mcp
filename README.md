# SEC filings for Claude Code

Created by Dameon Deans.

Ask Claude about any company that files with the US regulator, the SEC, and the answer comes from the filing itself. Every reported figure arrives with the filing it came from, the date it was filed, where it sits in the document and a link straight to the number.

It is free, needs no account or key, and only reads.

## What you can ask

| You want | Ask something like |
| - | - |
| A reported figure | What revenue did Nvidia report for its latest quarter? Give me the filing, its date and where the figure is. |
| A split by segment | Show Amazon's operating income by segment from its latest 10-Q. |
| The text of a filing | Summarise the risk factors in Cheniere's latest 10-K. |
| Insider trades | Which Nvidia insiders have bought or sold in the last 90 days? |
| A fund manager's US holdings | What does Berkshire Hathaway hold, and what changed last quarter? |
| Executive pay | What was the chief executive of Apple paid last year? |
| Any mention of a topic | Which companies have mentioned helium shortages in their filings this year? |
| The notes to the accounts | What does Microsoft say about its lease commitments? |

## Set it up

1. Open Claude Code.
2. Paste this:

   > Set up the SEC filings tool for me from https://github.com/Asset-Intelligence-Portfolio-Management/sec-filings-mcp. Read SETUP.md in that repository and follow it.

3. Claude asks which name and email address to use, then installs everything. Approve the steps as it asks.
4. Start a new Claude Code session and try one of the questions above.

The first set-up downloads the tool and its parts, which take up 330 MB.

### Why it needs a name and email

The SEC asks for a contact from any software that reads its website, so that it can get in touch if there is a problem. Your name and email go to the SEC with each request and nowhere else. They are kept in one file on your own computer, `contact.txt`, which is never uploaded here. Until that file exists the tool refuses every question and sends nothing.

To change them later, edit that one line. The change applies from your next question.

## Quoting a figure

Ask Claude for the figure **as reported**, with its filing and place. It then uses `edgar_reported_figures`, which returns the numbers exactly as the company filed them.

The tools that compare companies or show long trends use standardised numbers, some of them calculated. They are useful for exploring. Go back to the reported figure before you quote one.

Check the period as well: a 10-Q usually gives both the quarter and the year to date.

## What it does not cover

- **Companies that file nothing with the SEC**, which is most companies listed only outside the US. Use their own reports.
- **Prices, analyst estimates and valuation ratios.** Filings do not contain them.
- **The date of an insider trade in the summary list.** The list shows the date each form was filed, and the trade usually came up to two business days earlier. Ask Claude to open the form for the trade date.
- **A fund manager's full portfolio.** A 13F shows US-listed long positions only and is filed up to 45 days after the quarter ends. The answer names the quarter and filing it used. If the fund has filed a correction that only adds holdings, the answer says so and leaves them out.
- **Tagged figures before 2009.** Older filings can be read as text.

Foreign companies with a US listing file a 20-F or 40-F instead of a 10-K. Both can be requested, and the 20-F has been tested.

## The tools

Claude chooses between these for you.

| Tool | What it does |
| - | - |
| `edgar_reported_figures` | Figures exactly as filed, each with its filing, date, place and link |
| `edgar_company` | A company's profile, financial summary, recent filings and ownership |
| `edgar_search` | Finds companies, and lists filings by type |
| `edgar_filing` | Opens one filing and says what is in it |
| `edgar_read` | Reads sections of a filing, such as risk factors or management's discussion |
| `edgar_notes` | Reads the notes to the accounts |
| `edgar_text_search` | Searches the text of all filings |
| `edgar_ownership` | Insider trades, and fund managers' 13F holdings |
| `edgar_proxy` | Executive pay and governance |
| `edgar_fund` | US mutual funds, ETFs, business development companies and money market funds |
| `edgar_compare` | Compares companies side by side, on standardised figures |
| `edgar_trends` | Growth over several years, on standardised figures |
| `edgar_screen` | Finds companies by industry, exchange or state |
| `edgar_monitor` | The latest filings as they arrive |

## Update or remove it

To update, ask Claude Code: *Update my SEC filings tool: pull the latest version in its folder and run `uv sync --frozen`.*

To remove it, ask: *Remove the sec-filings MCP server and delete its folder.*

Filings you have read are kept in the tool's `cache` folder, at 1 to 10 MB each, so that they open faster next time. You can delete that folder whenever you like.

## How it works

`server.py` starts the server that comes with [EdgarTools](https://github.com/dgunning/edgartools), an open-source library by Dwight Gunning released under the MIT licence, and adds three things: the contact check, a local cache, and `edgar_reported_figures`. It runs on your computer and talks to the SEC directly.

The EdgarTools version is fixed in `uv.lock`, because `server.py` depends on how that version works inside. After changing it, run the checks. The first two compare what the tools return with real filings, with the internet blocked during the comparison. The third asks the SEC one live question:

```
uv run --frozen python test/get_samples.py
uv run --frozen python test/check_offline.py
uv run --frozen python test/check_live.py
```
