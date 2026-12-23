import { useEffect, useState } from "react";
import {
  getHelperSettings,
  setHelperSettings,
  testHelperServer,
  type HelperMode,
  type HelperSettings,
} from "../api";
import { InfoIcon, SettingsLabel } from "./InfoIcon";
import { ModelPicker, type ModelOption } from "./ModelPicker";

type Props = {
  /** Model choices from the active main provider (Custom Model probe or ChatGPT models). */
  providerModels: ModelOption[];
  /** The connection in use: each one has its own helper choice, read again on a switch. */
  connection?: string;
  /** True when the main connection is ChatGPT Sign-In (tailors the help note). */
  chatgptMain?: boolean;
  /** Disable controls while parent Settings are busy. */
  disabled?: boolean;
  /** Called after loading or saving so parent can sync helper mode / Built-in status. */
  onSaved?: (saved: HelperSettings) => void;
  onLoaded?: (loaded: HelperSettings) => void;
};

/** Pick a fast, economical default helper model from the provider's live list
 *  when the user opts into "Another model on this provider". */
export function pickSuggestedHelperModel(options: ModelOption[]): string {
  if (!options || options.length === 0) return "";
  const lower = options.map((o) => ({ value: o.value, key: o.value.toLowerCase() }));
  const patterns: RegExp[] = [
    /flash-lite/,
    /3\.8-flash/,
    /\bflash\b|flash(?!.*thinking)/,
    /\bmini\b|\bnano\b|\bhaiku\b/,
  ];
  for (const re of patterns) {
    const hit = lower.find((o) => re.test(o.key));
    if (hit) return hit.value;
  }
  return options[0].value;
}

/** Optional Helper Model section (Settings -> Connection).
 *  Hidden in Built-in mode; shown in Custom Model and ChatGPT Sign-In so
 *  background tasks (summaries, memory learning, captions, translations) can
 *  use a faster/cheaper model, the bundled local model, or a second server. */
