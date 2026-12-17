# Workflow

You ask for something. The lead picks a variant, the team builds it, a fresh reviewer checks it, and you review every PR before anything is pushed (in Coder Agents, the branch is pushed early and you review the PR once the lead opens it ready for review; see below).

```mermaid
flowchart TD
    A[You ask for something] --> B{Lead proposes a variant<br/>with a one-line reason.<br/>You confirm.}
    B -->|Quick| Q[Lead posts a 3-5 line plan.<br/>Engineer writes a failing test,<br/>then the fix]
    B -->|Spike| S[Engineer explores on a branch<br/>within a time box,<br/>writes findings.md]
    B -->|Feature| F1[Architect asks a few<br/>questions in chat]
    F1 --> F2[Architect writes design.md:<br/>plain language, diagrams]
    F2 --> F3{You review design.md<br/>in Crit, or in chat}
    F3 -->|comments| F2
    F3 -->|approved| F4[Engineer builds each PR in the plan:<br/>tests and code together]
    Q --> R
    F4 --> R[Fresh reviewer: checks the diff and tests<br/>against the doc, runs the real tools]
    R -->|blockers or majors| X[Engineer fixes] --> R2[New fresh reviewer<br/>checks only the fix]
    R2 --> P
    R -.->|risky area touched| SEC[Security reviewer: scanners and attack paths,<br/>one fresh check per finding]
    SEC -.->|confirmed finding| X
    SEC -.-> P
    R -->|clean| P[Lead drafts the PR description:<br/>what changed, where to look,<br/>decisions made, not verified, risk line]
    S --> SR[One review] --> SH[You read the findings.<br/>A spike never merges as is]
    P --> H{You review the code}
    H -->|changes| F4
    H -->|approved| G[team-guard sign, push, open the PR]
    G --> W[Lead watches the PR:<br/>answers comments, fixes checks]
    W --> M[You merge]
    M --> C[Follow-ups become issues,<br/>workspace close]
```

The lead stops and asks you at four points: the variant, the design doc (Feature only), the code review before anything is pushed (in Coder Agents the branch is pushed early, so that gate is the diff on crit-web before the PR opens, and you also review the PR), and any problem it cannot settle alone (a blocker left after the re-check, a security question, or a design change during the build).

## Pick a variant

| Variant | For | Design doc | What happens |
|---|---|---|---|
| **Quick** | A chore, or a bug with a repro, with no open design question | No. A 3 to 5 line plan in chat. | The engineer writes a failing test (for a bug, following `diagnosing-bugs`), fixes it, gets one review, and you review the code. |
| **Feature** | Any new or changed behavior, or any open design question | Yes | The full flow above. |
| **Spike** | "Can this work?" or "what shape would it have?" | No. A time box. | A branch plus `findings.md`, one review. To ship it, run it again as a Feature with the findings as input. |

The lead picks by judgment and says why in one line. Security, stored data, a public interface others rely on, and work in more than one repo always mean Feature. A task can move up, never down.

## What you see and approve

| When | What you get | What you do |
|---|---|---|
| Start | The variant and a one-line reason (plus the short plan for Quick) | Confirm or change it in one line |
| Feature, before the doc | A few numbered questions, each with a recommendation | Answer, or accept the recommendations |
| Feature, design | `design.md` in Crit (diagrams render there): local Crit on Claude Code and Codex, crit-web in Coder Agents | Comment until you are happy, then approve in Crit, or reply `approve design` in chat |
| During the build | Nothing, unless there is a blocker, a security question or a design change | Answer in one line |
| Before any push (in Coder Agents, the diff gate on crit-web before the PR opens) | The proposed PR description and the full diff, test changes included | Approve, or ask for changes |
| Open PR | Replies to your comments, and fixes | Resolve threads, merge |

When you approve the doc, the lead adds "Approved on <date>" at its top and saves a copy as `design-approved.md`. If the design must change during the build, the lead adds a "Changes after approval" note at the end of the doc and asks you in one line.

Coder Agents does not use `team-guard`: a Coder workspace is already self-contained, so the workflow workspace is a plain directory under `~/work/.workflow/<feature>/`, the repos are ordinary clones, and commits stay unsigned. The design and diff gates run on crit-web (below), and the push gate is gone, because a workspace is erased when it stops: the lead pushes the branch after the first commit and after every commit (a security fix on a public repo is never pushed; on a private repo it goes to the PR without describing the vulnerability), and opens a PR ready for review (`gh pr create`, a normal PR) when the work is done, its body linking the issue with `Closes #<number>` when the work fully resolves it and `Part of #<number>` when it is partial (multi-PR work), never a closing keyword (`Closes`, `Fixes`, `Resolves`) on a partial one, so merging a PR that finishes the work closes the issue. A Coder Agents chat is turn-based: it runs when prompted and goes idle once its reply is posted, and nothing wakes an idle chat. So it says in one line that the PR is ready for review and then ends its turn, never watching the PR or polling in the background — and it could not merge the PR even if it did. Each time you ping it with feedback it does one bounded sweep — the four sources in [Watch an open PR](./pr-loop.md), once — and answers it, until you merge it. All work, including cloned repos and workflow workspaces, lives under `~/work`, the only directory that survives a stop. It requests your review on the PR with `gh pr edit --add-reviewer "$TEAM_REVIEWER"`, so the image sets `TEAM_REVIEWER` to your GitHub login.

