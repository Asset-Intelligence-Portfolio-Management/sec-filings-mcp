# Set-up steps for the assistant

These steps are for Claude Code, on the user's own computer. Say what each step does before you ask for approval.

1. **Ask for the contact.** Ask which name and email address the SEC should see, and explain that both are sent to the SEC with each request because it asks for them. Never choose them, and never take them from git, the operating system or an account without asking.

2. **Check for git and uv** with `git --version` and `uv --version`. uv installs Python and the libraries. If one is missing, ask before installing it:
   - Windows: `winget install --id astral-sh.uv -e` and `winget install --id Git.Git -e`
   - macOS: `brew install uv git`

   Newly installed software may only be found in a new terminal.

3. **Download the tool** into the user's home folder. Do not put it in a folder that syncs, such as OneDrive. If the folder already exists, run `git pull` in it instead.

   ```
   git clone https://github.com/Asset-Intelligence-Portfolio-Management/sec-filings-mcp.git <home>/sec-filings-mcp
   ```

4. **Install its parts.** This creates `.venv` inside that folder and takes a minute or two the first time.

   ```
   uv sync --frozen --directory <home>/sec-filings-mcp
   ```

5. **Save the contact** as one line, name then email, in `<home>/sec-filings-mcp/contact.txt`:

   ```
   Jane Smith jane.smith@example.com
   ```

6. **Register it** for all of the user's projects, with full paths.

   Windows:

   ```
   claude mcp add -s user sec-filings -- <home>\sec-filings-mcp\.venv\Scripts\python.exe <home>\sec-filings-mcp\server.py
   ```

   macOS or Linux:

   ```
   claude mcp add -s user sec-filings -- <home>/sec-filings-mcp/.venv/bin/python <home>/sec-filings-mcp/server.py
   ```

   If the `claude` command is not found, back up `.claude.json` in the user's home folder, then add this under `mcpServers` and leave everything else in the file as it is. Do not print the file: it can hold access tokens.

   ```json
   "sec-filings": { "type": "stdio", "command": "<full path to python>", "args": ["<full path to server.py>"] }
   ```

7. **Check it.** `claude mcp get sec-filings` should say it is connected. If it does not, run it once more, because the first start is the slowest.

8. **Finish.** Tell the user to start a new Claude Code session, because this one cannot see the new tools, and to ask: *What revenue did Nvidia report for its latest quarter? Give me the filing, its date and where the figure is.*

If a download is blocked or a step fails, show the user the exact error and stop. Do not work around a security setting.

Any other assistant that supports MCP can use the same command and path as step 6 in its own settings.
