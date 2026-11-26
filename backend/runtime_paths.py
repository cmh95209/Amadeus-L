"""Install-relative paths and the installers' recorded fallbacks."""
from pathlib import Path

RUNTIME_DIR = Path(__file__).resolve().parents[1] / ".runtime"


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
