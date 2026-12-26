<p align="center">
  <img src="docs/images/amadeus-l-banner.png" alt="Amadeus-L v3.7.1: Open-source desktop AI companion and assistant with modular Live2D and Outfit System" width="100%" />
</p>

<p align="center">
  <strong>English</strong> &middot;
  <a href="docs/i18n/README.ja.md">日本語</a> &middot;
  <a href="docs/i18n/README.zh-CN.md">简体中文</a> &middot;
  <a href="docs/i18n/README.ko.md">한국어</a> &middot;
  <a href="docs/i18n/README.ms.md">Bahasa Melayu</a> &middot;
  <a href="docs/i18n/README.es.md">Español</a> &middot;
  <a href="docs/i18n/README.pt-BR.md">Português (BR)</a> &middot;
  <a href="docs/i18n/README.ru.md">Русский</a>
</p>

<p align="center">
  <a href="https://cmh95209.github.io/Amadeus-L/"><img src="https://img.shields.io/badge/Website-Amadeus--L-e89624?style=flat-square" alt="Website" /></a>
  <a href="https://github.com/cmh95209/Amadeus-L/releases/latest"><img src="https://img.shields.io/badge/Release-v3.7.1-2ea043?style=flat-square" alt="Latest Release v3.7.1" /></a>
  <a href="https://discord.gg/qSYmSYkpuA"><img src="https://img.shields.io/badge/Discord-Join%20Server-5865F2?style=flat-square&logo=discord&logoColor=white" alt="Discord" /></a>
  <a href="https://www.reddit.com/r/AmadeusProject/"><img src="https://img.shields.io/badge/Reddit-r%2FAmadeusProject-FF4500?style=flat-square&logo=reddit&logoColor=white" alt="Reddit" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-AGPL--3.0-blue?style=flat-square" alt="License AGPL-3.0" /></a>
</p>

# Amadeus-L: Open-Source AI Companion & Desktop Assistant (Steins;Gate 0)

> **Free, open-source AI companion and desktop assistant for Windows, macOS, and Linux.** Talk, bounce ideas, read PDFs, search the web, watch YouTube videos together, or just unwind with an expressive Live2D AI who actually remembers you.

Most AI companion apps are shallow roleplay wrappers with a static picture, weak memory, and a monthly subscription. **Amadeus-L** is engineered to surpass established companion and chat apps in real day-to-day capability and depth, while staying free, private, and completely under your control.

Her personality and speech patterns are faithfully reconstructed from *Steins;Gate 0* (distinct from Makise Kurisu), bringing a sharp, witty, genuinely thoughtful AI presence to your desktop whether you know the anime or not. I build and use it every single day.

<p align="center">
  <img src="docs/images/live2d-outfits-showcase.png" alt="Amadeus-L Modular Live2D Outfit System: Holly in Merlot Christmas outfit, Buttoned Lab Coat, Open Lab Coat, and Brown Jacket" width="100%" />
</p>

<table>
  <tr>
    <td align="center" width="33%">
      <img src="docs/images/screenshot-holly-outfit.png" alt="Amadeus-L in the v3.7.1 Holly in Merlot Christmas outfit with bilingual dialogue, Her passing thoughts, and Reasoning summary" /><br />
      <sub><strong>Live2D &amp; Her Passing Thoughts</strong></sub>
    </td>
    <td align="center" width="33%">
      <img src="docs/images/screenshot-touch-menu.png" alt="Open lab coat with Quick and Hold Touch Menu and natural bilingual reaction" /><br />
      <sub><strong>Quick/Hold Touch Menu &amp; Reactions</strong></sub>
    </td>
    <td align="center" width="33%">
      <img src="docs/images/screenshot-youtube-docs.png" alt="Brown jacket with YouTube Watch Memory, PDF document reading, and cited sources" /><br />
      <sub><strong>YouTube Watch Memory &amp; PDF Desk</strong></sub>
    </td>
  </tr>
</table>

<details>
<summary><h2>Quick Install (Windows &middot; macOS &middot; Linux)</h2></summary>

One installer sets up her Live2D interface, GPT-SoVITS voice, custom local memory engine, `yt-dlp` for YouTube watching, and optional offline local AI (`llama.cpp`) inside a single self-contained folder.

### Windows (10 / 11)

Download and double-click [**Install Amadeus.bat**](https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/Install%20Amadeus.bat), or paste this into PowerShell:

