from argparse import ArgumentParser
import os
from pathlib import Path
import shutil
from subprocess import run
import sys
from tempfile import TemporaryDirectory


# Mach-O headers for thin and fat binaries in either byte order.
MACH_O_MAGIC = {b"\xfe\xed\xfa\xce", b"\xce\xfa\xed\xfe", b"\xfe\xed\xfa\xcf",
                b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca",
                b"\xca\xfe\xba\xbf", b"\xbf\xba\xfe\xca"}


def verify_universal(app: Path):
    for path in app.rglob("*"):
        if not path.is_file() or path.is_symlink():
            continue
        with path.open("rb") as file:
            is_macho = file.read(4) in MACH_O_MAGIC
        if is_macho:
            run(["lipo", str(path), "-verify_arch", "arm64", "x86_64"], check=True)
    run(["codesign", "--verify", "--deep", "--strict", str(app)], check=True)


def main():
    parser = ArgumentParser(description="Verify a relocated build and create a release archive.")
    targets = {
        "linux": ("linux-x64", "GX Studio"),
        "win32": ("windows-x64", "GX Studio.exe"),
        "darwin": ("macos-universal2", "GX Studio.app/Contents/MacOS/GX Studio"),
    }
    parser.add_argument("target", choices=[target for target, _ in targets.values()])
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
        command = [str(relocated / launcher), "--check-startup"]
        launches = [command]
        if sys.platform == "darwin":
            verify_universal(relocated / "GX Studio.app")
            launches = [["arch", f"-{arch}", *command] for arch in ("arm64", "x86_64")]
        for launch in launches:
            run(launch, cwd=temporary, timeout=60, check=True,
                env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
    basename = directory / f"gx-studio-{args.version}-{args.target}"
    shutil.make_archive(str(basename), "gztar",
                        root_dir=directory, base_dir=portable.name)


if __name__ == "__main__":
    main()
