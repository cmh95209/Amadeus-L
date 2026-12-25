import { useEffect, useMemo, useRef, useState } from "react";
import type { PointerEvent, ReactNode, RefObject } from "react";
import { canHold, interactions } from "../interactions";
import type { InteractionName } from "../interactions";
import { aimSpots, allowsNearestSpot, resolveTouchSpot, TOUCH_AIM_TUNABLES } from "../touchAim";

import { pompomPosition, spotPosition, type Mode } from "../kurisu04/view";

type TouchViewportProps = {
  figureMode?: Mode;
  holly?: boolean;
  onBoot?: (side: "left" | "right", phase: "quick" | "hold_start" | "hold_release") => void;
  onPompom?: () => void;
  children: ReactNode;
  disabled: boolean;
  feedback: boolean;
  recorded: boolean;
  scope: RefObject<number>;
  onStart: (spot: InteractionName, detail?: "hair" | "forehead", side?: "left" | "right") => void;
  onEnd: (spot: InteractionName, pointerLeft?: boolean) => void;
  onCancel: (spot?: InteractionName) => void;
  onTap: (spot: InteractionName, animated?: boolean) => void;
};

type AimedPress = {
  id: number;
  spot: InteractionName;
  scope: number;
  x: number;
  y: number;
};

type Feedback = { id: number; spot: InteractionName; left: string; top: string };

