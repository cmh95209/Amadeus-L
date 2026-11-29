"""Install-relative paths and the installers' recorded fallbacks."""
import os
import ssl
import sys
from pathlib import Path

RUNTIME_DIR = Path(__file__).resolve().parents[1] / ".runtime"


def certificate_file(environ=os.environ, *, platform: str = sys.platform,
                     prefix: str = sys.prefix, default_cafile: str | None = None) -> str | None:
    """The certificate list to hand to Python's ssl, or None when its own one works.

    A Linux/Mac conda Python keeps the certificate path of the folder it was installed in.
    v3.3.1 moves those Pythons into runtime/envs, so that path points at a folder that is gone and
    every urllib HTTPS call fails (update check, weather, web search). The moved folder still holds
    its own copy (ssl/cert.pem); certifi is the fallback. Windows uses its own certificate store.
    """
    if platform == "win32":
        return None
    current = environ.get("SSL_CERT_FILE")
    if current and os.path.isfile(current):
        return None
    if default_cafile is None:
        default_cafile = ssl.get_default_verify_paths().openssl_cafile
    if default_cafile and os.path.isfile(default_cafile):
        return None
    candidates = [os.path.join(prefix, "ssl", "cert.pem")]
    try:
        import certifi
        candidates.append(certifi.where())
    except ImportError:
        pass
    return next((path for path in candidates if os.path.isfile(path)), None)


def fix_certificates(environ=os.environ) -> str | None:
    """Point SSL_CERT_FILE at a working certificate list when needed (inherited by child processes)."""
    path = certificate_file(environ)
    if path:
        environ["SSL_CERT_FILE"] = path
    return path


def install_runtime(runtime_dir: Path) -> Path:
    return runtime_dir.parent.parent / "runtime"


def env_suffix(file: Path) -> str:
    try:
        text = file.read_text(encoding="utf-8").strip()
    except (OSError, ValueError):
        return ""
    valid = text.startswith("-") and len(text) > 1 and all(
        c.isalnum() or c in "_-" for c in text[1:])
    return text if valid else ""


def read_path(file: Path, *, directory: bool = False) -> Path | None:
    try:
        value = file.read_text(encoding="utf-8-sig").strip()
        if value:
            path = Path(value)
            exists = path.is_dir() if directory else path.is_file()
            if exists:
                return path
    except (OSError, ValueError):
        pass
    return None


def runtime_path(*parts: str, record: str, runtime_dir: Path,
                 directory: bool = False) -> Path | None:
    path = install_runtime(runtime_dir).joinpath(*parts)
    exists = path.is_dir() if directory else path.is_file()
    if exists:
        return path
    return read_path(runtime_dir / record, directory=directory)


def installed_voice_python(runtime_dir: Path, suffix: str, *, windows: bool) -> Path | None:
    envs = install_runtime(runtime_dir) / "envs"
    executable = "python.exe" if windows else "bin/python"
    for name in ("GPTSoVits", "GPTSoVITS"):
        path = envs / (name + suffix) / executable
        if path.is_file():
            return path
    return read_path(runtime_dir / "voice_python.txt")


def recorded_tool(*parts: str, runtime_dir: Path | None = None,
                  directory: bool = False) -> Path | None:
    folder = runtime_dir or RUNTIME_DIR
    tool = install_runtime(folder).joinpath("tools", *parts)
    exists = tool.is_dir() if directory else tool.is_file()
    if exists:
        return tool
    tools = read_path(folder / "tools_dir.txt", directory=True)
    if tools is None:
        return None
    tool = tools.joinpath(*parts)
    exists = tool.is_dir() if directory else tool.is_file()
    return tool if exists else None
