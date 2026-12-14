# Harnesses

The workflow is written once in `core/` and rendered for each agent harness (Claude Code, Codex CLI, opencode and Coder Agents) by `build.py` through an adapter.

```mermaid
flowchart LR
    C["core/<br/>instructions, roles,<br/>team.json, bin, skills"] --> B["build.py HARNESS"]
    A["adapters/HARNESS/adapter.json<br/>models and placeholder values"] --> B
    B --> D["dist/HARNESS/<br/>committed build output"]
    D --> I["adapters/HARNESS/install.sh"]
    I --> H["Harness home<br/>~/.claude or ~/.codex"]
```

## Know what each part supplies

| Part | Supplies |
|---|---|
| `core/instructions.md`, `core/roles/*.md` | The workflow and role prose, with `{{placeholders}}` wherever the harnesses differ. |
| `core/team.json` | Each role's description and model tier: `strong`, `standard`, or `fast`, and `"access": "read-only"` for a role that must not edit. |
| `core/bin/`, `core/skills/` | `team-guard` and the skills, shared by every harness. |
| `core/vars.json` | Default text for the workspace and signing placeholders (the `team-guard` flow). An adapter overrides any of them. |
| `adapters/<harness>/adapter.json` | The `harness` type, the model for each tier, and a value for every placeholder `core/vars.json` doesn't default. |

| Tier | Claude Code | Codex CLI |
|---|---|---|
| `strong` | `claude-opus-5-5` | `gpt-6-astra` |
| `standard` | `claude-sonnet-5-5` | `gpt-6-sol` |
| `fast` | `claude-haiku-5-5` | `gpt-6-luna` |

The Codex adapter also sets a reasoning effort per tier (`efforts`).

## Build

Build one harness per run, from the repo root:

```bash
./build.py claude-code
./build.py codex
./build.py --check claude-code   # exit 1 if dist/claude-code is stale
```

`build.py`:

- Renders `core/instructions.md` into `CLAUDE.md` or `AGENTS.md`, and appends the adapter's optional `instructions_footer`.
- Renders each role from its prose and its `team.json` entry.
- Renders each skill's `SKILL.md`, and copies the skill's other files and `core/bin/` unchanged.
- Fails if a file uses a placeholder the adapter doesn't define.

Role prose in `core/roles/` has no frontmatter; the build generates it from `team.json`:

| Harness | Role file | Generated from `team.json` and the adapter |
|---|---|---|
| Claude Code | `dist/claude-code/agents/<role>.md` | YAML frontmatter with `name`, `model`, and `description`, followed by the prose |
| Codex CLI | `dist/codex/agents/<role>.toml` | `name`, `description`, `model`, and `model_reasoning_effort`, with the prose in `developer_instructions` |
| opencode | `dist/opencode/agents/<role>.md` | Single-line frontmatter: `description`, `mode: subagent`, a `model` placeholder per tier, and for the read-only role a one-line JSON `permissions` list |

The build parses each TOML file before writing it, so it fails rather than ship a file Codex can't read.

`dist/` is committed so diffs stay readable.
Don't edit it: change `core/` or an adapter, then rebuild.
`tests/run.sh` checks that every `dist/` is up to date. The build also fails if the rendered instructions pass 16 KB, half of Codex's 32 KiB limit.

## Ship the vendored skills

