"""Bake the non-Japanese touch lines with a running GPT-SoVITS engine."""

import sys

sys.dont_write_bytecode = True

import argparse
from pathlib import Path
from tempfile import NamedTemporaryFile
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from chat_interactions import INTERACTION_RESPONSES
import voice_lang

# --- TUNABLES ---
DEFAULT_ENGINE = "http://127.0.0.1:9882"
REQUEST_TIMEOUT = (10, 120)
CHUNK_BYTES = 4096


def _record(tts, endpoint, path, text, engine_language):
    temporary = None
    try:
        with tts.requests.post(endpoint, json=tts._request_payload(text, engine_language),
                               stream=True, timeout=REQUEST_TIMEOUT) as response:
            response.raise_for_status()
            with NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as wav:
                temporary = Path(wav.name)
                for chunk in response.iter_content(chunk_size=CHUNK_BYTES):
                    wav.write(chunk)
        tts.fix_wav_sizes(temporary)
        with wave.open(str(temporary), "rb") as wav:
            if not wav.readframes(1):
                raise ValueError("GPT-SoVITS returned empty audio")
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", default=DEFAULT_ENGINE, help="GPT-SoVITS base URL")
    parser.add_argument("--force", action="store_true", help="Replace existing localized clips")
    parser.add_argument("--dry-run", action="store_true", help="List planned recordings")
    args = parser.parse_args()

    output = voice_lang.REACTION_AUDIO_DIR
    if not output.is_dir() or output.resolve() != output:
        parser.error("Expected an existing backend/assets/reaction_audio directory")

    jobs = []
    skipped = 0
    for lines in INTERACTION_RESPONSES.values():
        for line in lines:
            original = Path(line["audio_url"]).name
            for code, voice in voice_lang.VOICES.items():
                if code == voice_lang.DEFAULT:
                    continue
                path = output / voice_lang.reaction_clip_name(original, code)
                if path.exists() and not args.force:
                    skipped += 1
                else:
                    jobs.append((path, line["spoken"][code], voice["engine"]))

    if args.dry_run:
        for path, _, _ in jobs:
            print(f"Would record {path.name}")
        print(f"{len(jobs)} to record, {skipped} existing clips skipped.")
        return 0

    if not jobs:
        print(f"0 recorded, {skipped} existing clips skipped.")
        return 0

    import tts

    endpoint = args.engine.rstrip("/") + "/tts"
    recorded = 0
    for path, text, engine_language in jobs:
        try:
            _record(tts, endpoint, path, text, engine_language)
        except (tts.requests.RequestException, OSError, ValueError, EOFError, wave.Error) as exc:
            print(f"Failed to record {path.name} ({type(exc).__name__}).", file=sys.stderr)
            print(f"{recorded} recorded, {skipped} existing clips skipped, "
                  f"{len(jobs) - recorded} remaining.")
            return 1
        recorded += 1
        print(f"Recorded {path.name}", flush=True)
    print(f"{recorded} recorded, {skipped} existing clips skipped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
