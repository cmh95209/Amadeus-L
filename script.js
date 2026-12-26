(function () {
  const SUPPORTED_LANGS = ["en", "ja", "zh", "ko", "ms", "es", "pt", "ru"];
  const LANG_STORAGE_KEY = "amadeusSiteLang";

  const PAGE_LANG = (document.body && document.body.getAttribute("data-lang")) || "en";
  const BASE = (document.body && document.body.getAttribute("data-base")) || "";
  const asset = (rel) => `${BASE}${rel}`;

  // Legacy ?lang=xx redirect on root page -> canonical static /xx/ URL
  if (PAGE_LANG === "en") {
    const qLang = new URLSearchParams(window.location.search).get("lang");
    if (qLang && SUPPORTED_LANGS.includes(qLang) && qLang !== "en") {
      try { localStorage.setItem(LANG_STORAGE_KEY, qLang); } catch {}
      window.location.replace(`${BASE}${qLang}/${window.location.hash || ""}`);
      return;
    }
  }

  const STUDIO_ASSETS = {
    holly: {
      defaultExpr: "wink",
      exprs: {
        standing: asset("assets/live2d/kurisu08-holly-standing.webp"),
        wink: asset("assets/live2d/kurisu08-holly-wink.webp")
      }
    },
    buttoned: {
      defaultExpr: "happy",
      exprs: {
        happy: asset("assets/live2d/kurisu08-buttoned-happy.webp"),
        blush: asset("assets/live2d/kurisu08-buttoned-blush.webp"),
        surprised: asset("assets/live2d/kurisu08-buttoned-surprised.webp")
      }
    },
    open: {
      defaultExpr: "wink",
      exprs: {
        standing: asset("assets/live2d/kurisu08-open-standing.webp"),
        happy: asset("assets/live2d/kurisu08-open-happy.webp"),
        wink: asset("assets/live2d/kurisu08-open-wink.webp"),
        surprised: asset("assets/live2d/kurisu08-open-surprised.webp")
      }
    },
    jacket: {
      defaultExpr: "blush",
      exprs: {
        standing: asset("assets/live2d/kurisu08-jacket-standing.webp"),
        happy: asset("assets/live2d/kurisu08-jacket-happy.webp"),
        wink: asset("assets/live2d/kurisu08-jacket-wink.webp"),
        blush: asset("assets/live2d/kurisu08-jacket-blush.webp"),
        surprised: asset("assets/live2d/kurisu08-jacket-surprised.webp")
      }
    },
    kurisu04: {
      defaultExpr: "standing",
      exprs: {
        standing: asset("assets/live2d/kurisu04-standing.webp")
      }
    }
  };

  const SCENE_SOURCES = [
    asset("assets/shot-1-chat.png"),
    asset("assets/shot-2-touch.png"),
    asset("assets/shot-9-live2d.png"),
    asset("assets/shot-8-trust.png"),
    asset("assets/shot-5-docs.png"),
    asset("assets/shot-3-gallery.png"),
    asset("assets/shot-4-search.png"),
    asset("assets/shot-6-models.png"),
    asset("assets/shot-7-updater.png")
  ];

  const DEFAULT_EN = {
    meta: {
      title: "Amadeus-L | Open-Source AI Companion & Desktop Assistant (Steins;Gate 0, v3.7.1)",
      description: "Amadeus-L is a free, open-source (AGPL-3.0) desktop AI companion and assistant. Talk, work, read documents, watch YouTube, or hang out with dynamic conversations, evolving trust, custom 12-layer local memory, modular Live2D avatars and outfits, real neural voice, and local or cloud AI."
    },
    common: { prev: "Prev", next: "Next", close: "Close", copied: "Copied", selectText: "Select text" },
    studio: {
      pause: "Pause loop",
      play: "Play loop",
      motionCaption: "Live2D motion preview (muted)",
      outfitNames: {
        open: "Open lab coat",
        buttoned: "Buttoned lab coat",
        jacket: "Brown jacket",
        kurisu04: "Alternate model",
        holly: "Holly in Merlot"
      },
      exprNames: {
        standing: "Standing",
        happy: "Happy",
        wink: "Wink",
        blush: "Blush",
        surprised: "Surprised"
      }
    },
    scenes: [
      {
        title: "Live2D & Her passing thoughts",
        alt: "Amadeus-L v3.7.1 desktop interface showing her Live2D avatar, chat groups sidebar, bilingual English and Japanese dialogue, expanded Her passing thought panel, Reasoning summary chip, and shared desk media",
        copy: "Authentic Steins;Gate 0 dialogue in native Japanese plus 17 display languages, paired with her Live2D avatar and an expanded passing thought showing what crossed her mind and why she let you read it."
      },
      {
        title: "Touch menu",
        alt: "Amadeus-L showing her Live2D avatar in the open lab coat with the Quick and Hold Touch Menu open beside a bilingual Natural head-pat reaction",
        copy: "Interact with her Live2D avatar through the Quick/Hold Touch Menu or by touching her avatar directly, unlocking warmer reactions as closeness grows."
      },
      {
        title: "Outfit System & Live2D settings",
        alt: "Amadeus-L Settings Preferences screen showing the modular Live2D avatar selector, four switchable outfits, lighting styles, blush tuning, 4K and 8K textures, and animation previews",
        copy: "Switch between swappable Live2D models and four outfits (open lab coat, buttoned lab coat, brown jacket, Holly in Merlot), tune lighting and blush, and preview 34+ animations right in the app."
      },
      {
        title: "Trust & mood system",
        alt: "Amadeus-L Personality and mood settings showing closeness levels, familiarity, short-term feelings, and how trust grows over conversations",
        copy: "Closeness grows organically through your conversations, shaping her tone, short-term mood, concerns, and unlocked interactions."
      },
      {
        title: "YouTube watching & docs",
        alt: "Amadeus-L answering a question about a shared YouTube lecture and attached PDF document with Watch Memory and cited sources",
        copy: "Share YouTube links she watches and remembers via Watch Memory, or drop photos, PDFs, Word docs, and videos onto her desk with cited sources."
      },
      {
        title: "Gallery",
        alt: "Amadeus-L Gallery modal displaying All, Photos, Videos, Documents, and GIFs and Stickers tabs with monthly timeline cards and Desk indicators",
        copy: "Browse every photo, video, PDF, and sticker you shared together, grouped by month with Desk indicators and jump-to-chat links."
      },
      {
        title: "Chat search",
        alt: "Amadeus-L Chat Search bar querying Kyoto across All chats with Keyword and By meaning toggles and highlighted matches",
        copy: "Find any past moment across all chats by exact keyword or by meaning in any language, powered by her custom local embedder pipeline."
      },
      {
        title: "Local & cloud AI",
        alt: "Amadeus-L Settings Connection screen showing Built-in Gemma 4 loaded with Vision file and Context size, plus Custom Model and Sign in with ChatGPT tabs",
        copy: "Run Gemma 4 offline in one click with configurable Context size, point at Ollama, LM Studio, Basalt, Strata, or vLLM, or connect Gemini, Vertex AI, OpenRouter, and ChatGPT Plus/Pro."
      },
      {
        title: "System & updater",
        alt: "Amadeus-L Settings System tab showing v3.7.1 live status, session Unload controls for voice, memory, built-in model, and decision model, and the resilient built-in app updater",
        copy: "Monitor all services live, unload or reload her voice, memory, built-in model, or decision model per session, and install updates in one click."
      }
    ],
    modes: {
      builtin: {
        desc: "Pick the built-in Gemma 4 model during setup and Amadeus-L sizes it to your machine automatically using llama.cpp. Choose Automatic or custom Context size right in Settings. No accounts or API keys needed.",
        bullets: [
          "Windows & Linux: 6 GB+ GPU (NVIDIA, AMD, or Intel)",
          "macOS: Apple Silicon (M1 or newer, 16 GB+ RAM)",
          "Unload or reload her model per session in Settings when you need VRAM"
        ]
      },
      custom: {
        desc: "Already running Ollama, LM Studio, vLLM, Basalt, Strata, or llama.cpp? Point Amadeus-L at your server and pick models directly from live chips.",
        bullets: [
          "Auto-detects common local ports (8888 and 8000) and context windows",
          "Each connection keeps its own main model, helper model, and prompt cap",
          "One-click Test button verifies your model with a real message before saving"
        ]
      },
      cloud: {
        desc: "Use frontier cloud models for speed and reasoning while keeping her Live2D avatar, voice, and long-term memory completely local on your PC.",
        bullets: [
          "Google Gemini & Vertex AI (native API), OpenRouter, OpenAI, DeepSeek, and Groq",
          "Built-in ChatGPT Plus and Pro sign-in with Reasoning level support",
          "Works smoothly even on lightweight laptops or Intel Macs"
        ]
      }
    },
    install: {
      copy: "Copy",
      windows: {
        note: "Double-click <code>Install Amadeus.bat</code>, or paste this line in PowerShell:",
        directLabel: "Download Install Amadeus.bat"
      },
      macos: {
        note: "Open Terminal and paste this line (no sudo password needed):",
        directLabel: "Download from Releases"
      },
      linux: {
        note: "For Ubuntu 22.04 / 24.04 and Debian 12 (installs into your home folder, no sudo):",
        directLabel: "Download from Releases"
      }
    }
  };

  const INSTALL_COMMANDS = {
    windows: {
      directHref: "https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/Install%20Amadeus.bat",
      cmd: 'Set-ExecutionPolicy -Scope Process Bypass; irm "https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/scripts/install_windows.ps1" -OutFile "$HOME\\Downloads\\install_windows.ps1"; & "$HOME\\Downloads\\install_windows.ps1"'
    },
    macos: {
      directHref: "https://github.com/cmh95209/Amadeus-L/releases/latest",
      cmd: 'curl -fsSL https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/scripts/install_macos.sh -o install_macos.sh && bash install_macos.sh'
    },
    linux: {
      directHref: "https://github.com/cmh95209/Amadeus-L/releases/latest",
      cmd: 'wget -O install_linux.sh https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/scripts/install_linux.sh && bash install_linux.sh'
    }
  };

  // Use pre-embedded page dictionary for instant zero-flash interactivity on localized static pages
  let embeddedDict = null;
  const embeddedNode = document.getElementById("site-i18n-data");
  if (embeddedNode) {
    try { embeddedDict = JSON.parse(embeddedNode.textContent || ""); } catch {}
  }

  let currentDict = embeddedDict || DEFAULT_EN;

  let studioMode = "portrait";
  let currentOutfit = "open";
  let currentExpr = "wink";
  let activeScene = 0;
  let activeModelMode = "builtin";
  let activeOS = "windows";

  // Header scroll separation
  const header = document.getElementById("site-header");
  if (header) {
    const syncHeader = () => header.classList.toggle("is-scrolled", window.scrollY > 24);
    syncHeader();
    window.addEventListener("scroll", syncHeader, { passive: true });
  }

  // Mobile drawer
  const mobileDrawer = document.getElementById("mobile-drawer");
  const menuOpenBtn = document.getElementById("menu-open-btn");
  const menuCloseBtn = document.getElementById("menu-close-btn");

  if (mobileDrawer && menuOpenBtn) {
    menuOpenBtn.addEventListener("click", () => mobileDrawer.showModal());
    if (menuCloseBtn) menuCloseBtn.addEventListener("click", () => mobileDrawer.close());
    mobileDrawer.querySelectorAll("a").forEach((link) => {
      link.addEventListener("click", () => mobileDrawer.close());
    });
    if (!("closedBy" in HTMLDialogElement.prototype)) {
      mobileDrawer.addEventListener("click", (event) => {
        if (event.target !== mobileDrawer) return;
        const rect = mobileDrawer.getBoundingClientRect();
        const inside =
          rect.top <= event.clientY && event.clientY <= rect.top + rect.height &&
          rect.left <= event.clientX && event.clientX <= rect.left + rect.width;
        if (!inside) mobileDrawer.close();
      });
    }
  }

  // Live2D Interactive Studio
  const studioImg = document.getElementById("studio-img");
  const studioVideo = document.getElementById("studio-video");
  const studioCaption = document.getElementById("studio-caption");
  const studioVideoToggle = document.getElementById("studio-video-toggle");
  const reducedMotionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");

  function syncVideoToggleLabel() {
    if (!studioVideo || !studioVideoToggle) return;
    const s = currentDict.studio || DEFAULT_EN.studio;
    studioVideoToggle.textContent = studioVideo.paused ? (s.play || "Play loop") : (s.pause || "Pause loop");
  }

  function renderStudio() {
    const studioText = currentDict.studio || DEFAULT_EN.studio;
    const outfitNames = studioText.outfitNames || DEFAULT_EN.studio.outfitNames;
    const exprNames = studioText.exprNames || DEFAULT_EN.studio.exprNames;

    document.querySelectorAll("[data-studio-mode]").forEach((btn) => {
      const match = btn.getAttribute("data-studio-mode") === studioMode;
      btn.classList.toggle("is-active", match);
      btn.setAttribute("aria-selected", String(match));
    });

    const isMotion = studioMode === "motion";
    if (studioImg) studioImg.classList.toggle("is-hidden", isMotion);
    if (studioVideo) studioVideo.classList.toggle("is-hidden", !isMotion);
    if (studioVideoToggle) studioVideoToggle.classList.toggle("is-hidden", !isMotion);

    const spec = STUDIO_ASSETS[currentOutfit] || STUDIO_ASSETS.open;
    if (!spec.exprs[currentExpr]) currentExpr = spec.defaultExpr;

    // Keep outfit & expression selectors visible in both modes; clear active highlight in motion mode
    document.querySelectorAll("[data-outfit]").forEach((btn) => {
      const match = !isMotion && btn.getAttribute("data-outfit") === currentOutfit;
      btn.classList.toggle("is-active", match);
      btn.setAttribute("aria-selected", String(match));
    });

    document.querySelectorAll("[data-expr]").forEach((btn) => {
      const key = btn.getAttribute("data-expr");
      const available = Boolean(spec.exprs[key]);
      btn.classList.toggle("is-hidden", !available);
      const match = !isMotion && key === currentExpr;
      btn.classList.toggle("is-active", match);
      btn.setAttribute("aria-selected", String(match));
    });

    if (isMotion) {
      if (studioCaption) studioCaption.textContent = studioText.motionCaption || DEFAULT_EN.studio.motionCaption;
      if (studioVideo) {
        if (reducedMotionQuery.matches) {
          studioVideo.pause();
        } else {
          studioVideo.play().catch(() => {});
        }
        syncVideoToggleLabel();
      }
      return;
    }

    if (studioVideo && !studioVideo.paused) studioVideo.pause();

    if (studioImg) {
      const nextSrc = spec.exprs[currentExpr];
      if (studioImg.getAttribute("src") !== nextSrc) {
        studioImg.style.opacity = "0.28";
        requestAnimationFrame(() => {
          studioImg.src = nextSrc;
          studioImg.alt = `${outfitNames[currentOutfit] || currentOutfit} · ${exprNames[currentExpr] || currentExpr}`;
          studioImg.style.opacity = "1";
        });
      }
    }
    if (studioCaption) {
      studioCaption.textContent = `${outfitNames[currentOutfit] || currentOutfit} · ${exprNames[currentExpr] || currentExpr}`;
    }
  }

  document.querySelectorAll("[data-studio-mode]").forEach((btn) => {
    btn.addEventListener("click", () => {
      studioMode = btn.getAttribute("data-studio-mode") || "portrait";
      renderStudio();
    });
  });

  document.querySelectorAll("[data-outfit]").forEach((btn) => {
    btn.addEventListener("click", () => {
      studioMode = "portrait";
      currentOutfit = btn.getAttribute("data-outfit") || "open";
      const spec = STUDIO_ASSETS[currentOutfit];
      if (spec && !spec.exprs[currentExpr]) currentExpr = spec.defaultExpr;
      renderStudio();
    });
  });

  document.querySelectorAll("[data-expr]").forEach((btn) => {
    btn.addEventListener("click", () => {
      studioMode = "portrait";
      currentExpr = btn.getAttribute("data-expr") || "standing";
      renderStudio();
    });
  });

  if (studioVideoToggle && studioVideo) {
    studioVideoToggle.addEventListener("click", () => {
      if (studioVideo.paused) {
        studioVideo.play().catch(() => {});
      } else {
        studioVideo.pause();
      }
      syncVideoToggleLabel();
    });
    studioVideo.addEventListener("play", syncVideoToggleLabel);
    studioVideo.addEventListener("pause", syncVideoToggleLabel);
  }

  reducedMotionQuery.addEventListener("change", (ev) => {
    if (studioVideo && ev.matches) {
      studioVideo.removeAttribute("autoplay");
      studioVideo.pause();
      syncVideoToggleLabel();
    }
  });

  // Interactive 9-tab interface showcase + lightbox
  const stageImg = document.getElementById("stage-image");
  const stageCopy = document.getElementById("stage-copy");
  const stagePrev = document.getElementById("stage-prev-btn");
  const stageNext = document.getElementById("stage-next-btn");
  const expandBtn = document.getElementById("stage-expand-btn");
  const dialog = document.getElementById("lightbox-dialog");
  const lbImg = document.getElementById("lightbox-img");
  const lbTitle = document.getElementById("lightbox-title");
  const lbCaption = document.getElementById("lightbox-caption");
  const lbPrev = document.getElementById("lightbox-prev");
  const lbNext = document.getElementById("lightbox-next");
  const lbClose = document.getElementById("lightbox-close");

  function getSceneData(index) {
    const list = (currentDict.scenes && currentDict.scenes.length === SCENE_SOURCES.length)
      ? currentDict.scenes
      : DEFAULT_EN.scenes;
    const item = list[index] || DEFAULT_EN.scenes[index];
    return { src: SCENE_SOURCES[index], ...item };
  }

  function setScene(index, immediate = false) {
    activeScene = (index + SCENE_SOURCES.length) % SCENE_SOURCES.length;
    const scene = getSceneData(activeScene);

    document.querySelectorAll("[data-scene]").forEach((btn) => {
      const match = Number(btn.getAttribute("data-scene")) === activeScene;
      btn.classList.toggle("is-active", match);
      btn.setAttribute("aria-selected", String(match));
    });

    if (stageImg) {
      if (immediate) {
        stageImg.src = scene.src;
        stageImg.alt = scene.alt;
      } else {
        stageImg.style.opacity = "0.25";
        requestAnimationFrame(() => {
          stageImg.src = scene.src;
          stageImg.alt = scene.alt;
          stageImg.style.opacity = "1";
        });
      }
    }
    if (stageCopy) stageCopy.innerHTML = `<strong>${scene.title}:</strong> ${scene.copy}`;
    if (dialog && dialog.open) syncLightbox();
  }

  function syncLightbox() {
    const scene = getSceneData(activeScene);
    if (lbImg) {
      lbImg.src = scene.src;
      lbImg.alt = scene.alt;
    }
    if (lbTitle) lbTitle.textContent = scene.title;
    if (lbCaption) lbCaption.textContent = scene.copy;
  }

  function openLightbox() {
    if (!dialog) return;
    syncLightbox();
    dialog.showModal();
  }

  document.querySelectorAll("[data-scene]").forEach((btn) => {
    btn.addEventListener("click", () => setScene(Number(btn.getAttribute("data-scene") || 0)));
  });

  if (stagePrev) stagePrev.addEventListener("click", () => setScene(activeScene - 1));
  if (stageNext) stageNext.addEventListener("click", () => setScene(activeScene + 1));
  if (expandBtn) expandBtn.addEventListener("click", openLightbox);
  if (stageImg) stageImg.addEventListener("click", openLightbox);
  if (lbPrev) lbPrev.addEventListener("click", () => setScene(activeScene - 1));
  if (lbNext) lbNext.addEventListener("click", () => setScene(activeScene + 1));
  if (lbClose && dialog) lbClose.addEventListener("click", () => dialog.close());

  if (dialog && !("closedBy" in HTMLDialogElement.prototype)) {
    dialog.addEventListener("click", (event) => {
      if (event.target !== dialog) return;
      const rect = dialog.getBoundingClientRect();
      const inside =
        rect.top <= event.clientY && event.clientY <= rect.top + rect.height &&
        rect.left <= event.clientX && event.clientX <= rect.left + rect.width;
      if (!inside) dialog.close();
    });
  }

  if (dialog) {
    dialog.addEventListener("keydown", (event) => {
      if (event.key === "ArrowLeft") setScene(activeScene - 1);
      if (event.key === "ArrowRight") setScene(activeScene + 1);
    });
  }

  // Model tabs
  const modePanel = document.getElementById("mode-panel");
  function renderModelMode(key) {
    activeModelMode = key;
    const modes = currentDict.modes || DEFAULT_EN.modes;
    const data = modes[key] || DEFAULT_EN.modes[key];
    if (!data || !modePanel) return;

    document.querySelectorAll("[data-mode]").forEach((b) => {
      const active = b.getAttribute("data-mode") === key;
      b.classList.toggle("is-active", active);
      b.setAttribute("aria-selected", String(active));
    });

    const bullets = data.bullets.map((item) => `<li>${item}</li>`).join("");
    modePanel.innerHTML = `<p>${data.desc}</p><ul class="prose-list">${bullets}</ul>`;
  }

  document.querySelectorAll("[data-mode]").forEach((btn) => {
    btn.addEventListener("click", () => renderModelMode(btn.getAttribute("data-mode") || "builtin"));
  });

  // OS installer tabs + hero OS shortcuts (preserves GoatCounter OS click tracking)
  const installNote = document.getElementById("install-note");
  const installBtn = document.getElementById("install-direct-btn");
  const installCmd = document.getElementById("install-cmd");
  const copyBtn = document.getElementById("copy-cmd-btn");

  function selectOS(key) {
    const cmdData = INSTALL_COMMANDS[key];
    if (!cmdData) return;
    activeOS = key;
    const i18nInstall = currentDict.install || DEFAULT_EN.install;
    const osText = i18nInstall[key] || DEFAULT_EN.install[key];

    document.querySelectorAll("[data-os]").forEach((b) => {
      const active = b.getAttribute("data-os") === key;
      b.classList.toggle("is-active", active);
      b.setAttribute("aria-selected", String(active));
    });

    if (installNote) installNote.innerHTML = osText.note;
    if (installBtn) {
      installBtn.href = cmdData.directHref;
      installBtn.textContent = osText.directLabel;
    }
    if (installCmd) installCmd.textContent = cmdData.cmd;
    if (copyBtn) copyBtn.textContent = i18nInstall.copy || DEFAULT_EN.install.copy;

    // Visitor counter: keep stable English OS labels for GoatCounter
    if (installBtn) installBtn.dataset.goatcounterClick = `install-button-${key}`;
    if (copyBtn) copyBtn.dataset.goatcounterClick = `copy-command-${key}`;
  }

  document.querySelectorAll("[data-os]").forEach((btn) => {
    btn.addEventListener("click", () => selectOS(btn.getAttribute("data-os")));
  });

  document.querySelectorAll("[data-jump-os]").forEach((link) => {
    link.addEventListener("click", () => selectOS(link.getAttribute("data-jump-os")));
  });

  if (copyBtn && installCmd) {
    copyBtn.addEventListener("click", async () => {
      const c = currentDict.common || DEFAULT_EN.common;
      const copyText = (currentDict.install && currentDict.install.copy) || DEFAULT_EN.install.copy;
      try {
        await navigator.clipboard.writeText(installCmd.textContent || "");
        copyBtn.textContent = c.copied || "Copied";
        setTimeout(() => {
          copyBtn.textContent = copyText;
        }, 1800);
      } catch {
        copyBtn.textContent = c.selectText || "Select text";
      }
    });
  }

  // Top-bar language switcher -> navigates to canonical pre-rendered language URL
  const langSelects = [
    document.getElementById("lang-select"),
    document.getElementById("lang-select-mobile")
  ].filter(Boolean);

  function targetUrlForLang(lang) {
    const clean = SUPPORTED_LANGS.includes(lang) ? lang : "en";
    const hash = window.location.hash || "";
    if (clean === "en") return `${BASE || "./"}${hash}`;
    return `${BASE}${clean}/${hash}`;
  }

  langSelects.forEach((sel) => {
    sel.value = PAGE_LANG;
    sel.addEventListener("change", () => {
      const next = sel.value;
      if (next === PAGE_LANG) return;
      try { localStorage.setItem(LANG_STORAGE_KEY, next); } catch {}
      window.location.href = targetUrlForLang(next);
    });
  });

  // Footer crawlable language links also persist manual choice so auto-detect respects switching to English
  document.querySelectorAll(".footer-langs a[data-lang-target]").forEach((link) => {
    link.addEventListener("click", () => {
      const target = link.getAttribute("data-lang-target");
      if (target && SUPPORTED_LANGS.includes(target)) {
        try { localStorage.setItem(LANG_STORAGE_KEY, target); } catch {}
      }
    });
  });

  renderStudio();
  setScene(0, true);
  renderModelMode("builtin");
  selectOS("windows");
})();
