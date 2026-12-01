# Amadeus architecture map

A one-page map of the code for anyone changing it: contributors, testers
reading logs, and AI coding agents. It says **where things are**; the code and
its comments say how they work. User-facing docs live in [`docs/`](docs/).

**Keep it current.** A change that adds, removes, renames or moves the job of a
file updates this map in the same commit.
`backend/tests/test_architecture_map.py` fails when a Python file in
`backend/`, `memory_sidecar/` or `scripts/` is not listed here.

---

## 1. The running parts

| Part | Address | Started by | Code |
|---|---|---|---|
| Page (React + TypeScript, Live2D) | `127.0.0.1:5173` | launcher (built copy via `vite preview`; Vite dev server as fallback) | `frontend/` |
| Backend (Flask) | `127.0.0.1:5050` | launcher | `backend/main.py` -> `backend/api.py` |
| Voice engine (GPT-SoVITS) | `127.0.0.1:9880` | launcher | `backend/start_gptsovits.py`; the engine is cloned into `GPT-SoVITS/` (not in git) |
| Long-term memory sidecar (CharacterMemory) | `127.0.0.1:9870` | launcher (own Python venv) | `memory_sidecar/` |
| Built-in local model (llama-server, optional) | `127.0.0.1:8091` | the backend (`builtin_server.py`) | - |
| The user's own model server or cloud provider | any | the user, outside the app | - |

The launcher (`scripts/launcher.py`) starts the parts, waits for each, writes
one log per part to `logs/`, and stops everything on exit. The sidecar is
**soft-fail**: when it is down, chat works exactly as without memory.

## 2. One message, end to end

```text
page  POST /  (frontend/src/api.ts -> backend/api.py request_message)
  pin the conversation; atomically admit one foreground reply per conversation
  a persisted request ID resolves to the saved reply without a new model call
  web access OFF (default): chat.getOutputPackedVoiceFirst()
    1. store the user turn (memory.py), including its request ID and device
    2. build the prompt (section 3) and make ONE model call -> her line in her
       voice language (AmadeusReply format, guarded and retried in chat.py)
    3. stream event "voice": speech id -> page opens GET /speech/<id>
       -> tts.streamVoiceChunks -> GPT-SoVITS :9880 -> audio streams to the page
    4. background: one short call writes the translation line in the user's
       display language (chat._backfill_english / _translate_reply_en)
       -> stream event "text"
    5. mirror both turns to the sidecar after the spoken reply is saved
       background trust check (run_trust_rescore), rolling-summary fold
  web access ON: chat.getOutputPacked() inside api._web_stream
    triage (weather / explicit search / neither) -> tool loop with web_search
    and get_weather -> pages read (webreader.py) -> one AmadeusPack answer
```

On reload, reconnect, or a cut stream, the page polls
`GET /conversations/<id>/reply-status` for its displayed conversation and
reloads that history. The worker owns the busy state through translation
or failure. The persisted user request ID and answer linkage survive a backend
restart, while the busy state is process-local. A request interrupted before
the answer was stored shows the latest unanswered user row with **Ask again**.
That action checks the conversation under the reply gate, reads the saved text
and attachments, and links the new answer to the same user row. If no user row
was saved, the page keeps a **Not sent** bubble with its text and attachments in
session storage. Resend reuses its request ID while the text is unchanged.

Other entry points in `chat.py`: `generate_greeting` (startup, tab switch, wake;
greetings READ the sidecar but never WRITE to it), `regenerateReply`,
`regenerate_greeting`, the picture reaction, and special interactions
(`chat_interactions.py`). The first-run ceremony is `ceremony.py`.

## 3. Her prompt

`chat._ordered_prompt` builds every prompt. Things that stay the same go first,
so providers can reuse (and discount) the start of the prompt:

1. **Fixed part**, merged into ONE system message
   (`chat._merge_leading_system_messages`; some local chat templates accept only
   one): personality -> voice rules (`ja_voice.py`) -> reply-format rules -> web
   rules (on/off) -> other-tabs catch-up (`cross_tab.py`) -> this tab's running
   summary.
