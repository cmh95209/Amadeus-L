# Latest features (v3.7.1)

Everything Amadeus-L can do today. Full version history is in [changelog.md](changelog.md).

## v3.7.1 (Merry Kurisu-masu Update)

- **Outfit System & Holly in Merlot (Christmas outfit):** Four switchable Kurisu 08 outfits: Holly in Merlot (default for the holidays, with an interactive pom-pom tap on her hat), buttoned lab coat, open lab coat, and brown jacket. Change her outfit in **Settings > Preferences > Outfit** and click Save/Close/X, and she notices and reacts naturally to what she is wearing.
- **Voice-synced reactions & livelier gestures:** Kurisu 08 and Kurisu 04 keep gesturing while speaking and react again during longer replies.
- **Built-in model Context size setting:** Choose Automatic or a custom context size from 16,384 tokens up to the model's maximum in **Settings > Connection > Built-in** (automatically falls back to Automatic if your PC cannot fit it).
- **Hidden-context local server support:** Local servers that hide their model context size (including multi-model `llama.cpp` routers) now work cleanly.
- **Resilient in-app updates:** Updates continue smoothly even if you edited or deleted files locally; your edited files are safely backed up into `my-edits/` inside the Amadeus folder.

## v3.7.0

- **Redrawn Kurisu 08 Live2D:** New default Live2D avatar with two lighting styles (`Reserved` and `Original`), blush tuning (`Auto`, `Clear`, `Soft`, `Warm`), optional 8K textures, and over 34 animations. Kurisu 04 and Classic Live2D stay selectable anytime in **Settings > Preferences > Character view**.
- **Livelier reactions:** Her face reacts to the feeling of her own replies, she listens while you type, looks at your pictures, and notices when you interrupt her or come back.
- **Her passing thoughts:** After each reply, a short private thought crosses her mind. She chooses whether you can read it or whether she keeps it locked (you can ask to see a locked thought, and she may still say no). Toggle in **Settings > Connection**.
- **Visible model reasoning:** Optional expandable summary of the AI model's technical reasoning (off by default), plus Reasoning levels on ChatGPT Plus/Pro sign-in.
- **Optional local File recall check (`d1-2B`):** A small optional local decision model (1.9 GB download, LiquidAI `d1-2B`) verifies which past photo, PDF, or file you meant before it enters her prompt. Configure in **Settings > Preferences > File recall check**.
- **Per-connection model settings & session service controls:** Each provider/server keeps its own main model, helper model, and prompt cap. **Settings > System** lets you load/unload her voice, memory, built-in model, and decision model per session to free RAM/VRAM.
- **Basalt & Strata local server support** plus sources panel showing why she searched the web.

## v3.6.0 & v3.5.0

- **YouTube watching with Watch Memory:** Paste a YouTube link and she watches it (using bundled `yt-dlp`) and keeps Watch Memory notes for the rest of the chat without re-watching.
- **Self-awareness layer:** Tracks her version, service changes, and shared milestones with you.
- **Monthly Gallery:** Browse all shared photos, videos, PDFs, Word docs, and stickers grouped by month with Desk indicators and jump-to-chat links.
- **Cross-chat search & Chat Groups:** Organize chats into groups and archives, and search across all conversations by exact keyword or by meaning in any language.
- **Quick/Hold Touch Menu:** Touch her avatar directly or open the Quick/Hold Touch Menu beside her avatar to interact across trust tiers.

## Core capabilities (v3.4 and earlier)

- **Custom 12-layer local memory & embedder engine:** Local SQLite conversation storage plus our custom local embedding pipeline (Qwen3-Embedding-0.6B sidecar) powering cross-tab hybrid recall, cross-language search, file lookup, reply-feeling cues, rolling summaries, decaying mood/feelings, and open concerns.
- **Voice-first bilingual dialogue:** She writes her spoken line in natural Japanese natively, then translates it into your UI language in the same turn. GPT-SoVITS voices her locally in 5 languages (Japanese default, English, Mandarin, Cantonese, Korean) alongside 17 display languages.
- **Built-in offline AI or any cloud/local server:** One-click offline Gemma 4 via `llama.cpp` (6 GB+ GPU on Windows/Linux or Apple Silicon 16 GB+ on macOS), or connect Ollama, LM Studio, Basalt, Strata, vLLM, Google Gemini, Vertex AI, OpenRouter, OpenAI, DeepSeek, Groq, or ChatGPT Plus/Pro sign-in.
- **Multimodal Desk:** Share photos, PDFs, Word documents, text files, videos, emojis, GIFs, and stickers onto her desk.
- **Keyless live web search & real-time weather:** Checks real web pages, news, and local weather with air quality when needed, citing every source.
- **Private phone access:** Reach her securely from your phone over Tailscale ([remote-access.md](remote-access.md)).
- **One-shot installers & built-in updater:** Self-contained folder on Windows, macOS, and Linux with one-click updates from the launcher or **Settings > System**.
