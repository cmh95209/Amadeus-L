from patches import apply_all_patches
apply_all_patches()

# Whatever the user's Windows locale is, our console (the launcher's log
# file, or a real terminal) must be able to hold her Japanese lines: on
# an English PC a redirected console defaults to Windows-1252, and the
# first such print crashed the request with UnicodeEncodeError (2026-10-07,
# fresh en-US VM: 500 on every chat message).
import console_encoding
console_encoding.force_utf8_stdio()

# Linux/Mac: a Python moved into runtime/envs keeps its old certificate path (also when the
# backend is started without the launcher). Before anything opens an HTTPS connection.
import runtime_paths
runtime_paths.fix_certificates()

# After an update: her personality / voice files that are still an untouched
# older default get the new default (edited ones are kept; Settings offers
# the new default). Before anything reads them.
import defaults_refresh
defaults_refresh.refresh_untouched()

import warnings
warnings.filterwarnings("ignore", category=FutureWarning)
import logging
from api import application
import memory_plan_bridge
import providers

# One-time background job: give old replies their Japanese voice lines.
# Waits politely for the local model server; never blocks the UI.
import threading as _threading
import chat as _chat

# Google Vertex: keep the sign-in pass fresh while it is the chosen provider.
# Started BEFORE the startup jobs below: they wait for its first renewal, so
# none of them builds a client with the expired pass an earlier run left in
# api_key.txt (2026-12-05: that client stayed cached and every background
# job got 401 for ~45 min). The page itself never waits.
providers.start_vertex_keeper()


def _after_first_renewal(job, *args):
    def run():
        providers.wait_first_renewal()
        job(*args)
    return run


_threading.Thread(target=_after_first_renewal(_chat.backfill_japanese_voice),
                  daemon=True, name="ja-backfill").start()
# One-time: things already on her mind about you, from the last 30 days.
_threading.Thread(target=_after_first_renewal(_chat.seed_concerns_once),
                  daemon=True, name="concerns-seed").start()

# Pictures attached but never sent (over a day old) are cleaned up.
import attachments as _attachments


def _clean_unsent_attachments():
    try:
        gone = _attachments.cleanup_unsent()
        if gone:
            print(f"[Amadeus] Removed {gone} picture(s) that were attached but never sent.")
    except Exception as exc:
        print("[Amadeus] Unsent-picture clean-up skipped:", repr(exc))
    try:   # reading notes the last session did not finish (Phase 4b)
        going = _attachments.resume_notes()
        if going:
            print(f"[Amadeus] Going on with the reading notes of {going} document(s).")
    except Exception as exc:
        print("[Amadeus] Reading notes not resumed:", repr(exc))
    try:   # videos the last session did not finish preparing (video plan)
        import video as _video
        going = _video.resume()
        if going:
            print(f"[Amadeus] Going on with preparing {going} video(s).")
    except Exception as exc:
        print("[Amadeus] Video preparing not resumed:", repr(exc))
    try:   # the speech model for videos, when the installer could not get it
        import transcribe as _transcribe
        if _transcribe.status()["state"] in ("missing", "failed"):
            print("[Amadeus] Downloading the speech model for videos (~0.5 GB, once).")
            _transcribe.start_download()
    except Exception as exc:
        print("[Amadeus] Speech model download not started:", repr(exc))


_threading.Thread(target=_after_first_renewal(_clean_unsent_attachments),
                  daemon=True, name="attachments-cleanup").start()

# Meaning checks (weather questions, file recall, the made-up weather net):
# fetch their example vectors from the memory sidecar in the background.
import meaning as _meaning
_meaning.start()

import cross_tab as _cross_tab
import memory as _store
import transcript_vector_index as _transcript_vectors
_transcript_vectors.start(_store.PATH_TO_MEMORY, _store.DATA_DIR, _cross_tab.search_on)

# Her built-in model (option A): loads in the background, unless the
# launcher said "start without it". Settings can unload / load / switch it.
import builtin_server as _builtin_server
_builtin_server.start_at_launch()

# The decision model (File recall check, Settings -> Preferences): starts in
# the background after her model; recall uses the embedder until it is ready.
import decision_server as _decision_server
_decision_server.start_at_launch()

# Her voice: one short throw-away line once the engine is up, so the first
# real reply is not the slowest. Skipped when the user turned her voice engine off.
import tts as _tts
import voice_engine as _voice_engine
if _voice_engine.is_enabled():
    _threading.Thread(target=_tts.warm_up, daemon=True, name="voice-warm-up").start()
logging.basicConfig(level=logging.ERROR)
warnings.filterwarnings("ignore", category=FutureWarning)
warnings.filterwarnings("ignore", category=UserWarning, module='torch')
logging.getLogger("httpx").setLevel(logging.WARNING)


class _QuietStatusPolls(logging.Filter):
    """The launcher asks GET /builtinModel every few seconds (to print her
    model's load / unload in its window) - one log line each would bury
    backend.log. Every other request is still logged."""

    def filter(self, record):
        return '"GET /builtinModel ' not in record.getMessage()


logging.getLogger("werkzeug").addFilter(_QuietStatusPolls())
logging.getLogger("httpcore").setLevel(logging.WARNING)
logging.getLogger("openai").setLevel(logging.WARNING)
from tqdm import tqdm
tqdm.disable = True

def run_flask():
    memory_plan_bridge.initialize()
    providers.start_vertex_keeper()   # already running (started above); a no-op
    _threading.Thread(target=_after_first_renewal(_store.resume_summaries, _chat.summary_encoding),
                      daemon=True, name="summary-resume").start()
    application.run(port=application.config["BACKEND_PORT"])
if __name__ == "__main__":
    run_flask()






