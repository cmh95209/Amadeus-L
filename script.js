(function () {
  const SCENES = [
    {
      src: "assets/shot-1-chat.png",
      title: "Live2D & bilingual chat",
      alt: "Amadeus-L desktop interface showing Live2D Kurisu, chat groups sidebar, bilingual English and Japanese dialogue, reply versions, and shared desk media",
      copy: "Built from linguistic corpus analysis of the Steins;Gate 0 visual novel so her speech patterns and personality feel authentically like Amadeus, with native Japanese voice, 17 display languages, chat groups, reply versions, and voice replay."
    },
    {
      src: "assets/shot-2-touch.png",
      title: "Touch menu",
      alt: "Amadeus-L showing the Touch Menu open beside Live2D Kurisu with Head and face options and a bilingual Natural head-pat reaction",
      copy: "Interact with her Live2D avatar with the touch menu, or by touching her avatar directly!"
    },
    {
      src: "assets/shot-8-trust.png",
      title: "Trust system",
      alt: "Amadeus-L Personality and mood settings showing closeness levels, familiarity, short-term feelings, and how trust grows over conversations",
      copy: "Closeness grows organically through your conversations, shaping her tone, mood, and unlocked interactions."
    },
    {
      src: "assets/shot-3-gallery.png",
      title: "Gallery",
      alt: "Amadeus-L Gallery modal displaying All, Photos, Videos, Documents, and GIFs & Stickers tabs with monthly timeline cards and Desk indicators",
      copy: "Browse every photo, video, and document you shared together, grouped by month with Desk indicators."
    },
    {
      src: "assets/shot-4-search.png",
      title: "Chat search",
      alt: "Amadeus-L Chat Search bar querying Kyoto across All chats with Keyword and By meaning toggles and highlighted matches",
      copy: "Find any past moment across all chats by exact keyword or by meaning in any language."
    },
    {
      src: "assets/shot-5-docs.png",
      title: "Docs & vision",
      alt: "Amadeus-L summarizing pages 12-15 of an attached PDF document alongside a bilingual reply and shared desk thumbnail",
      copy: "Drop photos, PDFs, Word docs, or videos onto her desk and talk through them together."
    },
    {
      src: "assets/shot-6-models.png",
      title: "Local & cloud AI",
      alt: "Amadeus-L Settings Connection screen showing Built-in Gemma 4 loaded with Vision file, plus Custom Model and Sign in with ChatGPT tabs",
      copy: "One-click setup for local LLM models to chat with Amadeus, or use powerful cloud models with your ChatGPT subscription, Gemini API, and more."
    },
    {
      src: "assets/shot-7-updater.png",
      title: "Built-in app updater",
      alt: "Amadeus-L Settings System tab showing all 4 services Running alongside the Update available v3.5.1 one-click Update now card",
      copy: "Check live service status, restart cleanly, and install new releases in one click from Settings."
    }
  ];

  const MODES = {
    builtin: {
      desc: "Pick the built-in Gemma 4 model during setup and Amadeus-L sizes it to your machine automatically. No accounts or API keys needed.",
      bullets: [
        "Windows & Linux: 6 GB+ GPU (NVIDIA, AMD, or Intel)",
        "macOS: Apple Silicon (M1 or newer, 16 GB+ RAM)",
        "100% private on your own hardware"
      ]
    },
    custom: {
      desc: "Already running Ollama, LM Studio, vLLM, or llama.cpp? Point Amadeus-L at your server address and pick models directly from live chips.",
      bullets: [
        "Auto-detects common local ports (8888 and 8000)",
        "One-click Test button checks the connection before saving",
        "Optional launcher skips the bundled model when you need VRAM"
      ]
    },
    cloud: {
      desc: "Use frontier cloud models for speed and reasoning while keeping her avatar, voice, and memory completely local on your PC.",
      bullets: [
        "OpenRouter, Google Gemini, Vertex AI, OpenAI, DeepSeek, and Groq",
        "Built-in ChatGPT Plus and Pro sign-in",
        "Works smoothly even on laptops or Intel Macs"
      ]
    }
  };

  const INSTALLERS = {
    windows: {
      note: "Double-click <code>Install Amadeus.bat</code>, or paste this line in PowerShell:",
      directHref: "https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/Install%20Amadeus.bat",
      directLabel: "Download Install Amadeus.bat",
      cmd: 'Set-ExecutionPolicy -Scope Process Bypass; irm "https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/scripts/install_windows.ps1" -OutFile "$HOME\\Downloads\\install_windows.ps1"; & "$HOME\\Downloads\\install_windows.ps1"'
    },
    macos: {
      note: "Open Terminal and paste this line (no sudo password needed):",
      directHref: "https://github.com/cmh95209/Amadeus-L/releases/latest",
      directLabel: "Download from Releases",
      cmd: 'curl -fsSL https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/scripts/install_macos.sh -o install_macos.sh && bash install_macos.sh'
    },
    linux: {
      note: "For Ubuntu 22.04 / 24.04 and Debian 12 (installs into your home folder, no sudo):",
      directHref: "https://github.com/cmh95209/Amadeus-L/releases/latest",
      directLabel: "Download from Releases",
      cmd: 'wget -O install_linux.sh https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/scripts/install_linux.sh && bash install_linux.sh'
    }
  };

  // Header scroll separation
  const header = document.getElementById("site-header");
  if (header) {
    const syncHeader = () => {
      header.classList.toggle("is-scrolled", window.scrollY > 24);
    };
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
          rect.top <= event.clientY &&
          event.clientY <= rect.top + rect.height &&
          rect.left <= event.clientX &&
          event.clientX <= rect.left + rect.width;
        if (!inside) mobileDrawer.close();
      });
    }
  }

  // Interactive showcase + lightbox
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

  let activeScene = 0;

  function setScene(index) {
    activeScene = (index + SCENES.length) % SCENES.length;
    const scene = SCENES[activeScene];

    document.querySelectorAll("[data-scene]").forEach((btn) => {
      const match = Number(btn.getAttribute("data-scene")) === activeScene;
      btn.classList.toggle("is-active", match);
      btn.setAttribute("aria-selected", String(match));
    });

    if (stageImg) {
      stageImg.style.opacity = "0.25";
      requestAnimationFrame(() => {
        stageImg.src = scene.src;
        stageImg.alt = scene.alt;
        stageImg.style.opacity = "1";
      });
    }
    if (stageCopy) stageCopy.innerHTML = `<strong>${scene.title}:</strong> ${scene.copy}`;
    if (dialog && dialog.open) syncLightbox();
  }

  function syncLightbox() {
    const scene = SCENES[activeScene];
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
        rect.top <= event.clientY &&
        event.clientY <= rect.top + rect.height &&
        rect.left <= event.clientX &&
        event.clientX <= rect.left + rect.width;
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
  document.querySelectorAll("[data-mode]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const data = MODES[btn.getAttribute("data-mode")];
      if (!data || !modePanel) return;

      document.querySelectorAll("[data-mode]").forEach((b) => {
        const active = b === btn;
        b.classList.toggle("is-active", active);
        b.setAttribute("aria-selected", String(active));
      });

      const bullets = data.bullets.map((item) => `<li>${item}</li>`).join("");
      modePanel.innerHTML = `<p>${data.desc}</p><ul class="prose-list">${bullets}</ul>`;
    });
  });

  // OS installer tabs + hero OS shortcuts
  const installNote = document.getElementById("install-note");
  const installBtn = document.getElementById("install-direct-btn");
  const installCmd = document.getElementById("install-cmd");
  const copyBtn = document.getElementById("copy-cmd-btn");

  function selectOS(key) {
    const data = INSTALLERS[key];
    if (!data) return;

    document.querySelectorAll("[data-os]").forEach((b) => {
      const active = b.getAttribute("data-os") === key;
      b.classList.toggle("is-active", active);
      b.setAttribute("aria-selected", String(active));
    });

    if (installNote) installNote.innerHTML = data.note;
    if (installBtn) {
      installBtn.href = data.directHref;
      installBtn.textContent = data.directLabel;
    }
    if (installCmd) installCmd.textContent = data.cmd;
    if (copyBtn) copyBtn.textContent = "Copy";
  }

  document.querySelectorAll("[data-os]").forEach((btn) => {
    btn.addEventListener("click", () => selectOS(btn.getAttribute("data-os")));
  });

  document.querySelectorAll("[data-jump-os]").forEach((link) => {
    link.addEventListener("click", () => selectOS(link.getAttribute("data-jump-os")));
  });

  if (copyBtn && installCmd) {
    copyBtn.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(installCmd.textContent || "");
        copyBtn.textContent = "Copied";
        setTimeout(() => {
          copyBtn.textContent = "Copy";
        }, 1800);
      } catch {
        copyBtn.textContent = "Select text";
      }
    });
  }
})();
