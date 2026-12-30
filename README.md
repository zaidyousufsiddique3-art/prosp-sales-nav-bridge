# Sales Navigator Bridge (independent community skill)

Create a small reviewed lead list for a permitted team account without copying profile cookies or scraping LinkedIn. Two paths: describe your target or paste your own existing Sales Navigator people-search URL. Review, import to a new Prosp V2 list, export locally, optionally transfer to V1 after explicit approval. It is not an official Prosp or LinkedIn product.

## Install (Claude Code)
Clone this repository once published (exact command below), then copy `skills/sales-nav-bridge` into `~/.claude/skills/sales-nav-bridge` (or project `.claude/skills`). For local installation from a checkout, POSIX:
```sh
git clone https://github.com/zaidyousufsiddique3-art/prosp-sales-nav-bridge.git
cd prosp-sales-nav-bridge
mkdir -p ~/.claude/skills
cp -R skills/sales-nav-bridge ~/.claude/skills/
claude mcp add --transport http prosp https://app.prosp.ai/mcp
```
PowerShell from checkout:
```powershell
git clone https://github.com/zaidyousufsiddique3-art/prosp-sales-nav-bridge.git
cd prosp-sales-nav-bridge
New-Item -ItemType Directory -Force "$HOME/.claude/skills" | Out-Null
Copy-Item -Recurse "skills/sales-nav-bridge" "$HOME/.claude/skills/"
claude mcp add --transport http prosp https://app.prosp.ai/mcp
```
Start a fresh Claude Code session if needed for discovery; use `/mcp` to authenticate through official browser OAuth for your Prosp V2 user. Connection status and workspace membership need verification. The optional plugin manifest supports local `claude --plugin-dir .` for plugin testing; the skill-copy method is the simplest. Python 3.10+ required; no third-party Python dependencies. No real test account necessary for offline tests.

Paste into Claude Code:
> Install or update the sales-nav-bridge skill from this repository. Run first-time onboarding NOW for both Prosp V2 MCP and Prosp V1 API. Let me sign into V2 through OAuth. For V1, check whether my key is configured; if missing, ask me for it via the private local key setup and offer to open the exact file. Wait for me to paste and save it, or explicitly skip V1. If Windows blocks the private file, guide me to Credential Manager or the masked terminal option. Never ask me to paste keys into this chat. Verify both setup statuses separately. Run offline tests. Do not import leads, discover V1 destinations or enroll them until separately approved.

The V1 key prompt is part of first-run onboarding, before any lead-list or CSV work. V1 transfer itself is still optional; the user can explicitly skip V1 setup and use V2/CSV only. An existing local key is not re-requested. V1 status is local only and does not verify API authentication.

### Use
> Create a lead list for our UK sender: B2B SaaS founders, 10–50 staff, English, recently posted in 30 days, only 2nd-degree contacts, 10-lead pilot. Ask for sender/workspace if unclear. Show plan and wait.

> Create a lead list using the Sales Navigator people-search URL I provide. Preserve all filters exactly. I will confirm the authorized source sender and workspace. Import a 10-lead pilot, wait for review, export CSV privately and then show V1 campaign choices.

The builder supports titles, region, industry, size, function, seniority, profile language, and recent-post toggle where documented. It does **not** support degree filters; use the authorized sender's official UI to apply 1st/2nd/3rd+ and copy the resulting URL. The existing-URL path validates exact HTTPS host/search path and query shape without claiming semantic verification of opaque filters. Confirm actual filters in UI. No automated browser sign-in. No campaign activation or messaging functions. A V1 active campaign may send after enrollment; require separate explicit consent. Only authorize accounts belonging to the proper company and individually permitted team members.

## Tests
```sh
python -m unittest discover -s tests -v
python skills/sales-nav-bridge/upstream/scripts/build_url.py --test
```
These tests are offline, using synthetic records and responses only. Actual OAuth access, provider limits, tool permissions, current V1 schema, import/export and enrollment must be verified in the user's authorized environment; no real import tested.

### Windows fallback: Credential Manager (one paste, no key file)

If the private file's Windows ACL check is blocked, do **not** weaken permissions or retry that failed setup. Use your own Windows Credential Manager instead:

1. Search for **Credential Manager** in Windows Start; choose **Windows Credentials** → **Add a generic credential**.
2. Enter exactly:
   - Internet or network address: `ProspSalesNavBridge`
   - User name: `ProspV1`
   - Password: paste your own V1 API key once. Save it yourself.
