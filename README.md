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
> Install the sales-nav-bridge skill from this reviewed repository using its README. Configure Prosp V2 MCP with the official endpoint only, let me complete OAuth, and verify my identity/workspaces. Do not ask for passwords or keys in chat. Run offline tests. Do not import or enroll any leads until I approve the plan.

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

## Sources
- [Claude Code MCP](https://code.claude.com/docs/en/mcp), [Prosp V2 MCP catalog](https://www.prosp.ai/mcp/docs), [Prosp V1 guide](https://prospai.apidocumentation.com/guide/prosp-api), [V1 spec](https://prospai.apidocumentation.com/prosp-api).
- [LinkedIn connection degrees](https://www.linkedin.com/help/linkedin/answer/a528043/)
- [LaGrowthMachine URL builder, pinned commit](https://github.com/LaGrowthMachine/gtm-system/tree/acb9aae6d2be3843aa22e303095f1cc6b06eb833/skills/sales-nav-search-builder), MIT license in vendored directory. Public upstream files only, unchanged. No attachment, private records or secrets.

## V1 transfer (optional)
Use the V1-specific key from Settings → API privately in your own terminal session; never paste it into Claude chat. With no configured env var, the helper prompts for a hidden key only in an interactive terminal; alternatively set PROSP_V1_API_KEY securely. Use the command and review gates in the [workflow reference](skills/sales-nav-bridge/references/workflow.md). The V1 script uses only documented POST endpoints, blocks redirects, validates exact target/status and checks the target and active campaigns. It cannot independently establish campaign-to-sender assignment or workspace-wide contact membership: verify in official V1 UI. A real human must type digest-bound terminal confirmation. It stops on first failure and records partial results; no blind retry, fallback enrollment, start or message API.
