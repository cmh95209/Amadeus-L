# -*- coding: utf-8 -*-
"""The Windows installer's FFmpeg step: videos need ffmpeg AND ffprobe.

2026-11-06: an ffmpeg that another program had put on the PATH (without its
ffprobe) counted as "FFmpeg already present", and videos then failed. The
real block is taken out of the installer and run with a stand-in for the
portable download (fake, empty .exe files - only their names are looked up).
"""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

_WIN = Path(__file__).resolve().parents[2] / "scripts" / "install_windows.ps1"
_POWERSHELL = shutil.which("powershell.exe") if os.name == "nt" else None


def _ffmpeg_block() -> str:
    text = _WIN.read_text(encoding="utf-8").replace("\r\n", "\n")

    def definition(anchor):
        start = text.index(anchor)
        return text[start:text.index("\n}\n", start) + len("\n}\n")]

    pair = next(line for line in text.splitlines() if line.startswith("function Test-FfmpegPair "))
    start = text.index("    # FFmpeg (her voice engine reads audio with it")
    end = text.index("    # Speech model for videos", start)
    return (definition("$ToolMarkers = ") + definition("function Test-ToolPart(") + pair + "\n"
            + definition("function Install-OwnFfmpeg(") + text[start:end])


@unittest.skipUnless(_POWERSHELL, "Windows PowerShell needed")
class FfmpegStepTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="amadeus_ffmpeg_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.other = self.tmp / "other-program"     # some program's own ffmpeg
        self.other.mkdir()
        self.tools = self.tmp / "tools" / "ffmpeg"

    def run_step(self, on_path, fail_portable=False):
        for name in on_path:
            (self.other / name).write_bytes(b"")
        script = self.tmp / "run.ps1"
        script.write_text(
            "function Log($m, $c) { Write-Output (\"LOG \" + $m) }\n"
            "function Add-Ffmpeg($dest) {\n"
            "  New-Item -ItemType Directory -Force -Path (Join-Path $dest 'bin') | Out-Null\n"
            "  foreach ($n in 'ffmpeg.exe', 'ffprobe.exe') { Set-Content -Path (Join-Path $dest ('bin\\' + $n)) -Value '' }\n"
            "}\n"
            "function Install-PortableZip($label, $url, $b, $sha, $inner, $dest) {\n"
            "  Write-Output \"PORTABLE $label\"\n"
            "  if ($failPortable) { throw 'portable download interrupted' }\n"
            "  Add-Ffmpeg $dest\n"
            "}\n"
            "function Refresh-Path { $env:PATH = (Join-Path $FfmpegDir 'bin') + ';' + $env:PATH }\n"
            f"$failPortable = ${str(fail_portable).lower()}\n"
            "$failedMoves = @{}\n"
            f"$env:PATH = '{self.other}' + ';' + $env:SystemRoot + '\\System32'\n"
            f"$ToolsDir = '{self.tools.parent}'\n"
            "$FfmpegDir = Join-Path $ToolsDir 'ffmpeg'\n"
            + _ffmpeg_block() + "Write-Output 'RESULT=OK'\n",
            encoding="utf-8-sig")
        out = subprocess.run([_POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)],
                             capture_output=True, text=True)
        return out.stdout + out.stderr

    def test_both_present_installs_nothing(self):
        out = self.run_step(["ffmpeg.exe", "ffprobe.exe"])
        self.assertIn("FFmpeg already present", out)
        self.assertNotIn("PORTABLE", out)

    def test_ffmpeg_without_ffprobe_gets_her_own_copy(self):
        out = self.run_step(["ffmpeg.exe"])
        self.assertIn("RESULT=OK", out, out)
        self.assertNotIn("already present", out)
        self.assertIn("PORTABLE", out)
        self.assertIn("FFmpeg ready", out)
        self.assertTrue((self.tools / "bin" / "ffprobe.exe").is_file())

    def test_none_installs_the_portable_copy(self):
        out = self.run_step([])
        self.assertIn("RESULT=OK", out, out)
        self.assertIn("PORTABLE", out)
        self.assertIn("FFmpeg ready", out)
        self.assertTrue((self.tools / "bin" / "ffprobe.exe").is_file())

    def test_failed_portable_download_reports_the_failure(self):
        out = self.run_step([], fail_portable=True)
        self.assertIn("FFmpeg could not be set up", out)
        self.assertIn("RESULT=OK", out, out)
        self.assertFalse((self.tools / "bin" / "ffprobe.exe").exists())


if __name__ == "__main__":
    unittest.main()
