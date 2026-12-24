import { useState, useSyncExternalStore } from "react";
import { appearance, changeAppearance, observeAppearance, type Blush, type Outfit } from "./appearance";
import { performances, preview, type Performance } from "./undertone";

export function KurisuSettings({ onPreview }: { onPreview: () => void }) {
  const look = useSyncExternalStore(observeAppearance, appearance, appearance);
  const is08 = look.edition === "08";
  const [clip, setClip] = useState<Performance>("Listening");
  const [result, setResult] = useState("");
  const outfit = !is08 && look.outfit === "buttoned" ? "coat" : look.outfit;

  function play() {
    const status = preview(clip);
    if (status === "started") onPreview();
    setResult(status === "started" ? "" : status === "busy"
      ? "Wait for her current reaction or speech to finish." : "The model is still loading. Try again in a moment.");
  }

  return <>
    <div className="settings-field">
      <label htmlFor="kurisu-edition">Character model</label>
      <select id="kurisu-edition" value={look.edition} onChange={event =>
        changeAppearance({ edition: event.target.value === "04" ? "04" : "08" })}>
        <option value="08">Kurisu 08 · Undertone</option>
        <option value="04">Kurisu 04</option>
      </select>
      <small>Kurisu {look.edition} by @linaqruf_ × Astra · STEINS;GATE fan model</small>
    </div>
    <div className="settings-field">
      <label htmlFor="kurisu-outfit">Outfit</label>
      <select id="kurisu-outfit" value={outfit} onChange={event =>
        changeAppearance({ outfit: event.target.value as Outfit })}>
        {is08 && <option value="buttoned">Amadeus · Buttoned lab coat</option>}
        <option value="coat">{is08 ? "Alpha · Open lab coat" : "White lab coat"}</option>
        <option value="jacket">Classic · Brown jacket</option>
      </select>
    </div>
    <div className="settings-field">
      <label htmlFor="kurisu-finish">Expression and lighting</label>
      <select id="kurisu-finish" value={look.finish} onChange={event =>
        changeAppearance({ finish: event.target.value === "original" ? "original" : "reserved" })}>
        <option value="reserved">Reserved · Soft light</option>
        <option value="original">Original</option>
      </select>
    </div>
    {is08 && <>
      <div className="settings-field">
        <label htmlFor="kurisu-blush">Blush</label>
        <select id="kurisu-blush" value={look.blush} onChange={event =>
          changeAppearance({ blush: event.target.value as Blush })}>
          <option value="auto">Follow expression</option>
          <option value="clear">Clear</option>
          <option value="soft">Soft</option>
          <option value="warm">Warm</option>
        </select>
      </div>
      <div className="settings-field">
        <label htmlFor="kurisu-quality">Texture quality</label>
        <select id="kurisu-quality" value={look.quality} onChange={event =>
          changeAppearance({ quality: event.target.value === "8k" ? "8k" : "4k" })}>
          <option value="4k">4K · Standard</option>
          <option value="8k">Prefer 8K when installed</option>
        </select>
        {look.quality === "8k" && <small>Uses 4K if the optional textures or GPU support are missing.</small>}
      </div>
      <div className="settings-field">
        <label htmlFor="kurisu-preview">New motions</label>
        <select id="kurisu-preview" value={clip} onChange={event => {
          setClip(event.target.value as Performance);
          setResult("");
        }}>
          {Object.entries(performances).map(([id, title]) => <option value={id} key={id}>{title}</option>)}
        </select>
        <button type="button" className="ghost-button" onClick={play}>Preview and close settings</button>
        {result && <small role="status">{result}</small>}
      </div>
    </>}
  </>;
}