2. **Chat history**: this tab's recent turns word for word
   (`memory.build_prompt_messages`, inside the token budget). Device metadata
   is rendered beside user text in the response prompt and on greeting events.
   Summaries, translation, recall, and the sidecar receive the original text.
3. **Changing part**: closeness (the current tier's section of the voice file in
   full, one line per lower tier, and one per higher tier she once reached -
   `stats.record_trust_peak`; never a tier she has not reached), feelings,
   concerns, character book (when asked),
   long-term memory (`cm_bridge.fetch_memory_block`), search results from old
   chats, lookup and picture index, time and situation.
   - Built-in model or any cloud provider: placed after the newest user message
     as one "RIGHT NOW" note (`chat._right_now_note`; sent as a **user** message
     to cloud providers by `llm._right_now_note_as_user`).
   - The user's own local or LAN server: inside the fixed system message.

Pictures are added after building (`attachments.with_pictures`). Stored history uses
text labels. With consent, ChatGPT attachment reactions can also use media previews.

## 4. Where settings and user data live

| What | Where | Notes |
|---|---|---|
| Model server address, model name | `backend/llm_server.txt`, `backend/data/llm_model.txt` | tracked with defaults, then personal |
| Personality | `backend/data/personality.txt` (default: `personality.default.txt`) | user-editable; `defaults_refresh.py` updates untouched old defaults |
| API keys, Vertex sign-in, chosen provider | `backend/data/api_key.txt`, `api_keys.json`, `vertex_key.json`, `llm_provider.txt` | **secret, git-ignored** |
| Built-in model choice | `backend/data/local_llm.json` | written by the installer |
| Display language, voice language | `backend/language.txt`, `backend/voice_language.txt` | read fresh each time |
| Other switches (web access, sampling, cross-tab, greeting cooldown, ...) | small files in `backend/data/` | read live by the running app; `memory.py` holds most readers |
| **Chats, tabs, attachments, voice files** | `backend/data/memory.db`, `backend/data/attachments/` | user data |
| **Trust and other stats** | `backend/data/stats.db` (`stats.py`) | user data |
| **Long-term memory** | `backend/data/character_memory/` (owned by the sidecar) | user data |
| Launcher state, page mode | `.runtime/` | internal |
| Installer paths, installed version and update state | `.runtime/` | installer records tool and Python paths, `hf_home.txt` and `version.txt`. Launcher and backend share `update_state.json` |

Personal files that git tracks with a default show as "modified" on a
user's PC: that is normal. Never commit them, and never put keys, chats or
memory data in an issue, log paste or test fixture.

## 5. Backend modules (`backend/`)

