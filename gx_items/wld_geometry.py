"""Bake one WLD and SVMAP snapshot through the native GX server tool."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from .wld_portals import matching_svmap


def geometry_builder(server_folder, configured=""):
    """Prefer explicit native tooling, with a development checkout fallback."""
    roots = [Path.cwd(), Path(__file__).resolve().parents[1],
             Path.home() / "src" / "shaiya-go-client"]
    if server_folder:
        roots.insert(0, Path(server_folder))
    candidates = [os.environ.get("GX_STUDIO_MAPBUILD"), configured, shutil.which("gx_mapbuild")]
    suffix = ".exe" if os.name == "nt" else ""
    for root in roots:
        candidates.extend(root / folder / f"gx_mapbuild{suffix}" for folder in ("tools", "build", "work/mapbuild"))
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return Path(candidate).resolve()
    for root in roots:
        script = root / "server" / "tools" / "mapbuild" / "generate.py"
        if script.is_file():
            return script.resolve()
    return None


def geometry_map_id(source):
    stem = source.stem
    if not (stem.isascii() and stem.isdecimal() and len(stem) <= 5 and int(stem) <= 65535):
        raise ValueError("The WLD needs a numeric GX map ID.")
    return int(stem)


def geometry_inputs(source, layout, server_data):
    map_id = geometry_map_id(source)
    if layout.server_edit is not None:
        server, _, raw = layout.server_edit
        if geometry_map_id(server) != map_id:
            raise ValueError("The SVMAP draft does not match this WLD.")
    else:
        server = matching_svmap(source, server_data)
        if server is None:
            raise ValueError(f"Provide {map_id}.svmap beside the WLD or in the GX Server workspace maps folder.")
        raw = server.read_bytes()
    return map_id, layout.raw, raw


def run_mapbuild(builder, data, output, map_id, wld, svmap, dungeon_structure):
    env = dict(os.environ)
    if builder.suffix == ".py":
        python = shutil.which("python3") if getattr(sys, "frozen", False) else sys.executable
        if not python:
            raise ValueError("The source map builder needs Python 3. Select a native gx_mapbuild instead.")
        command, prefix = [python, str(builder)], "--"
    else:
        command, prefix = [str(builder)], "-"
        suffix = builder.suffix if builder.suffix == ".exe" else ""
        helper = builder.with_name(f"gx_recast_baker{suffix}")
        if helper.is_file() and not env.get("GX_RECAST_BAKER"):
            env["GX_RECAST_BAKER"] = str(helper)
    for flag, value in (("data", data), ("output", output), ("maps", map_id), ("wld", wld), ("svmap", svmap)):
        command.extend((prefix + flag, str(value)))
    if dungeon_structure:
        command.append(prefix + "mob-dungeons-only")
    try:
        result = subprocess.run(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                check=False, text=True, encoding="utf-8", errors="replace", timeout=900)
    except subprocess.TimeoutExpired as error:
        raise ValueError("GX map builder timed out.") from error
    if result.returncode:
        detail = "\n".join(result.stdout.strip().splitlines()[-10:])
        raise ValueError(f"GX map builder exited with code {result.returncode}.\n{detail}")


def verify_geometry(folder, map_id, wld_digest, svmap_digest=None):
    manifest = json.loads((folder / f"{map_id}.manifest.json").read_bytes())
    if manifest.get("map_id") != map_id or not manifest.get("player_physics"):
        raise ValueError("The builder did not produce a complete GX player physics generation.")
    sources = manifest["sources"]
    if sources.get(f"world/{map_id}.wld") != wld_digest or (
        svmap_digest is not None and sources.get(f"server/maps/{map_id}.svmap") != svmap_digest
    ):
        raise ValueError("Exported geometry does not match the selected map snapshots.")
    for ext in ("gxnav", "gxcol", "gxphysics"):
        name = f"{map_id}.{ext}"
        with (folder / name).open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if digest != manifest["files"].get(name):
            raise ValueError(f"Geometry hash mismatch: {name}")
    if map_id not in json.loads((folder / "catalog.json").read_bytes())["maps"]:
        raise ValueError(f"The geometry catalog is missing map {map_id}.")


def export_geometry(builder, data, destination, inputs, dungeon, server_data=None):
    map_id, wld_raw, svmap_raw = inputs
    if destination.exists():
        raise ValueError(f"The export destination already exists: {destination}")
    with TemporaryDirectory(prefix=".gx-geometry-", dir=destination.parent) as temp:
        stage = Path(temp)
        wld, svmap = stage / f"{map_id}.wld", stage / f"{map_id}.svmap"
        wld.write_bytes(wld_raw)
        svmap.write_bytes(svmap_raw)
        output = stage / "geometry"
        output.mkdir()
        # Merge the selected map using the native catalog writer. Other map
        # artifacts remain in the installed catalog and are not copied.
        borrowed = []
        for relative in (Path(), Path("mob-dungeons")) if dungeon else (Path(),):
            catalog = server_data / "geometry" / relative / "catalog.json" if server_data else None
            if catalog and catalog.is_file():
                target = output / relative
                target.mkdir(exist_ok=True)
                catalog_bytes = catalog.read_bytes()
                (target / "catalog.json").write_bytes(catalog_bytes)
                for existing_id in json.loads(catalog_bytes)["maps"]:
                    if type(existing_id) is not int or not 0 <= existing_id <= 65535:
                        raise ValueError("The existing server geometry catalog has an invalid map ID.")
                    if existing_id != map_id:
                        name = f"{existing_id}.manifest.json"
                        shutil.copyfile(catalog.parent / name, target / name)
                        borrowed.append(target / name)
        run_mapbuild(builder, data, output, map_id, wld, svmap, False)
        wld_digest = hashlib.sha256(wld_raw).hexdigest()
        verify_geometry(output, map_id, wld_digest, hashlib.sha256(svmap_raw).hexdigest())
        if dungeon:
            run_mapbuild(builder, data, output, map_id, wld, svmap, True)
            verify_geometry(output / "mob-dungeons", map_id, wld_digest)
        for manifest in borrowed:
            manifest.unlink()
        if destination.exists():
            raise ValueError(f"The export destination already exists: {destination}")
        output.rename(destination)
    return destination
