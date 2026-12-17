# Live2D motion study

This change targets Amadeus-L v3.5.1 (main at `ef61f76`). It adds a runtime pose layer to the existing 1381 × 3383 model. The artwork, compiled model, seven motion clips, SDK, saved preferences and backend stay unchanged.

## Try it

From an installed checkout, run `cd frontend` and `npm run dev`. Open `/tests/live2d.html` on the local Vite address. This development page uses the real renderer and scripted cues. It needs no Flask process or API key. Speech amplitude is simulated. It starts in Lively and does not save settings.

1. Select **Think**. The head tilts and one brow lifts. After 1.2 seconds the hand begins to rise. Switch to **Speak** to watch it return.
2. Alternate **Look left** and **Look right**. The eyes should lead the turn. Check for slipping highlights, exposed seams along the hairline or a gap above the collar.
3. Try **Nod**, **Shake** and **Bow** during speech. Wait for the current gesture to finish before triggering another.
4. Select **Off** to check the original clips. In **Subtle**, thinking keeps the hands still. In the main app try a touch reaction during speech and confirm that movement resumes after the clip ends.

Use **Settings → Preferences → Avatar liveliness** in the main app. The existing default is **Subtle**. For an installed release served from the built frontend, rebuild it with `npm run build` in `frontend` and restart the app.

## Integration

The Avatar Director routes gaze, mood, activity, posture and gesture cues. Idle movement, thinking and speech respond to existing producers. The preview explicitly triggers the other gestures. To request one from an existing producer, use its own increasing sequence number.

```ts
source.pulse(++sequence, { group: "gesture", id: "nod" });
```

`PerformancePose.ts` filters movement in seconds. `KurisuMesh.ts` projects the current drawable vertices into reusable buffers during drawing, including the eye and mouth masks. Its dimensions, anchors and drawable IDs are specific to this export. If the rig changes, check those values before enabling the adapter. The supported turns are small frontal movements. No side-view or new hand artwork is synthesized.

Run `npm test` in `frontend` for the repository tests. The new checks in `tests/motions.test.ts` cover gesture duration, 30 and 60 Hz behavior, hand timing, reaction priority, Off, draw errors and restoration of Core buffers.
