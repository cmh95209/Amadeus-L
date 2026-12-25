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
| Decision model (llama-server with d1-2B, optional: File recall check) | `127.0.0.1:8092`+ (first free port) | the backend (`decision_server.py`) | files in `decision_model/` (not in git) |
| The user's own model server or cloud provider | any | the user, outside the app | - |

The launcher (`scripts/launcher.py`) starts the parts, waits for each, writes
one log per part to `logs/`, and stops everything on exit. The sidecar is
**soft-fail**: when it is down, chat can continue with local history and summaries.

## 2. One message, end to end

```text
page  POST /  (frontend/src/api.ts -> backend/api.py request_message)
  pin the conversation; atomically admit one foreground reply per conversation
  a persisted request ID resolves to the saved reply without a new model call
  the page opts into live progress and cancellation with live_reply
  web ON -> chat.getOutputPacked(): triage, tools and page reading as needed
  web OFF -> choose the reply path in api._request_turn:
    cloud + no early voice + non-Japanese display -> chat.getOutputPacked()
      request Japanese and display text together, without web tools
    otherwise -> chat.getOutputPackedVoiceFirst()
      save Japanese first (plain text locally, AmadeusReply on cloud)
      "voice" event -> GET /speech/<id> when speech is requested
      background display text -> "text" event (reuse Japanese for Japanese display)
  packed replies deliver both lines in the "reply" event
  live requests use api._live_reply_stream; older web clients use api._web_stream
```

On reload, reconnect, or a cut stream, the page polls
`GET /conversations/<id>/reply-status` for its displayed conversation and
reloads that history. A failed pre-send status check leaves admission to the
send route. The worker owns the busy state through translation
or failure. The persisted user request ID and answer linkage survive a backend
restart, while the busy state is process-local. A request interrupted before
the answer was stored shows the latest unanswered user row with **Ask again**.
That action checks the conversation under the reply gate, reads the saved text
and attachments, and links the new answer to the same user row. If no user row
was saved, the page keeps a **Not sent** bubble with its text and attachments in
session storage. Resend reuses its request ID while the text is unchanged.

Live typed and Natural touch streams report the current stage and warn after
the slow-reply threshold in `reply_jobs.py`. The page cancels by conversation
and job ID. A job lock serializes cancellation with the assistant save: a
committed reply stands (including voice-first replies still translating), or
cancellation persists the outcome and prevents late results from saving or
starting speech. Foreground work checks cancellation at the same checkpoints
as the deadline. Cancelled and failed typed replies keep a `reply_outcome`
field on the sent user row. The page can edit that row and retry it through
Ask again, including when a newer message has been sent. Deleting the
recovery bubble dismisses it and keeps the sent message. The UI history
response alone exposes recovery metadata. Prompt, summary, transcript, lookup
and CharacterMemory inputs use their normal dialogue projections.

Editing an assistant message uses one `edit_rewrite` call at the replies tier.
Identical in-flight requests share the original edit's result. The newest
distinct edit for a row owns the text and voice update. The page stores a
pending draft in session storage and checks the saved row after a dropped
response or a reload.
Picture captions awaited by a typed reply use `caption_now` at the replies
tier and can finish in the shared caption job after that reply stops waiting.

Other entry points in `chat.py`: `generate_greeting` (startup, tab switch, wake;
greetings READ the sidecar but never WRITE to it), `regenerateReply`,
`regenerate_greeting`, the picture reaction, and `generate_touch_pack`.
The first-run ceremony is `ceremony.py`.

Natural Live2D taps and holds share a 1.5-second window across spots in `touchBursts.ts` and
go to the conversation-scoped touch route. `touch_reactions.py` chooses a
recording or treats the facts as a pending user turn in the normal chat prompt.
Natural uses chat history planning, sidecar and cross-tab recall, reasoning,
and provider limits. Additional bursts join until dispatch and queue behind
the running call after dispatch. The page opts into a Natural touch stream.
Each validated request emits an `accepted` event at queue entry with its
resolved spots, counts, hold durations, and whether it joined a reaction.
Natural touches interrupt active speech immediately. If a group cuts off
speech, its request marks the interruption for the current reaction prompt.
A touch during a typed reply opens a generic pending bubble. After the typed
user row is ready, the touch can queue on the server and be cancelled while
waiting for the typed reply to settle. Its reaction voice waits for the
typed reply's voice. If speech is already playing when the group sends, the
touch interrupts it. The accepted detail fills the italic bubble, and the
typing dots show the group's status and Cancel control. Joined requests share
one job. Pending touches leave the composer available.
Each reaction saves the event and reply together, and deleting either removes
the pair. The `reply` event replaces the pending bubble with the saved rows,
deduplicated by ID. Cancelled or failed Natural touches store their retry
payload and display details in the UI-only `touch_outcomes` table. Retry
reuses the gesture in the current chat with the saved touch mode and clears its
marker in the same transaction as saving the new reaction. Menu gestures
require Natural mode. Touch attempt numbers correlate
queue, model, save, failure and disconnect lines in the backend log.
Local Natural touches share the typed-reply prompt start and deadline. The
Japanese line and display translation are produced within the same job,
with the translation skipped for Japanese display. Cancellation closes the
local HTTP request before the queue advances. If translation fails, the
Japanese line is saved and spoken, and the bubble offers **Translate again**.
Cloud Natural touches use
`touch_reactions.TOUCH_TIMEOUT_S`. Each outcome keeps `anchor_id` (the newest
row when the touch happened), so the page places it there.
`GET /conversations/<id>/touch-jobs` lists touches still running. A
reloaded page shows them again and polls until they finish. A running retry
shows "Retrying…" inside its bubble, and deleting the bubble cancels the
retry first.
Natural clients without stream opt-in and Pre-recorded requests use JSON.
The backend uses trust to resolve intimate Natural touches before building
the confirmation, prompt and saved event. The page sends combined chest timing so
chest and breast touches can share one burst when resolved to chest. The
latest real user message anchors consecutive reactions.
Neither touch row is exported to summaries, sidecar learning or transcript
embeddings. Only the current reaction prompt receives the full touch timing.
The legacy `/doSpecialInteraction` route always uses recordings.
Pre-recorded taps and holds use the same clips. Breast spots use chest clips,
and spots without recordings play only their motion. Playback uses the current
voice language, falling back to the original Japanese WAV when a localized
file is missing. Saved reaction rows keep the original line's path so they
can follow later language changes.
Japanese WAVs keep their original names. The other recordings add the voice
code before `.wav` in `backend/assets/reaction_audio/`.

