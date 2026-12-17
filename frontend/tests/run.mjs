import { readFile } from "node:fs/promises";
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
  // First: it does not depend on the Live2D core. (motions.test.ts failed
  // here from 2026-10 to 2026-11-19 - its tap wait was shorter than the
  // 5.5 s tap motion - and stopped the run before speech.test.ts.)
  await server.ssrLoadModule("/tests/greeting.test.ts");
  await server.ssrLoadModule("/tests/brainSwitchNotice.test.ts");
  await server.ssrLoadModule("/tests/modelPicker.test.ts");
  await server.ssrLoadModule("/tests/providers.test.ts");
  await server.ssrLoadModule("/tests/geminiCache.test.ts");
  await server.ssrLoadModule("/tests/phase2Settings.test.ts");
  await server.ssrLoadModule("/tests/nameList.test.ts");
  await server.ssrLoadModule("/tests/voiceFirst.test.ts");
  await server.ssrLoadModule("/tests/replyRecovery.test.ts");
  await server.ssrLoadModule("/tests/sources.test.ts");
  await server.ssrLoadModule("/tests/linkText.test.ts");
  await server.ssrLoadModule("/tests/webStream.test.ts");
  await server.ssrLoadModule("/tests/attachments.test.ts");
  await server.ssrLoadModule("/tests/gallery.test.ts");
  await server.ssrLoadModule("/tests/chatSearch.test.ts");
  await server.ssrLoadModule("/tests/picker.test.ts");
  await server.ssrLoadModule("/tests/systemStatus.test.ts");
  await server.ssrLoadModule("/tests/updateCheck.test.ts");
  await server.ssrLoadModule("/tests/voicePacing.test.ts");
  await server.ssrLoadModule("/tests/pagePerf.test.ts");
  await server.ssrLoadModule("/tests/touchAim.test.ts");
  await server.ssrLoadModule("/tests/touchMenu.test.ts");
  await server.ssrLoadModule("/tests/touchBursts.test.ts");
  await server.ssrLoadModule("/tests/kurisu04Touch.test.ts");
  await server.ssrLoadModule("/tests/touchStream.test.ts");
  await server.ssrLoadModule("/tests/touchRecovery.test.ts");
  await server.ssrLoadModule("/tests/avatarDirector.test.ts");
  await server.ssrLoadModule("/tests/motions.test.ts");
  await server.ssrLoadModule("/tests/speech.test.ts");
  await server.ssrLoadModule("/tests/voiceVolume.test.ts");
  await server.ssrLoadModule("/tests/voiceWake.test.ts");
  await server.ssrLoadModule("/tests/languageRetry.test.ts");
  await server.ssrLoadModule("/tests/composerEnter.test.ts");
} finally {
  await server.close();
}