| File | Owns |
|---|---|
| `main.py` | process entry: patches, UTF-8 console, default refresh, starts the Flask app |
| `api.py` | HTTP routes, conversation-scoped chat admission, saved request replay, Ask again, and reply status |
| `reply_jobs.py` | per-conversation worker ownership and cooperative reply deadline |
| `client_context.py` | validated device metadata and response-prompt labels |
| `chat.py` | **the core**: reply and greeting pipelines, web-search loop, triage, honesty nets and retries, prompt ordering, translation line, trust re-check, summary merge |
| `memory.py` | SQLite store (`memory.db`): messages, tabs, versions, presence, attachments index; most setting readers; `build_prompt_messages`; rolling summary |
| `llm.py` | model client (`get_llm`), server address probing, local-vs-cloud rules, reasoning levels |
| `context_window.py` | provider limits and background metadata caching, prompt token accounting and history selection |
| `chatgpt_auth.py` | ChatGPT sign-in, renewal, sign-out and consent |
| `chatgpt_llm.py` | ChatGPT Responses client, reasoning levels and background usage limits |
| `origin_guard.py` | browser origin, host and route checks |
| `providers.py` | the provider list in Settings and per-provider keys |
| `vertex_auth.py` | Google Vertex AI sign-in (service-account JSON -> short-lived token) |
| `vertex_priority.py` | the Vertex "Priority" switch (request headers) |
| `cloud_retry.py` | waits and retries when a cloud provider answers busy (429/503) |
| `reply_errors.py` | plain error messages when a reply cannot be completed |
| `builtin_llm.py` | talking to the built-in model (mode, file choice, fixed alias) |
| `builtin_server.py` | starting/stopping the built-in llama-server on :8091 |
| `cm_bridge.py` | backend calls to the memory sidecar: `save_turn`, `learn_now`, `fetch_memory_block` |
| `memory_plan_bridge.py` | authenticated loopback route for consented sidecar extraction on the ChatGPT plan |
| `meaning.py` | meaning checks through the sidecar's embedder (`/embed`); returns None when it is off, callers keep their old rule |
| `cross_tab.py` | what she knows about the user's other tabs (catch-up block, search block) |
| `moment_recall.py` | scene boundaries, recall evidence, cadence and excerpt rendering |
| `transcript_vector_index.py` | disposable transcript embeddings and the background index worker |
| `cross_files.py` | finding a file the user sent in another chat |
| `attachments.py` | pictures and documents: upload, shrink, captions, her desk, `with_pictures` |
| `video.py` | videos and animated GIF/WebP: resumable upload, watch copy, frames, preparation worker |
| `gifs.py` | online GIF and sticker search through KLIPY and GIPHY, media downloads |
| `picker.py` | picker state and selected media staged as attachment cards |
| `picker_store.py` | recents, favourites and install ID in `backend/data/picker.json`, offline media copies |
| `stickers.py` | imports, searches and manages user sticker packs in `backend/data/stickers/` |
| `transcribe.py` | speech in videos -> text with times (runs `transcribe_helper.py`) |
| `transcribe_helper.py` | the faster-whisper step, run with the voice engine's Python |
| `ceremony.py` | the first-launch ceremony and its saved state |
| `greeting_cooldown.py` | no second greeting right after a reopen |
| `chat_interactions.py` | touch/pat/tap events and her recorded answers |
| `ja_voice.py` | her editable voice rules and the closeness-tier context |
| `stats.py` | key-value stats (trust and others) in `stats.db` |
| `feelings.py` | short-term feelings that fade by half-life |
| `concerns.py` | things on her mind about the user, with dates |
| `timing.py` | "[Timing]" log lines per reply stage (measure only) |
| `source_tags.py` | labels saying where each prompt item came from |
| `live_lookup.py` | her `get_weather` tool and the "nothing looked up yet" note |
| `weather.py` | live weather and air quality from Open-Meteo |
| `websearch.py` | keyless search engines and their fallback order |
| `webfetch.py` | reading a URL into clean text (bounded, private-address guard) |
| `webreader.py` | reader mode / quick mode: notes from pages for her answer |
| `webpdf.py` | bounded text extraction from PDF search results |
| `weblinks.py` | links the user pastes: find and open them |
| `webdates.py` | dates in web text relative to today |
| `tts.py` | voice client for GPT-SoVITS: streaming to the page, saved files |
| `speech_text.py` | rewriting text into speakable form (numbers, names, English words) |
| `voice_gate.py` | lets background model work wait while her voice is made |
| `voice_lang.py` | the "Voice language" setting |
| `display_lang.py` | the "Your language" setting |
| `start_gptsovits.py` | starts the voice engine with Windows audio fixes |
| `restart_control.py` | restart from Settings and the parts' live status (via the launcher) |
| `runtime_paths.py` | existing paths recorded by the installers and per-tool lookups; on Linux/Mac points a moved Python at its own certificate list (SSL_CERT_FILE, set by the launcher and main.py) |
| `update_check.py` | installed version, anonymous GitHub release check, short release intros and shared update state |
| `update_routes.py` | origin-guarded Settings update routes and launcher handoff |
| `remote_access.py` | phone access through Tailscale and ChatGPT's device-owner check (`docs/remote-access.md`) |
| `defaults_refresh.py` | updates untouched old default files after an update |
| `console_encoding.py` | forces a UTF-8 console |
| `patches.py` | small compatibility patches applied at startup |