The stage touch menu sends existing screen spots and namespaced Natural gestures
through the same burst and recovery paths. `/stats` supplies the menu's trust
floors and the current trust value. The backend checks menu access again when
receiving a gesture or retry.

## 3. Her prompt

`chat._ordered_prompt` orders conversation prompts. Things that stay the same go first,
so providers can reuse (and discount) the start of the prompt:

1. **Fixed part**, merged into ONE system message
   (`chat._merge_leading_system_messages`; some local chat templates accept only
   one): personality -> voice rules (`ja_voice.py`) -> static self-card -> reply-format rules -> web
   rules (on/off) -> other-tabs catch-up (`cross_tab.py`) -> this tab's running
   summary.
2. **Chat history**: this tab's recent turns inside the token budget
   (`memory.build_prompt_messages`). Device metadata is rendered beside user
   text in the response prompt and on greeting events. A whole single-asterisk
   line in a new user message becomes a neutral action note. Inline emphasis
   keeps its words. A migration cutoff preserves the prior reading of old
   messages. Touch history supplies compact facts. Italics in the page are
   display formatting. Summaries and sidecar mirrors use the typed dialogue,
   with attachment labels retained in sidecar mirrors.
3. **Changing part**: closeness (the current tier's section of the voice file in
   full, one line per lower tier, and one per higher tier she once reached -
   `stats.record_trust_peak`; never a tier she has not reached), feelings,
   concerns, character book (when asked),
   long-term memory (`cm_bridge.fetch_memory_block`), search results from old
   chats, lookup and picture index, then time and situation.
   - Built-in model or any cloud provider: placed after the newest user message
     as one "RIGHT NOW" note (`chat._right_now_note`; sent as a **user** message
     to cloud providers by `llm._right_now_note_as_user`).
   - Custom local and LAN servers, including NInfer, normally keep changing
     context in the leading system message. The optional NInfer append-only
     path is disabled (`prompt_reuse.ENABLED`).
4. **Self-awareness notes and cards** (when there is something to report or the
   user asks) always come LAST, after the newest user message, and never change
   the fixed part: inside the RIGHT NOW note before the language reminder (order
   B), as their own RIGHT NOW note after a greeting's arrival line, or appended
   to the newest user message on order A servers (`chat._place_awareness`). Their
   room is kept free while planning (`chat._plan_with_awareness`,
   `context_window.plan_history(extra=...)`). The note pass reuses the actual
   memory and search costs from the first pass. It trims only whole exchanges
   needed for the note without repeating the cache step. Selection uses the plain token
   estimate and the effective input ceiling. Ordinary notes get 1% and up to
   six whole items. An explicit self card gets 3% with the version first and
   no count cap. One item may exceed its share if the final plan fits. On a
   tight fit, try fewer items before withholding news. Only the selected
   pending IDs are leased, including highlights on cards. Greetings without
   a history plan use the legacy token budget.

Pictures are added after building (`attachments.with_pictures`). Stored history uses
text labels. With consent, ChatGPT attachment reactions can also use media previews.

### Running summary

The history planner sizes summary storage from the connection's input capacity
and accounts for fixed instructions, closeness, tools and the recall reserve.
Verbatim history starts after the saved summary's coverage. The planner counts the
always-sent parts first, then chat lines lazily from the newest, so a long chat's old
lines are never counted and each reply's tokenizer budget goes to what is sent. A
summary squeezed below its cap is cut in `SUMMARY_RENDER_STEP` steps so small changes
in room keep the same leading message. A full window drops old exchanges
`HISTORY_START_STEP` at a time, so the oldest kept line stays put for several replies.
Connections without a token counter scale the
character guess by a ratio learned from earlier replies (`token_calibration.py`).
The ratio accounts for prose, dense ASCII and non-ASCII shares. It backs off
when that mix changes. Dense ASCII keeps at least the original estimate.
A larger budget gives
new exchanges more room and preserves the same summary. Unpinned pictures and
incoming text above `STEADY_USER_TEXT_TOKENS` (512) can displace extra exchanges
from the current prompt. Those exchanges can return verbatim on a later turn.
One-turn web results, recalled files and video material have the same protection.
Optional desk material yields to the latest complete exchange. The worker checks
each piece against the summary model's window, including the previous summary.
The latest complete exchange takes priority over optional memory and summary
text when it fits. Chat search uses the final visible IDs. The `fold_pacing`
table tracks attempted merges per conversation across timer wakes and restarts.
The next real user turn renews the allowance. Progress stays in `summary_progress`.
Pinned pictures stay in the steady accounting because they can recur. Cross-tab
catch-up reads the same summary.

