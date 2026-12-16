"""Build RapidFOAM Studio standalone desktop bundle (PyInstaller + optional Velopack).

Usage:
    python packaging/build_desktop.py          # PyInstaller --onedir bundle in dist/RapidFOAM-Studio/
    python packaging/build_desktop.py --pack   # Also pack installer / AppImage with Velopack (vpk)
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from rapidfoam import __version__  # noqa: E402


def _run(cmd: list[str]) -> None:
    print(">>>", " ".join(cmd))
    subprocess.run(cmd, cwd=ROOT, check=True)


def _write_sha256(release_dir: Path) -> None:
    lines: list[str] = []
    for path in sorted(release_dir.iterdir()):
        if not path.is_file() or path.name == "SHA256SUMS.txt":
            continue
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        lines.append(f"{digest}  {path.name}")
    if lines:
        (release_dir / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build RapidFOAM Studio desktop bundle.")
    parser.add_argument("--pack", action="store_true", help="Run Velopack `vpk pack` to create Setup.exe / AppImage")
    parser.add_argument("--version", default=__version__, help="Version string for Velopack (default: package version)")
    parser.add_argument("--output-dir", default="Releases", help="Output directory for Velopack release artifacts")
    args = parser.parse_args()

    spec = ROOT / "packaging" / "rapidfoam_studio.spec"
    _run([sys.executable, "-m", "PyInstaller", "--clean", "--noconfirm", str(spec)])

    dist_dir = ROOT / "dist" / "RapidFOAM-Studio"
    if not dist_dir.is_dir():
        raise SystemExit(f"Expected PyInstaller output directory not found: {dist_dir}")
    print(f"Built standalone bundle: {dist_dir}")

    main_exe = "RapidFOAM-Studio.exe" if sys.platform == "win32" else "RapidFOAM-Studio"
    exe_path = dist_dir / main_exe
    with tempfile.TemporaryDirectory(prefix="rapidfoam_smoke_") as tmp:
        proc = subprocess.run([str(exe_path), "--smoke-test", "--data-dir", tmp, "--port", "0"], cwd=ROOT)
        smoke_log = Path(tmp) / "smoke_test.log"
        if proc.returncode != 0:
            detail = (
                smoke_log.read_text(encoding="utf-8", errors="replace").strip()
                if smoke_log.is_file()
                else "(no log)"
            )
            raise SystemExit(f"Smoke test exited with code {proc.returncode}: {detail}")
    print("Smoke test passed (frozen server started, paramiko loaded, seeded config.json, served UI).")

    if not args.pack:
        return

    vpk = shutil.which("vpk")
    if not vpk:
        raise SystemExit("Velopack CLI `vpk` not found on PATH. Install via: dotnet tool install -g vpk")

    out_dir = ROOT / args.output_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    icon = ROOT / "packaging" / ("icon.ico" if sys.platform == "win32" else "icon.png")

    cmd = [
        vpk,
        "pack",
        "--packId", "RapidFOAMStudio",
        "--packTitle", "RapidFOAM Studio",
        "--packAuthors", "Tadtapong Chuenchumsaeng",
        "--packVersion", args.version.lstrip("v"),
        "--packDir", str(dist_dir),
        "--mainExe", main_exe,
        "--outputDir", str(out_dir),
    ]
    if icon.is_file():
        cmd += ["--icon", str(icon)]
    _run(cmd)
    _write_sha256(out_dir)
    print(f"Velopack release artifacts written to: {out_dir}")


if __name__ == "__main__":
    main()
