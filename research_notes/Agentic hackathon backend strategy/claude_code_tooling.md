# Claude Code tooling for a 4-hour, spec-defined backend hackathon (Rust/axum on Azure), state as of 2026-12-10

Research date 2026-12-10. Official docs were fetched live from code.claude.com. The official plugin catalog was downloaded and parsed from `anthropics/claude-plugins-official`. Target environment: Windows 11 with Git Bash, Node 26, Python 3.14, Azure CLI and gh. Rust and Docker are not installed. "(search summary)" marks a source seen only through a web-search summary, not fetched in full. Treat those as weaker evidence.

## 1. Current Claude Code features and file formats (skills, subagents, plugins/marketplaces, hooks, settings/permissions, CLAUDE.md, headless)

### Takeaway
Everything is a committable file. Skills live at `.claude/skills/<name>/SKILL.md`, and custom slash commands are now merged into skills. Subagents live at `.claude/agents/*.md` and need only `name` and `description`. Hooks, permissions and enabled plugins go in `.claude/settings.json`, and project MCP servers go in `.mcp.json`. For a compile-heavy Rust build, the strongest controls that run every time are a `Stop` hook that exits 2 until `cargo check` and `cargo test` pass, plus a permission allowlist. CLAUDE.md should stay short: commands, pinned versions and decisions Claude can't work out from the code.

### Cited Findings