The worker folds exchanges from oldest to newest. It captures the source and its
fingerprint with the prompt snapshot, then checkpoints each completed piece in
SQLite's `summary_progress` table. A large exchange carries a character offset
until the whole exchange is covered. Each piece gets a fresh tokenizer budget.
Startup resumes checkpointed work. A new plan cancels obsolete folds and removes
their checkpoints when the exchanges can stay verbatim.
Rebuilds publish usable partials at complete exchange boundaries, and publication
keeps coverage moving forward. Chat edits, deletes and undo cancel jobs from an
older revision and retain checkpoints whose source ends before the changed row.
Touch rows stay outside the summary source. A policy migration flags legacy
summaries for one idle cleaning pass and keeps the existing story available.

The local worker waits for foreground replies, speech and explicit memory-helper
learning requests to settle. After its initial burst it processes one piece per
quiet interval. Foreground admission cancels the summary task on its owning event
loop. Closing the SDK's streaming HTTP connection releases the local model request,
and the next quiet interval resumes from the last checkpoint. Local folding,
shrinking and cleaning use a short neutral prompt and the normal reply timeout. The
client strips inline model thoughts before summary text is processed. Cloud
summaries retain their batch and consent behavior. Vertex reserves output room
for the summary client's low reasoning level.

#### Summary policy tunables

| Tunable | Default | Effect |
|---|---:|---|
| `CHUNK_BUDGET_SHARE` | `0.5` | Bounds dialogue in a live fold so the seed and instructions fit beside it |
| `MIN_CHUNK_TOKENS` | `64` | Minimum live piece limit on small connections |
| `MIN_SUMMARY_TEXT_TOKENS` | `64` | Minimum stored text allowance when the current prompt has little display room |
| `CAP_CHANGE_TOLERANCE_TOKENS` | `32` | Tolerates small cap changes while a job already covers that boundary |
| `PUBLISH_EVERY_PIECES` | `3` | Publishes a rebuild after this many pieces, at the next complete exchange |
| `IDLE_POLL_S` | `0.25` | Checks foreground and voice activity while local work waits |

## 4. Where settings and user data live