export function TouchViewport({
  figureMode = "classic", holly = false, onBoot, onPompom, children, disabled, feedback, recorded, scope, onStart, onEnd, onCancel, onTap,
}: TouchViewportProps) {
  const viewport = useRef<HTMLDivElement>(null);
  const aimedPress = useRef<AimedPress | null>(null);
  const spots = useMemo(() => figureMode === "classic" ? undefined
    : aimSpots((name) => spotPosition(figureMode, name, holly)), [figureMode, holly]);
  // Boots are local visuals only and never start a chat burst.
  const boot = useRef<{ id: number; finish: () => void } | null>(null);
  function endBoot(id?: number) {
    if (!boot.current || (id !== undefined && boot.current.id !== id)) return;
    const { finish } = boot.current;
    boot.current = null;
    finish();
  }
  const cancelPress = useRef(onCancel);
  useEffect(() => { cancelPress.current = onCancel; }, [onCancel]);
  useEffect(() => {
    if (figureMode === "classic" || disabled) return;
    // A blurred browser may never receive pointerup. Cancel locally
    // without turning the interrupted hold into a message.
    const cancel = () => { endBoot(); aimedPress.current = null; cancelPress.current(); };
    const visibility = () => { if (document.hidden) cancel(); };
    window.addEventListener("blur", cancel);
    document.addEventListener("visibilitychange", visibility);
    return () => {
      window.removeEventListener("blur", cancel);
      document.removeEventListener("visibilitychange", visibility);
      cancel();
    };
  }, [figureMode, disabled]);

  const markerSequence = useRef(0);
  const [marker, setMarker] = useState<Feedback | null>(null);

  useEffect(() => {
    if (!marker) return;
    const timeout = window.setTimeout(() => setMarker(null), TOUCH_AIM_TUNABLES.feedbackMs);
    return () => window.clearTimeout(timeout);
  }, [marker]);

  function showFeedback(spot: InteractionName, event: PointerEvent, rect?: DOMRect) {
    if (!feedback) return;
    rect ??= viewport.current?.getBoundingClientRect();
    if (!rect || rect.width <= 0 || rect.height <= 0) return;
    setMarker({
      id: ++markerSequence.current, spot,
      left: `${(event.clientX - rect.left) / rect.width * 100}%`,
      top: `${(event.clientY - rect.top) / rect.height * 100}%`,
    });
  }

  function startAimedPress(event: PointerEvent<HTMLDivElement>) {
    if (disabled || !event.isPrimary || event.button !== 0 ||
        !allowsNearestSpot(event.pointerType)) return;
    if (aimedPress.current?.scope === scope.current) return;
    // Exact buttons and the Live2D retry control keep their own handlers.
    if (event.target !== event.currentTarget && !(event.target instanceof HTMLCanvasElement)) return;
    const stage = event.currentTarget.getBoundingClientRect();
    const spot = resolveTouchSpot(stage, event, spots);
    if (spot === undefined) return;

    aimedPress.current = {
      id: event.pointerId, spot, scope: scope.current, x: event.clientX, y: event.clientY,
    };
    event.currentTarget.setPointerCapture(event.pointerId);
    showFeedback(spot, event, stage);
    onStart(spot);
  }

  function cancelAimedPress(event: PointerEvent<HTMLDivElement>) {
    const press = aimedPress.current;
    if (press?.id !== event.pointerId) return;
    aimedPress.current = null;
    if (press.scope === scope.current) onCancel(press.spot);
  }

  function dragged(event: PointerEvent<HTMLDivElement>, press: AimedPress) {
    return Math.hypot(event.clientX - press.x, event.clientY - press.y) > TOUCH_AIM_TUNABLES.dragSlopPx;
  }

  function endAimedPress(event: PointerEvent<HTMLDivElement>) {
    const press = aimedPress.current;
    if (press?.id !== event.pointerId) return;
    if (disabled || dragged(event, press)) {
      cancelAimedPress(event);
      return;
    }
    aimedPress.current = null;
    if (press.scope !== scope.current) return;
    onEnd(press.spot);
    // The captured pointer's native click targets the viewport. Use the
    // button's tap handler here, including its suppression after a hold.
    onTap(press.spot, figureMode !== "classic");
  }

  return (
    <div
      className="character-viewport"
      data-view={figureMode}
      ref={viewport}
      onPointerDown={startAimedPress}
      onPointerMove={(event) => {
        const press = aimedPress.current;
        if (press?.id === event.pointerId && dragged(event, press)) cancelAimedPress(event);
      }}
      onPointerUp={endAimedPress}
      onPointerCancel={cancelAimedPress}
      onLostPointerCapture={(event) => {
        if (event.target === event.currentTarget) cancelAimedPress(event);
      }}
      onContextMenu={(event) => {
        const press = aimedPress.current;
        if (press && press.scope === scope.current && canHold(press.spot)) event.preventDefault();
      }}
    >
      {children}
      {figureMode === "full" && onBoot && (["right", "left"] as const).map(side => (
        <button
          key={side}
          type="button"
          aria-label={side === "left" ? "Lift left heel" : "Lift right heel"}
          className="touch-button"
          style={{ left: side === "left" ? "55%" : "45%", top: "90%", width: "8.5%", height: "14%" }}
          disabled={disabled}
          onPointerDown={event => {
            if (!event.isPrimary || event.button !== 0) return;
            endBoot();
            boot.current = { id: event.pointerId, finish: () => onBoot(side, "hold_release") };
            onBoot(side, "hold_start");
          }}
          onPointerUp={event => endBoot(event.pointerId)}
          onPointerLeave={event => endBoot(event.pointerId)}
          onPointerCancel={event => endBoot(event.pointerId)}
          onContextMenu={event => event.preventDefault()}
          onClick={event => { if (!event.detail) onBoot(side, "quick"); }}
        />
      ))}
      {figureMode !== "classic" && holly && onPompom && (() => {
        const position = pompomPosition(figureMode);
        if (!position) return null;
        return (
          <button
            type="button"
            aria-label="Tap pom-pom"
            className="touch-button"
            style={position}
            disabled={disabled}
            onPointerDown={event => {
              if (!event.isPrimary || event.button !== 0) return;
              onPompom();
            }}
            onContextMenu={event => event.preventDefault()}
            onClick={event => { if (!event.detail) onPompom(); }}
          />
        );
      })()}
      {(Object.keys(interactions) as InteractionName[]).map((spot) => {
        const interaction = interactions[spot];
        const position = figureMode === "classic" ? interaction.position : spotPosition(figureMode, spot, holly);
        if (!position) return null;
        return (
          <button
            key={spot}
            type="button"
            className="touch-button"
            style={position}
            aria-label={interaction.label}
            disabled={disabled}
            onClick={event => onTap(spot, figureMode !== "classic" && event.detail > 0)}
            onPointerDown={(event) => {
              if (figureMode !== "classic" && (!event.isPrimary || event.button !== 0)) return;
              if (event.button === 0) showFeedback(spot, event);
              if (figureMode !== "classic" && spot === "head") {
                // Head details share the existing head-pat voice and chat event.
                const rect = event.currentTarget.getBoundingClientRect();
                const x = (event.clientX - rect.left) / rect.width;
                const y = (event.clientY - rect.top) / rect.height;
                if (x < 0.23 || x > 0.77) return onStart(spot, "hair", x > 0.5 ? "left" : "right");
                if (y > 0.64) return onStart(spot, "forehead");
              }
              if (event.button === 0 || recorded) onStart(spot);
            }}
            onPointerUp={event => { if (figureMode === "classic" || event.isPrimary) onEnd(spot); }}
            onPointerLeave={event => { if (figureMode === "classic" || event.isPrimary) onEnd(spot, true); }}
            onPointerCancel={event => { if (figureMode === "classic" || event.isPrimary) onCancel(spot); }}
            onContextMenu={canHold(spot) ? (event) => event.preventDefault() : undefined}
          >
            {interaction.label}
          </button>
        );
      })}
      {feedback && marker && (
        <span key={marker.id} className="touch-feedback" style={{ left: marker.left, top: marker.top }} aria-hidden="true">
          <span className="touch-feedback-label" dir="auto">{interactions[marker.spot].label}</span>
        </span>
      )}
    </div>
  );
}
