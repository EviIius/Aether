# Aether roadmap

Aether is moving from a local chat app to a personal agent that runs on the Mac mini: it listens (recordings), remembers (memory and Library), reads (the web and your files) and acts (tools and routines), and other agents can use it through MCP.

## Done: P0 · Clean house (December 2026)

- Fresh public repository; QA evidence and captured web pages stay private.
- Short `AGENTS.md`, size-based test gates, and a privacy audit over the whole tree.
- Dependency updates for the known advisories; Dependabot and `SECURITY.md`.
- Workflow Studio removed. Automation returns as routines inside chat.
- Deployment requires the Tailscale owner lock and keeps the previous build for rollback.

## Now: P1 · Qwen4 and the agent loop (in progress)

- **Done:** Qwen4-35B-A3B runs on the Mac mini through Ollama 0.40.21 (`qwen4:35b-a3b-64k` on Ollama's MLX runner, about 67 tokens/s), with Qwen 3.8 27B kept as the deeper option.
- **Done:** one native agent loop on Ollama's `/api/chat` with host-owned read tools (web search, read page, calculator, time), budgets, **Answer now**, inline tool steps and an Activity log. See SPEC §F5.
- **Done:** a one-tap **Unload chat model and retry** when an image job needs the memory.
- **Done, pulled forward from P3:** Claude's desktop app, Claude Code, VS Code and Codex can list, search and read transcripts through Aether's MCP server (`make connect-claude`). See SPEC §F6.
- **Done:** Library search as an agent tool. With Search off, the model can still look in your files (Settings › Library turns this off).
- **Next:** the bake-off on real prompts.
- Permission tiers are enforced in code: read runs freely, write asks first (P2–P3), act comes later.

## P2 · Everyday use

- **Done:** home feed on the new chat: routines that ran in the last day and memory suggestions waiting for a Save. See SPEC §F8–F9.
- **Done:** routines inside chat: a chat thread with a schedule, with the start of each answer on your phone. Type "every weekday at 7, brief me…" and Aether offers to make it one; Settings › Routines lists them all. See SPEC §F8.
- **Done (22 December 2026):** *Scheduled*, one page for everything Aether does on its own, with tasks that run once ("remind me tomorrow at 9 to…"), a history of their runs and a second try when one fails; Settings › Routines is gone. See SPEC §F8.
- **Done (22 December 2026):** the daily brief on Home: the weather and the news on topics you follow, gathered by the host and written by Qwen4. See SPEC §F19. No calendar in it: Jake doesn't use one.
- **Done (22 December 2026):** deep research with a plan you can change and a check of every cited statement, and `@` for tools and files by name. See SPEC §F20.
- **Done:** phone notifications over Web Push. See SPEC §F7.
- **Done:** editable memory: the model suggests, you tap Save (the first approval card), listed and editable in Settings › Memory, local models only by default. See SPEC §F9.
- **Done:** free search on the Mac (`make searxng`): SearXNG answers alone when it can, so services with quotas are only a backup. Blended providers and reader fallbacks for blocked pages.
- **Done:** the Industrial palette (Settings › Appearance): an instrument-panel look with mono labels and one signal-orange key.
- **Done:** read-only transcript tools for the agent, local models only; web search stays off in a chat once a transcript is read.
- **Done:** live weather from Apple Weather and Open-Meteo through SearXNG (`weather`), and Search on by default for new chats.
- **Done:** a choice of models for the 64 GB Mac: Qwen4 35B-A3B for everyday use (about 67 tokens/s here) and Qwen 3.8 27B as the deeper, slower option. Measured on this Mac, a dense 70B (Llama 3.3) writes about 6 tokens/s and takes ten times as long to answer, so it isn't offered.
- **Next:** the Qwen4 bake-off on real prompts; a full Settings page and a top-level Library.

## P3 · Aether works while you're away, and does the paperwork

The theme: your documents, automation and your own corpus. Everything here runs on the Mac, and asks before it changes anything outside Aether. Items are in build order.

1. **Documents: read anything, fill forms, make files.** The aim is a small local model that fills out a tax form from your documents, accurately, with you checking every value.
   - **Done (December 2026):** scanned pages and phone photos are read with Apple's text recognition on the Mac, so every digit of a W-2 or a receipt reaches the model as printed. See SPEC §F10.
   - **Done (December 2026):** fillable PDF forms. The model reads a form's fields and drafts values from your messages and attached documents, each with its source; you review, change or drop any of them, and Save writes a filled copy. The original is never changed and nothing is submitted. Reading a form closes the web for that answer. See SPEC §F10.
   - **Done (December 2026):** Word and Excel files. Ask for "notes in a Word doc" or "put this in a spreadsheet" and the answer comes with a .docx or .xlsx; any answer downloads as Word (or Excel when it has a table), and a chat exports to Word. No new packages. See SPEC §F11.
   - **Done (December 2026):** notes follow the template Jake chose (a details table, a note on the source, the key points, sections in order, registers), with drafted flows (processes, before and after, timelines, groups, hubs) drawn in the chat and, in Word, as pictures in the template's own style (Matplotlib, as the template's figures were made), with points listed inside their boxes; every Word file takes the template's look. See SPEC §F14.
   - **Done (December 2026):** notes precision. Five real meetings were written up by Qwen4 and by Claude and compared line by line; the notes guide now puts accuracy first (who said what, kept on the right side of the call; no garbled quotes; dates as dates; totals and conflicting statements flagged; no small talk), sizes the notes and their figures to the meeting, and sends the entries of your own names-and-terms list that the transcript mentions (Settings › Meeting notes). See SPEC §F14.
   - **Done (December 2026), for any form (Jake, 7 December 2026: "fill out anything"; taxes last):** the words printed beside each field are read from the page, so a field with no tooltip, or one like "Line 1", reads as "Applicant name", a row like City, State, ZIP gives each box its own word, and a radio button or checkbox reads as its option ("Yes" for the stored "1"). The model can name an option by those words, and the review card's lists show them. See SPEC §F10.
   - **Done (December 2026), for any form:** checks on the review card that don't trust the model. A value is marked "check this" when its shape is wrong for the field (an amount that doesn't parse, an SSN, EIN or ZIP code with the wrong digits), when it has no source, or when its digits aren't in the document it cites or anywhere the model was given. The model is told which values are marked, so it names them. See SPEC §F10.
   - **Last:** a tax eval set of invented W-2s, 1099s and a 1040 page, scoring how many fields Qwen4 fills right, run before any model or prompt change; then tuning from what it finds.
   - **Done (23 December 2026):** flat forms. A scan, a printed PDF without fields or a photo of a form gets a field at every place where something is to be written, found by looking at the page, and is then filled in like any other form, on its own lines and in its own boxes. Later rounds ("add my phone number", "now for my daughter") go on from an earlier draft or start over. See SPEC §F10.