These are [Matt Pocock's skills](https://github.com/mattpocock/skills), MIT licensed, and two skills from [Trail of Bits](https://github.com/trailofbits/skills), CC-BY-SA-4.0 licensed. They are copied into `core/skills/` and pinned at one commit per source, recorded in `core/skills/UPSTREAM.json`.
The Trail of Bits copies and our patches to them stay CC-BY-SA-4.0: the credit is here and in the README, the provenance line names the source, the commit, the license and the patch, and each copy carries the upstream `LICENSE`. The logo in their `assets/` is kept as upstream attribution only; the license grants no trademark rights.
The plugin is not installed, and the copies never auto-update, so prompts that run commands can't change under you.
Every copy carries its `LICENSE` and a provenance line naming the source, the commit and whether it was modified.
A patched skill is upstream plus a stored patch in `core/skills/patches/`, which keeps workflow files in the workspace dir and never in a project repo.

| Skill | Status | Used by |
|---|---|---|
| `grilling` | as-is | the lead, as the chat way to ask the human numbered questions |
| `writing-for-agents` | as-is | whoever edits `core/` |
| `handoff` | patched | the human, as a slash command; writes `handoff-<slug>.md` in the workspace dir |
| `diagnosing-bugs` | patched | the engineer, on a Quick bug fix |
| `tdd` | patched | software-engineer only |
| `differential-review` | patched | security-reviewer only, to review a diff |
| `fp-check` | patched | security-reviewer only, to try to disprove one finding |

Three skills are ours, not vendored: none has an upstream and none carries a provenance line. `research-hub-context` tells a chat to read the homelab's shared context from the Research Hub before work and write durable facts back after it; the context itself is not in this repo, it lives at `research.at.home` in the topic `agent-context`, so it changes without a rebuild. `library-research` tells a chat to search our calibre shelf of books, pick the right search for the question, and cite what it takes by book and character range. `hub-memories` teaches the hub's memory routine through the memory tools a chat with the grant carries: search memories scoped to the repo, service or project before working in it, record an episode when a task finishes and a memory only for a durable lesson, and correct or retire what proves false.

`build.py` ships only the directories of `core/skills/` that hold a `SKILL.md`, so `UPSTREAM.json` and `patches/` stay behind. It renders each `SKILL.md` with the adapter's vars: `skill_call` and `skill_sigil` say how a skill names another one (Claude Code calls the Skill tool; Codex mentions `$name`).

Run `scripts/vendor-check` to see drift: it compares each copy with upstream at the pin plus its patch (`local drift`) and with a newer ref (`upstream changed`, `upstream removed`, or a `patch conflict`), reports a LICENSE the upstream deleted or changed as `LICENSE <source>: upstream removed` or `upstream changed`, checks every source (`--source <name>` limits it to one, and `--upstream` and `--ref` need it when there are two), exits 1 on drift and 2 when it can't run, and never changes anything.
Moving the pin is a person's decision: update the copies and patches, then the pin.

The byte-for-byte checks need a local clone of each upstream at its pin. Run the suite with `VENDOR_UPSTREAM_CLONE=<clone of mattpocock/skills at the pin>` and `VENDOR_UPSTREAM_CLONE_TRAILOFBITS=<clone of trailofbits/skills at the pin>` set; without them those tests skip with that reason, and nothing touches the network.

## Know what is unverified

On Codex, the engineer loads `$tdd` by mentioning it in its developer instructions. The Codex docs say an explicit `$skill` mention still works when implicit invocation is off, but that loading from developer instructions rather than a user turn is unverified.
If it doesn't load, the lead can put `$tdd` in the engineer's spawn prompt, which is a user turn.

The security reviewer is read-only by its tool list on Claude Code and by its own text on Codex. Because it needs Bash for the scanners, the Claude Code list is a guard, not a wall. No live Codex team has run this role, so how it behaves there is unverified.

## Install

Each installer runs `tests/run.sh` first, backs up what it replaces to `backups/agentic-workflow-<timestamp>-<suffix>/` in the harness home (a new directory on every run, even within one second), and copies the build.
That includes every skill directory it is about to write, under `skills/` in the backup.
If a skill's target is a symlink, for example into a `skills.sh` store, the installer backs up the link itself and replaces it with a real directory, so it never writes through the link.
An existing skill directory, an upstream `tdd` skill included, is backed up, then removed and copied fresh, so nothing is written through a symlink inside it and your own files never merge into ours.
If a skill can't be installed, the installer prints `agentic-workflow install: skill <name> failed: ...` and exits non-zero.

Then `scripts/install-cleanup` tidies up, and never deletes anything:

```mermaid
flowchart LR
    A[install.sh] --> B[Run tests and build checks]
    B --> C[Copy the new build in,<br/>backing up what it replaces]
    C --> G[Remove our hooks from settings,<br/>after a backup]
    G --> D{In the old manifest<br/>or the first-time list,<br/>but not in the new build?}
    D -->|no| H
    D -->|yes| E{Still mentioned in your<br/>settings or hooks?}
    E -->|yes| E1[Leave it, print a warning]
    E -->|no| E2[Move it to the backup dir]
    E1 --> H
    E2 --> H[Write the new manifest]
```

- **Manifest.** Each install writes `team/installed.json` in the harness home, listing every file and directory it put in place. On the next install, anything in the old manifest that is not in the new build is retired. With no manifest yet, a fixed list stands in: `agents/tester.*`, the skills `jev-decide`, `codebase-design`, `domain-modeling`, `to-questionnaire` and `tdd-inner-loop`, `team/bin/mutation-check`, and `team/docs/guard-rails.md` and `decisions-with-jev.md`.
- **Retire means move.** A retired file goes into `<backup>/retired/`.
- **Something of yours still uses it? It stays.** Before retiring a file, the installer checks whether your settings or your `hooks/` directory still mention its path, and if they do it leaves the file and prints a warning. For example, a Jev permission hook that imports `~/.claude/skills/jev-decide` keeps that skill in place.
- **Settings.** The installer backs up `settings.json` (`hooks.json` on Codex), removes only entries whose command runs `team-guard hook-…` or `mutation-check`, adds the one `team-guard` allow rule on Claude Code if it is missing, and prints what it changed. It exits with an error if a `team-guard hook-…` entry is still there. Your other hooks are never touched.
- **Left for you.** The old hidden-scenario directory, `routing-log.jsonl` and old archives under `~/.agentic-workflow` are your data. Delete them by hand when you no longer want them, for example `rm -rf ~/.agentic-workflow/holdout ~/.agentic-workflow/routing-log.jsonl`.

After installing, check that nothing stale is left in the harness home (it should print nothing, apart from any file the installer warned it left in place for your own hooks):

```bash
grep -rlE 'mutation-check|agents/tester' ~/.claude/CLAUDE.md ~/.claude/agents ~/.claude/team/bin ~/.claude/skills
grep -rlE 'mutation-check|agents/tester' ~/.codex/AGENTS.md ~/.codex/agents ~/.codex/team/bin ~/.codex/rules ~/.agents/skills
```

### Remove old git hooks first

An earlier version installed `pre-commit` and `pre-push` git hooks in project repos. Run this once, before you reinstall. `--scan` finds every repo under a directory (a few levels deep, skipping `node_modules` and similar), including repos you never used through a workspace:

```bash
scripts/remove-old-git-hooks --scan ~/Code --dry-run    # list what it would change
scripts/remove-old-git-hooks --scan ~/Code              # then do it
```

Without `--scan` it knows only the repos named in a workspace or archive under `~/.agentic-workflow`, plus any paths you pass. It removes only the hooks team-guard installed, puts back any hook they had wrapped, and removes the old lock record from the git directory.

As a safety net, `team-guard pre-commit`, `pre-push`, `git-hook`, `hook-pretool`, `hook-stop` and `hook-task` stay as silent no-ops that exit 0, and are not listed in `team-guard help`. They are a few lines, so they stay for good: a repo the script missed can still commit, and a Claude Code or Codex session that was already open when you installed (it still runs the hook entries it loaded) keeps working. Restart open sessions after installing. Any other unknown command exits 1.

### Install for Claude Code

```bash
adapters/claude-code/install.sh
```

It installs `~/.claude/CLAUDE.md`, `~/.claude/agents/*.md`, the tools in `~/.claude/team/bin/`, and the skills in `~/.claude/skills/`, then cleans up as above.

> **Caution:** The installer overwrites `~/.claude/CLAUDE.md` and the agent files, after backing them up. Make future edits in `core/`, rebuild, and reinstall, or the copies drift.

### Install for Codex CLI

```bash
adapters/codex/install.sh
```

It installs `~/.codex/AGENTS.md`, `~/.codex/agents/<role>.toml`, the tools in `~/.codex/team/bin/`, and the skills in `~/.agents/skills/`.
It also writes `~/.codex/rules/agentic-workflow.rules`, which lets `team-guard` run outside the sandbox, then cleans up as above.

### Install for opencode

```bash
adapters/opencode/install.sh
OPENCODE_MODEL_STRONG=bifrost/openrouter/qwen/qwen3.6-plus adapters/opencode/install.sh
```

It installs `AGENTS.md`, `agents/<role>.md`, `skills/` and `team/` (the tools and docs) into `${XDG_CONFIG_HOME:-~/.config}/opencode`, the directory opencode reads (`OPENCODE_HOME` changes it; opencode then needs `OPENCODE_CONFIG_DIR` set to the same path, and the installer says so), then cleans up as above. It edits no settings file.
Copying `dist/opencode/agents` by hand does not work: the files hold a `REPLACE-WITH-OPENCODE-MODEL-*` placeholder per tier, and opencode silently drops every role file whose model it cannot read, so it would list none of the roles. Use the installer, which fills the models in and then asks `opencode debug agents` whether it sees every role (for example `opencode v2.5.1 sees 7 of 7 roles.`), naming any it does not.

**Models.** Each role's tier comes from `core/team.json`. A tier's model is the install-time variable if set, else the default from `adapters/opencode/adapter.json`. A value may only use `A-Za-z0-9._:/@+-`, or the install stops before copying anything.

| Tier | Roles | Default | Variable |
|---|---|---|---|
| `strong` | architect, researcher, reviewer, security-reviewer | `bifrost/openrouter/xiaomi/mimo-v2.6-pro` | `OPENCODE_MODEL_STRONG` |
| `standard` | software-engineer, doc-writer, product-owner | `bifrost/homelab/qwen4-35b-a3b` | `OPENCODE_MODEL_STANDARD` |
| `fast` | none today | `bifrost/homelab/qwen4-35b-a3b` | `OPENCODE_MODEL_FAST` |

The lead is opencode's main session (its `build` agent). Its model comes from your own config (top-level `model`, or `agent.build.model`); the installer never sets it.

**Overriding one role.** From lowest to highest precedence, as checked on opencode v2.4.5 and v2.5.1:

1. `agent.<role>.model` in your global `~/.config/opencode/opencode.json`
2. our role file in `~/.config/opencode/agents/<role>.md`
3. a project's `opencode.json`
4. `OPENCODE_CONFIG` and `OPENCODE_CONFIG_CONTENT`

So the global config loses to our role file. To make it win, the installer reads (never writes) `agent.<role>.model` or `agents.<role>.model` from the global `opencode.json` and writes that role's file without a `model:` line, then prints `<role>: model from your opencode.json (<model>)`. It prints nothing else from that file, since it can hold credentials. Adding an override for another role later needs one reinstall. If `opencode.json` is not plain JSON, the installer warns once with the line and column and uses the tier models. It never reads `opencode.jsonc` (comments make it not plain JSON): if that file exists it warns once that per-role models in it are not read, so keep per-role models in `opencode.json`.

**Checks after the install.** None of these fail the install; each prints a warning. opencode older than v2.4.5 (the floor, since the role files use the newer `permissions` list); a role opencode does not see; a model that `opencode models` does not list or that a role does not run on; and a shell rule in your permissions that would ask before, or refuse, `team-guard`. For the last one it prints the entry to add, after your other rules, under `permission` > `bash` in your `opencode.json` (create the block if you have none):

```json
"team-guard *": "allow"
```

opencode also reads `~/.claude/skills` and `~/.agents/skills`, so it sees the Claude Code and Codex copies of the same skills beside its own; they differ only in how one skill names another; opencode loads its own copy first (checked with `tdd`). It also reads `~/.claude/CLAUDE.md` beside `AGENTS.md`, so if you have installed the Claude Code build the lead sees the workflow text twice. opencode's `OPENCODE_DISABLE_CLAUDE_CODE_PROMPT=1` stops that, and `OPENCODE_DISABLE_CLAUDE_CODE_SKILLS=1` stops the skill copies; both are environment variables for your shell profile, and both also hide anything else of yours in those files. We have not tested what they change. `team-guard` runs from `PATH`, so `PATH` must find exactly one copy.

## Compare the harnesses

| | Claude Code | Codex CLI |
|---|---|---|
| Instructions | `~/.claude/CLAUDE.md` | `~/.codex/AGENTS.md`, with no `@imports` and a 32 KiB cap together with project `AGENTS.md` files |
| Step ordering | The lead starts one subagent per step and waits for its report | The lead spawns each step with `spawn_agent` and waits with `wait_agent` |
| Tool permissions | One allow rule in `settings.json` | `prefix_rule`s in `~/.codex/rules/` |
| Read-only role | The build gives the security reviewer a `tools:` line (`read_only_tools` in the adapter) with no Edit, Write, web or Agent tool | Prose only: no tool list exists, and a read-only sandbox would also block the scanners |
| Skills | `~/.claude/skills/` | `~/.agents/skills/` (`$tdd`) |

Coder Agents differs from both:

| | Coder Agents |
|---|---|
| Instructions | `~/.coder/AGENTS.md` in the workspace image, 64 KiB cap, loaded as context rather than as the system prompt |
| Roles | No agent-type files. Each role is a skill, `role-<name>`, that a spawned child reads first with `read_skill`; the roster in `AGENTS.md` gives each role's `type`, `model_config_id` and `reasoning_effort` |
| Step ordering | The lead starts each role with `spawn_agent` and waits with `wait_agent`. A child can't spawn or ask the human |
| Read-only role | The `explore` child type has no `write_file` or `edit_files` but keeps the shell (`execute`): the same tool list as Claude Code's read-only role, with no permission prompt on the shell. A guard, not a wall |
| Skills | `~/.coder/skills/`, installed when the image is built |
| Signing | None: commits stay unsigned and the lead says so in the PR description |
| Human gates | The design doc and the diff go to crit-web: the agent publishes them with `crit share --org homelab --visibility organization` and posts the link, you comment there and reply `done` here, and the agent runs `crit fetch` and revises. Approval stays `approve design` in the chat. If `crit share` fails, the agent posts the content in the chat instead |

On opencode the instructions are `~/.config/opencode/AGENTS.md`, each role is a subagent file with its own model, the lead's model follows your own config, no settings file is edited, and the read-only role carries `edit`, `webfetch`, `websearch` and `subagent` denials as a guard, not a wall, since it keeps the shell for the scanners.

Claude Code, Codex and opencode share the workspace and archive directories under `~/.agentic-workflow/`, so one team can mix them.

## Install for Coder Agents

Run the installer when the workspace image is built. A chat pins a snapshot of its skills when it starts, so they must already be on disk. Give it the deployment's `model_config_id` values (`list_subagent_models` shows them):

```bash
CODER_MODEL_STRONG=<id> CODER_MODEL_STANDARD=<id> CODER_MODEL_FAST=<id> adapters/coder-agents/install.sh
```

It exits with `agentic-workflow install: <VAR> is not set ...` and writes nothing if one is missing. It copies `AGENTS.md`, `skills/` and the docs into `~/.coder` (no `team-guard`: the Coder build keeps its workspace as a plain directory), writes the IDs into the roster, and backs up what it replaces to `~/.coder/backups/agentic-workflow-<timestamp>-<suffix>/`. It never touches `~/.claude` or `~/.codex`. Set `TEAM_REVIEWER` to your GitHub login in the image, so the lead can request your review.

- **Skill names.** Coder scans `~/.coder` before the project and keeps the first skill of each name, so a project skill named `tdd`, `grilling` or `role-reviewer` is silently dropped, and a project can't override a role.
- **Strict frontmatter.** Coder parses skill frontmatter as strict YAML and silently drops a skill it can't parse. The build quotes every frontmatter value and fails on any it can't check.
- **Ignored keys.** Coder ignores `disable-model-invocation` and `allowed-tools` in vendored skills; they stay in the files, quoted, and do no harm.
- **Size.** The build fails on a `SKILL.md` or `AGENTS.md` over 64 KiB.
- **Version.** These chat APIs are experimental. The adapter was checked against Coder v2.38.1; use that version's behavior as the baseline when upgrading.

## Add a harness

1. Create `adapters/<harness>/adapter.json` with `harness`, `models`, and a value for every placeholder in `core/` that `core/vars.json` doesn't default.
2. Add a builder for its output format to `BUILDERS` in `build.py`, unless its `harness` type reuses an existing one.
3. Run `./build.py <harness>`, and add an `install.sh` next to the adapter.

## Next steps

- Follow the steps in [Workflow](./workflow.md).
- Set up a task: [Workspaces](./workspaces.md).