3. Close Credential Manager. Tell Claude you created the entry and explicitly approve this storage mode. Claude may run `python skills/sales-nav-bridge/scripts/v1.py --windows-key status`; only local configured/not configured/blocked status is returned. No Prosp API call occurs.
4. After separate approval for destination discovery, use the same `--windows-key` flag before `discover` or `enroll`. This option reads only the exact generic credential from the current Windows user's vault; it never enumerates, creates, edits or deletes entries, and never falls back silently to the private file or environment. The helper's existing campaign consent and enrollment safeguards remain unchanged.

If Credential Manager is unavailable in Claude's current Windows logon session or the saved credential is not supported text, use the masked terminal fallback. To rotate/remove, edit only your exact entry manually from Windows Credential Manager. No key in chat, terminal command arguments, screenshots or Git. Native OS-vault creation/read has not been tested with real credentials; the narrow reader is covered with synthetic mocked Win32 responses. Windows Login/profile restrictions may still apply.

## Sources
- [Claude Code MCP](https://code.claude.com/docs/en/mcp), [Prosp V2 MCP catalog](https://www.prosp.ai/mcp/docs), [Prosp V1 guide](https://prospai.apidocumentation.com/guide/prosp-api), [V1 spec](https://prospai.apidocumentation.com/prosp-api).
- [Microsoft Credential Manager](https://support.microsoft.com/en-us/windows/security/credential-manager-in-windows), [CredReadW](https://learn.microsoft.com/en-us/windows/win32/api/wincred/nf-wincred-credreadw), [CREDENTIALW](https://learn.microsoft.com/en-us/windows/win32/api/wincred/ns-wincred-credentialw), [CredFree](https://learn.microsoft.com/en-us/windows/win32/api/wincred/nf-wincred-credfree).
- [LinkedIn connection degrees](https://www.linkedin.com/help/linkedin/answer/a528043/)
- [LaGrowthMachine URL builder, pinned commit](https://github.com/LaGrowthMachine/gtm-system/tree/acb9aae6d2be3843aa22e303095f1cc6b06eb833/skills/sales-nav-search-builder), MIT license in vendored directory. Public upstream files only, unchanged. No attachment, private records or secrets.

## V1 transfer (optional)
**One-time key setup during onboarding (no technical key handling needed):**

1. In your Claude Code chat, ask Claude to run the setup command below from the cloned repository. It creates a blank local file and tells you the path, without reading or overwriting an existing file.

   ```sh
   python skills/sales-nav-bridge/scripts/v1.py setup
   ```
2. Sign in to the **V1** Prosp account at prosp.ai. Open Settings → API; generate or copy your API key.
3. Claude can offer to open the exact verified local file in your editor, then leave control to you. It must not inspect your editor or capture any key. On Windows, the command is `notepad "$env:USERPROFILE\.prosp-sales-nav-bridge\.env.local"`; on macOS, `open -e "$HOME/.prosp-sales-nav-bridge/.env.local"` (plain text mode). File path: `%USERPROFILE%\.prosp-sales-nav-bridge\.env.local` on Windows, `~/.prosp-sales-nav-bridge/.env.local` on Linux/macOS. It contains only `PROSP_V1_API_KEY=`. Paste your key immediately after the equals sign, then save it as plain text. Do not add quotes, spaces, comments, or other lines.
4. Return to Claude Code and say: “The key is saved.” Claude runs `python skills/sales-nav-bridge/scripts/v1.py status`. It reports configured, not configured, or blocked (format/permissions), without displaying the key or contacting Prosp. Once configured, approve read-only V1 destination discovery separately. **Never paste the key in Claude chat, screenshots, or Git. If a key is accidentally pasted into chat, revoke and regenerate it in Prosp, and use only the replacement locally. Claude must not inspect the file or ask you to display it.** The helper alone loads it locally when needed. A separately configured environment variable takes precedence; if you replace the file key and an old environment variable is present, remove that old variable yourself first.
5. To rotate or clear the key, edit the same local file yourself. Leave the assignment blank to clear it. Setup never overwrites it. If private folder permissions cannot be verified, use the helper in your own terminal with `--prompt-key` before `discover` or `enroll` instead. The prompt is masked; no key is echoed or saved. On Windows, setup verifies user-only ACLs; failure means use the masked prompt, not an insecure file. POSIX requires directory 0700 and file 0600. Use the command and review gates in the [workflow reference](skills/sales-nav-bridge/references/workflow.md). The V1 script uses only documented POST endpoints, blocks redirects, validates exact target/status and checks the target and active campaigns. It cannot independently establish campaign-to-sender assignment or workspace-wide contact membership: verify in official V1 UI. A real human must type digest-bound terminal confirmation. It stops on first failure and records partial results; no blind retry, fallback enrollment, start or message API.
