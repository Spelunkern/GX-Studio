"""Install Universal 2 wheels for dependencies shipped as separate slices."""
from argparse import ArgumentParser
from pathlib import Path
from subprocess import run
import sys
from tempfile import TemporaryDirectory


def main():
    parser = ArgumentParser(description=__doc__)
    if sys.platform != "darwin" or sys.version_info[:2] != (3, 12):
        parser.error("Use a Universal 2 Python 3.12 installation on macOS.")
    parser.parse_args()
    run(["lipo", sys.executable, "-verify_arch", "arm64", "x86_64"], check=True)
    pins = (Path(__file__).with_name("release-requirements.txt")).read_text().splitlines()
    # Matching Accelerate builds avoid mixing NumPy's older OpenBLAS wheels.
    platforms = {
        "numpy": ("macosx_14_0_arm64", "macosx_14_0_x86_64"),
        "pillow": ("macosx_11_0_arm64", "macosx_10_13_x86_64"),
        "psutil": ("macosx_11_0_arm64", "macosx_10_9_x86_64"),
    }
    pip = [sys.executable, "-m", "pip"]
    with TemporaryDirectory(prefix="gx-universal-wheels-") as temporary:
        root = Path(temporary)
        fused = root / "universal2"
        for requirement in pins:
            package = requirement.split("==", 1)[0].lower()
            if package not in platforms:
                continue
            slices = []
            for target in platforms[package]:
                directory = root / target / package
                run([*pip, "download", "--no-deps", "--only-binary=:all:",
                     "--platform", target, "--dest", str(directory), requirement], check=True)
                wheel, = directory.glob("*.whl")
                slices.append(str(wheel))
            run([sys.executable, "-m", "delocate.cmd.delocate_merge",
                 "-w", str(fused), *slices], check=True)
        wheels = sorted(fused.glob("*universal2.whl"))
        if len(wheels) != len(platforms):
            raise RuntimeError("Expected one Universal 2 wheel for each split dependency.")
        run([*pip, "install", "--no-deps", "--force-reinstall", *map(str, wheels)], check=True)


if __name__ == "__main__":
    main()
