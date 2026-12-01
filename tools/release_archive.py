from argparse import ArgumentParser
import os
import platform
from pathlib import Path
import shutil
from subprocess import run
import sys
from tempfile import TemporaryDirectory


def main():
    parser = ArgumentParser(description="Verify a relocated build and create a release archive.")
    targets = {
        "linux": ("linux-x64", "GX Studio"),
        "win32": ("windows-x64", "GX Studio.exe"),
        "darwin": (
            {"arm64": "macos-arm64", "x86_64": "macos-x64"}.get(platform.machine()),
            "GX Studio.app/Contents/MacOS/GX Studio",
        ),
    }
    parser.add_argument("target", choices=("linux-x64", "windows-x64", "macos-arm64", "macos-x64"))
    parser.add_argument("version")
    args = parser.parse_args()
    target, launcher = targets.get(sys.platform, (None, None))
    if args.target != target:
        parser.error("Run the release archive tool on the target OS and architecture.")
    directory = Path("dist").resolve()
    portable = directory / "GX Studio"
    with TemporaryDirectory(prefix="GX Studio test ñ ") as temporary:
        relocated = Path(temporary) / portable.name
        shutil.copytree(portable, relocated, symlinks=True)
        run([str(relocated / launcher), "--check-startup"], cwd=temporary, timeout=45, check=True,
            env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
    basename = directory / f"gx-studio-{args.version}-{args.target}"
    shutil.make_archive(str(basename), "gztar",
                        root_dir=directory, base_dir=portable.name)


if __name__ == "__main__":
    main()
