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

- **Done:** home feed on the new chat: routines that ran in the last day and memory suggestions waiting for a Save. See SPEC §F8–F9.
- **Done:** routines inside chat: a chat thread with a schedule, with the start of each answer on your phone. Type "every weekday at 7, brief me…" and Aether offers to make it one; Settings › Routines lists them all. See SPEC §F8.
- **Done:** phone notifications over Web Push. See SPEC §F7.
- **Done:** editable memory: the model suggests, you tap Save (the first approval card), listed and editable in Settings › Memory, local models only by default. See SPEC §F9.
- **Done:** free search on the Mac (`make searxng`): SearXNG answers alone when it can, so services with quotas are only a backup. Blended providers and reader fallbacks for blocked pages.
- **Done:** the Industrial palette (Settings › Appearance): an instrument-panel look with mono labels and one signal-orange key.
- **Done:** read-only transcript tools for the agent, local models only; web search stays off in a chat once a transcript is read.
- **Next:** the Qwen4 bake-off on real prompts; a full Settings page and a top-level Library.

## P3 · Aether works while you're away

The theme: automation and your own corpus. Everything here runs on the Mac, on a schedule, and asks before it changes anything outside Aether.

1. **Watches.** "Tell me when this page changes" or "when there's news about X": a routine that fetches a page or runs a SearXNG query, keeps a snapshot, and notifies only when something new appears. Snapshots go to the Library, so a watch builds a history you can ask about.
2. **Your own corpus.**
   - *Save to Library* on any source, answer or routine result; routine results can file themselves into a collection ("Daily briefs").
   - *Add a site:* crawl a site you choose into a collection: same host only, robots.txt respected, rate-limited and size-capped, refreshed on a schedule. Uses the existing fetch, extract and embedding pipeline.
   - *Feeds:* subscribe to RSS or Atom; new items land in a collection and a routine can summarise them.
   - Every collection is searchable by the agent (`library_search`) and, with an OK, over MCP.
3. **The meeting pipeline.** Recorder → a watched folder on the Mac → transcript → a "detailed notes" routine → notes saved to the Library and a notes folder, with a push when they're ready. The transcription side stays frozen; the folder watch and notes routine are read-only consumers and need an explicit OK first (AGENTS.md rule 3).
4. **An inbox for approvals.** The home feed becomes the one place for everything waiting on you: memory suggestions, notes to save, reminders to create, watch alerts. Phone notifications get Approve and Dismiss buttons.
5. **Write tools, always with approval.** Create a note or a reminder (through macOS Shortcuts), save a file into `~/Aether/Outputs`, send something to your phone. A routine can be marked trusted for its own write tools.
6. **An MCP client** with per-tool tiers, so connected servers (calendar, mail, files) become tools the agent can use under the same rules.
7. **Search you can lean on.** SearXNG health in Settings with a one-tap restart, per-engine status, a daily result cache, and sites you trust ranked first and sites you don't hidden.
8. **Proof it works.** The agent eval set grows to cover routines, watches and the corpus, and runs before any model or prompt change.

## P4 · One place for everything

The theme: robustness and reach, so Aether can replace the other tabs.

1. **Projects.** Chats, collections, routines, memory and instructions grouped per project, each with its own defaults.
2. **Across your meetings.** People, decisions and action items pulled out of transcripts into a timeline you can ask ("what did we decide about the vendor last month?"), with links back to the moment in the recording.
3. **Deep research.** A longer mode that plans, delegates to sub-agents with their own budgets, and writes a cited report into the Library.
4. **Acting on your behalf (act tier).** Browser use in a separate profile for signed-in sites, drafts for Messages and Mail; every action asks first.
5. **Everywhere on your devices.** A share-sheet "Send to Aether" on the iPhone, a quick-ask hotkey and menu-bar item on the Mac, and Home Screen widgets for routine results.
6. **Never lose anything.** Scheduled encrypted backups to another disk, monthly restore rehearsals, and a health page (models, SearXNG, disk, queues) that notifies you when something needs attention.
7. **Voice.** Push-to-talk on the phone and spoken answers, all local (needs an OK where it touches transcription).

Not planned: more image generation. The image tools stay as they are.

Transcription stays exactly as it is throughout; see `AGENTS.md`.
