# Ratoon · 破竹

**You decide what matters. Your AI agent explores how much better the result can be.**

Ratoon is a Markdown protocol for working with AI agents over the life of a project. Describe the problem and what must stay intact. Within those limits, the agent chooses an approach, tests alternatives and delivers something you can inspect. Project files let a new agent pick up where the last one stopped.

English ｜ [中文](README.md) ｜ [Get started](#getting-started) ｜ [Core protocol v2.9](00_协议.md) ｜ [Evaluations](evals/README.md)

## Project goals

**Help people get better results with less repetition, supervision and rework.** Ratoon gives agents room to reason, create and exercise judgment. Code handles repeatable work when it can do so reliably. We judge changes by four outcomes.

| Goal | What progress looks like |
|---|---|
| Solve the user's actual problem | Someone with the intended permissions can complete the critical step. The agent revisits a contradicted assumption before building more on it. |
| Find a better approach | The agent identifies a bottleneck, tries an ambitious alternative and reports gains, costs and remaining gaps under comparable conditions. |
| Reduce supervision | A new agent can find the latest decisions, deliverables, failures and next action without asking you to repeat settled decisions. |
| Make experience useful again | A regression check catches an old mistake, or a method proven on an independent task helps with the next one. |

**You keep the final say** on goals, design preferences, cost, privacy, publishing and acceptance. Agents can compare technical approaches independently. When a rule adds work or consumes more context, maintainers should explain what loss it prevents and consider simplifying or automating it.

## An example

Suppose you say, “Combining department reports takes me 15 minutes every week. Save me time, keep the data local and leave the original sheets untouched.”

1. **Observe the work.** The agent measures the whole process, from receiving the sheets to checking the totals.
2. **Set a challenge.** It might aim for a checked report in two minutes with no manual copying. It tries the approach on copies and checks for missing rows, incorrect totals and changes to the originals.
3. **Challenge assumptions.** Can the workflow handle a department it has never seen? If rollout depends on the answer, the agent can request an independent check when authorized and available.
4. **Deliver the result.** If the run takes three minutes, the agent can deliver the improvement and report the one-minute gap. If you explicitly required two minutes, the work remains short of acceptance.

This scenario is illustrative. Your agent runs experiments and makes judgments. The core protocol needs only file access. It calls no model and dispatches no background tasks. [Optional local tools](#optional-local-tools) prepare context, draft blind reviews and compare measurements.

## Getting started

1. Clone/download Ratoon to a directory on your computer. The personal `库/` is not shipped; an agent initializes it from templates when first needed.
2. Copy [bootstrap.md](bootstrap.md) into the root of a new project.
3. Tell an agent with read and write access to the project, **“Read `bootstrap.md` and follow it.”** Include your problem and constraints if you know them.
4. The agent reuses valid bindings and defaults to a separate local log for a new project. Point it to the downloaded folder if needed. It sets up the project and brings you a plain-language blueprint for approval.
5. After approval and setup, the agent removes the project copy of `bootstrap.md` and starts delivering one piece at a time.

## Three stages

- **Ideate.** Agree on goals, deliverables, success criteria and risks. Isolated prototypes can test key assumptions before you approve the blueprint for production.
- **Advance.** Each section is a bounded iteration with an output, evidence, open questions and decisions. While awaiting acceptance, the agent can record a checkpoint and switch to authorized, independent work that leaves the pending output untouched.
- **Close.** Deliver the final work, compare outcomes with the original intent and preserve a usable handoff and reusable methods. Publication requires separate authorization.

The software pack supplies Git checkpoints, code navigation and release checks when relevant. The GitHub release Skill loads only on an explicit publishing request.

## Three layers

- **Kernel** (`00`–`04`, stage modules): goals, boundaries, acceptance, decision rights, persistent project state, rollback and closure. It does not prescribe GitHub, Git or software architecture.
- **Domain packs** (`领域/<name>/`): how to produce a particular kind of output. A project can have several product lines in different domains; a domain pack attaches to a **product line**, not to the whole project. A software pack ships today. Design, fiction and video are supported by the generic kernel but do not yet have built-in specialist packs.
- **Skills**: reusable procedures in an open, portable `SKILL.md` directory format, readable by any agent that can read files. Packs may bundle read-only skills; personal skills live in a git-ignored local library.

## Personal Skill library

The `库/` directory inside Ratoon is shared by all Ratoon projects on this computer and is ignored by Git. A fresh clone is clean; your personal methods and project origins stay local.

- Agents consider methods learned from difficult tasks, failed approaches and human feedback for `库/候选/`. Project facts and personal preferences stay in the project.
- When existing methods fall short, the agent may try a suitable, reversible candidate on a real task. It records the original plan and uses `guide review` to compare the actual contribution with that plan.
- A candidate becomes active after successful, accepted reuse of the same version on an independent task, even within one project, or after explicit approval of the method. Splitting one task into several records adds no independent evidence.
- For a reusable improvement, the agent proposes the change, evidence, impact and verification plan. After confirmation, it backs up the old package and increments the version. Candidates still need validation. Active revisions apply immediately on the next load. Bundled Skills receive local overrides. The next applicable task tests the change against the original failure and a normal case.
- Format: `SKILL.md` plus optional `references/`, `templates/`, `scripts/`, `assets/`. No Hermes-, Claude- or vendor-specific syntax is required.
- Maintenance starts light: provenance, version, scope, boundaries, actual usage and supersession records. No background auto-merging or age-based deletion until real volume justifies it.

## Optional local dashboard

On macOS, double-click `Ratoon Index.command`. Alternatively, run `python3 -m ratoon_index` from this directory with Python 3.9+. Keep the terminal open and use the browser page it launches or the complete URL it prints. Opening `index.html` directly only displays startup instructions. Index uses the standard library, runs on loopback and needs no AI. Keep the launch URL private. Stop the service in Settings or press Control+C in the terminal. Closing the tab leaves it running.

Choose a Ratoon directory and search folders in Settings. Index discovers `.ratoon.local` files on refresh and saves preferences in `~/.config/ratoon-index/settings.json`. Review file changes before creating a project or repairing a binding. Complete the new project's entry and overview in `00_根/` after confirming its blueprint. You can keep using Ratoon independently.

Open a task to change its status, record a decision, request revisions or accept the result. Select a project for batch review. Preview changes before writing to the original section files. Decisions are individual. Acceptance removes the item from your queue and leaves project closeout to the agent. Handwritten indexes are preserved.

At session start, the project agent runs `python3 ratoon.py inbox PROJECT` to surface decisions, reviews and feedback in conversation. This works independently of Index and does not use a background notification service.

Tasks, review markers and skills come from local files. Index displays valid entries from the last 200 lines of each log. Allow external or shared logs individually in Settings. Project filters use unique project names within each shared log. Older shared entries and ambiguous names remain searchable in the full log. Allow archives separately to view them.

## Optional local tools

Run these commands from Ratoon with Python 3.9+ and the standard library. The project directory contains `40_节/`. All commands below are read-only.

```sh
python3 ratoon.py check
python3 ratoon.py project PROJECT
python3 ratoon.py guide
python3 ratoon.py new PROJECT TITLE --trigger KEYWORDS
python3 ratoon.py section SECTION_FILE
python3 ratoon.py index PROJECT
python3 ratoon.py log LOG_FILE
python3 ratoon.py log PROJECT --agent TOOL/ROLE --section 001 --skill "Review" --summary "Result"
python3 ratoon.py skills
python3 ratoon.py eligible NAME PROOF.json
```

Run `project` from the bound installation to check setup without reading the log. After blueprint approval, add `--ready` to check workstreams, current state, next steps and local Markdown references.

When continuing an approved plan in the same section, use `guide` for writing without a domain pack or `guide software` for software. Read project decisions and navigation separately. Compare explicitly frozen files with `frozen PROJECT` before edits and `frozen PROJECT --expect DIGEST` afterwards. Use `section SECTION_FILE --before-decision` to check scope and search records or `--awaiting-review` to check review status.

Add `--write` to create a pending section from the [template](03-根与模板.md) with `new`, refresh a marked generated view with `index`, or append a v2 record using the project binding with `log PROJECT --agent TOOL/ROLE --summary "Result"`. Omit the section or skills when unused. Direct file writes require `--project NAME`. Use `index PROJECT --check` to detect drift. `section` checks delivery, evidence fields and the verdict on completed sections. Use `skills` and `eligible` for read-only checks. The project agent previews [library changes](04-领域与技能库.md) with `skill` and applies them with `--write TOKEN`. Format checks cannot establish that evidence is true or that the user approved a decision.

To archive a three-field log, pause all writers and ensure Git ignores both files. Preview with `python3 ratoon.py log-archive LOG_FILE` and add `--write` to proceed. The original bytes move to `log-archive.jsonl` for `Log.jsonl`, or `<stem>-archive.jsonl` otherwise. The same live path starts empty. Existing archives and malformed rows block migration. For mixed logs, add `--keep-v2` to both commands to retain valid v2 entries in place. Save new entries separately before restoring the archive.

Maintainers can run `python3 -m unittest discover -s tests` and `python3 ratoon.py check --tracked` to check Git coverage and ignore rules. Failures return a nonzero exit code. The Markdown workflow remains available without Python. [Evaluation design and results (Chinese)](evals/README.md)

### Continuation, independent review and measurement

Append these read-only commands to `python3 ratoon.py`. Without Python, use 00 §0 or the full guides and check the original records using 02 §§1 and 3.1.

- `guide quick` and `guide quick-software` select 00 §0 for confirmed same-section writing without a domain pack and software respectively. Read the project entry too. Return to the full protocol when scope or risk changes.
- `context PROJECT --section 089` shows excerpts and possible references by section number. Check the originals for omissions, false matches and newer decisions.
- `review PROJECT --limit 10` lists active and completed sections by descending number, counting only recorded Index returns. Archives are excluded.
- `verify PROJECT --section 089 --blind` drafts a brief from the standard user quote only. Code, comments and subsections may be omitted. Check for omissions, permissions, private information and answer leakage before supplying constraints and a versioned deliverable to an independent reviewer. It does not dispatch agents or isolate context.
- `benchmark PROJECT --file src/main.py --evidence samples.json` emits JSON with raw bytes, SHA-256 and LF line counts including a final unterminated line. Repeat --file for distinct files. Supply existing measurements and test results from the working directory, e.g. `{"conditions":"sample A / device B / cold / suite C","samples":{"ms":[10,12,11]},"checks":{"export":"pass","restore":"unknown"}}`. Checks accept pass, fail or unknown. Use empty objects for absent samples or checks.
- Save each output as UTF-8 JSON. Use `compare baseline.json A.json B.json` to compare medians, files, missing checks and regressions. Verify conditions and units yourself. Successful comparison does not imply equivalent behavior or acceptance. No project commands are run.

## Honest limits

- This is a collaboration and memory protocol, not a substitute for legal, security, professional quality or backup practice. The person relying on the output still owns those decisions.
- The personal library is local to one machine. To share a Skill, the user must select and sanitize specific files; never upload the whole library automatically.
- Agents record real usage. Other sessions keep the version already loaded. Daily use needs neither the maintainer evaluation scripts in `evals/` nor `tests/`.
- Only software has a built-in domain pack today. Other domains can run on the generic kernel without pretending specialist methods exist.

## Files

| Path | Purpose |
|---|---|
| `00_协议.md` | Core rules, stages and reading index |
| `01-需求链与节.md` | Collaboration loop and closure |
| `02-证据与验收.md` | Evidence, acceptance, rollback |
| `03-根与模板.md` | Multi-product-line project structure and templates |
| `04-领域与技能库.md` | Domain packs, open Skill format, trials, promotion, review and versioned updates |
| `bootstrap.md` | One-time project setup |
| `ratoon.py`, `ratoon_tools/` | Local command line interface and implementation |
| `Ratoon Index.command`, `ratoon_index/` | macOS launcher and optional local dashboard |
| `阶段①_构思/`, `阶段③_收尾/` | Generic ideation and closure modules |
| `领域/软件/` | Software playbook, release checks, GitHub release Skill |
| `模板/技能库/` | Templates for initializing the local library |
| `tests/` | Protocol and tool regression tests |
| `evals/`, `evals/records/` | Evaluation scripts, plans, reports and data grouped by topic |
| `库/` | Personal, Git-ignored, machine-local library |
| `维护/` | Local version history, change lists and proposals, ignored by Git |
| `_backup/` | Old version for recovery only; excluded from distribution |

## Credits and license

The v1.0 kernel and Skill lifecycle draw conceptual inspiration from [Hermes Agent Skills](https://hermes-agent.nousresearch.com/docs/user-guide/features/skills) and [Curator](https://hermes-agent.nousresearch.com/docs/user-guide/features/curator): procedural memory, progressive disclosure, event-driven capture, lessons rather than logs, and recoverable maintenance. No code or source text was copied. Earlier framework influences are listed in [README.md](README.md).

[CC BY-SA 4.0](LICENSE) · **wumohan**.
