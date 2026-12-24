"""Build a transparent, source-based .app and ZIP on any host.

A native flat .pkg can additionally be built using the macOS-only pkgbuild
utility. This script does not claim to sign or notarise the app.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse
import plistlib
import shutil
import zipfile

ROOT = Path(__file__).resolve().parents[1]
MAC = ROOT / "macos"
APP_NAME = "Live Plot Studio"
VERSION = "0.1.1"
IDENTIFIER = "com.gwb2025.liveplotstudio"


def _copy_executable(source, destination):
    shutil.copyfile(source, destination)
    destination.chmod(0o755)


def build_bundle(directory):
    """Create a new .app containing only allowlisted runtime source files."""
    app = Path(directory) / f"{APP_NAME}.app"
    contents = app / "Contents"
    resources = contents / "Resources"
    bin_dir = contents / "MacOS"
    resources.mkdir(parents=True)
    bin_dir.mkdir()
    info = {
        "CFBundleDevelopmentRegion": "en-GB",
        "CFBundleDisplayName": APP_NAME,
        "CFBundleName": APP_NAME,
        "CFBundleExecutable": "LivePlotStudio",
        "CFBundleIdentifier": IDENTIFIER,
        "CFBundlePackageType": "APPL",
        "CFBundleInfoDictionaryVersion": "6.0",
        "CFBundleShortVersionString": VERSION,
        "CFBundleVersion": VERSION,
        "LSMinimumSystemVersion": "12.0",
        "LSApplicationCategoryType": "public.app-category.graphics-design",
        "LSUIElement": True,
        "NSHumanReadableCopyright": "Copyright © 2026 Gordon Brindle",
    }
    (contents / "Info.plist").write_bytes(plistlib.dumps(info))
    _copy_executable(MAC / "LivePlotStudio", bin_dir / "LivePlotStudio")
    _copy_executable(MAC / "Launch-Live-Plot-Studio.command",
                     resources / "Launch-Live-Plot-Studio.command")
    for folder, filenames in {
        "liveplot": ["__init__.py", "engine.py", "drivers.py", "server.py"],
        "web": ["index.html", "app.js", "style.css"],
    }.items():
        (resources / folder).mkdir()
        for filename in filenames:
            shutil.copyfile(ROOT / folder / filename, resources / folder / filename)
    return app


def build_zip(directory):
    """Bundle the app, installer and instructions; preserve executable bits."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"Live-Plot-Studio-{VERSION}-macOS-Installer.zip"
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        build_bundle(root)
        _copy_executable(MAC / "Install-Live-Plot-Studio.command",
                         root / "Install-Live-Plot-Studio.command")
        shutil.copyfile(MAC / "README-Install.txt", root / "README-Install.txt")
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for f in sorted(root.rglob("*")):
                if f.is_file():
                    archive.write(f, f.relative_to(root))
        with zipfile.ZipFile(path) as archive:
            if archive.testzip():
                raise RuntimeError("Installer archive failed integrity check.")
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    parser.add_argument("--bundle-only", action="store_true")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    result = build_bundle(args.output) if args.bundle_only else build_zip(args.output)
    print(result.resolve())


if __name__ == "__main__":
    main()
