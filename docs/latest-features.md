# Latest features (v3.4)

Everything Amadeus can do today.


The current version (v3.4) includes:

- **App auto updater** (v3.4): the launcher window and Settings > System tell you when a
  new version is out and update her with one key or one click
- **Touch interactions** (v3.4): tap or hold her head, cheeks, shoulders, arms, hands, waist
  and more; she reacts by trust tier and chat history, with voice lines in each voice language
- **Action tags** (v3.4): send a roleplaying action on its own line as `*your action*`
- **Reply status, cancel and retry** (v3.4), and device tags on each message
- **Everything in one folder** (v3.4): all her tools live inside the Amadeus folder; updates
  clear old caches and junk

- **Sign in with ChatGPT** (v3.3): use your ChatGPT Plus or Pro plan for her replies,
  from Settings or the installer (option C)
- **Emoji, GIF and sticker picker** (v3.3): next to Send; she sees what you send
- **Better recall in long chats** (v3.3): her history is sized to the model's real
  context, and she can look back at earlier messages of the current chat

- **Your language** (v3.2): the page, Settings and her translation line in one of 17
  languages (English, Chinese, Japanese, Korean, Spanish, French, German, Brazilian
  Portuguese, European Portuguese, Russian, Arabic, Hindi, Tamil, Malay, Indonesian, Thai,
  Vietnamese; both Portuguese since v3.2.1)
- **Voice language** (v3.2): her voice in Japanese, English, Mandarin, Cantonese or Korean
- **Live weather lookups and honest sources** (v3.2): she checks the weather herself
  when it fits, and the sources chip only shows what she really looked up
- **Smarter recall** (v3.2): memories and files from other chats are matched by meaning,
  in any language
- **Greeting cooldown** (v3.2): reopening or refreshing the app right after her greeting
  keeps that greeting instead of a new one (Settings -> Preferences)
- **Rides out busy cloud services** (v3.2): on a "busy" (429) answer she waits and tries
  again; Google Vertex AI users can also turn on the paid "Priority" switch
  (Settings -> Custom Model)

- **Provider list + Test button** (v3.1): OpenRouter, Google Gemini, Google Vertex AI,
  OpenAI, DeepSeek, Groq and more, or a local server - each with its own key; Test sends
  one real message and says plainly whether it works
- **Memory across chat tabs** (v3.1): she keeps up with your other tabs and searches your
  old chats for what you just said, in any language (Settings -> Preferences)
- **Cheaper cloud replies** (v3.1): her fixed instructions are reused between replies

- **Her own built-in local model** (v3.0): Gemma 4 through llama.cpp, set up by
  the installer to fit your graphics card (Windows) or your Mac's memory (Apple
  chip, 16 GB or more) - no account or API key needed
- **Pictures, documents and videos** (v3.0): she looks at pictures, reads PDF /
  Word / text documents (long ones with reading notes) and watches videos
  (still frames + what is said)
- **Closeness levels and feelings** (v3.0): finer levels, short-term feelings
  that fade, things on her mind about you; Settings -> Personality & mood
- **Poke, Restart and Quit** from the app (v3.0)
- **Phone layouts and remote access** (v3.0): open her on your own phone through
  Tailscale - see [Remote access](remote-access.md)
- **Reasoning levels** in Settings (v3.0), replacing the Deep thinking switch

- React + TypeScript browser interface
- Python / Flask backend
- Configurable LLM access: her built-in model, any local OpenAI-compatible server,
  **or** OpenRouter
- **Long-term memory** (CharacterMemory sidecar: facts, episodes, summaries)
- **Voice-first dialogue**: she writes natural spoken Japanese natively; the
  on-screen text is its translation
- **A Japanese voice for everything** (v2.1): numbers, your name and English
  words are read the Japanese way; a personal pronunciation list for fixes
- **About you** (v2.1): optional pronouns and "What she calls you" (fixed, or
  "Let her decide" by trust)
- **First-meeting ceremony**: she wakes up on her own line and is honest
  about what she can't do yet; the model is configured in Settings
- **One-shot installers**: Windows (v4.13) and macOS (v1.6) — both
  cross-platform launcher support included
- Persistent SQLite conversation history
- Runtime LLM model switching
- GPT-SoVITS character voice synthesis (Japanese by default, streamed, lip-synced)
- Live2D Cubism rendering directly in the WebUI
- Natural looping idle and talking-body motions
- Touch interactions with one-shot character reactions
- Browser-side streamed speech playback
- Audio-amplitude-driven Live2D lip synchronization
- Paired text + prerecorded audio variants for special interactions
- Optional web search (Firecrawl keyless search with a DuckDuckGo-style
  backup, no API key; dated results; also reads the top result's page for
  real content), reads the links you send, plus
  live weather and air quality; the pages she used are listed under her reply
- Live connection status with the server's model list and a "Test
  connection" button
- Trust-based relationship stats and trust-aware voice lines
- Multiple named chat sessions (create, rename, delete, switch)
- Reply regeneration with saved versions, plus edit / delete / undo
- Per-message voice replay and on-demand re-voice
- Voice retention cap (keep the last N recordings)
- Backend connection/status display
- Conversation memory reset controls

The Live2D character system handles idle, talking, touch reactions, motion
priority, and audio-driven mouth movement in the browser. Generated
GPT-SoVITS speech is streamed through Flask to the WebUI, where the same
audio signal sent to the speakers is analyzed to drive `ParamMouthOpenY`.

Next major work includes:

- More expression and motion control from model responses
