import { useEffect, useRef, useState } from "react";
import type { PointerEvent, ReactNode, RefObject } from "react";
import { canHold, interactions } from "../interactions";
import type { InteractionName } from "../interactions";
import { allowsNearestSpot, resolveTouchSpot, TOUCH_AIM_TUNABLES } from "../touchAim";

import { spotPosition, type Mode } from "../kurisu04/view";

type TouchViewportProps = {
  figureMode?: Mode;
  onBoot?: (side: "left" | "right") => void;
  children: ReactNode;
  disabled: boolean;
  feedback: boolean;
  recorded: boolean;
  scope: RefObject<number>;
  onStart: (spot: InteractionName) => void;
  onEnd: (spot: InteractionName, pointerLeft?: boolean) => void;
  onCancel: (spot: InteractionName) => void;
  onTap: (spot: InteractionName) => void;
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
  figureMode = "classic", onBoot, children, disabled, feedback, recorded, scope, onStart, onEnd, onCancel, onTap,
}: TouchViewportProps) {
  const viewport = useRef<HTMLDivElement>(null);
  const aimedPress = useRef<AimedPress | null>(null);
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
    if (figureMode !== "classic" || disabled || !event.isPrimary || event.button !== 0 ||
        !allowsNearestSpot(event.pointerType)) return;
    if (aimedPress.current?.scope === scope.current) return;
    // Exact buttons and the Live2D retry control keep their own handlers.
    if (event.target !== event.currentTarget && !(event.target instanceof HTMLCanvasElement)) return;
    const stage = event.currentTarget.getBoundingClientRect();
    const spot = resolveTouchSpot(stage, event);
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
    onTap(press.spot);
  }

  return (
    <div
      className="character-viewport"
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
          onClick={() => onBoot(side)}
        />
      ))}
      {(Object.keys(interactions) as InteractionName[]).map((spot) => {
        const interaction = interactions[spot];
        const position = figureMode === "classic" ? interaction.position : spotPosition(figureMode, spot);
        if (!position) return null;
        return (
          <button
            key={spot}
            type="button"
            className="touch-button"
            style={position}
            aria-label={interaction.label}
            disabled={disabled}
            onClick={() => onTap(spot)}
            onPointerDown={(event) => {
              if (event.button === 0) showFeedback(spot, event);
              if (event.button === 0 || recorded) onStart(spot);
            }}
            onPointerUp={() => onEnd(spot)}
            onPointerLeave={() => onEnd(spot, true)}
            onPointerCancel={() => onCancel(spot)}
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
