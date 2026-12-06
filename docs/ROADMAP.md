# Aether roadmap

Aether is moving from a local chat app to a personal agent that runs on the Mac mini: it listens (recordings), remembers (memory and Library), reads (the web and your files) and acts (tools and routines), and other agents can use it through MCP.

## Done: P0 · Clean house (December 2026)

- Fresh public repository; QA evidence and captured web pages stay private.
- Short `AGENTS.md`, size-based test gates, and a privacy audit over the whole tree.
- Dependency updates for the known advisories; Dependabot and `SECURITY.md`.
- Workflow Studio removed. Automation returns as routines inside chat.
- Deployment requires the Tailscale owner lock and keeps the previous build for rollback.

## Now: P1 · Qwen4 and the agent loop (in progress)

- **Done:** Qwen4-35B-A3B runs on the Mac mini through Ollama 0.40.21 (`qwen4:35b-a3b-64k`, about 42 tokens/s), with Qwen 3.8 27B kept as a fallback.
- **Done:** one native agent loop on Ollama's `/api/chat` with host-owned read tools (web search, read page, calculator, time), budgets, **Answer now**, inline tool steps and an Activity log. See SPEC §F5.
- **Done:** a one-tap **Unload chat model and retry** when an image job needs the memory.
- **Done, pulled forward from P3:** Claude's desktop app, Claude Code, VS Code and Codex can list, search and read transcripts through Aether's MCP server (`make connect-claude`). See SPEC §F6.
- **Done:** Library search as an agent tool. With Search off, the model can still look in your files (Settings › Library turns this off).
- **Next:** the bake-off on real prompts.
- Permission tiers are enforced in code: read runs freely, write asks first (P2–P3), act comes later.

## P2 · Everyday use

- Home feed: what Aether did for you and what needs your approval.
- **Done:** routines inside chat: a chat thread with a schedule, with the start of each answer on your phone. See SPEC §F8. Next: making one by typing "every weekday at 7, brief me…".
- **Done:** phone notifications over Web Push. See SPEC §F7.
- **Done:** editable memory: the model suggests, you tap Save (the first approval card), listed and editable in Settings › Memory, local models only by default. See SPEC §F9.
- **Done:** free search on the Mac (`make searxng`), blended providers, and reader fallbacks for blocked pages.
- Screen capture, a full Settings page and a top-level Library.
- **Done:** read-only transcript tools for the agent, local models only; web search stays off in a chat once a transcript is read.

## P3 · Reach

- More of Aether over MCP: Library and memory search next to the transcript tools.
- An MCP client with per-tool tiers; write tools for notes, reminders and files with approval.

## Later

Browser use in a separate profile, iMessage drafts, computer use in a VM, and voice.

Transcription stays exactly as it is throughout; see `AGENTS.md`.
