from argparse import ArgumentParser
import os
from pathlib import Path
import shutil
from subprocess import run
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile


def main():
    parser = ArgumentParser(description="Verify a relocated build and create a release archive.")
    targets = {
        "linux": ("linux-x64", "GX Studio"),
        "win32": ("windows-x64", "GX Studio.exe"),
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
        run(command, cwd=temporary, timeout=60, check=True,
            env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
    basename = directory / f"gx-studio-{args.version}-{args.target}"
    shutil.make_archive(str(basename), "zip",
                        root_dir=directory, base_dir=portable.name)
    # The distributed file is the ZIP: check that its extracted copy also starts.
    with TemporaryDirectory(prefix="GX Studio zip ") as temporary:
        with ZipFile(f"{basename}.zip") as archive:
            archive.extractall(temporary)
            for info in archive.infolist():
                if mode := info.external_attr >> 16 & 0o777:
                    (Path(temporary) / info.filename).chmod(mode)
        run([str(Path(temporary) / portable.name / launcher), "--check-startup"], cwd=temporary,
            timeout=45, check=True, env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})


if __name__ == "__main__":
    main()
