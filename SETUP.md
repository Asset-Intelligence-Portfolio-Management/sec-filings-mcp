# Set-up steps for the assistant

These steps are for Claude Code, on the user's own computer. Say what each step does before you ask for approval.

`<home>` below is the user's own folder: `%USERPROFILE%` on Windows, `~` on macOS and Linux. Write it out in full, and keep the quotation marks, because the path may contain a space.

1. **Look for an existing copy** with `claude mcp list`. If an SEC filings tool is already there, under this name or another, tell the user and ask before adding a second one. Two copies give Claude the same tools twice.

2. **Ask for the contact.** Ask which name and email address the SEC should see, and explain that both are sent to the SEC with each request because it asks for them. Never choose them, and never take them from git, the operating system or an account without asking.

3. **Check for git and uv** with `git --version` and `uv --version`. uv installs Python and the libraries. If one is missing, ask before installing it:
   - Windows: `winget install --id astral-sh.uv -e` and `winget install --id Git.Git -e`
   - macOS: `brew install uv git`. Without Homebrew, use the installers at https://docs.astral.sh/uv/ and https://git-scm.com

   If newly installed software is not found, ask the user to restart Claude Code and carry on from this step.

4. **Download the tool** straight into `<home>`. Do not put it in a folder that syncs, such as OneDrive, which on Windows often includes Desktop and Documents. If the folder already exists, run `git pull` in it instead and carry on with the next step.

   ```
   git clone https://github.com/Asset-Intelligence-Portfolio-Management/sec-filings-mcp.git "<home>/sec-filings-mcp"
   ```

5. **Install its parts.** This creates `.venv` inside that folder and takes a minute or two the first time.

   ```
   uv sync --frozen --directory "<home>/sec-filings-mcp"
   ```

6. **Save the contact** as one line, name then email, in `<home>/sec-filings-mcp/contact.txt`:

   ```
   Jane Smith jane.smith@example.com
   ```

7. **Register it** for all of the user's projects, with full paths.

   Windows:

   ```
   claude mcp add -s user sec-filings -- "<home>\sec-filings-mcp\.venv\Scripts\python.exe" "<home>\sec-filings-mcp\server.py"
   ```

   macOS or Linux:

   ```
   claude mcp add -s user sec-filings -- "<home>/sec-filings-mcp/.venv/bin/python" "<home>/sec-filings-mcp/server.py"
   ```

   If the `claude` command is not found, back up `.claude.json` in the user's home folder, then add this to the `mcpServers` at the top level of the file (not the one inside a project) and leave everything else as it is. JSON needs each backslash doubled. Do not print the file: it can hold access tokens.

   ```json
   "sec-filings": { "type": "stdio", "command": "<full path to python>", "args": ["<full path to server.py>"] }
   ```

8. **Check it, in two parts.**
   - This asks the SEC one real question, using the contact. It should print Nvidia's latest quarterly revenue with its filing and date.

     ```
     uv run --frozen --directory "<home>/sec-filings-mcp" python test/check_live.py
     ```

   - `claude mcp get sec-filings` should then say it is connected. If it does not, run `claude mcp get sec-filings` again, because the first start is the slowest.

9. **Finish.** Tell the user to start a new Claude Code session, because this one cannot see the new tools, and to ask: *What revenue did Nvidia report for its latest quarter? Give me the filing, its date and where the figure is.*

If a download is blocked or a step fails, show the user the exact error and stop. Do not work around a security setting.

Any other assistant that supports MCP can use the same command and path as step 7 in its own settings.