export function HelperModelSettings({
  providerModels,
  connection = "",
  chatgptMain = false,
  disabled = false,
  onSaved,
  onLoaded,
}: Props) {
  const [settings, setSettings] = useState<HelperSettings | null>(null);
  const [mode, setMode] = useState<HelperMode>("same");
  const [model, setModel] = useState("");
  const [serverUrl, setServerUrl] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [keyDirty, setKeyDirty] = useState(false);
  const [customModels, setCustomModels] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [testing, setTesting] = useState(false);
  const [status, setStatus] = useState<{ tone: "" | "ok" | "fail"; text: string }>({ tone: "", text: "" });

  useEffect(() => {
    let alive = true;
    void getHelperSettings()
      .then((loaded) => {
        if (!alive) return;
        setSettings(loaded);
        setMode(loaded.mode);
        setModel(loaded.model);
        setServerUrl(loaded.server_url);
        setApiKey("");
        setKeyDirty(false);
        setStatus({ tone: "", text: "" });
        onLoaded?.(loaded);
      })
      .catch(() => {
        if (alive) setSettings(null);
      });
    return () => {
      alive = false;
    };
  }, [chatgptMain, connection]);

  if (!settings) return null;

  const controlsDisabled = disabled || busy;

  async function savePatch(patch: Parameters<typeof setHelperSettings>[0], savedNote?: string) {
    setBusy(true);
    setStatus({ tone: "", text: "" });
    try {
      const saved = await setHelperSettings(patch);
      setSettings(saved);
      setMode(saved.mode);
      setModel(saved.model);
      setServerUrl(saved.server_url);
      setApiKey("");
      setKeyDirty(false);
      if (savedNote) setStatus({ tone: "ok", text: savedNote });
      onSaved?.(saved);
    } catch (error) {
      setStatus({
        tone: "fail",
        text: error instanceof Error ? error.message : "Could not save the helper model setting.",
      });
    } finally {
      setBusy(false);
    }
  }

  function handleModeChange(nextMode: HelperMode) {
    setMode(nextMode);
    setStatus({ tone: "", text: "" });
    if (nextMode === "same") {
      void savePatch({ mode: "same" }, "Background tasks use your main model.");
    } else if (nextMode === "builtin") {
      void savePatch({ mode: "builtin" }, "Built-in local model enabled for background tasks.");
    } else if (nextMode === "provider_model") {
      // A name kept from another server is not offered here.
      const known = model && (!providerModels.length || providerModels.some((m) => m.value === model));
      const nextModel = known ? model : pickSuggestedHelperModel(providerModels);
      setModel(nextModel);
      if (nextModel) {
        void savePatch({ mode: "provider_model", model: nextModel }, "Helper model saved.");
      }
    }
  }

  function handleProviderModelChange(nextModel: string) {
    setModel(nextModel);
    if (nextModel.trim()) {
      void savePatch({ mode: "provider_model", model: nextModel.trim() }, "Helper model saved.");
    }
  }

  async function handleSaveCustom() {
    const trimmedUrl = serverUrl.trim();
    const trimmedModel = model.trim();
    if (!trimmedUrl) {
      setStatus({ tone: "fail", text: "Enter a server address starting with http:// or https://" });
      return;
    }
    if (!trimmedModel) {
      setStatus({ tone: "fail", text: "Enter or pick a model name for the helper server." });
      return;
    }
    await savePatch(
      {
        mode: "custom_server",
        server_url: trimmedUrl,
        model: trimmedModel,
        ...(keyDirty ? { api_key: apiKey } : {}),
      },
      "Helper server saved."
    );
  }

  async function handleClearKey() {
    await savePatch({ clear_key: true }, "Helper API key cleared.");
  }

  async function handleTestCustom() {
    const trimmedUrl = serverUrl.trim();
    if (!trimmedUrl) {
      setStatus({ tone: "fail", text: "Enter a server address starting with http:// or https://" });
      return;
    }
    setTesting(true);
    setStatus({ tone: "", text: "" });
    try {
      const result = await testHelperServer(trimmedUrl, keyDirty ? apiKey : "", model.trim());
      if (result.models.length > 0) setCustomModels(result.models);
      if (result.ok) {
        if (!model.trim() && result.models.length > 0) {
          setModel(result.models[0]);
        }
        setStatus({
          tone: "ok",
          text: result.models.length > 0
            ? `Connected (${result.models.length} models found).`
            : "Connected to the helper server.",
        });
      } else {
        setStatus({ tone: "fail", text: result.error || "Could not reach the helper server." });
      }
    } catch (error) {
      setStatus({
        tone: "fail",
        text: error instanceof Error ? error.message : "Could not reach the helper server.",
      });
    } finally {
      setTesting(false);
    }
  }

  return (
    <div className="settings-section" aria-label="Helper model">
      <div className="settings-label-line">
        <h4 className="settings-section-title">Helper model</h4>
        <InfoIcon>
          Optional faster or cheaper model for background tasks like memory learning, summaries, and captions.
        </InfoIcon>
      </div>
      <p className="settings-help">
        {chatgptMain
          ? "Handles background tasks without spending your main ChatGPT model's quota."
          : "Handles background tasks without slowing down or adding cost to your main model."}
      </p>
      <div className="settings-field">
        <SettingsLabel htmlFor="helper-model-mode" tip="Choose where background tasks run.">
          Background tasks
        </SettingsLabel>
        <select
          id="helper-model-mode"
          value={mode}
          disabled={controlsDisabled}
          onChange={(event) => handleModeChange(event.target.value as HelperMode)}
        >
          <option value="same">Same as main</option>
          <option value="provider_model">Another model on this provider</option>
          {settings.builtin_available && (
            <option value="builtin">Built-in local model</option>
          )}
          <option value="custom_server">Different server</option>
        </select>
      </div>

      {mode === "provider_model" && (
        <div className="settings-field">
          <SettingsLabel
            htmlFor="helper-provider-model"
            tip="Uses the same account or API key as your main model."
          >
            Helper model name
          </SettingsLabel>
          <div className="conn-row">
            <ModelPicker
              ariaLabel="Helper model name"
              options={providerModels}
              value={model}
              onChange={handleProviderModelChange}
              allowCustom={!chatgptMain}
              disabled={controlsDisabled}
              emptyText="Type a model name or connect your main provider first"
            />
          </div>
          {settings.missing && settings.mode === "provider_model" && (
            <p className="settings-help" role="status">
              This server doesn't have the helper model right now, so your main model does the background tasks.
            </p>
          )}
        </div>
      )}

      {mode === "builtin" && (
        <p className="settings-help">
          Runs her bundled local model on this PC for background tasks (no cloud cost; uses extra RAM/VRAM while active).
        </p>
      )}

      {mode === "custom_server" && (
        <>
          <div className="settings-field">
            <SettingsLabel htmlFor="helper-server-url" tip="OpenAI-compatible server URL (local or cloud).">
              Helper server address
            </SettingsLabel>
            <input
              id="helper-server-url"
              value={serverUrl}
              disabled={controlsDisabled}
              onChange={(event) => setServerUrl(event.target.value)}
              placeholder="http://localhost:8080/v1"
              spellCheck={false}
              autoComplete="off"
            />
          </div>
          <div className="settings-field">
            <SettingsLabel htmlFor="helper-api-key" tip="Leave blank for local servers that do not need a key.">
              Helper API key (optional)
            </SettingsLabel>
            <div className="conn-row">
              <input
                id="helper-api-key"
                type="password"
                value={apiKey}
                disabled={controlsDisabled}
                onChange={(event) => {
                  setApiKey(event.target.value);
                  setKeyDirty(true);
                }}
                placeholder={settings.has_key ? "A key is saved - type a new one to replace it" : "Optional"}
                spellCheck={false}
                autoComplete="off"
              />
              {settings.has_key && (
                <button
                  type="button"
                  className="ghost-button"
                  disabled={controlsDisabled}
                  onClick={() => void handleClearKey()}
                >
                  Clear key
                </button>
              )}
            </div>
          </div>
          <div className="settings-field">
            <SettingsLabel htmlFor="helper-custom-model" tip="Press Test to load models from the helper server, or type one.">
              Helper model name
            </SettingsLabel>
            <div className="conn-row">
              <ModelPicker
                ariaLabel="Helper model name"
                options={customModels.map((m) => ({ value: m }))}
                value={model}
                onChange={setModel}
                allowCustom
                disabled={controlsDisabled}
                emptyText="Press Test to load models, or type a model name"
              />
            </div>
          </div>
          <div className="conn-row">
            <button
              type="button"
              className="ghost-button"
              disabled={controlsDisabled || testing}
              onClick={() => void handleSaveCustom()}
            >
              Save
            </button>
            <button
              type="button"
              className="ghost-button"
              disabled={controlsDisabled || testing}
              onClick={() => void handleTestCustom()}
            >
              {testing ? "Testing..." : "Test"}
            </button>
          </div>
        </>
      )}

      {status.text && (
        <div
          className={`conn-status${status.tone ? ` ${status.tone}` : ""}`}
          role="status"
        >
          <span className="conn-dot" aria-hidden="true" />
          <span className="conn-text">{status.text}</span>
        </div>
      )}
    </div>
  );
}