#### Skills (`SKILL.md`)
- Locations: project `.claude/skills/<skill-name>/SKILL.md` (commit it to share it), personal `~/.claude/skills/<skill-name>/SKILL.md`, and plugin `<plugin>/skills/<skill-name>/SKILL.md`. Plugin skills are invoked as `/plugin-name:skill-name`. A nested `<subdir>/.claude/skills/` loads for sessions in or below that subdirectory. On a name clash, enterprise beats personal and personal beats project — [Skills docs](https://code.claude.com/docs/en/skills)
- Layout: `SKILL.md` is required. `reference.md` and `examples.md` are optional and load only when needed. Files in `scripts/` are executed, not loaded into context — [Skills docs](https://code.claude.com/docs/en/skills)
- Every frontmatter field is optional, and `description` is the recommended one. Frontmatter is read only if `---` is the file's first line, and unrecognized fields are ignored without error. The documented fields are `name`, `description`, `when_to_use`, `argument-hint`, `arguments`, `disable-model-invocation`, `user-invocable`, `allowed-tools`, `disallowed-tools`, `model`, `effort` (low/medium/high/xhigh/max), `context` (`fork`), `agent` (subagent type used with `context: fork`), `background`, `hooks`, `paths` (globs that activate the skill), `shell` (`bash`/`powershell`), `metadata`, `license` and `compatibility` — [Skills docs](https://code.claude.com/docs/en/skills)
- In the skill listing, `description` plus `when_to_use` is truncated at 1,536 characters — [Skills docs](https://code.claude.com/docs/en/skills)
- Invocation: Claude loads a skill automatically when its description matches the task, or you type `/skill-name`. `disable-model-invocation: true` makes a skill user-only. `user-invocable: false` makes it Claude-only — [Skills docs](https://code.claude.com/docs/en/skills)
- "Commands are merged into skills." `.claude/commands/*.md` files keep working. To add supporting files, move `.claude/commands/deploy.md` to `.claude/skills/deploy/SKILL.md`. You still type `/deploy` — [Skills docs](https://code.claude.com/docs/en/skills)
- Size: "Keep `SKILL.md` under 500 lines." A skill's body loads only when invoked, then stays in context across turns — [Skills docs](https://code.claude.com/docs/en/skills)
- Substitutions: `$ARGUMENTS`, `$ARGUMENTS[N]`/`$N`, `$name`, `${CLAUDE_SKILL_DIR}`, `${CLAUDE_PROJECT_DIR}` and `${CLAUDE_SESSION_ID}`. `` !`command` `` runs before Claude sees the skill, and its output replaces the placeholder. "If a command fails, the whole skill invocation aborts" — [Skills docs](https://code.claude.com/docs/en/skills)
- Portability: outside Claude Code (claude.ai uploads, the Skills API) only `name`, `description`, `license`, `compatibility`, `metadata` and `allowed-tools` are allowed. Other keys cause a hard error — [Skills docs](https://code.claude.com/docs/en/skills)
- Verbatim example: a skill whose only frontmatter is `description: Summarizes uncommitted changes...`, with ``!`git diff HEAD` `` injected into the body — [Skills docs](https://code.claude.com/docs/en/skills)

#### Subagents (`.claude/agents/*.md`)
- Priority, highest first: managed settings, then the `--agents` CLI flag, then `.claude/agents/`, then `~/.claude/agents/`, then a plugin's `agents/`. Directories are scanned recursively, and identity comes from the `name` field, not the file path — [Subagents docs](https://code.claude.com/docs/en/sub-agents)
- Required fields are `name` (at most 256 characters, no `:`) and `description`. Field names are camelCase. Optional fields: `tools`, `disallowedTools`, `model`, `permissionMode`, `maxTurns`, `autoCompactWindow`, `skills` (preloads the full content), `mcpServers`, `hooks`, `memory` (user/project/local), `background`, `omitClaudeMd`, `effort`, `isolation` (`worktree`), `color`, `initialPrompt` and `experimental` — [Subagents docs](https://code.claude.com/docs/en/sub-agents)
- `model` accepts `sonnet`, `opus`, `haiku`, `fable`, a full ID such as `claude-opus-5-5`, or `inherit`. Resolution order: the per-invocation parameter, then frontmatter, then `CLAUDE_CODE_SUBAGENT_MODEL`, then the parent's model — [Subagents docs](https://code.claude.com/docs/en/sub-agents)
- If `tools` is omitted, the subagent inherits the main conversation's tools. Background subagents, the default, get a smaller built-in set. `disallowedTools` is applied first, then `tools` is resolved against what remains — [Subagents docs](https://code.claude.com/docs/en/sub-agents)
- `permissionMode`, `mcpServers`, `hooks` and `initialPrompt` are ignored for plugin subagents. If the main session is in `bypassPermissions`, `acceptEdits` or auto mode, the subagent runs in that mode and ignores the field — [Subagents docs](https://code.claude.com/docs/en/sub-agents)
- Subagents can spawn subagents up to three layers below the main conversation. `CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH=1` turns nesting off — [Subagents docs](https://code.claude.com/docs/en/sub-agents)
- `isolation: worktree` runs the subagent in a temporary git worktree. "By default, the copy branches from your default branch, not the parent session's `HEAD`." Bash commands that resolve to the main checkout fail — [Subagents docs](https://code.claude.com/docs/en/sub-agents)
- Built-in subagents: Explore (read-only search), Plan, general-purpose, plus `claude`, `statusline-setup`, `claude-code-guide` and `web-fetch` — [Subagents docs](https://code.claude.com/docs/en/sub-agents)
- Verbatim example: `name: code-reviewer`, `tools: Read, Glob, Grep`, `model: sonnet`, followed by a system-prompt body — [Subagents docs](https://code.claude.com/docs/en/sub-agents)

#### Hooks
- Events include `SessionStart`, `UserPromptSubmit`, `PreToolUse`, `PermissionRequest`, `PostToolUse`, `PostToolUseFailure`, `PostToolBatch`, `Notification`, `SubagentStart`, `SubagentStop`, `TaskCreated`, `TaskCompleted`, `Stop`, `StopFailure`, `TeammateIdle`, `PreCompact`, `PostCompact`, `WorktreeCreate`, `WorktreeRemove`, `FileChanged`, `SessionEnd` and others, 34 in all — [Hooks reference](https://code.claude.com/docs/en/hooks)
- Shape: `"hooks": { "<Event>": [ { "matcher": "...", "hooks": [ { "type": "command", "command": "...", "timeout": N, "if": "Bash(rm *)" } ] } ] }` — [Hooks reference](https://code.claude.com/docs/en/hooks)
- Matchers: `"*"`, `""` or an omitted matcher matches everything. A matcher made only of letters, digits, `_`, `-`, spaces, `,` and `|` is an exact name or list, such as `"Edit|Write"` or `"Edit, Write"`. Any other character makes it an unanchored JavaScript regex: `"Edit.*"` also matches `NotebookEdit`, so use `^Edit$` for an exact match. MCP tools are named `mcp__<server>__<tool>`, so use `mcp__memory__.*`. Plugin servers are named `mcp__plugin_<plugin>_<server>__<tool>` — [Hooks reference](https://code.claude.com/docs/en/hooks)
- The `if` field narrows a handler with one permission-rule pattern, such as `"Bash(git *)"` or `"Edit(*.ts)"` — [Hooks reference](https://code.claude.com/docs/en/hooks)
- Handler types: `command`, `http`, `mcp_tool`, `prompt` and `agent` (experimental). Default timeouts are 600 s for command, http and mcp_tool, 30 s for prompt, and 60 s for agent — [Hooks reference](https://code.claude.com/docs/en/hooks)
- Exit codes: 0 means success, and stdout JSON is applied. 2 is a blocking error, and stderr is the reason. Any other code is non-blocking unless the hook sets `"onFailure": "block"`. Per event: `PreToolUse` exit 2 blocks the tool call. `PostToolUse` exit 2 does not block, because the tool already ran, but stderr is shown to Claude. `Stop` exit 2 prevents Claude from stopping and continues the conversation — [Hooks reference](https://code.claude.com/docs/en/hooks)
- JSON output fields: `decision: "block"` with `reason` (for PostToolUse, Stop, SubagentStop and others), `hookSpecificOutput.additionalContext`, `continue`, `stopReason` and `systemMessage`. Each string is capped at 10,000 characters. Longer output is saved to a file, and Claude gets the path plus a 2,000-character preview — [Hooks reference](https://code.claude.com/docs/en/hooks)
- `"async": true` runs the hook in the background with no timeout enforced. `"asyncRewake": true` wakes Claude on exit 2 — [Hooks reference](https://code.claude.com/docs/en/hooks)
- Windows: the `shell` field is `"bash"` (Git Bash, the default) or `"powershell"`, which becomes the default when Git Bash isn't installed. `CLAUDE_CODE_GIT_BASH_PATH` sets the Git Bash location. Exec form (`command` plus `args`) needs a real executable. "`.cmd` and `.bat` shims from npm don't work in exec form" — [Hooks reference](https://code.claude.com/docs/en/hooks)
- `CLAUDE_PROJECT_DIR` is the project root and "stays fixed when Claude enters a worktree" — [Hooks reference](https://code.claude.com/docs/en/hooks)
- Official PostToolUse example: matcher `"Edit|Write"`, command `f=$(jq -r '.tool_input.file_path') && npx prettier --write --ignore-unknown "$f"`. The protect-files example normalizes Windows backslashes with `FILE_PATH="${FILE_PATH//\\//}"` — [Hooks guide](https://code.claude.com/docs/en/hooks-guide)
- Stop-hook loop guard: "Claude Code overrides a Stop hook after it blocks eight times in a row with no tool call from Claude in between". Scripts can check `stop_hook_active` and `exit 0` when it is true — [Hooks guide](https://code.claude.com/docs/en/hooks-guide). `CLAUDE_CODE_STOP_HOOK_BLOCK_CAP` raises the cap — [Best practices](https://code.claude.com/docs/en/best-practices)
- Official Stop-gate example, verbatim: `{ "hooks": { "Stop": [ { "hooks": [ { "type": "command", "command": "pnpm tsc --noEmit 1>&2 || exit 2" } ] } ] } }`. For real enforcement, use command, http or mcp_tool hooks, because prompt and agent hooks aren't deterministic — [Best practices](https://code.claude.com/docs/en/best-practices)

#### Plugins and marketplaces (file formats and commands)
- A marketplace is `.claude-plugin/marketplace.json`. It requires `name`, `owner` and a `plugins` array, and each entry needs `name` and `source`. Example: `{"name":"my-marketplace","owner":{"name":"Your Name"},"plugins":[{"name":"my-first-plugin","source":"./plugins/my-first-plugin","description":"..."}]}` — [Create a marketplace](https://code.claude.com/docs/en/plugin-marketplaces)
- Source types: a relative path written from the marketplace root with no `..`, `{ "source": "github", "repo": "org/repo" }`, `git-subdir`, `url`, `archive`, `npm` and `command`. Keep the entry name identical to the plugin.json name. The name `claude-plugins-official` is reserved — [Create a marketplace](https://code.claude.com/docs/en/plugin-marketplaces)
- Commands: `claude plugin validate <dir>`, `claude plugin marketplace add <dir|owner/repo|url>`, `claude plugin install <plugin>@<marketplace>`, `claude plugin list`, `claude plugin details <name>`, `/reload-plugins` and `claude plugin marketplace remove <name>` — [Create a marketplace](https://code.claude.com/docs/en/plugin-marketplaces)
- The manifest is `.claude-plugin/plugin.json`, and it is optional. Only `name` (kebab-case) is required. Every other component sits at the plugin root, not inside `.claude-plugin/`: `skills/`, `commands/`, `agents/`, `hooks/hooks.json`, `.mcp.json`, `.lsp.json`, `bin/` (on the Bash PATH while the plugin is enabled), `output-styles/` and `monitors/`. Component paths must start with `./`. A CLAUDE.md at the plugin root is not loaded — [Manifest reference](https://code.claude.com/docs/en/plugins/manifest-reference)
- A plugin's `hooks/hooks.json` wraps the event map in a top-level `"hooks"` key. Use `${CLAUDE_PLUGIN_ROOT}` for bundled scripts and `${CLAUDE_PLUGIN_DATA}` for persistent state — [Manifest reference](https://code.claude.com/docs/en/plugins/manifest-reference)
- Install with `/plugin install <name>@claude-plugins-official`. On v2.1.339+ this installs at user scope with no confirmation step. From the shell: `claude plugin install <name>@<mkt> [--scope project|local]`. Claude Code adds the official marketplace on the first interactive terminal session. A script on a fresh machine must first run `claude plugin marketplace add anthropics/claude-plugins-official` — [Install and manage plugins](https://code.claude.com/docs/en/discover-plugins)
- Project scope writes `enabledPlugins` into `.claude/settings.json` but doesn't download the plugin. "Each collaborator also runs `claude plugin install <name>@<marketplace> --scope project` once per clone" — [Install and manage plugins](https://code.claude.com/docs/en/discover-plugins)
- For official-marketplace plugins, the `/plugin` details pane shows a "Context cost" estimate split into "Every turn" and "When invoked". `claude plugin details <name>` prints an `Always-on` token figure — [Install and manage plugins](https://code.claude.com/docs/en/discover-plugins)
- Auto-update is on by default for `claude-plugins-official` and off for third-party and community marketplaces. `/plugin` doesn't work in `claude -p`, but installed plugins still load — [Install and manage plugins](https://code.claude.com/docs/en/discover-plugins)

#### Settings and permissions
- Files: user `~/.claude/settings.json`, shared project `.claude/settings.json` (commit it), local `.claude/settings.local.json` (kept out of git) and managed. Precedence: managed, then `--settings`, then local, then project, then user. List keys such as `permissions.allow` merge across files — [Settings](https://code.claude.com/docs/en/settings)
- Settings are strict JSON: a `//` comment or trailing comma is an error. `"$schema": "https://json.schemastore.org/claude-code-settings.json"` gives editor validation. Edits hot-reload. `/status` lists the loaded sources, and `claude doctor` lists rejected entries — [Settings](https://code.claude.com/docs/en/settings)
- `permissions.defaultMode` values `auto` and `bypassPermissions` "don't take effect from project or local settings". Set them in user settings or pass `--permission-mode` — [Settings](https://code.claude.com/docs/en/settings)
- Project `permissions.allow`, `additionalDirectories`, `extraKnownMarketplaces` and most `env` values apply only after each person trusts the folder. `deny` and `ask` apply immediately — [Settings](https://code.claude.com/docs/en/settings)
- Rule syntax: `Bash(npm run build)` is exact. `Bash(npm run *)` matches `npm run build` and `npm run`. A trailing ` *` with a space before it also matches the bare command. `Bash(ls*)` with no space also matches `lsof`. The legacy `:*` suffix is equivalent (`Bash(ls:*)`) but only at the end of a pattern. `WebFetch(domain:example.com)` works. `mcp__puppeteer__*` is valid, but unanchored `"*"` or `"mcp__*"` allow globs are skipped — [Permissions](https://code.claude.com/docs/en/permissions)
- Compound commands: the separators `&&`, `||`, `;`, `|`, `|&`, `&` and newline are recognized. "Every subcommand must be allowed for a compound command to run without a prompt." Deny and ask rules apply when any subcommand matches — [Permissions](https://code.claude.com/docs/en/permissions)
- Modes: `default` (labeled Manual), `acceptEdits` (file edits plus `mkdir`, `touch`, `mv` and `cp`), `plan`, `auto` (a classifier checks shell and network actions), `dontAsk`, and `bypassPermissions` (only in isolated containers or VMs) — [Permissions](https://code.claude.com/docs/en/permissions)
- "new terminal and VS Code sessions start in auto mode" — [Best practices](https://code.claude.com/docs/en/best-practices)
- `deny` rules hold in every mode, auto and bypass included. A `Read` deny also blocks Edit and Write on the same path. A WebFetch deny doesn't stop `curl` unless the sandbox is on. The sandbox (`/sandbox`) confines shell commands on macOS, Linux and WSL2. Native Windows is not listed — [Best practices](https://code.claude.com/docs/en/best-practices)
- PowerShell rules use the same shape, for example `PowerShell(Get-ChildItem *)`, and aliases are canonicalized — [Permissions](https://code.claude.com/docs/en/permissions)
- "Yes, and don't ask again" saves an allow rule to `.claude/settings.local.json`. On Windows, that file stays beside `.claude/settings.json` instead of moving to the repo root — [Settings](https://code.claude.com/docs/en/settings)

#### CLAUDE.md and built-in workflow commands
- Keep CLAUDE.md short. It should hold the exact test, typecheck and lint commands (including how to run one test file), places where the code is misleading, decisions that aren't in the repo, and "anything you've had to correct twice already". The docs give a verbatim sample with `# Commands`, `# Conventions` and `# Gotchas` sections. "the single most useful line in your `CLAUDE.md` is the command that runs [the check]" — [Best practices](https://code.claude.com/docs/en/best-practices)
- `/init` generates a starting CLAUDE.md, and the memory guide recommends staying under 200 lines. `/doctor` suggests cuts and `/doctor prompt-audit` flags outdated instructions. Personal preferences go in `CLAUDE.local.md`, which you gitignore — [Best practices](https://code.claude.com/docs/en/best-practices)
- Advice the docs now call outdated: adding IMPORTANT or ALL CAPS ("a rule that can't bend" belongs in a hook or deny rule instead), describing architecture or file layout in CLAUDE.md, writing "think hard" (effort is the control, though `ultrathink` still works), and "keep going / don't be lazy" lines, which "are more likely to cause over-work" — [Best practices](https://code.claude.com/docs/en/best-practices)
- Built-in commands: `/code-review` reviews the diff in a fresh subagent. `/verify` has Claude build and run the app. `/goal <condition>` is checked by a separate model after every turn. `/batch` splits a large mechanical change into 5 to 30 units, each in its own worktree. `claude -w <name>` starts a session in a new worktree, and `.worktreeinclude` copies gitignored files such as `.env` into new worktrees — [Best practices](https://code.claude.com/docs/en/best-practices)

#### Headless mode (`claude -p`)
- Usage: `claude -p "Find and fix the bug in auth.py" --allowedTools "Read,Edit,Bash"`. It exits 0 on success and non-zero on failure — [Headless](https://code.claude.com/docs/en/headless)
- `--bare` skips hooks, skills, commands, subagents, MCP servers, auto memory and CLAUDE.md. It "doesn't use your subscription login", so set `ANTHROPIC_API_KEY`. It is recommended for scripted calls and "will become the default for `-p`" — [Headless](https://code.claude.com/docs/en/headless)
- Without `--bare`, `claude -p` runs a project's `.claude/settings.json` hooks and connects its `.mcp.json` servers "even in a folder you've never trusted", with no prompts — [Headless](https://code.claude.com/docs/en/headless)
- Output flags: `--output-format text|json|stream-json`. `--json-schema` returns a `structured_output` field. JSON output includes `session_id` and `total_cost_usd`. Use `--continue` or `--resume <session_id>` to carry a conversation across calls — [Headless](https://code.claude.com/docs/en/headless)
- Since v2.1.302, `-p` runs start in Manual mode when nothing sets a mode, and calls that need approval are denied. `--permission-mode auto|dontAsk|acceptEdits` sets a baseline, `--permission-prompts none` (v2.1.259+) denies instead of waiting, and `--max-budget-usd` caps spend. In auto-mode runs, a bare `Bash` allow entry "is dropped as a broad allow rule" — [Headless](https://code.claude.com/docs/en/headless)
- `BASH_DEFAULT_TIMEOUT_MS=300000` gives long commands such as a cold `cargo build` more time. User-invoked skills run in `-p` when the prompt starts with `/skill-name` — [Headless](https://code.claude.com/docs/en/headless)

### Inferences
- The smallest harness that covers this hackathon: a short CLAUDE.md (about 30 lines), a `.claude/settings.json` with allow, ask and deny rules plus a Stop gate, two agents (an independent test-writer and a read-only spec-reviewer), and one user-only deploy skill. Anything beyond that is probably overhead in a 4-hour window. Section 6 has the full files.
- Use a Stop gate rather than a per-edit `cargo check` PostToolUse hook. PostToolUse exit 2 doesn't block, and multi-file edits pass through broken states that produce noise. The rust-analyzer LSP plugin already pushes diagnostics after every edit at no compile cost. The Stop gate turns "compiles and tests pass" into the enforced definition of done.
- Trim hook output, for example with `--message-format short` and `tail -n 60`, to stay under the 10,000-character cap. Otherwise Claude gets a file path and a preview instead of the errors.
- The project path contains a space (`ruet base`), so quote `"$CLAUDE_PROJECT_DIR"` in every hook command.
- Put `az` approvals in the deploy skill's `allowed-tools` rather than the global allowlist. Deploy rights then exist only while the user-invoked skill runs.
- Don't set `defaultMode` in project settings. `auto` is ignored there, and `acceptEdits` would override each person's auto-mode default with less autonomy. The allowlist speeds up the hot loop in any mode.
- Headless loops: drop `--bare` unless you have an API key, because a subscription login won't work with it. Use plain `claude -p` with explicit `--allowedTools` or `--permission-mode acceptEdits`, plus `--max-budget-usd`.
- Worktree subagents branch from the default branch, so commit the scaffold before fanning out. Otherwise the parallel agents won't see it.
- Version-sensitive: many of the cited features need recent builds (v2.1.259 to v2.1.339+). Update Claude Code before the event, for example with `claude update`, and re-check `/status`.

### Gaps
- The exact JSON shape of `enabledPlugins` and `extraKnownMarketplaces` was not captured verbatim. The docs imply `{"<name>@<marketplace>": true|false}`.
- Not confirmed: whether specific allow rules such as `Bash(cargo *)` skip the auto-mode classifier. The docs only say broad rules are dropped. Auto-mode availability by plan or provider and the classifier's latency were not quantified.
- The fetched text didn't show the exact list syntax for a skill's `allowed-tools` (comma-separated or YAML list). Subagent `tools` accepts both.
- Agent teams (implied by the `TeammateIdle`, `TaskCreated` and `TaskCompleted` events) were not researched.

## 2. Official plugins and community collections: what is worth installing for this scenario

### Takeaway
Only a few items earn a place: `rust-analyzer-lsp`, which gives per-edit Rust diagnostics, and `context7`, which gives version-correct crate docs. Add `azure` if the agent deploys. `security-guidance` or the built-in `/security-review` is an end-of-build option. Big workflow frameworks (Superpowers, feature-dev, wshobson/agents, Spec Kit) add ceremony and context cost that a 4-hour build with a given spec can't afford. Borrow their patterns instead of installing them.

### Cited Findings
- The official marketplace `claude-plugins-official` (owner Anthropic) listed 316 plugin entries when downloaded and parsed on 2026-12-10 — [marketplace.json](https://raw.githubusercontent.com/anthropics/claude-plugins-official/main/.claude-plugin/marketplace.json)
- Install with "`/plugin install {plugin-name}@claude-plugins-official`" or browse `/plugin > Discover`. Repo warning: "Make sure you trust a plugin before installing... Anthropic does not control what MCP servers, files, or other software are included in plugins" — [claude-plugins-official README](https://github.com/anthropics/claude-plugins-official)
- `rust-analyzer-lsp` (v1.0.0, Anthropic-maintained) needs the `rust-analyzer` binary, "a rustup component". It gives "Diagnostics after edits" (Claude "sees a type error, missing import, or syntax error it introduced without running a compiler") and a read-only `LSP` navigation tool. Install the binary first, then `/plugin install rust-analyzer-lsp@claude-plugins-official`. If the binary is missing, the `/plugin` Errors tab shows `Executable not found in $PATH`. It works in terminal sessions, not cloud sessions — [Code intelligence plugins](https://code.claude.com/docs/en/plugins/code-intelligence)
- Catalog descriptions, quoted or paraphrased from the official catalog [marketplace.json](https://raw.githubusercontent.com/anthropics/claude-plugins-official/main/.claude-plugin/marketplace.json):
  - `security-guidance` v2.0.23: "Pattern-based warnings on edits, LLM-powered diff review on Stop, and an agentic commit reviewer that catches injection, XSS, SSRF, hardcoded secrets, and 25+ other vulnerability classes."
  - `feature-dev`: "feature development workflow with specialized agents for codebase exploration, architecture design, and quality review."
  - `code-review`: "Automated code review for pull requests using multiple specialized agents with confidence-based scoring."
  - `pr-review-toolkit`: PR review agents for comments, tests, error handling, type design and quality.
  - `commit-commands`: commit, push and PR creation.
  - `hookify`: "create custom hooks... Define rules via simple markdown files."
  - `ralph-loop`: "Claude works on the same task repeatedly... until completion."
  - `code-simplifier`.
  - `claude-code-setup`: "Analyze codebases and recommend tailored Claude Code automations."
  - `claude-md-management`.
  - `context7`: hosted remote MCP, "no local Node.js or npx required... Works anonymously out of the box; set CONTEXT7_API_KEY for higher rate limits."
  - `github`: "Official GitHub MCP server".
  - `azure`: from microsoft/azure-skills, "integrates the Azure MCP server and specialized Azure skills".
  - `microsoft-docs`: official Microsoft documentation.
  - `superpowers`: from obra, pinned by commit sha.
  - `mattpocock-skills`: "grilling, spec/ticket flows, TDD, code review".
  - `42crunch-api-security-testing`: audits OpenAPI specs for OWASP API risks including BOLA and BFLA.
  - `postman`: can "mock an API before it's implemented".
  - `playwright`, `serena` (LSP-based semantic analysis) and `semgrep`.
- Superpowers install: `/plugin install superpowers@claude-plugins-official`, or `/plugin marketplace add obra/superpowers-marketplace` then `/plugin install superpowers@superpowers-marketplace`. Its skills: test-driven-development, systematic-debugging, verification-before-completion, brainstorming, writing-plans, executing-plans, dispatching-parallel-agents, requesting-code-review, using-git-worktrees, subagent-driven-development and others. The workflow runs brainstorming, worktree, plan, subagent-driven development, TDD, review and finish. "Mandatory workflows, not suggestions." "It's not uncommon for your agent to work autonomously for a couple hours at a time." The README documents no way to disable individual skills — [obra/superpowers](https://github.com/obra/superpowers)
- wshobson/agents install: `/plugin marketplace add wshobson/agents`, then for example `/plugin install python-development@claude-code-workflows`. The catalog has 93 plugins, 199 agents, 185 skills and 103 commands. Individual skills can be installed with `gh skill` or `npx skills`. The README doesn't mention Rust, OpenAPI or Azure plugins — [wshobson/agents](https://github.com/wshobson/agents)
- Azure plugin install: `/plugin install azure@claude-plugins-official`. Its skills include azure-prepare, azure-validate, azure-deploy, azure-diagnostics, azure-resource-lookup, azure-cost and appinsights-instrumentation. It bundles the Azure MCP Server ("200+ structured tools across 40+ Azure services") and Foundry MCP. Prerequisites: Node.js 18+ (npx starts the servers), `az login`, and `azd auth login` for deployment workflows — [microsoft/azure-skills](https://github.com/microsoft/azure-skills)
- Built-in alternatives that need no install: `/code-review` ("reviews the diff in a fresh subagent that hasn't seen your conversation") and `/verify` — [Best practices](https://code.claude.com/docs/en/best-practices). This environment's Claude Code also lists the bundled skills `/security-review`, `/simplify` and `/fewer-permission-prompts`; the last one scans transcripts and adds an allowlist to project `.claude/settings.json` — [Local observation of the session's skill list, 2026-12-10; not checked against the docs]
- Skills Claude can invoke itself put their name and description into every session; the full body loads only when used — [Best practices](https://code.claude.com/docs/en/best-practices)

### Inferences
- Install:
  1. `rust-analyzer-lsp`. It is the cheapest fix for Rust compile-error loops because errors surface per edit, not per `cargo` run.
  2. `context7`. Version drift is the most-reported Rust agent failure (see section 5).
  3. `azure`, only if the agent itself will deploy and you want the guided prepare, validate and deploy skills. Otherwise drive `az` from a hand-written deploy skill.
- Optional: run `/security-review` once before submission, instead of keeping `security-guidance` on all the time. Its LLM diff review on every Stop adds latency and tokens to each turn. `microsoft-docs` is optional; Context7 and WebFetch to learn.microsoft.com may be enough.
- Skip as bloat for this scenario:
  - Superpowers: its forced brainstorm, plan, worktree and subagent ceremony suits multi-hour autonomous runs and burns the 4-hour budget. It's all or nothing.
  - feature-dev: exploration and architecture agents suit existing codebases, not a greenfield build from a spec.
  - code-review and pr-review-toolkit: PR-centric; the built-in `/code-review` covers a local diff.
  - commit-commands: Claude commits fine unaided.
  - hookify: two hand-written hooks are faster.
  - ralph-loop: unattended loops are risky under time pressure.
  - code-simplifier, playwright (no UI) and serena (overlaps the LSP plugin).
  - github MCP: gh is installed and allowlisting `Bash(gh *)` is enough.
  - wshobson/agents: a generic catalog of 199 agents with no Rust or Azure focus shown.
  - mattpocock-skills: generic and overlaps the built-ins.
  - Spec Kit: see section 4.
- Borrow patterns instead: Superpowers' "two-stage review (spec compliance, then code quality)" maps onto one spec-reviewer agent, and its TDD loop maps onto test-writer plus Stop gate (section 6).
- Before the clock starts, install everything and check `claude plugin details <name>` (Always-on tokens). Disable anything not earning its cost.

### Gaps
- Per-plugin Always-on token costs were not measured. That needs `claude plugin details` on the target machine.
- wshobson's full catalog (`docs/plugins.md`) and the "awesome-claude-code" lists were not reviewed within the tool budget. Given 316 official entries, their marginal value for this scenario is probably low.
- security-guidance's per-Stop review latency is not documented.
- Whether the hackathon's rules allow pre-built harness config, as opposed to pre-written code, is unknown.

## 3. MCP servers: Context7, Azure MCP, GitHub, web, databases (commands, scope, Windows caveats)

### Takeaway
Two servers are worth configuring: Context7 for current axum, serde, sqlx and tower-http docs, and Azure MCP, preferably through the `azure` plugin. Skip GitHub MCP (gh is installed), web MCPs (WebFetch and WebSearch are built in) and DB MCPs. MCP tool definitions are now deferred by default ("tool search"), so the old "too many MCPs blow up context" warning is mostly outdated. The exception is Claude served from Microsoft Foundry on Azure, which disables tool search. The current docs no longer mention a `cmd /c` wrapper for `npx` on native Windows.

### Cited Findings
- Syntax: `claude mcp add [options] <name> -- <command> [args...]`, for example `claude mcp add --env AIRTABLE_API_KEY=YOUR_KEY --transport stdio airtable -- npx -y airtable-mcp-server`. For remote servers: `claude mcp add --transport http <name> <url> [--header "Authorization: Bearer ..."]`. Short forms: `-t`, `-H`, `-e`, `-s`. Put another option between `--env` and the server name — [MCP docs](https://code.claude.com/docs/en/mcp)
- Scopes: local is the default (`~/.claude.json`, this project only). Project scope uses `.mcp.json` at the repo root and is meant to be committed. User scope (`~/.claude.json`) applies to all projects. Precedence: Local, then Project, then User, then plugin-provided, then claude.ai connectors, and fields are not merged across scopes — [MCP docs](https://code.claude.com/docs/en/mcp)
- `.mcp.json` format: `{"mcpServers":{"name":{"type":"http","url":"..."}}}`. `${VAR}` and `${VAR:-default}` expand in `command`, `args`, `env`, `url` and `headers`. A `url` entry with no `type` is rejected — [MCP docs](https://code.claude.com/docs/en/mcp)
- Project servers need approval in interactive sessions (reset with `claude mcp reset-project-choices`). In `claude -p` they load without asking — [MCP docs](https://code.claude.com/docs/en/mcp)
- Tool search is on by default: "Only tool names and server instructions load at session start, so adding more MCP servers has minimal impact on your context window." `ENABLE_TOOL_SEARCH` accepts unset, `true`, `auto`, `auto:N` or `false`. It "isn't supported on Microsoft Foundry deployments hosted on Azure", where tools load upfront. `alwaysLoad` exempts one server — [MCP docs](https://code.claude.com/docs/en/mcp)
- Output limits: `MAX_MCP_OUTPUT_TOKENS` defaults to 25,000, with a warning above 10,000 tokens. Text results over 50,000 characters are saved to a file — [MCP docs](https://code.claude.com/docs/en/mcp)
- Troubleshooting: "If a stdio server takes over 3 seconds to start, change its command from `npx` to the installed program" — [MCP docs](https://code.claude.com/docs/en/mcp)
- Windows: both halves of the current MCP page were checked on 2026-12-10. Neither contains a `cmd /c` requirement, and every stdio `npx` example runs `npx` directly. The only Windows-specific behavior documented is stdio shutdown: stdin is closed, then the process tree is ended after 300 ms — [MCP docs](https://code.claude.com/docs/en/mcp)
- Plugins can bundle MCP servers, whose tools are named `mcp__plugin_<plugin>_<server>__<tool>`. Other commands: `claude mcp list` (with health), `claude mcp get`, `claude mcp remove` and `claude mcp add-json` — [MCP docs](https://code.claude.com/docs/en/mcp)
- Database example from the docs: `claude mcp add --transport stdio db -- npx -y @bytebase/dbhub --dsn "postgresql://readonly:pass@prod.db.com:5432/analytics"` — [MCP docs](https://code.claude.com/docs/en/mcp)
- Context7: server URL `https://mcp.context7.com/mcp`, with the API key sent as an `Authorization: Bearer YOUR_API_KEY` header. The key is optional, but the README says "API Key Recommended" (free at context7.com/dashboard). Its tools are `resolve-library-id` and `query-docs`; there is no `get-library-docs` tool. Add "use context7" to a prompt, or name a library ID such as `/vercel/next.js`. Without MCP, `npx ctx7 setup --claude` installs a skill that uses the `ctx7` CLI, and `npx ctx7 remove` removes it — [upstash/context7](https://github.com/upstash/context7)
- The Context7 plugin connects to the hosted remote server with no npx, works anonymously, and reads `CONTEXT7_API_KEY` for higher rate limits — [marketplace.json](https://raw.githubusercontent.com/anthropics/claude-plugins-official/main/.claude-plugin/marketplace.json)
- Azure MCP Server runs with `npx -y @azure/mcp@latest server start`. Alternatives: `dnx Azure.Mcp ...`, `uvx --from msmcp-azure azmcp server start`, and Docker `mcr.microsoft.com/azure-sdk/azure-mcp:latest`. For Claude Code, the README points to `/plugin install azure@claude-plugins-official`. "Azure MCP Server 2.0 is now generally available." If startup is slow, pin a version (the README's example is `@azure/mcp@2.0.0-beta.13`). Its namespaces cover Container Apps, App Service, Container Registry, Key Vault, Monitor and ARM deployments. Authenticate (az login) before running it — [Azure MCP Server README](https://github.com/microsoft/mcp/blob/main/servers/Azure.Mcp.Server/README.md)
- Third-party guides give `claude mcp add azure -- npx -y @azure/mcp@latest server start` and a `--scope user` variant, and mention a read-only mode. One calls the server "1.0 GA", which conflicts with the README's "2.0 GA" — [tryglen guide](https://tryglen.com/mcp/servers/azure/claude-code), [better-design](https://better-design.com/blog/azure-mcp) (search summaries)
- Microsoft's SRE Agent docs, for Claude Code: "Add Azure MCP Server to your user or project MCP configuration". The default tool exposure mode groups tools by namespace — [Azure SRE Agent MCP overview](https://learn.microsoft.com/en-us/azure/sre-agent/mcp-server-overview) (search summary)
- Microsoft Learn MCP endpoint: `https://learn.microsoft.com/api/mcp`, which needs "no API keys, logins or sign-ups". Plugin: `/plugin install microsoft-docs@claude-plugins-official` — [MicrosoftDocs/mcp](https://github.com/microsoftdocs/mcp) (search summary). `microsoft-docs` is confirmed in the official catalog — [marketplace.json](https://raw.githubusercontent.com/anthropics/claude-plugins-official/main/.claude-plugin/marketplace.json)
- WebFetch (with "a built-in set of preapproved documentation domains") and WebSearch are built-in tools — [Permissions](https://code.claude.com/docs/en/permissions)

### Inferences
- Recommended commands, from most to least preferred:
  - Context7: `/plugin install context7@claude-plugins-official`. Or by hand: `claude mcp add --transport http context7 https://mcp.context7.com/mcp` to run anonymously, adding `--header "Authorization: Bearer <key>"` if you have a key. This command is assembled from the official syntax plus the Context7 README.
  - Azure: `/plugin install azure@claude-plugins-official`. For a bare server: `claude mcp add --transport stdio azure -- npx -y @azure/mcp@latest server start`.
  - Optional: `/plugin install microsoft-docs@claude-plugins-official`, or `claude mcp add --transport http microsoft-learn https://learn.microsoft.com/api/mcp` (assembled).
- Scope: for a team, commit Context7 in `.mcp.json`. Write the key into the file as a literal `${CONTEXT7_API_KEY}` rather than passing it on the bash command line, where bash would expand it immediately. Keep Azure at local or user scope or as a plugin, since credentials are per-person (`az login`) anyway.
- Windows: Node 26 is present, so `npx` servers should start directly. If a stdio server fails or is slow on native Windows, first `npm i -g @azure/mcp` and point the command at the installed program (documented advice). The `cmd /c npx ...` wrapper is legacy guidance from 2025-era docs and is no longer in the current docs. Try it only as a fallback, and verify with `claude mcp list`.
- If the hackathon serves Claude through Microsoft Foundry on Azure, tool search is off, so every MCP tool definition loads upfront. Keep to Context7 alone, and possibly Azure with namespace filtering.
- Skip GitHub MCP in favor of `gh` via Bash, skip web MCPs in favor of the built-ins, and skip SQLite/Postgres MCPs. Inspect the database through tests, `sqlite3` or `psql`, or the dbhub example above only if debugging needs it.
- Allow-rule names for plugin MCP tools follow `mcp__plugin_<plugin>_<server>__*`. Check the real server name in `/mcp` before writing the rule.

### Gaps
- The fetched Azure MCP README didn't document flags for read-only mode or namespace filtering (third-party sources claim both exist), so they were not verified.
- Context7's anonymous rate limits are not published on the README.
- Whether any current Claude Code build still needs `cmd /c` on native Windows is undocumented. Test locally.
- The exact server names inside the `context7` and `azure` plugins, needed for allow rules, were not captured.

## 4. Spec-driven development tooling and agent patterns

### Takeaway
For a 4-hour build with a given spec, the best-supported loop is short:
1. The spec (plus `openapi.yaml` if one is provided) is the source of truth.
2. An independent test-writer subagent turns it into black-box contract tests.
3. The main session implements behind a Stop gate.
4. A read-only spec-reviewer checks spec compliance with "skip style".
5. The same contract tests run against the deployed URL.

GitHub Spec Kit and Superpowers formalize the same ideas but add phases and setup (uv, mandatory workflows) a hackathon can't afford.

### Cited Findings
- Spec Kit install: `uv tool install specify-cli`, then `specify init my-project --integration copilot`. It needs Python 3.11+, uv and a supported agent, and runs on Linux, macOS or Windows. Commands: `/speckit-constitution`, `/speckit-specify`, `/speckit-plan`, `/speckit-tasks`, `/speckit-implement` and `/speckit-converge`. Flow: constitution, specify, plan, tasks, implement, converge, and "Repeat implement and converge until convergence reports `Converged`." State lives in `.specify/memory`. The newest news item is dated 2026-11-30 — [github/spec-kit](https://github.com/github/spec-kit)
- Anthropic's documented pattern: Claude interviews you, writes `SPEC.md`, and you build from it in a fresh session. Then: "use a subagent to review the rate limiter diff against SPEC.md, check every requirement is implemented and the listed edge cases have tests, report gaps that affect correctness and skip style". "A reviewer that's asked to find problems will always find *something*" — [Best practices](https://code.claude.com/docs/en/best-practices)
- Verbatim reviewer agent: `name: reviewer`, `tools: Read, Grep, Glob`, with the body "You're reviewing code you didn't write. Compare the changed files against the spec... report only the gaps that affect correctness. Skip style." A read-only reviewer is "enforced by Claude Code rather than requested in a prompt" — [Best practices](https://code.claude.com/docs/en/best-practices)
- "Handing the same task to a subagent doesn't make the answer any better. A fresh reviewer does help, because it hasn't seen your reasoning." Subagents cost tokens, and a fresh one "can end up *slower*" because it has to re-gather context — [Best practices](https://code.claude.com/docs/en/best-practices)
- Superpowers' subagent-driven-development uses a "two-stage review (spec compliance, then code quality)", alongside dispatching-parallel-agents, using-git-worktrees and a RED-GREEN-REFACTOR TDD skill — [obra/superpowers](https://github.com/obra/superpowers)
- Parallel work: `claude -w feature-auth` starts a session in a new worktree. A worktree is a fresh checkout without gitignored files or installed dependencies, which `.worktreeinclude` addresses. `/batch` covers large mechanical changes. "A second session is also the easiest independent reviewer you can get" — [Best practices](https://code.claude.com/docs/en/best-practices)
- Worktree subagents branch "from your default branch, not the parent session's `HEAD`" — [Subagents docs](https://code.claude.com/docs/en/sub-agents)
- OpenAPI-adjacent plugins: `42crunch-api-security-testing` runs an "audit->scan->remediate->validate loop" on OpenAPI specs, and `postman` can mock an API before it exists — [marketplace.json](https://raw.githubusercontent.com/anthropics/claude-plugins-official/main/.claude-plugin/marketplace.json)
- Practitioners: a second-place hackathon team ran parallel Claude instances "with one rule: each session owns a file or folder" — [inbarshirizly Substack](https://inbarshirizly.substack.com/p/coming-soon) (search summary). A Claude-a-thon write-up recommends a PRD, then README and CLAUDE.md, frequent pushes as checkpoints, and an MVP-first plan — [datumm Medium](https://medium.com/datumm/i-just-participated-in-a-claude-a-thon-heres-what-i-learned-and-implemented-ffb78af7aafa) (search summary)

### Inferences
- The recommended loop for this event: spec, then contract tests from the test-writer (spec only, no `src/` access), then implementation in the main session behind the Stop gate, then spec-reviewer (read-only, skip style), then deploy and rerun the contract tests against `BASE_URL`.
- Write the contract tests as a language-agnostic HTTP suite, for example pytest plus httpx on the installed Python 3.14, run via `py -3`. It stays independent of the implementer, doesn't wait on Rust compiles, and checks the deployed Azure URL unchanged. Rust integration tests with reqwest are the alternative if the team wants a single toolchain.
- Skip Spec Kit when the hackathon supplies the spec. It needs uv, which isn't confirmed installed, and six phases. Borrow its "converge" step as the spec-reviewer pass.
- Parallelism has Rust-specific costs. Each worktree gets its own `target/`, so dependencies such as axum, tokio and sqlx rebuild cold per worktree. A shared `CARGO_TARGET_DIR` serializes builds on cargo's lock. Prefer one implementer, with parallel subagents only for work that doesn't compile (test writing, review, doc lookups). If you must parallelize implementation, stay in one checkout with strict per-file ownership (one module per endpoint group), and have the main session own `main.rs` and router registration.
- Commit the scaffold to the default branch before any worktree fan-out.

### Gaps
- The Claude-specific Spec Kit init flag (probably `--integration claude`, since the README shows `--integration copilot`) and Windows PowerShell script details were not verified. Run `specify init --help`.
- No published measurement compares parallel and sequential agent throughput for Rust builds.
- OpenAPI-first Rust codegen (for example utoipa or openapi-generator) was not researched here and may belong to another research track.

## 5. Practitioner lessons: pitfalls (context bloat, Rust compile loops, permission prompts, hallucinated crate APIs) and mitigations

### Takeaway
The dominant Rust-specific failure is version drift: agents write code against older crate APIs, such as axum 0.7's `/:id` route syntax, which compiles but panics at startup in 0.8. The fixes are pinned versions in CLAUDE.md and Cargo.toml, Context7 lookups, LSP diagnostics and a compile/test Stop gate. Hackathon winners arrived with a pre-configured harness and enforced file ownership for parallel sessions. Losers trusted code they didn't read.

### Cited Findings
- The Anthropic x Forum Ventures hackathon was won by Affaan Mustafa, who built zenith.chat in 8 hours entirely through Claude Code with a pre-configured environment (the everything-claude-code repo) — [claudehub.fr](https://www.claudehub.fr/en/blog/hackathon-claude-code-everything-repo/) (search summary; the full fetch returned HTTP 429), [abhaykerala Medium](https://medium.com/@abhaykerala/i-spent-a-week-with-the-hackathon-winning-claude-code-setup-heres-what-actually-matters-ab7066afb184) (search summary). The follow-up post warns that enabling many MCP servers (Postgres, GitHub, Slack and others) "collapsed the context window" — [abhaykerala Medium](https://medium.com/@abhaykerala/i-spent-a-week-with-the-hackathon-winning-claude-code-setup-heres-what-actually-matters-ab7066afb184) (search summary). Current docs contradict this for MCP tools specifically, because tool search defers tool definitions by default — [MCP docs](https://code.claude.com/docs/en/mcp)
- One hackathon retro traced its failures to "reactivity where proactivity was needed". Prompts with examples beat lists of rules, positive direction beat negative guardrails, principles went into CLAUDE.md early, and the team budgeted time for integration — [djacobs Medium](https://medium.com/@djacobs/my-retro-on-last-weeks-hackathon-47278becf4e9) (search summary)
- One team lost a backend-heavy hackathon after relying on complex backend code it didn't understand: "never rely on AI code blindly" — [shrit Substack](https://shrit.substack.com/p/lost-so-bad-got-humble-again) (search summary)
- A company-wide "Claude Code Week" found it especially effective for backend work and recommends hooks to recover automatically from routine failures — [saitoxu, note.com](https://note.com/saitoxu/n/n24cb73658371?hl=en) (search summary)
- Shuttle (Sept 2025) tested seven AI tools building the same axum server. Claude Code was praised for accurate async axum handling and for explaining lifetimes and errors, but was slower to reach a runnable version because of "lots of intermediate narration". Hallucinated crate versions were "the most consistently reported problem" — [Shuttle blog](https://www.shuttle.dev/blog/2025/09/09/ai-coding-tools-rust) (search summary)
- Axum used `/:id` and `/*rest` through 0.7, and 0.8 uses `{id}`. The old syntax compiles, and the panic appears only when the server starts. Only one body-consuming extractor (`Json<T>`, `Form<T>`, `Bytes`, `String`, `Multipart`) is allowed per handler, and it must be the last argument — [The Prompt Shelf](https://thepromptshelf.dev/blog/claude-code-axum-rust-guide-2026/) (search summary)
- In one write-up, Sonnet 4.5 got the tower_governor API wrong (`error[E0433]`), tried to fetch an example link that returned 404, and eventually fixed it — [curzel.it](https://curzel.it/blog/2025_10_05_sonnet_4.5_blows_my_mind.html) (search summary)
- Rust's compiler acts as a defense layer that catches agent hallucinations such as calls to API methods that don't exist — [Marc Love](https://marclove.com/blog/2025-12-13-rust-feedback-loop-catches-claude-code-hallucinations-dead-code-bugs/) (search summary)
- Recurring Claude Code mistakes in Rust: wrong feature target, broken SQLx query, orphan-rule violation, hallucinated API. For a compile error, give the agent the full error text, the active features and the relevant file — [Rustify](https://rustify.rs/resources/claude-code-rust) (search summary)
- Opus reportedly reaches "only 62% Pass@1 compilation" generating Rust API handlers directly. The sample was tiny (5 of 8 test cases), so reliability is low — [ruoqijin.com](https://ruoqijin.com/research/neural-codegen) (search summary)
- Subagents have returned "complete, confident final reports without executing a single tool call" — [anthropics/claude-code#67730](https://github.com/anthropics/claude-code/issues/67730) (search summary). The docs advise: "ask Claude for *evidence*: the command it ran and its output" — [Best practices](https://code.claude.com/docs/en/best-practices)
- "Watch the first minute, press `Esc` the moment Claude drifts, and after two failed corrections run `/clear` and write a better prompt." Context is rarely the constraint now, given 1M-token windows and auto-compaction, but `/clear` between tasks still gives better and cheaper answers — [Best practices](https://code.claude.com/docs/en/best-practices)
- Local observations on this machine (2026-12-10): `python` resolves to the Microsoft Store alias and fails with exit 49 ("Python was not found"), while `py -3` works. `jq` is not on PATH, yet the docs' hook examples use `jq` — [Local observation, this machine, 2026-12-10]

### Inferences
- Pitfalls and their mitigations:

  | Pitfall | Mitigation |
  | --- | --- |
  | Hallucinated or outdated crate APIs | Pin crate versions in Cargo.toml and repeat them in CLAUDE.md, including the axum 0.8 `{id}` rule and the body-extractor-last rule. Install Context7. Allow `WebFetch(domain:docs.rs)`. Rely on rust-analyzer diagnostics. Have a human review every new `Cargo.toml` dependency. |
  | Compile-error loops | Per-edit LSP diagnostics, a Stop gate with trimmed output, and `/clear` plus a better prompt after two failed fixes. Give the full error text. |
  | Permission prompts | Auto mode (the default) plus a project allowlist for cargo, curl, git, gh, py and node. Scope `az` to the deploy skill. Accept workspace trust at startup. Run `/fewer-permission-prompts` after a rehearsal. |
  | Context bloat | Few plugins, a CLAUDE.md under about 40 lines, `/clear` between endpoint groups, and a look at `/usage` and `claude plugin details`. Rely on tool search, except on Foundry. |
  | Fabricated subagent output | Require the command and its output in every report. Verify with the Stop gate, not with what the agent claims. |
  | Over-fixing reviewer findings | Put "report only correctness gaps, skip style" in the reviewer prompt. |
  | Windows shell traps | Use `py -3`, not `python`, and `node` instead of `jq` in hooks. Quote paths, since the project path has a space. Don't count on the sandbox; it isn't available on native Windows. |

- Pre-warm before the clock starts, if the rules allow: install Rust and rust-analyzer, and run `cargo build` and `cargo test` once on a skeleton with the planned dependencies. That caches crates and checks that `cargo` is on Git Bash's PATH for hooks. Restart Claude Code after installing Rust so hooks inherit the new PATH.

### Gaps
- Most practitioner sources were seen only through search summaries; treat them as anecdotal. The claudehub.fr article couldn't be fetched (HTTP 429), so details such as skill counts for the winning setup are unverified.
- No published retro was found for a 4-hour Rust-on-Azure Claude Code hackathon specifically.
- Installing Rust on Windows was not researched here. The MSVC Build Tools prerequisite is a likely time sink and should be verified separately. So was deploying to Azure without local Docker (for example remote builds); verify both in the Azure deployment research.

## 6. Objective synthesis: shortlist, recommended configuration and file structure

### Takeaway
Install two plugins (`rust-analyzer-lsp`, `context7`) and optionally a third (`azure`). Commit one settings file containing an allowlist and a Stop gate, two agents (test-writer, spec-reviewer), one user-only deploy skill and a 30-line CLAUDE.md. Leave out everything else.

### Cited Findings
- File formats and locations: skills in `.claude/skills/<name>/SKILL.md` ([Skills docs](https://code.claude.com/docs/en/skills)); agents in `.claude/agents/*.md` with `name` and `description` required ([Subagents docs](https://code.claude.com/docs/en/sub-agents)); hooks and permissions in `.claude/settings.json` ([Settings](https://code.claude.com/docs/en/settings), [Hooks reference](https://code.claude.com/docs/en/hooks)); project MCP in `.mcp.json` ([MCP docs](https://code.claude.com/docs/en/mcp)).
- A Stop hook that exits 2 sends Claude back to work, capped at 8 consecutive blocks — [Best practices](https://code.claude.com/docs/en/best-practices), [Hooks guide](https://code.claude.com/docs/en/hooks-guide)
- A read-only reviewer (`tools: Read, Grep, Glob`) told to "skip style" is Anthropic's own documented pattern — [Best practices](https://code.claude.com/docs/en/best-practices)
- `disable-model-invocation: true` makes a skill user-only, and `allowed-tools` pre-approves tools while the skill is active — [Skills docs](https://code.claude.com/docs/en/skills)
- Official install commands: `/plugin install rust-analyzer-lsp@claude-plugins-official` ([Code intelligence](https://code.claude.com/docs/en/plugins/code-intelligence)), `/plugin install azure@claude-plugins-official` ([microsoft/azure-skills](https://github.com/microsoft/azure-skills)), and `context7` in the official catalog ([marketplace.json](https://raw.githubusercontent.com/anthropics/claude-plugins-official/main/.claude-plugin/marketplace.json))

### Inferences
These are recommended defaults assembled from the cited syntax. Validate them on the target machine with `/status`, `/hooks`, `/mcp` and `claude plugin list`.

#### Install shortlist, ranked
| # | Item | Install | Why |
|---|------|---------|-----|
| 1 | Rust toolchain plus rust-analyzer (prerequisite) | rustup, then `rustup component add rust-analyzer` | The LSP plugin needs the binary |
| 2 | `rust-analyzer-lsp` | `claude plugin install rust-analyzer-lsp@claude-plugins-official --scope project` | Per-edit compile diagnostics; fewest wasted `cargo` cycles |
| 3 | `context7` | `claude plugin install context7@claude-plugins-official --scope project`, or `claude mcp add --transport http context7 https://mcp.context7.com/mcp` | Current axum, sqlx and tower-http APIs against version drift |
| 4 | `azure` (only if the agent deploys) | `/plugin install azure@claude-plugins-official` (needs `az login`, and `azd auth login` for deploy flows), or the bare `claude mcp add --transport stdio azure -- npx -y @azure/mcp@latest server start` | Structured Azure tools plus prepare, validate and deploy skills |
| 5 | Built-ins, no install | `/code-review`, `/security-review` (once, before submitting), `/fewer-permission-prompts` (after a rehearsal), `/goal`, `/clear` | No context cost until used |

Skip: superpowers, feature-dev, code-review and pr-review-toolkit plugins, commit-commands, hookify, ralph-loop, code-simplifier, playwright, serena, github MCP, web or DB MCPs, wshobson/agents, Spec Kit, and security-guidance as an always-on plugin.

#### Recommended file structure
```text
<repo>/
├── CLAUDE.md                     # about 30 lines: commands, pinned stack, gotchas, pointer to the spec
├── SPEC.md  (and/or openapi.yaml) # source of truth from the organizers
├── .mcp.json                     # only if not using the context7/azure plugins
├── .claude/
│   ├── settings.json             # permissions + Stop gate + enabledPlugins (committed)
│   ├── settings.local.json       # personal; Claude Code keeps it out of git
│   ├── hooks/rust-gate.sh        # Stop hook: cargo check + cargo test, trimmed output, exit 2 on failure
│   ├── agents/test-writer.md     # black-box contract tests from the spec only
│   ├── agents/spec-reviewer.md   # read-only spec-compliance reviewer, skips style
│   └── skills/deploy-azure/SKILL.md  # user-only (/deploy-azure); az approvals scoped here
├── src/ ...
└── tests/contract/ ...           # HTTP contract tests with configurable BASE_URL
```

#### `.claude/settings.json`
`defaultMode` is deliberately left out, so each person's auto-mode default still applies.
```json
{
  "$schema": "https://json.schemastore.org/claude-code-settings.json",
  "permissions": {
    "allow": [
      "Bash(cargo *)", "Bash(rustup *)", "Bash(curl *)", "Bash(git *)", "Bash(gh *)",
      "Bash(py *)", "Bash(node *)", "Bash(npx *)",
      "WebFetch(domain:docs.rs)", "WebFetch(domain:crates.io)", "WebFetch(domain:learn.microsoft.com)",
      "WebSearch"
    ],
    "ask": ["Bash(git push --force *)", "Bash(az group delete *)", "Bash(az * delete *)"],
    "deny": ["Read(./.env)", "Read(./.env.*)"]
  },
  "hooks": {
    "Stop": [
      { "hooks": [ { "type": "command", "command": "bash \"$CLAUDE_PROJECT_DIR/.claude/hooks/rust-gate.sh\"", "timeout": 900 } ] }
    ]
  },
  "enabledPlugins": {
    "rust-analyzer-lsp@claude-plugins-official": true,
    "context7@claude-plugins-official": true
  }
}
```
Notes:
- `ask` overrides `allow`, so the delete and force-push patterns still prompt.
- Add `"Bash(az *)"` to `allow` only if the subscription is disposable.
- The `enabledPlugins` shape is inferred from the docs; see the gap in section 1.
- Optional formatter: a PostToolUse hook with matcher `"Edit|Write"` running `cd "$CLAUDE_PROJECT_DIR" && cargo fmt --quiet; exit 0`, timeout 30. It isn't needed for correctness.

#### `.claude/hooks/rust-gate.sh`
Git Bash. It doesn't need `jq`, because it never reads stdin.
```bash
#!/usr/bin/env bash
# Stop hook: Claude can't end its turn until the crate compiles and tests pass.
cd "$CLAUDE_PROJECT_DIR" || exit 0
[ -f Cargo.toml ] || exit 0                         # nothing to check yet
[ -f .claude/gate-off ] && exit 0                   # escape hatch: touch .claude/gate-off to pause the gate
if ! out=$(cargo check --quiet --all-targets --message-format short 2>&1); then
  { printf '%s\n' "$out" | tail -n 60; echo "^ cargo check failed: fix before finishing"; } >&2; exit 2
fi
if ! out=$(cargo test --quiet 2>&1); then
  { printf '%s\n' "$out" | tail -n 80; echo "^ cargo test failed: fix before finishing"; } >&2; exit 2
fi
exit 0
```
How it behaves:
- The 8-consecutive-block cap resets whenever Claude makes tool calls, so the script doesn't need a `stop_hook_active` guard for a compile gate.
- `tail` keeps output under the 10,000-character hook cap.
- If the test-writer lands tests ahead of the implementation, touch `.claude/gate-off`, or gate only `cargo check` until the implementation exists.

#### `.claude/agents/test-writer.md`
```markdown
---
name: test-writer
description: Writes black-box HTTP contract tests from SPEC.md/openapi.yaml only. Use before or independently of implementing an endpoint group.
tools: Read, Grep, Glob, Write, Edit, Bash
model: inherit
---
You write adversarial contract tests for an HTTP API whose implementation you have not seen.
Sources of truth: SPEC.md and openapi.yaml. Do not open files under src/.
For every endpoint cover: the happy path, every documented error status, validation edge cases
(missing/extra/wrong-type fields, boundary values, unknown IDs), and exact status codes and response shapes.
Put tests in tests/contract/, read the base URL from BASE_URL (default http://localhost:8080).
Run them once and report: files written, test count per endpoint, and the exact command you ran with its output.
```

#### `.claude/agents/spec-reviewer.md`
Adapted from the docs' reviewer.
```markdown
---
name: spec-reviewer
description: Reviews the implementation against SPEC.md/openapi.yaml. Use after an endpoint group is implemented and before deploying.
tools: Read, Grep, Glob
model: inherit
---
You're reviewing code you didn't write. Compare routes, handlers, validation and error mapping against
SPEC.md/openapi.yaml: every method, path, status code, required field and error body.
Report only gaps that affect correctness, as file:line, spec reference, expected vs actual. Skip style.
```

#### `.claude/skills/deploy-azure/SKILL.md`
The deploy command itself should come from the Azure-deployment research track. The command shown is a placeholder and was not verified here.
```markdown
---
name: deploy-azure
description: Deploy the API to Azure and smoke-test the public URL with the contract tests.
disable-model-invocation: true
allowed-tools: Bash(az *), Bash(curl *), Bash(py *)
argument-hint: [resource-group]
---
Azure context: !`az account show --query "{sub:name,user:user.name}" -o tsv`

1. Deploy to resource group $ARGUMENTS using the agreed command (e.g. `az containerapp up ... --source .`; see DEPLOY notes).
2. Get the public URL, then run: BASE_URL=<url> py -3 -m pytest tests/contract -q
3. Report the URL, the deploy command output tail, and the test summary. Never run delete commands.
```
If `az` isn't logged in, the `!` line fails and the skill aborts, which is a deliberate fail-fast according to the skills docs.

#### `CLAUDE.md` template
Keep it near this size.
```markdown
# Commands
- Check: cargo check --all-targets --message-format short
- Test all: cargo test --quiet | one file: cargo test --test <name>
- Run: cargo run  (listens on $PORT, default 8080)
- Contract tests (any URL): BASE_URL=http://localhost:8080 py -3 -m pytest tests/contract -q
- Deploy: only via /deploy-azure (user-invoked)

# Stack (pinned in Cargo.toml; don't change versions without asking)
- axum 0.8.x: routes use /{id} and /{*rest}, never /:id; Json<T>/body extractor must be the last handler arg
- Look up unfamiliar crate APIs with Context7 or docs.rs before writing code

# Spec
- SPEC.md / openapi.yaml are the source of truth: status codes, field names and error bodies must match exactly

# Gotchas (Windows + Git Bash)
- Use `py -3`, not `python`; jq is not installed
```
Confirm current crate versions on the day with `cargo search` or Context7. This note doesn't assert the latest version numbers.

#### `.mcp.json`, only if not using plugins
Remove `headers` to use Context7 anonymously.
```json
{
  "mcpServers": {
    "context7": { "type": "http", "url": "https://mcp.context7.com/mcp", "headers": { "Authorization": "Bearer ${CONTEXT7_API_KEY}" } },
    "azure": { "command": "npx", "args": ["-y", "@azure/mcp@latest", "server", "start"] }
  }
}
```

#### Headless loop example
Subscription login, so no `--bare`, and no `jq`.
```bash
claude -p "Implement SPEC.md section 3 until 'cargo test --test users' passes; finish with the test output" \
  --permission-mode acceptEdits --allowedTools "Bash(cargo *),Read,Edit,Write" \
  --max-budget-usd 5 --output-format json | py -3 -c "import json,sys; print(json.load(sys.stdin)['result'])"
```

#### Pre-hackathon checklist
1. Update Claude Code.
2. Install Rust and rust-analyzer, and confirm `cargo` and `rust-analyzer` resolve in Git Bash.
3. Run `az login` (and `azd auth login` if using the azure plugin's deploy skills).
4. Install the plugins.
5. Commit `.claude/`, CLAUDE.md and `.mcp.json`.
6. Open the folder, accept workspace trust and approve the project MCP servers.
7. Rehearse a two-endpoint toy API end to end, deploy included.
8. Run `/fewer-permission-prompts`, then check `/context`, `/usage` and `claude plugin details`.
9. Pre-build a skeleton with the planned dependencies to warm the crate cache.

### Gaps
- None of the composed configs were executed on the target machine. Rust isn't installed there, and the hackathon repo doesn't exist yet. Validate `rust-gate.sh`, the hook quoting with the space in the path, and the plugin and MCP names on the day.
- The exact Azure deploy command and the Container Apps vs App Service choice belong to the Azure research track.
- The Always-on context cost of the `azure` plugin's 20+ skills was not measured. Check it with `claude plugin details azure`, and fall back to the bare MCP server or plain `az` if it's large.
