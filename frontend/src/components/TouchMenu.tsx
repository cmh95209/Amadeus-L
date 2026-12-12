import { useEffect, useId, useRef, useState } from "react";
import { getTouchMenuStats } from "../api";
import type { TouchMode, TouchSpot } from "../touchBursts";
import {
  readTouchGesture, saveTouchGesture, touchMenuAvailability, touchMenuRows, TOUCH_MENU_TUNABLES,
} from "../touchMenu";
import type { TouchGesture, TouchMenuMetadata } from "../touchMenu";

const TOUCH_MENU_COMPONENT_TUNABLES = {
  defaultGroup: "head",
  gestures: { quick: "Quick", hold: "Hold" },
  sides: [
    { text: "L", label: "Left" },
    { text: "R", label: "Right" },
  ],
} as const;

type Props = {
  disabled: boolean;
  mode: TouchMode | null;
  moreTouchOptions: boolean;
  onPick: (spot: TouchSpot, holdMs: number | undefined, metadata: TouchMenuMetadata | undefined) => void;
};

export function TouchMenu({ disabled, mode, moreTouchOptions, onPick }: Props) {
  const [open, setOpen] = useState(false);
  const [gesture, setGesture] = useState(readTouchGesture);
  const [group, setGroup] = useState<keyof typeof TOUCH_MENU_TUNABLES.groups | null>(
    TOUCH_MENU_COMPONENT_TUNABLES.defaultGroup,
  );
  const [settings, setSettings] = useState<{ trust: number; metadata?: TouchMenuMetadata }>();
  const trigger = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const id = useId();
  const expanded = open && !disabled;

  useEffect(() => {
    if (disabled) setOpen(false);
  }, [disabled]);

  useEffect(() => {
    if (!expanded) return;
    let current = true;
    void getTouchMenuStats().then(({ stats, touch_menu }) => {
      if (current) setSettings({ trust: stats.find((stat) => stat.key === "trust")?.value ?? 0, metadata: touch_menu });
    }).catch(() => {});
    panel.current?.focus();

    function onOutside(event: PointerEvent) {
      if (event.target instanceof Node && !panel.current?.contains(event.target) &&
          !trigger.current?.contains(event.target)) setOpen(false);
    }

    function onEscape(event: KeyboardEvent) {
      if (event.key !== "Escape") return;
      event.preventDefault();
      event.stopPropagation();
      setOpen(false);
      trigger.current?.focus();
    }

    document.addEventListener("pointerdown", onOutside);
    document.addEventListener("keydown", onEscape, true);
    return () => {
      current = false;
      document.removeEventListener("pointerdown", onOutside);
      document.removeEventListener("keydown", onEscape, true);
    };
  }, [expanded]);

  function choose(next: TouchGesture) {
    setGesture(next);
    saveTouchGesture(next);
  }

  function close() {
    setOpen(false);
    trigger.current?.focus();
  }

  function pick(spot: TouchSpot) {
    close();
    onPick(spot, gesture === "hold" ? TOUCH_MENU_TUNABLES.MENU_HOLD_MS : undefined, settings?.metadata);
  }

  return (
    <>
      {expanded && <div className="touch-menu-backdrop" aria-hidden="true"
        onPointerDown={(event) => { event.preventDefault(); close(); }} />}
      <button
        ref={trigger}
        type="button"
        className="touch-menu-trigger"
        aria-label="Touch menu"
        title="Touch menu"
        aria-expanded={expanded}
        aria-controls={expanded ? id : undefined}
        disabled={disabled}
        onClick={() => {
          if (!open) setSettings(undefined);
          setOpen(!open);
        }}
      >
        <span aria-hidden="true">✋︎</span>
      </button>
      {expanded && (
        <div ref={panel} className="touch-menu-panel" id={id} tabIndex={-1} role="region" aria-label="Touch menu">
          <div className="touch-menu-segments">
            {(["quick", "hold"] as const).map((choice) => (
              <button key={choice} type="button" aria-pressed={gesture === choice} onClick={() => choose(choice)}>
                {TOUCH_MENU_COMPONENT_TUNABLES.gestures[choice]}
              </button>
            ))}
            <button type="button" className="touch-menu-close" onClick={close} aria-label="Close" title="Close">
              <span aria-hidden="true">×</span>
            </button>
          </div>
          <div className="touch-menu-groups">
            {Object.entries(TOUCH_MENU_TUNABLES.groups).map(([key, name]) => {
              const selected = group === key;
              const groupId = `${id}-${key}`;
              return (
                <div key={key} className="touch-menu-group">
                  <button type="button" className="touch-menu-group-heading" aria-expanded={selected}
                    aria-controls={groupId}
                    onClick={() => setGroup(selected ? null : key as keyof typeof TOUCH_MENU_TUNABLES.groups)}>
                    <span>{name}</span><span aria-hidden="true">{selected ? "⌄" : "›"}</span>
                  </button>
                  <div id={groupId} hidden={!selected}>
                    {selected && touchMenuRows.filter((row) => row.group === key).map((row) => {
                      const [first, second] = row.spots;
                      const { visible, lockedTier, naturalOnly } = touchMenuAvailability(
                        first, gesture, settings?.trust ?? 0, mode, settings?.metadata, moreTouchOptions,
                      );
                      if (!visible) return null;
                      const inactive = !!lockedTier || naturalOnly;
                      const action = row[gesture];
                      const actionId = `${id}-${first}`;
                      if (!second && !inactive) {
                        return (
                          <button key={first} type="button" className="touch-menu-row touch-menu-action"
                            aria-labelledby={actionId} onClick={() => pick(first)}>
                            <span className="touch-menu-part">{row.part}</span>
                            <span id={actionId}>{action}</span>
                          </button>
                        );
                      }
                      return (
                        <div key={first} className={`touch-menu-row${inactive ? " touch-menu-row-inactive" : ""}`}>
                          <span className="touch-menu-part">{row.part}</span>
                          <span id={actionId}>{action}</span>
                          {lockedTier && <span className="touch-menu-badge"><span aria-hidden="true">🔒︎</span> <span translate="no">{lockedTier}</span></span>}
                          {naturalOnly && <span className="touch-menu-badge">Natural only</span>}
                          {second && !inactive && (
                            <span className="touch-menu-sides">
                              {[first, second].map((spot, index) => {
                                const side = TOUCH_MENU_COMPONENT_TUNABLES.sides[index];
                                return (
                                  <button key={spot} type="button" aria-describedby={actionId} aria-label={side.label}
                                    title={side.label} onClick={() => pick(spot)}><span translate="no">{side.text}</span></button>
                                );
                              })}
                            </span>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}
    </>
  );
}