## 6. Page (`frontend/src/`)

| File | Owns |
|---|---|
| `App.tsx` | the whole screen: chat, tabs, Settings, status (the biggest file) |
| `api.ts` | shared backend address (`API_BASE`), conversation-scoped chat and settings calls, reply stream |
| `clientContext.ts` | per-browser device preference and default detection |
| `replyRecovery.ts` | local unsent messages, retry request IDs, unanswered history, and reply-status polling |
| `audio/SpeechPlayer.ts`, `audio/voicePacing.ts` | playing her voice smoothly |
| `greetingFlow.ts` | placing greetings and the status bar text (`deriveFooter`) |
| `attachments.ts`, `useAttachments.ts` | pictures, documents, videos in the composer |
| `sources.ts`, `components/SourcesBar.tsx` | the "where this came from" chips |
| `providers.ts`, `components/ModelPicker.tsx` | Settings: model provider and model |
| `components/ChatGPTConnection.tsx`, `components/ChatGPTComposerPicker.tsx` | ChatGPT sign-in, consent, model and reasoning controls |
| `components/InfoIcon.tsx` | shared Settings info tooltips and labels |
| `components/SystemPanel.tsx`, `components/UpdatePanel.tsx`, `components/ReleaseMarkdown.tsx`, `useUpdates.ts` | Settings → System live status and version, update controls, release intro and shared update indicator |
| `picker/` | resizable emoji, GIF and sticker picker below the composer, appearance preferences and inline chat media |
| `../public/icons/amadeus-logo.png` | logo in the desktop header |
| `scripts/build_emoji_data.mjs` (under `frontend/`) | builds the picker's Unicode emoji data and localized search names |
| `i18n.ts`, `lang/*.json` | page text in every display language |
| `live2d/`, `components/Live2DCharacter.tsx` | her Live2D model |
| `components/` | the other panels (mood, system, mobile access, quit, ...) |

## 7. Memory sidecar (`memory_sidecar/`)

| File | Owns |
|---|---|
| `memory_sidecar/cm_sidecar.py` | the service on :9870: `/health`, `/save`, `/context`, `/extract` (learning via the selected provider), `/embed` (Qwen3-Embedding-0.6B), `/memories` |
| `memory_sidecar/transcript_embed_jobs.py` | the single background job slot for transcript embeddings |

`lib/` is the vendored CharacterMemory engine (GPL-3.0, kept in its own
process). `seed_index/` is her lore, seeded on first start and re-seeded when
its `lore_version.txt` changes (rebuild it whenever `assets/Amadeus/Information/`
changes, then bump that file). A durable SQLite
queue runs learning through the configured provider or through the app's
ChatGPT bridge when the user has signed in and enabled background use.

## 8. Launcher and scripts (`scripts/`)

| File | Owns |
|---|---|
| `scripts/launcher.py` | starts, watches and stops every part; builds the page; sidecar venv |
| `scripts/launcher_update.py` | startup prompt, installer download and handoff markers |
| `scripts/install_windows.ps1`, `install_linux.sh`, `install_macos.sh` | one-shot installers, checkout verification, journaled runtime migration and final startup checks |
| `scripts/installer_cleanup.py` | verified copying of the memory model, legacy component dating, and journaled cleanup outside the install |
| `scripts/installer_state.py` | durable update checkpoints, move journal, and restoration of runtime folders and checkouts |
| `scripts/runtime_repair.py` | shared prefix rebasing for installer moves and launcher startup after an install folder is moved or copied |
| `backend/runtime_paths.py` | shared runtime and memory-venv lookup, and rebasing bundled model paths after a move |
| `scripts/make_pinned_installers.py` | each release's pinned installers |
| `scripts/llm_tiers.py` | built-in model tiers by graphics memory (`local_llm_tiers.json`) |
| `scripts/lang_her.py` | collects her fixed lines and error texts into `frontend/src/lang/en.json` |
| `scripts/lang_fill.py` | translates the lines a language file is missing (`--check` lists them) |
| `scripts/measure_asks.py`, `scripts/measure_meaning.py` | measuring tools for `meaning.py` against the running sidecar (development only) |
| `scripts/bench_embed_order.py` | measures embedding latency for web search result ordering |

