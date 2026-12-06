const NATIVE_CONTROLS = ['summary', 'video[controls]', 'audio[controls]'].join(',');
const TAB_CONTROLS = `button,input,textarea,select,a[href],[tabindex],${NATIVE_CONTROLS}`;

export function trapModalTab(event: KeyboardEvent, modal: HTMLElement) {
  if (event.key !== "Tab") return;
  const controls = Array.from(modal.querySelectorAll<HTMLElement>(TAB_CONTROLS)).filter((element) =>
    (element.tabIndex >= 0 || element.matches(NATIVE_CONTROLS))
    && !element.matches(':disabled, [tabindex="-1"]')
    && element.getClientRects().length > 0
    && getComputedStyle(element).visibility === "visible",
  );
  const active = document.activeElement;
  const boundary = event.shiftKey ? controls[0] : controls.at(-1);
  if (active !== boundary && active !== modal && modal.contains(active) && controls.length) return;
  event.preventDefault();
  (event.shiftKey ? controls.at(-1) ?? modal : controls[0] ?? modal).focus();
}