Coder Agents puts the design and diff gates on crit-web rather than in the chat, because a five-page doc or a full diff is awkward to read and comment on in a chat thread, especially on a phone. The agent publishes the file with `crit share --org homelab --visibility organization`, posts the printed link in the chat with "comment there, reply `done` here", and on your `done` runs `crit fetch` and addresses each comment, then re-shares for the next round, which keeps the review and its comments and adds a round. Design approval still works by replying `approve design` in the chat, so nothing else in the flow changes. If `crit share` fails, the agent says so and posts the content inline instead: a gate never deadlocks.

| Coder Agents gate | What the agent shares | How you answer | What happens next |
|---|---|---|---|
| Design doc | `design.md`, with `crit share --org homelab --visibility organization` | Comment on the review, then reply `done` in the chat | The architect fetches the comments and revises; you approve with `approve design` |
| Diff, before the PR opens | `git diff <base>...HEAD` written to a file and shared the same way | Comment on the review, then reply `done` in the chat | The lead fetches the comments and fixes what they ask for, then opens the PR ready for review |

Review state lives under `~/work/.workflow/<feature>/.crit`, because `~/.crit` dies with the workspace. `CRIT_AUTH_TOKEN` reaches the workspace as env: it is never echoed, never put on a command line, and anonymous sharing, `--preview` and `--visibility public` are never used. Claude Code and Codex keep their local `crit` gate.

## Read a design doc

Every Feature gets one `design.md` in its workspace, never in the project repo. It is plain language, has at least one Mermaid diagram, and aims for under five pages.

| Section | What goes in it |
|---|---|
| Title and summary | What we are building and the approach, in one line |
| 1. The problem | What is wrong or missing, who feels it, and what "done" looks like |
| 2. How it will work | A component diagram, a sequence diagram of the main and failure paths, and examples of what a user will see |
| 3. What changes | The files, commands or data added, changed or removed (when it helps) |
| 4. Decisions and alternatives | For each real choice: what we chose, what we didn't, and why |
| 5. How we'll know it works | The behaviors the tests cover, the scenarios the reviewer runs against the real tool, and what can't be verified |
| 6. Risks | Data, security, compatibility and how hard it is to undo |
| 7. Rollout and PR plan | The PRs in order, their rough size (about 400 changed lines, tests not counted), how each is reverted |
| 8. Open questions | Anything undecided, each with a recommendation |

## Who does what

| Role | Does | Produces |
|---|---|---|
| Lead (the main session) | Proposes the variant, starts each agent, checks test output itself, drafts the PR description, signs, pushes, watches the PR | The PR |
| Architect | Asks a few questions, writes and revises the design doc | `design.md` |
| Engineer | Writes tests and code together (red, then green), keeps `tests.md`, notes decisions made during the build | Code, tests |
| Reviewer (fresh each time) | Checks code and tests against the doc, confirms the tests cover its test section, runs the real-tool scenarios, writes "Where to look" and the risk line | Findings, `review-guide.md` |
| Security reviewer | Starts only when the design's risks or the diff touch a risky area, or the reviewer asks. Runs the installed scanners on the diff and traces untrusted input to risky operations. A second fresh run per finding tries to disprove it | `security-review.md` |
| Doc-writer | Updates user-facing docs, only when they change | Docs |
| Researcher, product-owner | On request, outside the flow | Notes, issues |

A confirmed security finding is a blocker (a low one a major), and the engineer fixes it before the PR. The PR description gets one neutral line, and the report stays in the workspace. A security fix, or a vulnerability the review finds in existing code, stops the work before any push so you decide what happens with the details (in Coder Agents, only on a public repo or one not confirmed private; a private repo follows the normal PR flow without describing the vulnerability); security findings never become public issues or PRs without your say-so.

The agents keep a few files for themselves, in the workspace: `tests.md` (one line per behavior in the doc's test section, with the test that covers it), `followups.md` (side findings that become issues after the merge), `questions.md`, the review reports and `review-guide.md`.

## Commit and sign

Agents commit unsigned with `git -c commit.gpgsign=false commit`. After you approve the code, the lead runs `team-guard sign --base origin/<base branch>`, which re-signs the branch's commits with your own key, then pushes and opens the PR (Coder Agents has no signing step and has pushed the branch already; it opens the PR ready for review instead). See [Watch an open PR](./pr-loop.md) for what happens next.

## Next steps

- Set up a workspace: [Workspaces](./workspaces.md).
- Install the workflow: [Harnesses](./harnesses.md).