New page text: write the English, run `node frontend/scripts/lang_extract.mjs`,
then `scripts/lang_her.py` and `scripts/lang_fill.py`.

Root start files: `start_windows.bat`, `start_linux.sh`, `start_macos.command`
(plus "no model" variants), `Update Amadeus.bat`, `check_amadeus.bat`.

Installer builds on `main` with `.runtime/version.txt` check at launch unless
the user turns off **Check at start**. The startup reminder and Settings'
seen version are stored independently. The System panel reads cached state
with `GET /system/update`. Its POSTs check GitHub, mark the displayed version
seen, save the startup preference or leave `update.request` for the launcher.
The launcher downloads the platform installer to `<install>/downloads/updater/`,
writes `.runtime/pending_update.txt` with the release tag and exits with code
75 after stopping its services. The start script runs the installer in the
same window, cleans up the handoff files and relaunches Amadeus. Settings
keeps the current page open and waits for the relaunched app. The launcher
uses `.runtime/update_resume.txt` to skip its startup update prompt and reuse
the open page after a Settings-initiated update.

The installers checkpoint the checkout and small runtime records before an
update. They verify the fetched commit and journal each migration before
copying its source. A complete rebuild uses a sibling staging folder and swaps
it into place by rename. The old directory remains available until startup
checks pass. An ordinary update reuses its existing package directories, and
in-place package changes survive rollback. A failed update reverses migrations
and swaps, restores runtime records and returns the checkout to its original
commit. The next installer or start script can resume from the journal. The
launcher records its install root and rebases private prefixes and runtime
records before starting services when it finds the folder at a new path.
`runtime/env_links.txt` records legacy compatibility links for later cleanup.
Windows caches a standalone recovery interpreter so rollback can rename the
application's Python directories. The installer reuses a healthy cache.

Each installer maintains `install_log.txt` and saves the newest ten dated
copies under the project's `logs/install-history/`. The history index has one
entry per run. An interrupted log is archived before the next run rotates it.

After writing the runtime paths, the installers check startup with the legacy
locations excluded. `scripts/installer_cleanup.py` dates legacy candidates
against the earliest known Amadeus installation, with a six-hour allowance for
tools installed before the clone. It keeps copies with evidence that they
predate that cutoff and keeps Conda bases that contain the user's own
environments. The dated condition also protects individual environments and
tool folders during moves. Cleanup tracks unfinished removals in
`runtime/outside_cleanup.json`, uses vendor uninstallers where available and
prunes Conda registry entries after their environments are removed. Windows
groups machine-wide removals into a single elevated step.
The installers copy verified Hugging Face snapshots into the runtime as regular
files. Cleanup retires verified shared payloads only after checking the whole
hub for other links to them under the Hugging Face blob lock.
The cleanup retires old compatibility links, scoped Git LFS and Conda settings,
and legacy pip, npm and Conda package caches. The summary lists removals, kept
components and commands for deferred removals. Older Amadeus copies that used
removed links need to update.

