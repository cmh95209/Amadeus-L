import { useState, useSyncExternalStore } from "react";
import { changeAppearance, chosenAppearance, observeAppearance, retryChosen, standingIn, type Blush, type Outfit } from "./appearance";
import { performances, preview, type Performance } from "./undertone";

export function KurisuSettings({ onPreview }: { onPreview: () => void }) {
  const look = useSyncExternalStore(observeAppearance, chosenAppearance, chosenAppearance);
  const replaced = useSyncExternalStore(observeAppearance, standingIn, standingIn);
  const is08 = look.edition === "08";
  const [clip, setClip] = useState<Performance>("Listening");
  const [result, setResult] = useState("");
  const outfit = !is08 && (look.outfit === "buttoned" || look.outfit === "holly") ? "coat" : look.outfit;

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
      {is08
        ? <small>Kurisu 08 by @linaqruf_ × Astra · STEINS;GATE fan model</small>
        : <small>Kurisu 04 by @linaqruf_ × Astra · STEINS;GATE fan model</small>}
      {replaced && <>
        <small>Kurisu 08 could not be shown, so she is Kurisu 04 for now.</small>
        <button type="button" className="ghost-button" onClick={retryChosen}>Try Kurisu 08 again</button>
      </>}
    </div>
    <div className="settings-field">
      <label htmlFor="kurisu-outfit">Outfit</label>
      <select id="kurisu-outfit" value={outfit} onChange={event =>
        changeAppearance({ outfit: event.target.value as Outfit })}>
        {is08 && <option value="holly">Holly in Merlot (Christmas)</option>}
        {is08 && <option value="buttoned">Buttoned lab coat</option>}
        <option value="coat">{is08 ? "Open lab coat" : "White lab coat"}</option>
        <option value="jacket">Brown jacket</option>
      </select>
    </div>
    <div className="settings-field">
      <label htmlFor="kurisu-finish">Expression and lighting</label>
      <select id="kurisu-finish" value={look.finish} onChange={event =>
        changeAppearance({ finish: event.target.value === "original" ? "original" : "reserved" })}>
        <option value="reserved">Reserved · Soft light</option>
        <option value="original">Original · Bright light</option>
      </select>
    </div>
    {is08 && <>
      <div className="settings-field">
        <label htmlFor="kurisu-blush">Blush</label>
        <select id="kurisu-blush" value={look.blush} onChange={event =>
          changeAppearance({ blush: event.target.value as Blush })}>
          <option value="auto">Follow her expression</option>
          <option value="clear">No blush</option>
          <option value="soft">Light blush</option>
          <option value="warm">Strong blush</option>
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
        <label htmlFor="kurisu-preview">New animations</label>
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