| What | Where | Notes |
|---|---|---|
| Model server address, model name | `backend/llm_server.txt`, `backend/data/llm_model.txt` | tracked with defaults, then personal |
| Personality | `backend/data/personality.txt` (default: `personality.default.txt`) | user-editable; `defaults_refresh.py` updates untouched old defaults |
| API keys, Vertex sign-in, chosen provider | `backend/data/api_key.txt`, `api_keys.json`, `vertex_key.json`, `llm_provider.txt` | **secret, git-ignored** |
| Built-in model choice | `backend/data/local_llm.json` | written by the installer |
| Built-in context size choice | `backend/data/builtin_context.txt` | `"auto"` or chosen token size (`builtin_llm.py`) |
| File recall check (decision model device) | `backend/data/decision_device.txt` | `auto` / `card` / `processor` / `off` (`decision_server.py`) |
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
| `api.py` | HTTP routes, conversation-scoped chat admission, saved request replay, Ask again, typed/touch progress streams and recovery routes |
| `reply_jobs.py` | worker ownership, cooperative deadlines, context-scoped status, reply-save cancellation, HTTP interruption for local touches, and foreground preemption of local summaries |
| `client_context.py` | validated device metadata and response-prompt labels |
| `chat.py` | **the core**: reply and greeting pipelines, web-search loop, triage, honesty nets and retries, prompt ordering, translation line, trust re-check, summary merge |
| `memory.py` | SQLite storage for messages, tabs, chat groups and archive status, versions, presence, attachment indexes, reply outcomes and summary checkpoints. Also owns settings readers, prompt history and rolling summaries |
| `action_lines.py` | action rule tunables, neutral prompt notes, dialogue projections and speech-only markup handling |
| `dot_lines.py` | her old lines' runs of dots collapsed to one "…" in the prompt and summary text (stored lines unchanged), and the "has real words" check that keeps a dots-only reply from being saved |
| `local_server_caps.py` | local engine identification, model catalogue, launcher capabilities and Muse output framing (stdlib only: the memory sidecar loads it too) |
| `local_reasoning.py` | per-request reasoning controls for local engines, preserving built-in llama.cpp tuning (stdlib only: the memory sidecar loads it too) |
| `llm.py` | model client (`get_llm`), server address probing, local-vs-cloud rules, reasoning levels and single-request transport for local touches and cloud triage |
| `context_window.py` | provider limits (each model of a llama.cpp router on its own; a local server without a size follows the prompt cap, and decides itself when only a guessed count says a request is too large) and background metadata caching, prompt token accounting and history selection |
| `token_calibration.py` | learned token-per-character ratio per cloud model (from the prompt tokens each reply reports), saved in `token_ratios.json` beside the active memory database (normally `data/`) |
| `chatgpt_auth.py` | ChatGPT sign-in, renewal, sign-out, consent and cached authentication for bounded triage |
| `chatgpt_llm.py` | ChatGPT Responses client, reasoning levels (with OpenAI's reasoning summary for Show model reasoning; her forced reply forms are asked as structured output so she can think, turned back into the same form call), background usage limits and bounded cloud triage. Sign-in reserves reply space locally because the provider excludes output limits |
| `origin_guard.py` | browser origin, host and route checks |
| `prompt_reuse.py` | optional NInfer reuse of earlier requests by preserving prior notes (disabled) |
| `providers.py` | the provider list in Settings, per-provider keys and connection tests using each provider's reply format |
| `vertex_auth.py` | Google Vertex AI sign-in (service-account JSON -> short-lived token) |
| `vertex_priority.py` | the legacy Vertex "Priority" switch (request headers, kept synced with `google_tier.py`) |
| `google_tier.py` | per-job Google Vertex AI & Gemini API service tiers (`standard` / `flex` / `priority` for replies and background tasks, Flex-safe timeouts & 400 fallback) |
| `connection_memory.py` | remembers the main model and prompt cap per connection (and the last custom address), so switching back to a provider restores its setup |
| `helper_budget.py` | resolves input room on the receiving model and fits helper requests, including tool and reply costs |
| `helper_llm.py` | optional Helper Model routing for background & routine jobs (`same` / `provider_model` / `builtin` / `custom_server`), chosen per connection; the main model stands in for a provider helper its server does not have |
| `prompt_cache.py` | what other clouds need before they reuse her prompt: cache marks for Claude and some Qwen models on OpenRouter, a session key for OpenRouter, OpenAI and Mistral (her messages and thoughts only) |
| `gemini_cache.py` | explicit context caching and native `:generateContent` video/Flex transport for Google Vertex AI and Gemini API (`cachedContents`, `fileData`/`inlineData`, TTL refresh, fallback); also her reply, greeting, hold-on line and touch / attachment reactions over native `:generateContent` by default, with Google's thought summary whenever the call thinks and a fallback to the OpenAI-style route (`try_generate_native_reply`) |
| `cloud_retry.py` | waits and retries when a cloud provider answers busy (429/503) |
| `thoughts.py` | "Model reasoning": the per-message collector of the model's reasoning text / thinking tokens for every message she writes (reply, greeting, touch and attachment reactions, hold-on line) and, kept apart, for its translation (rolled back for thrown-away attempts); saved whenever the model thought (Reasoning setting) with the row (`messages.thoughts`, `messages.translation_thoughts`) with one privacy-safe log line; which calls are her messages (`reply_call`, routes her Google reply and greeting natively); the "Show model reasoning" switch (`show_thoughts.json`, off by default) only shows or hides - never sent back to a model |
| `inner_thoughts.py` | "Show her thoughts" (`inner_thoughts.json`, on by default): after a reply, greeting, natural touch or attachment line is final, one extra call writes what goes through her mind as she says it (`messages.inner_thought`), then SHARE or PRIVATE, then one line why; the reply call never sees it and never waits for it (`inner_thought_pending`, `GET /messages/<id>/inner_thought`). After cloud trouble it is tried again quietly for up to an hour (`RETRY_AFTER_S`; the page side is `innerThought.ts` `pollInnerThought`). On Vertex / Gemini it goes through Google's own API (`thoughts.NATIVE_QUIET_JOBS`). A private one never leaves the backend (`for_ui`) until she says YES to "Ask to see it" (`POST /messages/<id>/ask_thought`). Tunables, prompts, answer reading and time limits |
| `reply_errors.py` | plain error messages when a reply cannot be completed |
| `builtin_llm.py` | talking to the built-in model (mode, file choice, context size choice in `data/builtin_context.txt`, fixed alias) |
| `builtin_server.py` | starting/stopping the built-in llama-server on :8091; a context size that cannot start goes back to the tier's |
| `gguf_info.py` | a GGUF file's largest context size, read from its header (stdlib only) |
| `decision_server.py` | the decision model's llama-server (d1-2B) on :8092+: graphics card or processor (auto rule, card room check, fallback to the processor), one crash restart, pauses on the card while her model is unloaded; the File recall check choice (`data/decision_device.txt`) |
| `backend/tests/test_decision_install.py` | runtime reuse, download verification, local route and retry tests |
| `decision_install.py` | Settings download and verification of pinned Liquid weights, shared installer runtime lookup, standalone fallback for cloud users |
| `frontend/src/DecisionDownload.tsx` | local optional model download, license, progress and retry in Preferences |
| `decision_engine.py` | the decision model's client (`/v1/systemone`): `ask` / `choose` / `yes_no` / `available`; never raises (None = use the old path), device-based timeout, small answer cache, log lines without message text |
| `recall_judge.py` | File recall checks the latest message first and adds a bounded contextual search for short or uncertain matches. Both share a preparation deadline that reserves time for the decision model. `meaning.py` logs query lengths and cache hits. The sidecar logs queue and processing times by turn. One judgement per turn picks a file or "none", verifies word-rule matches, hints and follow-ups. One or two file descriptions still missing are prepared after the searches when enough time is left. With more missing, a match among the ready files counts but "none" does not (log reason `descriptions not ready`). `attachments._by_meaning` / `_follow_up` and `cross_files.pick` use the previous path when no judgement is available. |
| `cm_bridge.py` | backend calls to the memory sidecar: `save_turn`, `learn_now`, `fetch_memory_block` |
| `recall_diag.py` | privacy-safe per-reply recall diagnostics line (sidecar + chat-search IDs, scores, outcomes) |
| `memory_plan_bridge.py` | authenticated loopback route for consented sidecar extraction on the ChatGPT plan |
| `meaning.py` | meaning checks through the sidecar's embedder (`/embed`); returns None when it is off, callers keep their old rule; the self-awareness examples warm first and are kept on disk beside the memory folder (`meaning_self_vectors.json`, keyed by the embedder fingerprint); the mention judge's pairwise scores need no examples and cache note lines; file descriptions for the recall check are prepared in the background (every file of the last 30 days at start-up, newest first; a new caption at once) |
| `reply_feeling.py` | which feeling a few sentences of hers show, for `POST /avatar/feeling` (animation only): the decision model on the graphics card, example lines through `meaning.py` when it is unsure or cannot answer; None = no reaction |
| `file_vectors.py` | the prepared file descriptions on disk beside the memory folder (`file_vectors.sqlite3`): hash, embedder fingerprint, vector, never the text. A disposable cache, pruned at start-up and after a file is deleted |
| `backend/tests/test_file_vectors.py` | saved vectors, background preparation and recall checks with descriptions still missing |
| `dev_highlights.py` | Validates the ignored install file `.runtime/dev_highlights.json` only on a verified `fresh/` branch, including linked worktrees. A valid record replaces public update news. Optional `based_on` overrides the installer version for awareness. Each note has an ID and text, optionally a sender and message that stay together in the prompt. |
| `self_awareness.py` | cached self-card (it also tells her that the app adds the RIGHT NOW note), curated release notes (none when the running version is unknown), local system and shared-life signals, and delivery tracking for generated replies and greetings (a busy mention judge defers instead of re-offering) |
| `self_judge.py` | Judges self-awareness questions, capabilities, sensitivity and mentions. One registry lets the planned decision engine use local embeddings as a fallback. Mentions use the whole reply (single language, pair mean or Japanese alone) and a capped set of sentences from both languages scored against each note line. |
| `cross_tab.py` | what she knows about the user's other tabs (catch-up block, search block) |
| `recall_policy.py` | tunables for single-rare-term direct recall, follow-up subject carry-over, and multi-scene transcript search |
| `moment_recall.py` | scene boundaries, recall evidence, cadence and excerpt rendering |
| `transcript_vector_index.py` | disposable transcript embeddings and the background index worker |
| `cross_files.py` | finding a file the user sent in another chat |
| `attachments.py` | pictures and documents: upload, shrink, captions, her desk, `with_pictures` |
| `gallery.py` | chat media & attachments gallery listing, category counts, Amadeus labels, and detached-file deletion |
| `chat_search.py` | conversation search across active messages (Unicode keyword + optional meaning mode via `transcript_vector_index`) |
| `video.py` | videos and animated GIF/WebP: resumable upload, downloaded YouTube imports, watch copy, frames, Companion Watch Memory, desk swap, closer looks, preparation worker |
| `gifs.py` | online GIF and sticker search through KLIPY and GIPHY, media downloads |
| `picker.py` | picker state and selected media staged as attachment cards |
| `picker_store.py` | recents, favourites and install ID in `backend/data/picker.json`, offline media copies |
| `stickers.py` | imports, searches and manages user sticker packs in `backend/data/stickers/` |
| `transcribe.py` | speech in videos -> text with times (runs `transcribe_helper.py`) |
| `transcribe_helper.py` | the faster-whisper step, run with the voice engine's Python |
| `ceremony.py` | the first-launch ceremony and its saved state |
| `greeting_cooldown.py` | no second greeting right after a reopen |
| `chat_interactions.py` | touch/pat/tap events, display keys and spoken scripts for the recordings |
| `touch_reactions.py` | touch mode preference, recorded and generated reactions, burst validation, trust rules, queueing, recovery and numbered touch logs |
| `touch_menu.py` | Natural-only menu gesture IDs, trust floors and prompt actions |
| `outfit_reaction.py` | Live2D outfit descriptions and prompt-only arrival line for spontaneous outfit-change reactions (`POST /conversations/<id>/outfit-reaction`) |
| `ja_voice.py` | her editable voice rules and the closeness-tier context |
| `stats.py` | key-value stats (trust and others) in `stats.db` |
| `feelings.py` | short-term feelings that fade by half-life |
| `concerns.py` | things on her mind about the user, with dates |
| `timing.py` | "[Timing]" log lines per reply stage (measure only) |
| `call_log.py` | privacy-safe one-line per-model-call telemetry (job, provider, tokens, thinking, duration, re-sent) |
| `resend_policy.py` | cloud stalled-request resend policy (interactive jobs only, adaptive patience, rolling budget) |
| `summary_policy.py` | rolling-summary pacing, token-based chunking, provider identification and error pauses |
| `source_tags.py` | labels saying where each prompt item came from |
| `live_lookup.py` | her `get_weather` tool and the "nothing looked up yet" note |
| `weather.py` | live weather and air quality from Open-Meteo |
| `websearch.py` | keyless search engines and their fallback order |
| `webfetch.py` | reading a URL into clean text (bounded, private-address guard) |
| `webreader.py` | reader mode / quick mode: notes from pages for her answer, with synchronous HTTP-bounded model calls on local servers |
| `webpdf.py` | bounded text extraction from PDF search results |
| `weblinks.py` | links the user pastes: find and open them (ordinary pages, X posts, YouTube videos) |
| `youtube.py` | YouTube watching & Companion Watch Memory: URL/timestamp parsing, metadata/chapters/transcript/storyboard extraction, embedder chunk selection, native/lightweight payloads, optional `yt-dlp` download mode |
| `webdates.py` | dates in web text relative to today |
| `tts.py` | voice client for GPT-SoVITS: streaming to the page, saved files |
| `speech_text.py` | rewriting text into speakable form (numbers, names, English words) |
| `voice_diag.py` | browser "[Voice]" playback diagnostics: whitelist, clamping, rate-limiting and log formatting |
| `voice_gate.py` | lets background model work wait while her voice is made |
| `voice_lang.py` | the "Voice language" setting, dialogue cleanup for live voice and replay, and selection of saved clips |
| `voice_engine.py` | the "Voice engine" on/off preference (`backend/data/voice_engine_enabled.txt`) and live start/stop requests to the launcher |
| `display_lang.py` | the "Your language" setting |
| `reply_lang.py` | cloud reply form + one end-of-prompt reminder in the reader's language, so the first call writes the translation line right (English/Japanese readers unchanged) |
| `start_gptsovits.py` | starts the voice engine with Windows audio fixes |
| `service_control.py` | /system/service and /system/status service details. Session-only load/unload for voice, memory, decision and configured built-in model. Only the launcher controls its own voice and memory children. |
| `recall_activity.py` | bounded per-session decision checks, fallback IDs and timings. No prompt or file contents. |
| `backend/tests/test_service_control.py` | offline lifecycle, input limits, diagnostics and launcher tests |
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
| `components/ChatOrganization.tsx` | collapsible chat groups, tab organization actions, group editor and read-only archive viewer |
| `api.ts` | shared backend address (`API_BASE`), conversation-scoped chat and settings calls, typed-message reply stream and Natural touch stream |
| `clientContext.ts` | per-browser device preference and default detection |
| `replyRecovery.ts` | local unsent messages, retry request IDs, unanswered history, and reply-status polling |
| `replyProgress.ts` | live reply status labels and the edit-and-retry save flow |
| `components/ReplyRecoveryActions.tsx` | Retry, Edit before retrying and Delete on recovery bubbles, with Retry and Delete for touches |
| `audio/SpeechPlayer.ts`, `audio/voicePacing.ts`, `audio/voiceDiagnostics.ts`, `audio/replayVoice.ts` | playing her voice smoothly, waking Web Audio, Tap-to-hear fallback, Replay handling and playback diagnostics |
| `greetingFlow.ts` | placing greetings and the status bar text (`deriveFooter`) |
| `attachments.ts`, `useAttachments.ts` | pictures, documents, videos in the composer |
| `gallery.ts`, `components/GalleryModal.tsx`, `components/ViewerActions.tsx`, `modalFocus.ts` | main-toolbar Gallery modal: category tabs, chat filter, Amadeus labels, pagination, detached cleanup, viewer navigation, and modal focus trapping |
| `chatSearch.ts`, `searchHighlight.ts`, `searchCaseFold.ts`, `components/ChatSearchBar.tsx` | Telegram/WhatsApp-style chat search bar, Unicode case-folding highlight matcher, and cross-chat / meaning results |
| `components/DeleteMessageDialog.tsx` | in-app confirmation dialog when deleting a message that has attachments (keep-in-Gallery choice) |
| `sources.ts`, `components/SourcesBar.tsx` | the "where this came from" chips, with her own reason beside a search she decided on herself (`chat._add_search_why`: written in the tool call, translated in the background when it is in another language) |
| `thoughts.ts`, `components/ThoughtsBar.tsx` | "Model reasoning" (full thinking) or "Reasoning summary" (a provider's summary), and "Translation reasoning", folded under her message, or "She thought it over · N s", while Show model reasoning is on |
| `innerThought.ts`, `components/InnerThoughtNote.tsx` | What went through her mind: a shared thought folded behind "Her thought" (with why she let you read it), a private one as a locked chip with "Ask to see it" and her answer |
| `providers.ts`, `components/ModelPicker.tsx`, `components/HelperModelSettings.tsx` | Settings: model provider, main model, and optional background helper model |
| `components/ChatGPTConnection.tsx`, `components/ChatGPTComposerPicker.tsx` | ChatGPT sign-in, consent, model and reasoning controls |
| `components/InfoIcon.tsx` | shared Settings info tooltips and labels |
| `components/SystemPanel.tsx`, `components/UpdatePanel.tsx`, `components/ReleaseMarkdown.tsx`, `useUpdates.ts` | Settings → System service controls, backend status, main and helper model roles, basic decision status, live status and version, update controls, release intro and shared update indicator |
| `interactions.ts`, `touchBursts.ts`, `touchMessages.ts` | Live2D hit areas, motions, hold cancellation, Natural tap bursts, pending and saved localized touch bubbles |
| `touchAim.ts`, `components/TouchViewport.tsx` | always-on nearest-spot aiming in viewport pixels for finger and pen, pointer routing, visual feedback and its browser-local switch |
| `touchMenu.ts`, `components/TouchMenu.tsx` | stage touch menu rows, visibility, gesture choice and browser-local preferences |
| `touchDelivery.ts` | Natural touch dispatch during typed replies and speech interruption |
| `linkText.ts`, `components/LinkedText.tsx` | clickable links and single-asterisk italics in chat bubbles |
| `picker/` | resizable emoji, GIF and sticker picker below the composer, appearance preferences and inline chat media |
| `../public/icons/amadeus-logo.png` | logo in the desktop header |
| `scripts/build_emoji_data.mjs` (under `frontend/`) | builds the picker's Unicode emoji data and localized search names |
| `i18n.ts`, `lang/*.json` | page text in every display language |
| `live2d/`, `components/Live2DCharacter.tsx` | her Live2D model: loading, drawing, motions; falls back from Kurisu 08 to 04 to Classic when a model cannot be shown |
| `live2d/PerformancePose.ts`, `live2d/KurisuMesh.ts` | Classic model: head, brow and body movement added while drawing |
| `kurisu04/AvatarSwitch.ts`, `kurisu04/Kurisu04Backend.ts` | Kurisu 08 (default), Kurisu 04 or Classic behind the avatar director; motions, gaze, speech of the first two |
| `kurisu04/clips.ts` | which motion clips each cue plays, per model |
| `kurisu04/talkGestures.ts` | Kurisu 04 and 08: gestures for as long as she speaks |
| `kurisu04/view.ts`, `kurisu04/appearance.ts` | camera and hit areas of Kurisu 04 and 08, saved view, model, outfit, lighting, blush and texture choices, temporary stand-in |
| `kurisu04/KurisuSettings.tsx`, `kurisu04/undertone.ts` | their settings and the previews of the new Kurisu 08 animations |
| `kurisu04/faces.ts`, `kurisu04/TouchResponse.ts` | Kurisu 04 and 08 faces per emotion and activity, touch reactions per zone |
| `kurisu04/Wardrobe.ts`, `kurisu04/coatArt.ts`, `kurisu04/RestPose.ts`, `kurisu04/coatOrder.ts` | Kurisu 04 lab coat; colours and resting arms of both (normalized for Holly's taller canvas); sleeve order of the Kurisu 08 coats and Holly |
| `../public/live2d/Kurisu04/` | Kurisu 04 model files, the artist's terms (`LICENSE.md`) and our changes (`CHANGES.md`) |
| `../public/live2d/Kurisu08/` | Kurisu 08 model files, one rig per outfit, the artist's terms (`SHARING-08.md`) and our changes (`README.md`). Shares motions and faces with `Kurisu04/` |
| `avatar/contract.ts`, `avatar/ratings.ts`, `avatar/fallbacks.ts`, `avatar/emotionDims.ts` | versioned cue vocabulary, content ratings and fallbacks |
| `avatar/director.ts`, `avatar/backend.ts`, `avatar/microLife.ts` | scoped cue ownership, backend interface, and procedural eyes and breathing |
| `avatar/preferences.ts`, `components/AdultContentDialog.tsx` | browser-local liveliness and the adult content switch with age confirmation |
| `avatar/touchCues.ts`, `avatar/moodSource.ts` | existing touch gesture mapping and numeric mood updates |
| `avatar/lineParts.ts` | cuts a line into parts of a few sentences, in any language, for `liveCues.ts` |
| `avatar/liveCues.ts` | what makes her move by herself: the feeling of a new line (held until its voice starts, then again every few sentences as she says them; a line without a clear feeling gets a plain movement), typing, pictures, interruptions, your return, long quiet stretches |
| `live2d/Live2DBackend.ts` | Live2D parameter capabilities and post-motion pose overlays |
| `components/` | the other panels (mood, system, mobile access, quit, ...) |

## 7. Memory sidecar (`memory_sidecar/`)

| File | Owns |
|---|---|
| `memory_sidecar/cm_sidecar.py` | the service on :9870 with launcher-requested graceful unloading: `/health`, `/save`, `/context`, `/extract` (learning via the selected provider), `/embed` (Qwen3-Embedding-0.6B), `/memories` |
| `memory_sidecar/transcript_embed_jobs.py` | the single background job slot for transcript embeddings, and embedder admission (replies first; a tiny background request may wait for the gap between transcript batches) |

`lib/` is the vendored CharacterMemory engine (GPL-3.0, kept in its own
process). `seed_index/` is her lore, seeded on first start and re-seeded when
its `lore_version.txt` changes (rebuild it whenever `assets/Amadeus/Information/`
changes, then bump that file). A durable SQLite
queue runs learning through the configured provider or through the app's
ChatGPT bridge when the user has signed in and enabled background use.

## 8. Launcher and scripts (`scripts/`)

| File | Owns |
|---|---|
| `scripts/launcher.py` | starts, watches and stops every part, reports decision self-test and fallback, requests graceful memory unload; builds the page; sidecar venv |
| `scripts/launcher_update.py` | startup prompt, installer download and handoff markers |
| `scripts/install_windows.ps1`, `install_linux.sh`, `install_macos.sh` | one-shot installers, checkout verification, journaled runtime migration and final startup checks |
| `scripts/installer_cleanup.py` | verified copying of the memory model, legacy component dating, and journaled cleanup outside the install |
| `scripts/installer_state.py` | durable update checkpoints, move journal, and restoration of runtime folders and checkouts. Before an update it puts missing program files back and saves edited ones in `my-edits/<date>/` in the install folder |
| `scripts/runtime_repair.py` | shared prefix rebasing for installer moves and launcher startup after an install folder is moved or copied |
| `backend/runtime_paths.py` | shared runtime and memory-venv lookup, and rebasing bundled model paths after a move |
| `scripts/make_pinned_installers.py` | each release's pinned installers |
| `scripts/llm_tiers.py` | built-in model tiers by graphics memory (`local_llm_tiers.json`) |
| `scripts/lang_her.py` | collects her fixed lines and error texts into `frontend/src/lang/en.json` |
| `scripts/lang_fill.py` | translates the lines a language file is missing (`--check` lists them) |
| `scripts/record_touch_lines.py` | records localized touch WAVs with the app's TTS settings against a running GPT-SoVITS engine |
| `scripts/measure_asks.py`, `scripts/measure_meaning.py` | measuring tools for `meaning.py` against the running sidecar (development only) |
| `scripts/bench_embed_order.py` | measures embedding latency for web search result ordering |

New page text: write the English, run `node frontend/scripts/lang_extract.mjs`,
then `scripts/lang_her.py` and `scripts/lang_fill.py`.

Run `python scripts/record_touch_lines.py --dry-run` to list missing localized
WAVs. Drop `--dry-run` to generate them with a running GPT-SoVITS engine at
`http://127.0.0.1:9882`, or pass its base URL with `--engine`. Use `--force`
to replace existing localized WAVs.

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
| context window, history budgets and recall | `context_window.py`, `token_calibration.py`, `memory.py`, `moment_recall.py`, `transcript_vector_index.py` |
| her personality or speaking rules | `backend/data/personality.default.txt`, `ja_voice.py` |
| a new setting | reader in `memory.py` (or its own module), route in `api.py`, UI in `App.tsx` + `api.ts`, text in `lang/*.json` |
| a new model provider | `providers.py`, `llm.py` |
| ChatGPT sign-in, consent or model selection | `chatgpt_auth.py`, `chatgpt_llm.py`, `origin_guard.py`, `components/ChatGPTConnection.tsx`, `components/ChatGPTComposerPicker.tsx` |
| long-term memory | `cm_bridge.py` (app side), `memory_sidecar/cm_sidecar.py` |
| greetings | `chat.generate_greeting`, `memory.compute_greeting_situation`, `frontend/src/greetingFlow.ts` |
| voice | `tts.py`, `speech_text.py`, `voice_lang.py`, `voice_engine.py`, `audio/SpeechPlayer.ts`, `audio/voiceVolume.ts` |
| web search / weather | `chat.py` web sections, `websearch.py`, `webreader.py`, `weather.py` |
| reading web PDFs | `webfetch.py`, `webpdf.py`, `webreader.py` |
| attachments / videos / YouTube | `attachments.py`, `video.py`, `youtube.py`, `frontend/src/attachments.ts` |
| file recall check (decision model) | `recall_judge.py`, `decision_engine.py`, `decision_server.py`, routes `/decisionModel` in `api.py`, row in `App.tsx` + `frontend/src/decisionStatus.ts` (shown option, recommended = auto, status lines) |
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
- **Self-awareness delivery.** Fit the note immediately before timing in the
  existing greeting or reply layout. Keep all recall when holding a note for
  a later turn. A direct self-awareness answer can replace transcript search
  while keeping long-term memory. Only generated greetings and typed or
  voice-first replies carry the note. Record offers after the answer is saved.
  An embedder check in the background marks ordinary announcements as told
  when the reply mentions them. Use the curated JSON for release highlights
  on public installs. Fresh keeps a separate pending list and durable ID
  outcomes in `self_awareness.json`. Developer messages stay in the private
  record and never appear on the read-only, PC-only status route
  (`backend/tests/test_self_awareness.py`).
- **Label sync.** `llm.RIGHT_NOW_LABEL` must equal `chat._RIGHT_NOW_LABEL`
  (`tests/test_prompt_order.py`).
- **No per-language word lists** for new behaviour: use the model or `meaning.py`.
- **Line endings.** Committed files are LF.

## 11. Tests

- Backend (from `backend/`, with the app's Python environment): run
  `python -m pytest tests -q` or add `-n 2 --dist worksteal` for parallel
  workers. Use pytest in both modes so standalone tests and shared setup
  in `tests/conftest.py` run too. For one file use `python -m pytest tests/test_x.py -q`.
- `backend/tests/test_local_inference.py` covers local routing, model capabilities, reasoning and output isolation.
- `backend/tests/fake_models.py` supplies offline greeting and search
  responses. `backend/tests/installer_modes.py` shares saved-mode checks across the three
  installers. `backend/tests/installer_powershell.py` caches extracted definitions per worker,
  keeping the folder and shell private to each test.
- Page (from `frontend/`): `node tests/run.mjs` and
  `node node_modules/typescript/bin/tsc -b`. Register each new `*.test.ts`
  file once in `tests/run.mjs`. The list sets the execution order.
