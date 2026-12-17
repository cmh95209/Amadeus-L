"""Extract trusted installer functions once per worker, never reuse a shell."""
from functools import lru_cache
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

# TUNABLES
EXTRACT_TIMEOUT = 180
_PS = [shutil.which("powershell.exe"), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File"]


@lru_cache(maxsize=3)
def definitions(extractor, source):
    """Cache only the extracted bytes, keyed by selection and installer contents."""
    with tempfile.TemporaryDirectory(prefix="amadeus_defs_") as folder:
        script = Path(folder) / "extract.ps1"
        installer = Path(folder) / "install_windows.ps1"
        result = Path(folder) / "defs.ps1"
        script.write_text(extractor, encoding="utf-8")
        installer.write_bytes(source)
        env = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}
        out = subprocess.run(_PS + [str(script), "-Installer", str(installer), "-Out", str(result)],
                             timeout=EXTRACT_TIMEOUT, capture_output=True, text=True, env=env)
        if out.returncode:
            raise AssertionError(out.stderr)
        return result.read_bytes()