```powershell
Set-ExecutionPolicy -Scope Process Bypass; irm "https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/scripts/install_windows.ps1" -OutFile "$HOME\Downloads\install_windows.ps1"; & "$HOME\Downloads\install_windows.ps1"
```

### macOS (Apple Silicon & Intel, no `sudo`)

```bash
curl -fsSL https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/scripts/install_macos.sh -o install_macos.sh && bash install_macos.sh
```

### Linux (Ubuntu 22.04 / 24.04 & Debian 12, no `sudo`)

```bash
wget -O install_linux.sh https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/scripts/install_linux.sh && bash install_linux.sh
```

**Setup tips:**
- **Windows SmartScreen / Antivirus:** Click **More info → Run anyway** on `Install Amadeus.bat`, or run the PowerShell line above.
- **Custom folder:** Add `-InstallDir "D:\Amadeus"` to the PowerShell command.
- **Start / Update:** Launch `start_windows.bat` (`start_macos.command` on macOS, `start_linux.sh` on Linux). Update later from **Settings → System** or `Update Amadeus.bat` (edited files are safely preserved in `my-edits`).
- **Cloud / Custom server:** Open **Settings → Connection**, pick your provider or local server, press **Test**, and save.
- **Pinned versions & manual setup:** Exact-version installers live on every [GitHub Release](https://github.com/cmh95209/Amadeus-L/releases); step-by-step setup is in [docs/manual-installation.md](docs/manual-installation.md).

</details>

## Amadeus-L at a glance

| Area | Details |
|---|---|
| **Category** | Open-source desktop AI companion & assistant (*Steins;Gate 0* Amadeus, welcoming to newcomers) |
| **Platforms** | Windows 10/11, macOS (Apple Silicon & Intel), Linux (Ubuntu 22.04/24.04, Debian 12) |
| **Offline Local AI** | Built-in Gemma 4 via `llama.cpp` (6 GB+ GPU or 16 GB+ Apple Silicon RAM), plus Ollama, LM Studio, vLLM, Basalt, Strata |
| **Cloud & Sign-In** | Google Gemini & Vertex AI (native API), OpenRouter, OpenAI, ChatGPT Plus/Pro sign-in, DeepSeek, Groq |
| **Memory Engine** | Custom 12-layer local memory + bespoke hybrid semantic recall + optional local file-recall verifier ([how it works](https://cmh95209.github.io/Amadeus-L/memory/)) |
| **Avatar & Voice** | Modular Live2D avatar (4 outfits, 34+ voice-synced animations) + local GPT-SoVITS neural voice in 5 languages, UI in 17 |
| **Everyday Tools** | YouTube Watch Memory, PDF/Word/photo/video desk, monthly Gallery, semantic chat search, cited live web & weather |
| **Privacy & License** | 100% local SQLite & memory storage (optional private Tailscale phone access); free under GNU AGPL-3.0 |

## Why Amadeus-L goes further than typical companion & chat apps

- **Custom 12-layer memory & embedder engine:** Built specifically for long-running daily conversations, not a stock RAG wrapper. Our custom local embedder pipeline powers hybrid word + semantic recall across all chat tabs, cross-language search, file lookup, and reply-feeling cues. Background rolling summaries, decaying short-term mood and feelings, open concerns she tracks about you, and an optional local decision model that verifies which old photo or PDF you meant all run inside a cache-aware prompt layout.
- **Modular Live2D Avatar & Outfit System:** Swappable Live2D models and four switchable outfits, including the v3.7.1 **Holly in Merlot** Christmas coat (tap her hat's pom-pom for a playful bounce!), open lab coat, buttoned lab coat, and brown jacket. When you change her outfit in Settings, she notices and comments naturally on what she is wearing. Paired with two lighting styles, blush tuning, optional 8K textures, over 34 voice-synced animations, direct touch, and the Quick/Hold Touch Menu. Alternate and classic Live2D models stay selectable in Settings.
- **Full chat-app capability on her desk:** Paste a YouTube link and she watches it, keeping Watch Memory notes for the rest of the chat. Drop photos, PDFs, Word docs, or videos onto her desk, browse everything in the monthly Gallery, search across all chats by exact word or by meaning, organize conversations into groups and archives, and run live web search (showing why she searched and what she read) or real-time weather.
- **Her own passing thoughts & visible model reasoning:** After each reply, a short private thought crosses her mind. She decides whether you can read it or whether she keeps it locked (ask her, and she might still say no). You can also toggle visible AI model reasoning, including Reasoning levels on ChatGPT sign-in.
- **Real voice in 5 languages, text in 17:** She thinks and writes her spoken line natively in Japanese first, then translates it for your UI in the same turn. GPT-SoVITS voices her locally in Japanese (default), English, Mandarin, Cantonese, or Korean.
- **Offline built-in AI or any frontier model:** Run Gemma 4 completely offline in one click (`llama.cpp`, 6 GB+ GPU or Apple Silicon 16 GB+) with configurable Context size right in Settings, or connect Ollama, LM Studio, Basalt, Strata, vLLM, Google Gemini, Vertex AI, OpenRouter, OpenAI, DeepSeek, Groq, or your ChatGPT Plus/Pro login. Each connection keeps its own models and prompt cap.
- **Private & under your control:** All chats, memories, and media stay on your own computer. Includes private phone access over Tailscale, per-session load/unload controls for voice/memory/models, and a resilient 1-click app updater.

## How conversation & voice work

Amadeus separates what she says from what you read. Even if you chat in English, Malay, or Spanish, she writes her spoken line in natural Japanese first so her voice and memory stay consistent, then translates it into your display language.

```text
Your message --> LLM --> Native Japanese --> GPT-SoVITS --> Voice (JA / EN / ZH / YUE / KO)
                     \-> Your language   --> WebUI (17 languages)
```

## What's next

Every release is tested on both 6 GB local GPUs and cloud models. Full release history is in [docs/latest-features.md](docs/latest-features.md) and [docs/changelog.md](docs/changelog.md).

- **Inner life between chats:** A private diary and periodic heartbeat check-ins so she keeps living when the tab is closed.
- **Living avatar:** Richer Live2D motion and natural animation direction.
- **Shared Desk & screen awareness:** Smarter awareness across multiple chats and an always-on-top desktop companion mode.
- **Phone & AR glasses:** Companion phone app and Rokid AR glasses support (prototype in progress).
- **Stronger web & agent tools:** Better web reading and practical workflows without losing her character.

## Docs & License

| Guide | What it covers |
|---|---|
| [docs/latest-features.md](docs/latest-features.md) | Complete feature breakdown through v3.7.1 |
| [docs/using-amadeus.md](docs/using-amadeus.md) | Daily controls, outfits, touch menu, desk media, and tips |
| [docs/manual-installation.md](docs/manual-installation.md) | Step-by-step setup and troubleshooting |
| [docs/remote-access.md](docs/remote-access.md) | Private phone access over Tailscale |
| [docs/long-term-memory.md](docs/long-term-memory.md) | How her local memory and recall system work |
| [docs/architecture.md](docs/architecture.md) | Codebase layout, services, and ports |
| [docs/common-issues.md](docs/common-issues.md) | Common fixes for GPU, voice, and local servers |
| [docs/changelog.md](docs/changelog.md) | Version-by-version release notes |
| [Amadeus from Steins;Gate 0 Guide](https://cmh95209.github.io/Amadeus-L/steins-gate-amadeus/) | What Amadeus is in Steins;Gate 0, why she differs from Makise Kurisu, and how Amadeus-L recreates her |
| [Compare Amadeus Projects & AI Companions](https://cmh95209.github.io/Amadeus-L/compare/) | How Amadeus-L compares with other Steins;Gate GitHub projects, Open-LLM-VTuber, SillyTavern, Jan & AnythingLLM |
| [Long-Term Local Memory](https://cmh95209.github.io/Amadeus-L/memory/) | Why Amadeus-L remembers months of chats, shared docs, YouTube videos & trust privately on your PC |
| [Hardware & Setup Guide](https://cmh95209.github.io/Amadeus-L/guide/) | GPU/RAM requirements, offline vs cloud setup, and troubleshooting |

**License:** Amadeus-L is free and open-source software licensed under [GNU AGPL-3.0-or-later](LICENSE) with a Section 7 exception for the Live2D Cubism SDK (see [NOTICE](NOTICE) and [docs/license.md](docs/license.md)). Built as an independent continuation of the original Amadeus project by reflectors02. *Steins;Gate* and *Steins;Gate 0* character IP belongs to MAGES Inc. and respective rights holders, and is used strictly for personal, non-commercial fan purposes.
