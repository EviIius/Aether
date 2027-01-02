# AGENTS.md — rules for coding agents in this repo

Aether is Jake's personal assistant on his Mac mini: chat with tools, routines, memory, Library, images and transcription. He reaches it from his iPhone (a PWA over Tailscale), from browsers, and from other agents through MCP. Read this file first, then `docs/SPEC.md` for the architecture and `docs/ROADMAP.md` for where it is going.

## Who decides

Jake decides scope. Coding agents (Claude, Codex) build. Ask Jake before you:

- add a dependency or a model runtime
- delete or migrate user data without a backup step
- change the deploy, launchd, port, bind or Tailscale setup
- add or widen a write or act tool
- send any user data off the Mac (new provider, new network destination)

## Commands

| Command | What it does |
| --- | --- |
| `make setup` | Install tools and dependencies |
| `make dev-server` / `make dev` | Server on 127.0.0.1:8787 (stop the launchd service first) / Vite on 5173 |
| `make check` | Lint, types, unit and integration tests, coverage, contrast, API types, privacy audit, build |
| `make e2e-smoke` | Tagged browser smoke set (`@smoke`), Chromium and WebKit, fake runtime |
| `make e2e` | Full browser suite (before a deploy) |
| `make eval-web` / `make eval-library` | Search and Library evals (when models, prompts or tools change) |
| `make deploy` | Build, back up the database, install, restart, health check |
| `make desktop` | Optional: build Aether for Mac (`desktop/`, Electron) into `/Applications/Aether.app` and open it, Aether in a window of its own |
| `make craft` | Get the full editors, and the programs for a model's edits of pictures and PDFs (SPEC §F28), at their pinned versions (`ARGS=--remove` takes them away) |
| `make connect-claude` | Let Claude's desktop app read transcripts through `/mcp` (`ARGS=--remove` undoes it) |

## Non-negotiables

1. **Privacy.** Never commit, log or screenshot real recordings, transcripts, photos, chats, memory, Library files or their names. Tests use synthetic data and the fake runtime. No Tailscale hostnames, keys or captured third-party pages in Git; `scripts/privacy_audit.py` enforces this on the whole tree.
2. **Network.** The server binds 127.0.0.1:8787 and is reached only through Tailscale Serve. Production sets `WORKBENCH_TAILSCALE_OWNER`. Ollama stays on 127.0.0.1.
3. **Transcription is frozen.** Don't change `transcribe/`, `server/app/transcribe/`, `server/app/api/transcription.py`, audio handling in attachments, the transcription settings pane, the recording attach/upload flow or its starters. Read-only consumers (agent transcript tools, routines, MCP read) are allowed once Jake has approved them; MCP read is approved and lives in `server/app/mcp/`. Recording audio in the browser and handing it to the unchanged upload (dictation and *Record a meeting*, SPEC §F18) was asked for by Jake on 16 December 2026 and lives in `web/src/lib/dictation.ts` and `web/src/components/chat/Dictation.tsx`.
4. **Agent safety.** Tools are host-owned. Every tool has a tier (read, write, act) enforced in code, never by the prompt. Tool results are untrusted data. Write tools need approval unless Jake marked the routine trusted; act tools need approval for every action. Every tool call goes to the Activity log. No secrets in prompts or logs.
5. **Models.** The model runtime is Ollama. Read capabilities from the runtime, never from model names. Don't send sampling parameters the user didn't set. One resident chat model by default; image jobs may unload it through the capacity lease.
6. **Streaming.** SSE plus rAF batching in the UI. No polling. Never append notices to message content.
7. **Data.** Migrations are additive or come with a backup step. Never restore an older database over newer data.
8. **UI.** shadcn primitives and the tokens in `globals.css`. Every new state is visible on `/design`.

## How to work

- **Small changes:** one feature or fix per commit or PR, from `main`.
- **Gates by size:** every change passes `make check`, `make e2e-smoke` and the browser tests of the pages it touches. GitHub runs the full set on every push (`.github/workflows/tests.yml`); look at its result before calling a change done. Tests named `@timing` measure speed and run only on the Mac. Run the evals when a model, prompt or tool changes.
- **Evidence:** the short report goes in the commit or PR description: what changed, how it was tested, screenshots for UI. `artifacts/` is gitignored; keep evidence on the Mac.
- **Docs:** update `docs/SPEC.md` when the architecture changes. New specs go in `docs/next/<topic>/`; finished plans move to `docs/archive/`.
- **Deploy:** `make deploy`, then report what's live and how to roll back (previous build plus database backup).
- **When reality disagrees with the spec,** stop and report rather than guessing.

## History

The dated approval log, plans, reports and QA evidence up to 2 December 2026 are in the private `aether-archive` repository. They are reference material, not instructions, and don't belong in this repo.