2. **The meeting pipeline.** The transcription side stays frozen; the notes are a read-only consumer. Jake approved this read-only version in December 2026 (AGENTS.md rule 3).
   - **Done (December 2026):** when a recording's transcript is ready, Aether writes detailed notes in a chat of their own, filed under Meeting notes, and notifies your phone; the notes download as Word. Turn it on in Settings › Meeting notes. See SPEC §F12.
   - **Next:** a watched folder on the Mac feeding recordings in.
3. **An inbox for approvals.** The home feed becomes the one place for everything waiting on you.
   - **Done (December 2026):** *Waiting for you* on Home: memory suggestions (Save, Don't save), form values to review (Review opens the card, Discard), and meeting notes that are ready or failed (Open, Dismiss), counted in the sidebar and on the app icon. A routine's memory suggestion asks on the phone, with Save and Don't save buttons where the device shows them (not on iPhone, where a tap opens the item); a long answer that drafted form values says it's ready for review. See SPEC §F13.
   - **Done (December 2026):** ready notes have *Save to Library* on Home.
   - **Done (22 December 2026):** what a watch told (item 5).
   - **Next:** reminders (item 6).
4. **Your own corpus.**
   - **Done (December 2026):** *Save to Library* on any answer (notes included) and any web source, unfiled or into a collection; routine results can file themselves into a collection ("Daily briefs"). See SPEC §F15.
   - **Done (December 2026):** *Add a site*: a site you choose is read into a collection (same host only, robots.txt respected, a second or more between requests, a page cap) and read again on a schedule, changed pages replacing their copies. *Feeds*: RSS or Atom; new items land in a collection, and a routine can summarise them. See SPEC §F15.
   - **Done (22 December 2026):** *Projects*, which is what folders became: chats that share instructions and files, with a page of their own. See SPEC §F22.
   - Every collection is searchable by the agent (`library_search`) and, with an OK, over MCP.

**Checkpoint D1 · the premium design pass.** Jake asked for a set point where the whole app is made to feel premium (6 December 2026). It comes here, once items 1–4 have added their screens and before more features land, so every surface gets the same pass:

- **Scope:** Home, the chat (answers, steps, figures and every card: forms, files, notes, memory), the composer and its menus, the sidebar, every Settings pane in the grouped-row design, Library, Activity, the approvals inbox, and `/design`. Phone and desktop, Midnight first, then light and dark and the other palettes.
- **What it fixes:** one type scale and spacing rhythm; one card material; consistent icons, empty states and loading skeletons (no jumps or layout shift); motion for arrival, progress and completion, with reduced motion respected; 44 px touch targets; copy read aloud for tone.
- **Done when:** screenshots of every screen at 390 and 1280 px, Midnight light and dark, are reviewed side by side against the previous build; axe, contrast and motion audits pass; and Jake signs off on his phone.

5. **Watches.** "Tell me when this page changes" or "when there's news about X": a routine that fetches a page or runs a SearXNG query, keeps a snapshot, and notifies only when something new appears.
   - **Done (22 December 2026):** pages and news, judged by Qwen4, told in the chat, on Home and on the phone. See SPEC §F21.
   - **Next:** pages behind a sign-in, and the snapshots in the Library, so a watch builds a history you can ask about.
6. **Write tools, always with approval.** Create a note or a reminder (through macOS Shortcuts), save a file into `~/Aether/Outputs`, send something to your phone. A routine can be marked trusted for its own write tools.
7. **An MCP client** with per-tool tiers, so connected servers (calendar, mail, files) become tools the agent can use under the same rules.
8. **Search you can lean on.** SearXNG health in Settings with a one-tap restart, per-engine status, a daily result cache, and sites you trust ranked first and sites you don't hidden.
9. **Proof it works.** The agent eval set grows to cover routines, watches, the corpus and forms, and runs before any model or prompt change.

## P4 · One place for everything

The theme: robustness and reach, so Aether can replace the other tabs.

1. **Filling forms on websites (first in P4).** Any site whose form is a web page, not a PDF: applications, accounts, registrations, and tax sites like TurboTax last. Jake asked for this on 6 December 2026 (Aether looks at a site's sections and fills in the fields) and on 7 December put taxes last, so it's built for anything first.
   - **Done (December 2026):** Aether's own browser on the Mac (Playwright with Chromium, a profile of its own), only on sites Jake lists in Settings › Websites. The model reads a page's fields and drafts values with their sources; the review card shows them, and only *Type into page* types the ones he keeps, after checking the page hasn't changed. The browser sheet shows the page live from anywhere: Jake taps to press or pick a field, swipes to scroll and types into the bar above it, passwords included (passed to the page and forgotten, never logged or shown to the model). Aether presses only what he taps, and asks before Submit, Pay, File, Sign, Agree or Delete. The model never drafts passwords, codes, full SSNs or bank and card numbers. See SPEC §F16 and `docs/next/website-forms/DESIGN.md`.
   - **Done (11 December 2026):** the live page feels like a browser, everywhere: one WebSocket with up to 30 pictures a second, typing straight into the page's fields (a phone opens its own keyboard), hover with the mouse. Aether's own browser stays the one browser; Aether for Mac (`desktop/`, Electron) is an optional window, with a native browser view as an opt-in. See SPEC §F16.
   - **Next:** reading pages inside frames, and a website eval set of invented forms (multi-page, sign-in redirects, radio groups, dates), run before any model or prompt change.
2. **Files inside Aether (Jake, 11 and 16 December 2026: "a working Google Docs, Word, Excel, PowerPoint, Sheets, Slides, everything inside of Aether").**
   - **Done (16 December 2026):** the file reader. Word, Excel (and CSV), PowerPoint, PDF, pictures and text open beside the chat or full screen on a phone, from attachments (originals are now kept), the Library, filled forms and answers' files. Word pages and slides edit in place, cells edit like Excel, PDFs take highlights, text, drawings and form fields (pdf.js, approved 11 December), pictures turn; saving keeps an edited copy and the original is never changed. See SPEC §F17.
   - **Done (20 December 2026):** Files in the sidebar: blank documents, spreadsheets and presentations, uploads, and copies kept from the reader, saved in place; slides added, moved and deleted. See SPEC §F17.
   - **Done (22 December 2026):** the model drafts changes to a file and Jake applies them ("do 1-6"): each on a card with what goes and what comes, marked in the file before anything happens, and undone in one tap. Rows and columns can be added and deleted with every reference moved, and Aether works out a workbook's results itself. See SPEC §F23 and §F17.
   - **Done (24 December 2026):** pages, sheets and slides look as in Word, Excel and PowerPoint, with the same controls around every file; Word's comments and tracked changes show; files in Files save themselves, with earlier versions to go back to; and Word documents have tools for styles, lists, sides, spacing, size and colour, on the phone where the keyboard was, and can be typed in beside pictures, notes' signs, fields, equations and tracked changes. Tables can be put into them, and rows and columns come and go; so can page breaks, lines, links and pictures. See SPEC §F17.
   - **Done (25 December 2026):** the same tools for the words on slides: lists and their levels, side and spacing, font, size, the theme's colours, links.
   - **Done (25 December 2026):** what stands on a slide: text boxes and pictures put there, and everything moved, sized, turned, laid over each other, copied and deleted, with the mouse, a finger or PowerPoint's keys.
   - **Done (25 December 2026):** whole slides: added with any of the deck's layouts, copied, moved and deleted at once, and undone like anything else; copying and cutting from slide to slide; pictures that fill a layout's place for them.
   - **Done (25 December 2026):** the slides in small beside the deck on a wide screen, and put in order by pulling them, on a phone too.
   - **Done (26 December 2026):** PowerPoint presentations from a chat: Qwen writes the slides, they come one by one as it does, and the file opens at the slide that's tapped. See SPEC §F11.
   - **Done (26 December 2026):** one of his own decks as the design of new presentations, also one that was drawn by hand on empty layouts, as AI assistants make them.
   - **Done (26 December 2026):** tables on slides: put in with the pad that documents have, with rows and columns that come and go and the table's own look going along.
   - **Done (26 December 2026):** shapes and lines on slides: 24 to put in beside each other, written in by typing, with a fill and an outline in the colors of the deck's design.
   - **Done (26 December 2026):** several things on a slide at once: chosen with Shift, a frame pulled around them, ⌘A or, on a phone, a tap each; moved, sized, copied, colored and lined up together.
   - **Done (31 December 2026):** things on a slide grouped and taken apart, also the groups a deck came with; turned and mirrored groups look as in PowerPoint.
   - **Done (1 January 2027):** full editors. On a computer a document, spreadsheet, presentation, PDF or photo opens in ArtCraft's WordCraft, GridCraft, DeckCraft, PdfCraft or PhotoCraft, sealed off inside Aether, and saves itself back. See SPEC §F28.
   - **Done (1 January 2027):** the same programs for Qwen4, without a window: pictures and PDFs by asking (crop, straighten, light, black out, erase, take the background away; put together, delete and turn pages, replace words, black out, number, read scans). It sees what it did and corrects it, and Jake sees the result, can leave steps out, and saves it or doesn't. Photos are kept in full size. See SPEC §F28.
   - **Done (2 January 2027):** spreadsheets by asking: charts, pivot tables, formatting, highlights, new columns, totals, sorting, duplicates. The chart is on the card before anything changes, and "make it a pie" goes on from there. A CSV becomes a workbook with all its rows. Questions about the numbers are worked out over every row, and show how. See SPEC §F23.
   - **Next:** looks, tables and pictures in documents and on slides; then video and sound (cut, captions from a transcript, export). Each shows what it did before anything is saved. After that the editors for video, drawings and sound, and Qwen4 working in the file that's open. What Aether's own editors still lacked (cropping, transitions, pivots) is left to these.
3. **Dictation and meeting recording (Jake, 16 December 2026, after trouble with his meeting recorders).**
   - **Done (16 December 2026):** the microphone beside Send (live words from the browser's speech service, or the Mac writes them), and + › Record a meeting on the phone or computer, transcribed on the Mac like any recording. The transcription engine is unchanged (rule 3); these are new ways to hand it audio. See SPEC §F18.
   - **Done (20 December 2026):** a meeting recording the page closed on is kept in the browser and offered next time.
4. **Projects.** Chats, collections, routines, memory and instructions grouped per project, each with its own defaults.
5. **Across your meetings.** People, decisions and action items pulled out of transcripts into a timeline you can ask ("what did we decide about the vendor last month?"), with links back to the moment in the recording.
6. **Deep research.** A longer mode that plans, delegates to sub-agents with their own budgets, and writes a cited report into the Library.
7. **Acting on your behalf (act tier).** Beyond forms: browser use in the same separate profile for other signed-in sites, drafts for Messages and Mail; every action asks first.
8. **Everywhere on your devices.** A share-sheet "Send to Aether" on the iPhone, a quick-ask hotkey and menu-bar item on the Mac, and Home Screen widgets for routine results.
9. **Never lose anything.** Scheduled encrypted backups to another disk, monthly restore rehearsals, and a health page (models, SearXNG, disk, queues) that notifies you when something needs attention.
10. **Voice.** Spoken answers, all local (needs an OK where it touches transcription). Speaking to Aether arrived with dictation (item 3).


Not planned: more image generation. The image tools stay as they are.

Transcription stays exactly as it is throughout; see `AGENTS.md`.