Runtime readers look for environments, tools and the Hugging Face cache under
`<install>/runtime/`, then use valid paths recorded in the project's
`.runtime/`, then use the legacy locations. Fresh one-folder setups put the
memory venv in `runtime/envs/amadeus-cm<suffix>-venv`. The launcher also supports
a recorded `cm_venv.txt` directory and the existing `memory_sidecar/venv`.
Developer PCs can set `AMADEUS_SHARED_TOOLS=1` or create `~/.amadeus-tools/.shared` (`%USERPROFILE%\.amadeus-tools\.shared` on Windows) to copy shared tools into `<install>/runtime/tools` and keep the original tools and Miniconda.
Update tests can set `AMADEUS_UPDATE_CHECK_URL` for release JSON (including `file:///`), `AMADEUS_UPDATE_SOURCE` for a local Git project, and `AMADEUS_UPDATE_BRANCH` for the branch (default `main`).

## 9. Want to change X? Look here

| Change | Start in |
|---|---|
| what she says / reply format / a guard or retry | `chat.py` (search the section banners) |
| what goes into her prompt, and in what order | `chat._ordered_prompt`, `memory.build_prompt_messages` |
| context window, history budgets and recall | `context_window.py`, `memory.py`, `moment_recall.py`, `transcript_vector_index.py` |
| her personality or speaking rules | `backend/data/personality.default.txt`, `ja_voice.py` |
| a new setting | reader in `memory.py` (or its own module), route in `api.py`, UI in `App.tsx` + `api.ts`, text in `lang/*.json` |
| a new model provider | `providers.py`, `llm.py` |
| ChatGPT sign-in, consent or model selection | `chatgpt_auth.py`, `chatgpt_llm.py`, `origin_guard.py`, `components/ChatGPTConnection.tsx`, `components/ChatGPTComposerPicker.tsx` |
| long-term memory | `cm_bridge.py` (app side), `memory_sidecar/cm_sidecar.py` |
| greetings | `chat.generate_greeting`, `memory.compute_greeting_situation`, `frontend/src/greetingFlow.ts` |
| voice | `tts.py`, `speech_text.py`, `voice_lang.py`, `audio/SpeechPlayer.ts` |
| web search / weather | `chat.py` web sections, `websearch.py`, `webreader.py`, `weather.py` |
| reading web PDFs | `webfetch.py`, `webpdf.py`, `webreader.py` |
| attachments / videos | `attachments.py`, `video.py`, `frontend/src/attachments.ts` |
| emoji, GIF and sticker picker | `frontend/src/picker/`, `picker.py`, `gifs.py`, `picker_store.py`, `stickers.py` |
| start-up, ports, logs | `scripts/launcher.py` |

## 10. Traps that break changes

- **One system message.** The fixed part must stay one leading system message.
  New fixed text goes through `_ordered_prompt`, not as an extra message.
- **Pass the tab.** Store helpers default to the ACTIVE tab. Any background or
  greeting path must pass its `conversation_id` explicitly.
- **Greetings never write to the sidecar** (`save_turn` stays out of the greeting
  path; `tests/test_cm_bridge.py` checks it).
- **Memory is optional.** `cm_bridge` and `meaning.py` must degrade to "no memory"
  or "old rule" when the sidecar is down, slow or still loading, and never raise.
- **ChatGPT memory learning queues while paused.** With ChatGPT selected, an
  unavailable bridge, signed-out session or disabled permission keeps the batch
  queued. Choosing the built-in or custom model explicitly resumes learning via
  that provider.
- **Prompt cache.** Anything that changes every turn belongs in the changing
  part, or it makes every prompt new for the provider.
- **Label sync.** `llm.RIGHT_NOW_LABEL` must equal `chat._RIGHT_NOW_LABEL`
  (`tests/test_prompt_order.py`).
- **No per-language word lists** for new behaviour: use the model or `meaning.py`.
- **Line endings.** Committed files are LF.

## 11. Tests

- Backend (from `backend/`, with the app's Python environment):
  `python -m pytest tests -n 4 --dist worksteal -q`
  (or `python -m unittest discover -s tests -p "test_*.py"`). One file:
  `python -m pytest tests/test_x.py -q`.
- Page (from `frontend/`): `node tests/run.mjs` and
  `node node_modules/typescript/bin/tsc -b`.
