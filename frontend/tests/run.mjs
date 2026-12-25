import { readFile, readdir } from "node:fs/promises";
import { createRequire } from "node:module";
import { runInThisContext } from "node:vm";
import { fileURLToPath } from "node:url";
import { createServer } from "vite";

// Run the exact bundled Core, without a browser or a Flask process.
const root = fileURLToPath(new URL("../", import.meta.url));
const core = await readFile(new URL("../public/live2dcubismcore.min.js", import.meta.url), "utf8");
globalThis.Live2DCubismCore = runInThisContext(
  `(function(require, __dirname) { ${core}; return Live2DCubismCore; })`
)(createRequire(import.meta.url), root);
const server = await createServer({ root, server: { middlewareMode: true }, appType: "custom" });
try {
  // Preserve order (especially greeting before motions) but fail if a file
  // was forgotten or would silently run only once through Vite's cache.
  const modules = [
    "greeting.test.ts",
    "brainSwitchNotice.test.ts",
    "modelPicker.test.ts",
    "providers.test.ts",
    "geminiCache.test.ts",
    "phase2Settings.test.ts",
    "decisionStatus.test.ts",
    "nameList.test.ts",
    "voiceFirst.test.ts",
    "replyRecovery.test.ts",
    "sources.test.ts",
    "thoughts.test.ts",
    "innerThought.test.ts",
    "linkText.test.ts",
    "webStream.test.ts",
    "attachments.test.ts",
    "gallery.test.ts",
    "chatSearch.test.ts",
    "picker.test.ts",
    "systemStatus.test.ts",
    "updateCheck.test.ts",
    "voicePacing.test.ts",
    "pagePerf.test.ts",
    "touchAim.test.ts",
    "touchMenu.test.ts",
    "touchBursts.test.ts",
    "kurisu04Touch.test.ts",
    "kurisu04Faces.test.ts",
    "kurisu08.test.ts",
    "liveCues.test.ts",
    "talkGestures.test.ts",
    "touchStream.test.ts",
    "touchRecovery.test.ts",
    "avatarDirector.test.ts",
    "motions.test.ts",
    "speech.test.ts",
    "voiceVolume.test.ts",
    "voiceWake.test.ts",
    "languageRetry.test.ts",
    "composerEnter.test.ts",
  ];
  const registered = new Set(modules);
  const missing = (await readdir(new URL("./", import.meta.url)))
    .filter(file => file.endsWith(".test.ts") && !registered.has(file));
  if (missing.length) throw new Error("Register these tests in run.mjs: " + missing.join(", "));
  if (registered.size !== modules.length) throw new Error("Duplicate test module in run.mjs");
  for (const file of modules) await server.ssrLoadModule("/tests/" + file);
} finally {
  await server.close();
}
