# Aether

Aether is a private AI workspace that runs on a Mac. Models run locally through Ollama; you use Aether from a browser or install it on your iPhone over Tailscale. Nothing leaves the Mac unless you turn on web search, turn on phone notifications, or have a connected app such as Claude read a transcript.

- **Chat:** pick a model, attach documents and photos, branch replies, search the web with cited sources, or answer from your own files (Library). Any answer, notes or web source can be saved into the Library, a routine can file each result there, and Settings › Library can read a whole site or follow an RSS or Atom feed into a collection.
- **Recordings:** transcribe audio locally with whisper.cpp, review timestamps, download text, SRT or JSON, or let Claude read them directly.
- **Images:** create images in chat and edit photos with a local FLUX.2 klein 4B worker; keep results in the gallery.
- **Themes:** nine palettes in light and dark, with restrained motion, including Industrial: an instrument-panel look with mono labels and one signal-orange key.

Where it's heading (watches, your own searchable corpus from sites and feeds, approvals for agent actions, and more tools) is in [the roadmap](docs/ROADMAP.md). The architecture is in [the build spec](docs/SPEC.md); transcription is covered by [its own spec](docs/TRANSCRIPTION-SPEC.md).

## Setup and development

Requires Python ≥ 3.12, [uv](https://docs.astral.sh/uv/), Node ≥ 22.12 and npm. Ollama must already be running on the Mac.

```sh
make setup
make build
make dev-server
# In a second terminal:
make dev
```

The server listens on **127.0.0.1:8787** with one worker. Vite serves the UI on 5173 and proxies `/api` to the server. Stop the installed launchd service before starting a development server. `/design` shows labelled synthetic states and is disabled in production.

```sh
make check       # lint, types, unit/integration tests, coverage, contrast, API types, privacy audit, build
make e2e-smoke   # tagged browser smoke set, Chromium + iPhone-sized WebKit, fake runtime
make e2e         # full browser suite (takes hours; GitHub runs it on every push, in ten parts)
make api-types   # regenerate the frontend API types after schema edits
make fmt
```

The browser tests run their own fake app on 127.0.0.1:18787 and a fake model runtime on 18080, so the installed app can keep running. Tests and fixtures use synthetic audio and text only. Real recordings, their names, transcripts, keys and personal glossary content never belong in Git or logs.

## Using it

- **Long chats:** Qwen4 can hold 256K tokens on a 64 GB Mac (about 400 pages), and 512K when you choose it: tap the ring in the message box, or Chat controls › Context length. It takes memory only as a chat fills it. A full 256K takes about four minutes to read the first time; after that answers start at once.
- **Models and thinking:** the pill in the message box ("Qwen4 35B High") opens your models and a slider for how hard this chat thinks, with a stop for each level the model offers. **Load** also selects a model; with more than eight, a search box and filters appear (vision, reasoning, tools, as Ollama reports them). Sampling controls left at **Default** are not sent.
- **Free web search on your Mac:** `make searxng` installs [SearXNG](https://github.com/searxng/searxng) (open-source metasearch, no key, no quota) as a background service on `127.0.0.1:8888`, asks Google, Bing, Brave, DuckDuckGo, Wikipedia and Mojeek from your Mac, and puts it first in Aether's search order. Re-run it to update; `make searxng ARGS=--remove` stops it.
- **Live weather:** with SearXNG running, a weather question goes to its weather engines instead of a web search: Apple's weather data (through DuckDuckGo) and Open-Meteo, read live with the time they were fetched. The answer names the service, and shows both when they differ.
- **Web search:** asks the first two working services in Settings → Web search (Ollama Search when its key is saved, then SearXNG, Exa, DuckDuckGo and Brave) and blends their results. When SearXNG comes first it answers on its own, so services with quotas are only asked if it fails. When a site blocks Aether, Ollama or Exa can read that page instead; that's only ever for pages from search results, never links you paste, and there's a switch for it. Each service shows why it isn't working, with the error code. Keys stay in the local database. Chats that contain a recording don't search the web unless you allow it.
- **Forms and scans:** attach a fillable PDF form and ask Aether to fill it in from your other documents and messages. It reads the words printed beside each field, drafts each value with where it came from, and marks any value worth a second look (an amount that doesn't parse, an ID with the wrong digits, a number that isn't in the document it cites). Nothing is written until you review them on the card under the answer and tap **Save filled copy**; your original isn't changed and nothing is submitted. Paper works too: attach a scan, a printed PDF without fields or a photo of a form, and Aether finds its lines, boxes and checkboxes by looking at the page and writes on them (places to sign are left to you). Ask for more afterwards ("add my phone number", "now for my daughter") and it goes on from what's there or starts over. Scanned PDFs and photos (a W-2, a receipt) are read with Apple's text recognition on the Mac, so the model gets every number as printed.
- **Forms on websites:** list the sites Aether may use in Settings › Websites, and it fills in their forms in a browser of its own on the Mac (not your everyday Chrome). Ask it to fill the page you're on: it drafts each value with its source, and types only the ones you keep when you tap **Type into page**. The page shows live, the same way in any browser, on your phone and in the optional Mac app (`make desktop`): beside the chat on a computer (a panel on the right you can widen), in a sheet on your phone. Tap it to press a button or pick a field, then type: the keys go straight into the field on the page, sign-ins included. Swipe or use the wheel to scroll. What you type goes straight to the page and is never saved or shown to the model. Qwen can look at the page and scroll through it itself (it glows while Aether works on it), but it never clicks or types: Aether presses only what you tap, and asks before Submit, Pay, File, Sign or Agree. Passwords, codes, full Social Security numbers and bank and card numbers are always yours to type; the model never drafts them.
- **Word, Excel and PowerPoint:** ask for "notes in a Word doc" or "put this in a spreadsheet" and the answer comes with a .docx or .xlsx to open or download. Ask for a presentation ("make six slides about our garden", "turn this into a deck") and its slides appear in the chat as they're written, with cards, steps, tables and speaker notes; tap one to open it there and change it, or ask for changes. Any answer can be downloaded as Word (as Excel when it has a table, as PowerPoint when it has several headings) from the ⋯ under it, and a whole chat exports to Word.
- **Open and edit files:** tap a Word, Excel, PowerPoint, PDF, picture or text file (attached, in the Library, a filled form, or an answer's file) and it opens beside the chat on a computer, full screen on a phone. Word pages and slides look as they do there and edit in place, with tools for styles, lists, tables, links, pictures, alignment, spacing, font, size and color (on slides for all of that but styles), text boxes, pictures, shapes and tables on slides are put in, moved, sized, turned, colored, lined up, grouped, copied and deleted, one or several at once, Excel cells edit like Excel with a formula bar, rows and columns that come and go, and totals worked out on saving, PDFs get highlights, text, drawings and form fields (with Mozilla's pdf.js), and pictures turn. **Save** keeps an edited copy and **Download** gives it; your original is never changed, and **Back to the original** removes the copy.
- **Have files changed:** ask in the chat ("the rent goes up to $425, and fix the typos", "add December", "one more slide with next steps") and Qwen drafts the changes to your Word document, spreadsheet, presentation or text file. A card under the answer shows each one, what goes and what comes, with the totals that follow. **See in file** marks them on the page before anything happens. Untick what you don't want, **Apply** the rest, and **Undo** if you change your mind. Point at a file by attaching it, with @, or with **Ask** when it's open.
- **Have spreadsheets worked on:** "make a chart of my spending by category", "a pivot table by month", "highlight everything over 150", "take out the duplicates and add a total", "make this look good". Qwen says what it wants done, Aether does it in the workbook itself, and the chart is on the card before anything changes. "Make it a pie" goes on from there. A CSV becomes an Excel file with all its rows. Ask about the numbers ("which month was the most expensive?") and the answer is worked out over every row, never in Qwen's head; tap the line over it to see how.
- **Have pictures and PDFs edited:** attach one and ask: "crop it to the cat and make it brighter", "black out the license plate", "take the background away", "put these together and delete page 2", "black out every phone number". Qwen sees what it did, puts right what went wrong, and shows you the result under the answer, with a line to pull between before and after. Untick a step to leave it out, then **Save**, **Save a copy**, or take it along without saving. What's blacked out in a PDF is really gone. Photos keep their full size. This needs `make craft` once, on a Mac with Apple's own chip.
- **Files:** *Files* in the sidebar is your own Google Docs, Sheets and Slides: start a blank document, spreadsheet or presentation, upload one, or keep a copy of any file you open. They save in place and download as Word, Excel and PowerPoint files. Slides are added with any of the deck's layouts, copied, deleted, and pulled into order in small beside the deck (on a phone, in the list under it: hold one), and everything can be undone. *Use its design for new ones*, in the ⋯ of any presentation, has new presentations look like that one, from a chat too.
- **Full editors:** on a computer, *WordCraft*, *GridCraft*, *DeckCraft*, *PdfCraft* or *PhotoCraft* above a file opens it in a complete editor, with ribbons, styles, charts, layers and the rest. It saves itself back, and says beforehand if there's something in the file it can't keep. `make craft` gets them once (380 MB, with the programs Qwen edits pictures and PDFs with); they run on your Mac, sealed off from everything else.
- **Dictation:** tap the microphone beside Send and talk; the words appear in the message box as you speak (with Safari's or Chrome's speech service), or, with *Live words* off in Settings › Dictation or in a browser without one, your Mac writes them when you stop. **+ › Record a meeting** records on your phone or computer with the screen kept awake, then attaches the recording for your Mac to transcribe and offers a summary, action items and decisions. If the page closes mid-meeting, the recording is kept in the browser and offered next time.
- **Meeting notes:** turn on Settings › Meeting notes and every newly transcribed recording gets notes (a short summary, how it's done if it was a training, the discussion in order, decisions, action items, open questions) in a chat of its own, written on the Mac, with a notification when they're ready, in the same layout as any notes you ask for. Notes, their chat and their Word file have one name with the day of the recording, such as `Tool_Library_Training_2_Loan_Process_Notes_2026-12-06`. Say what's wrong or missing in the chat, and just those lines are drafted for you to look at and apply.
- **Waiting for you:** memory suggestions, form values and changes to files to review, and new meeting notes are listed on Home and counted in the sidebar and on the app icon. Save, discard or open each one right there.
- **Notes and drafted flows:** ask for notes and they follow one layout: a details table, a note on the source with the names it misheard or wasn't sure of, a numbered summary, the discussion in order, and tables of actions and open questions; trainings also get a How to section with who has it at each step. Aether first reads the transcript closely (who is on which side, who took on what), which you can open from the answer, and then writes the notes, in one to three minutes on the Mac. Processes, before-and-afters, timelines and org structures are drawn as figures, in the chat and in the Word file, where they're pictures that look the same in Word, Pages, Google Docs and on a phone. Notes are sized to the meeting (a five-minute call gets a short note) and use your own list of names and terms, with the ways a transcript mishears them, from Settings › Meeting notes. On a new chat, the *Meeting notes* chip asks for them and opens the file picker for the transcript. Before you see them, notes are put back into the layout's exact shape in code.
- **Projects:** chats that belong together, with instructions and files they all share. Make one under *Projects* in the side menu, tell it how to answer ("we're nine volunteers with 24 beds, keep it short"), and drop in the files you'd otherwise attach again and again. Short ones go along with every message, long ones are looked up when a question needs them, and answers name the file they're from. Any chat can move in or out, and any answer can become one of the files.
- **Deep research:** ask a bigger question and Aether plans it, shows you the plan to change, reads dozens of pages and writes a report with a source behind every statement, then checks each one against its source. Two to eight minutes on a Mac mini with Qwen4. Ask for the report as a table, a summary or a Word file and its sources come along.
- **Watches:** "tell me when the Larch 250 is back in stock", with the page's address, or without one for news on something. Aether looks every hour (or as often as you say), says nothing until it happens, then tells you in the chat, on Home and on your phone. Qwen4 decides on your Mac whether it's really what you meant.
- **Meetings:** every recording day by day, with what its notes say was decided and is still to do. Ask across all of them ("What did we decide about the backup copies, and who does what?") or find where something came up; the answer shows the minute each thing was said, and a tap opens the transcript there. Add one to a message with *Ask* or by typing @ and its name. Only models on this Mac read them.
- **When a model is stuck:** if another model hangs in Ollama and keeps yours waiting, Aether says which one within seconds, and *Free it and try again* ends it, from your phone too.
- **Listen:** tap the loudspeaker under an answer, on the daily brief or on a meeting's notes, and your Mac reads it to you with the sentence lit. It goes on with the phone locked, at the speed you like. Settings › Voice has 35 quick voices, a 113 MB download through Ollama (0.40.9 or later) that Aether offers the first time, and ten more that sound best: `make voice` gets those (10 GB, an Apple chip, private use only). Tap one to hear it, or make one of your own with *Make a voice*: describe it, hear it, try another take, keep it. Nothing that's read leaves your Mac.
- **Talk:** the Send button of an empty message box starts a conversation. Talk, and the answer is said aloud while it's written; talk over it and it listens. On a phone it has the whole screen, on a computer it's a bar over the message box, and all of it is in the chat afterwards. It needs https (or the Mac itself) for the microphone, a voice (see *Listen*), and something that listens: the Mac's transcription, or much quicker, the ears that `make voice` gets. No sound leaves the Mac or is kept.
- **@ for tools and files:** type @ in the message box to use a tool by name for that message (deep research, search, watch, your Library, your recordings, an image, a Word file, a spreadsheet, a schedule) or to add one of your files.
- **Daily brief:** the weather and the news on up to six topics you follow, written on your Mac before you're up. Home shows it in full until you've read it, then as one line; every story opens in place with its sources, and *Tell me more* asks about it. It gathers with your own SearXNG, and your phone gets the first sentence.
- **Scheduled tasks:** *Scheduled* in the side menu lists everything Aether does on its own: each task under the day it runs next, how its last runs went, a switch, Run now and Edit, and what else runs by itself (sites, feeds, backup, meeting notes). Make one there, from a chat's menu (*Repeat on a schedule…*), or by typing "every weekday at 7, tell me…" or "remind me tomorrow at 9 to…" in a chat. Each run adds a turn to its chat, and your phone gets the start of the answer.
- **Memory:** say "remember that…" in a chat and tap **Save** on the suggestion under the answer, or add facts in Settings → Memory; every chat and scheduled task can then use them. Nothing is kept until you save it, each fact shows where it came from, and you can edit or remove it. By default only models on your Mac see your memory, and it's never put in web searches.
- **Share from the iPhone:** add two Shortcuts once in Settings › iPhone, and Aether is in the share sheet of every app: share a photo, a PDF, a page or some text, say what you'd like to know, and the answer comes as a notification. Your Mac makes and signs them; what you share goes to it and nowhere else.
- **Notifications:** Settings → Notifications pings your phone when a long answer is ready (not while Aether is on its screen). On iPhone, add Aether to the Home Screen first and turn it on from there. Notifications are encrypted for the device; Apple's or Google's push service delivers them but can't read them.
- **Shortcuts:** ⌘/Ctrl+K opens chat search and actions; ⌘/Ctrl+/ lists every shortcut.
- **Images:** use **Create image** or **Edit photo** from the **+** in the message box. **Settings → Data → Pictures** lists them all, with PNG export and storage controls.
- **Chat controls:** the sliders button at the top (in the ⋯ on a phone). The same thinking slider, temperature, answer length, and instructions for this chat alone. Changes save themselves; **Undo** steps back.

## Recordings and storage

Use **+ → Add files** (or drop a file on the chat) for WAV and other supported audio. Upload progress is shown; transcription jobs run one at a time and keep going if the browser closes. Review the text or timestamps, download text/SRT/JSON, or ask a local model about the transcript.

Audio is temporary by default: Aether deletes its uploaded copy after the transcript is saved. Settings → Transcription offers **Keep original audio after transcription** and **Clear stored audio**. Failed or cancelled audio stays available for Retry; unsent attachments expire after seven days. Original files on your phone or computer are never touched.

The engine lives in `transcribe/` and runs as a subprocess. Its weights, `config.json`, `glossary.txt` and `.python` are ignored by Git. It needs ffmpeg, ffprobe and whisper-cli:

```sh
WORKBENCH_TRANSCRIBE_HOME="$PWD/transcribe" make dev-server
```

## Full editors

```sh
make craft             # after make deploy; ARGS=--remove takes them away
```

The editors are [ArtCraft's Craft apps](https://getartcraft.com/apps) by Learning Machines LLC and their contributors, under the MIT or the Apache license, at the versions in `server/app/craft/apps.json`. `make craft` downloads them from their makers' releases on GitHub and checks that each file is the one Aether was tried with. Two of them, PhotoCraft and PdfCraft, also come as programs without a window, for what a model does to pictures and PDFs: those have to carry their makers' signature too, and run without a network. The fonts that come along, Carlito, Caladea and Liberation, are under the SIL Open Font License. None of it is part of this repository.

## Your transcripts in Claude

Claude's desktop app on the Mac can list, search and read your transcripts, so there's nothing to download first:

```sh
make connect-claude    # after make deploy; ARGS=--remove disconnects
```

Quit Claude (⌘Q) and open it again, then ask something like “Make detailed notes from my last Aether recording.” Claude Code, VS Code and Codex can use the same MCP server over HTTP at `http://127.0.0.1:8787/mcp`, or at your Tailscale address plus `/mcp` from your other devices. It's read-only. Settings → Connected apps turns reads off, and Settings → Activity lists every read. A transcript leaves the Mac only when you ask an app to read it.

## Deployment and Tailscale

```sh
./scripts/deploy.sh    # print and verify the deployment plan
make deploy            # build, back up, install and restart
```

Deployment reuses the existing launchd label (`dev.agenticrag.workbench`), its allowed hosts, the Tailscale route, the bind and the port. It installs code in `~/.local/share/workbench/app`, data in `~/.local/share/workbench/data` and logs in `~/.local/share/workbench/logs`. It makes a consistent SQLite backup first (the latest ten are kept) and restores the previous plist if the health check fails.

Keep Tailscale Serve as it is: HTTPS on the tailnet forwards to 127.0.0.1:8787. Put the MagicDNS hostname in `WORKBENCH_ALLOWED_HOSTS`. Only your Tailscale login may use the app: deployment takes `WORKBENCH_TAILSCALE_OWNER` from the environment, then from the installed service, then from the login this Mac is signed in to Tailscale with, and prints which one it used. It refuses to run without an owner unless you pass `--allow-no-owner`.

```sh
launchctl kickstart -k "gui/$(id -u)/dev.agenticrag.workbench"
```

### iPhone

Open the Tailscale HTTPS address in Safari, choose **Share → Add to Home Screen**, then open Aether from the icon. The service worker caches the app shell only, never `/api` responses, audio, transcripts or messages. Without a connection to the Mac the app shows a connection error. After an update, an open page switches to the new version by itself once you're not using it and nothing in it is unfinished; until then it offers **Reload**.

## Backups

Aether backs up its SQLite database at startup if the last automatic copy is older than 24 hours, then daily at 03:30. Settings → Data shows the last copy and offers **Back up now**. Copies are private (`0600`) in `~/.local/share/workbench/data/backups/`; the newest seven are kept. These are database-only: attachment, document and Library files on disk are not included.

To restore: stop the job (`launchctl bootout gui/$(id -u)/dev.agenticrag.workbench`), keep a dated copy of the whole data folder, put the chosen backup in a clean data folder as `workbench.db` (without the old `-wal`/`-shm` files), deploy the source version that matches the backup if a migration is involved, then bootstrap the job again and check `/api/health`.

## Security

See [SECURITY.md](SECURITY.md) to report a vulnerability privately.
