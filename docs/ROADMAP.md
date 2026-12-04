# Aether roadmap

Aether is moving from a local chat app to a personal agent that runs on the Mac mini: it listens (recordings), remembers (memory and Library), reads (the web and your files) and acts (tools and routines), and other agents can use it through MCP.

## Now: P0 · Clean house (done December 2026)

- Fresh public repository; QA evidence and captured web pages stay private.
- Short `AGENTS.md`, size-based test gates, and a privacy audit over the whole tree.
- Dependency updates for the known advisories; Dependabot and `SECURITY.md`.
- Workflow Studio removed. Automation returns as routines inside chat.
- Deployment requires the Tailscale owner lock and keeps the previous build for rollback.

## Next: P1 · Qwen4 and the agent loop

- Qwen4-35B-A3B as the default model (tool calling, vision, long context), with Qwen 3.8 27B kept as a fallback.
- One native agent loop on Ollama's `/api/chat` with host-owned tools: web search, read page, Library search, memory, calculator, time.
- Permission tiers enforced in code (read runs freely, write asks first, act comes later), budgets, an Activity log, and inline tool steps with **Answer now**.

## P2 · Everyday use

- Home feed: what Aether did for you and what needs your approval.
- Routines inside chat: a chat thread with a schedule ("every weekday at 7, brief me…").
- Editable memory, phone notifications, screen capture, a full Settings page and a top-level Library.
- Read-only transcript tools for the agent.

## P3 · Reach

- An Aether MCP server: Claude's desktop app, VS Code, Claude Code and Codex can read transcripts, search Library and memory.
- An MCP client with per-tool tiers; write tools for notes, reminders and files with approval.

## Later

Browser use in a separate profile, iMessage drafts, computer use in a VM, and voice.

Transcription stays exactly as it is throughout; see `AGENTS.md`.
