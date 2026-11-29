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


def memory_venv(runtime_dir: Path, cm_dir: Path) -> Path:
    suffix = env_suffix(runtime_dir / "env_suffix.txt")
    local_name = f"amadeus-cm{suffix}-venv"
    registered = runtime_path("envs", local_name, record="cm_venv.txt",
                              runtime_dir=runtime_dir, directory=True)
    if registered is not None:
        return registered
    envs = install_runtime(runtime_dir) / "envs"
    legacy = cm_dir / "venv"
    if legacy.is_dir() or not (envs / f"amadeus{suffix}").is_dir():
        return legacy
    return envs / local_name


def resolve_bundled_model_paths(config: dict, project_root: Path) -> dict:
    """Rebase missing files from the installer's models directory after a move."""
    server = Path(str(config.get("server_exe") or ""))
    release = config.get("llama_release")
    if not server.is_absolute() or not isinstance(release, str) or not release:
        return config
    for parent in server.parents:
        if parent.name == "llama.cpp" and parent.parent.name == "models":
            if server.relative_to(parent).parts[0].startswith(release + "-"):
                old_models = parent.parent
                break
    else:
        return config

    models = project_root.parent / "models"
    resolved = config.copy()
    for key in ("server_exe", "model_file", "selected_file"):
        value = config.get(key)
        if not isinstance(value, str) or not value:
            continue
        path = Path(value)
        if not path.is_relative_to(old_models) or path.is_file():
            continue
        relative = path.relative_to(old_models)
        if ".." in relative.parts:
            continue
        local = models / relative
        if local.is_file():
            resolved[key] = str(local)
    return resolved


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
