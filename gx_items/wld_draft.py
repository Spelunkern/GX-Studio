"""Persistent, transactional WLD draft revisions."""

from base64 import b64decode, b64encode
from contextlib import closing
from hashlib import sha256
from json import dumps, loads
from pathlib import Path
from tempfile import mkdtemp
from sqlite3 import connect
from zlib import compress, decompress

from .appmessage import appmessage
from .equipment_models import ModelAssets
from .install import create_file, replace_file, sync_folder
from .svmap import ServerMap
from .wld import WorldLayout
from .wld_terrain import mask_directory


def decode_revision(row):
    raw, encoded, path, digest, packed = row
    masks = {} if encoded is None else {
        name: (digest, b64decode(payload)) for name, (digest, payload) in loads(decompress(encoded)).items()
    }
    return WorldLayout(decompress(raw), masks, (Path(path), digest, decompress(packed)) if packed is not None else None)


CURRENT = "SELECT layout, terrain.payload, server.path, server.digest, server.payload FROM revision " \
          "JOIN cursor USING (id) LEFT JOIN terrain USING (id) LEFT JOIN server USING (id)"


class WorldDraft:
    def __init__(self, folder, source, original, new_file):
        key = sha256(str(source.resolve()).encode() + b"\0" + (b"new" if new_file else original.raw))
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path = Path(folder) / f"{source.stem}-{key.hexdigest()[:24]}.sqlite"
        with closing(connect(self.path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS revision (id INTEGER PRIMARY KEY, layout BLOB NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS terrain (id INTEGER PRIMARY KEY, payload BLOB NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS server (id INTEGER PRIMARY KEY, path TEXT, digest TEXT, payload BLOB)")
            db.execute("CREATE TABLE IF NOT EXISTS cursor (singleton INTEGER PRIMARY KEY CHECK(singleton = 1), id INTEGER)")
            payload = compress(original.raw, 1)
            db.execute("INSERT OR IGNORE INTO revision VALUES (0, ?)", (payload,))
            db.execute("INSERT OR IGNORE INTO cursor VALUES (1, 0)")
            if new_file:
                db.execute("UPDATE revision SET layout = ? WHERE id = 0 AND NOT EXISTS "
                           "(SELECT 1 FROM revision WHERE id > 0)", (payload,))

    def current(self):
        with closing(connect(self.path)) as db:
            row = db.execute(CURRENT).fetchone()
        return decode_revision(row)

    def append(self, data):
        payload = compress(data.raw, 1)
        with closing(connect(self.path, isolation_level="IMMEDIATE")) as db, db:
            db.execute("DELETE FROM revision WHERE id > (SELECT id FROM cursor)")
            db.execute("DELETE FROM terrain WHERE id > (SELECT id FROM cursor)")
            db.execute("DELETE FROM server WHERE id > (SELECT id FROM cursor)")
            db.execute("INSERT INTO revision SELECT id + 1, ? FROM cursor", (payload,))
            db.execute("UPDATE cursor SET id = id + 1")
            if data.server_edit is not None:
                path, digest, raw = data.server_edit
                db.execute("INSERT INTO server SELECT id, ?, ?, ? FROM cursor", (str(path), digest, compress(raw, 1)))
            if data.terrain_masks:
                encoded = {name: (digest, b64encode(raw).decode()) for name, (digest, raw) in data.terrain_masks.items()}
                db.execute("INSERT INTO terrain SELECT id, ? FROM cursor", (compress(dumps(encoded).encode(), 1),))

    def has_edits(self):
        with closing(connect(self.path)) as db:
            return bool(db.execute("SELECT EXISTS(SELECT 1 FROM revision WHERE id > 0)").fetchone()[0])

    def discard(self):
        with closing(connect(self.path, isolation_level="IMMEDIATE")) as db, db:
            db.execute("UPDATE cursor SET id = 0")
            db.execute("DELETE FROM revision WHERE id > 0")
            db.execute("DELETE FROM terrain WHERE id > 0")
            db.execute("DELETE FROM server WHERE id > 0")

    def move(self, direction):
        with closing(connect(self.path, isolation_level="IMMEDIATE")) as db, db:
            moved = db.execute(
                "UPDATE cursor SET id = id + ? WHERE EXISTS(SELECT 1 FROM revision WHERE revision.id = cursor.id + ?)",
                (direction, direction),
            ).rowcount
            if not moved:
                return None
            return decode_revision(db.execute(CURRENT).fetchone())


def read_existing(path):
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def recover_world_draft(source, backup_root):
    """Roll back an interrupted install before writing another revision."""
    for marker in backup_root.glob("WLD-*/world-pending.json"):
        transaction = loads(marker.read_bytes())
        if Path(transaction["source"]).resolve() != source.resolve():
            continue
        folder = marker.parent
        files = []
        for name in transaction["masks"] + [None]:
            if name is None:
                target, relative = source, Path(source.name)
            elif Path(name).name == name and name.lower().endswith(".dds"):
                target, relative = mask_directory(source) / name, Path("terrain") / name
            else:
                raise ValueError(appmessage("invalid_terrain_recovery_record_0", f'{marker}'))
            before = read_existing(folder / "previous" / relative)
            after = (folder / "installed" / relative).read_bytes()
            current = read_existing(target)
            if current not in (before, after):
                raise ValueError(appmessage("0_changed_during_an_interrupted_install_backups_1", f'{target.name}', f'{folder}'))
            files.append((target, before, after))
        if transaction.get("server"):
            target = Path(transaction["server"])
            relative = server_map_backup(source, target)
            before = (folder / "previous" / relative).read_bytes()
            after = (folder / "installed" / relative).read_bytes()
            if read_existing(target) not in (before, after):
                raise ValueError(appmessage("0_changed_during_an_interrupted_install_backups_1", f'{target.name}', f'{folder}'))
            files.insert(0, (target, before, after))
        rollback_world_files(files)
        marker.rename(folder / "world-rolled-back.json")
        sync_folder(folder)


def rollback_world_files(files):
    for target, old, new in reversed(files):
        if read_existing(target) != new:
            continue
        if old is None:
            target.unlink()
            sync_folder(target.parent)
        elif old != new:
            replace_file(target, old)


def install_world_draft(source, original, data, new_file, backup_root, draft=None):
    backup_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(connect(backup_root / ".world-install.sqlite", timeout=5)) as lock, lock:
        lock.execute("BEGIN IMMEDIATE")
        recover_world_draft(source, backup_root)
        return write_world_draft(source, original, data, new_file, backup_root, draft)


def server_map_backup(source, target):
    if not target.is_absolute() or target.name.casefold() != f"{source.stem}.svmap".casefold():
        raise ValueError(appmessage("the_server_map_filename_must_match_the_wld_map"))
    return Path("server") / target.name


def write_world_draft(source, original, data, new_file, backup_root, draft=None):
    before = None if new_file else original.raw
    if read_existing(source) != before:
        raise ValueError(appmessage("the_wld_changed_on_disk_your_draft_is_still"))
    previous_files = [(source, before, data.raw, Path(source.name))]
    server = None
    if data.server_edit is not None:
        server, digest, raw = data.server_edit
        relative = server_map_backup(source, server)
        old = read_existing(server)
        if old is None or sha256(old).hexdigest() != digest:
            raise ValueError(appmessage("the_svmap_changed_on_disk_your_draft_is_still"))
        old_portals, new_portals = ServerMap.read(old).portals, ServerMap.read(raw).portals
        old_section, new_section = original.sections["Portals"], data.sections["Portals"]
        client_changed = original.raw[old_section.start:old_section.end] != data.raw[new_section.start:new_section.end]
        if (client_changed or old_portals != new_portals) and len(new_portals) != new_section.count:
            raise ValueError(appmessage("the_wld_and_svmap_portal_counts_must_match"))
        previous_files.append((server, old, raw, relative))
    destination = mask_directory(source)
    for name, (digest, raw) in data.terrain_masks.items():
        if Path(name).name != name or not name.lower().endswith(".dds"):
            raise ValueError(appmessage("invalid_terrain_mask_filename"))
        target = destination / name
        found = ModelAssets(destination).resolve(name)
        if found is not None and found.name != name:
            raise ValueError(appmessage("0_changed_case_on_disk_your_draft_is_still", f'{name}'))
        old = read_existing(target)
        if (sha256(old).hexdigest() if old is not None else None) != digest:
            raise ValueError(appmessage("0_changed_on_disk_your_draft_is_still_saved", f'{target.name}'))
        previous_files.append((target, old, raw, Path("terrain") / name))

    folder = Path(mkdtemp(prefix=f"WLD-{source.stem}-", dir=backup_root))
    for _, old, new, relative in previous_files:
        for version, raw in (("previous", old), ("installed", new)):
            if raw is None:
                continue
            path = folder / version / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            create_file(path, raw)
            if path.read_bytes() != raw:
                raise ValueError(appmessage("installation_backup_could_not_be_verified_0", f'{folder}'))
    if draft is not None:
        with closing(connect(draft.path)) as history, closing(connect(folder / "history.sqlite")) as copy:
            history.backup(copy)
        with closing(connect(folder / "history.sqlite")) as copy:
            if copy.execute("PRAGMA quick_check").fetchone() != ("ok",):
                raise ValueError(appmessage("draft_backup_could_not_be_verified_0", f'{folder}'))
    if any(read_existing(target) != old for target, old, _, _ in previous_files):
        raise ValueError(appmessage("world_assets_changed_during_backup_0", f'{folder}'))
    pending = folder / "world-pending.json"
    create_file(pending, dumps({"source": str(source.resolve()), "masks": list(data.terrain_masks),
                                "server": str(server) if server else None}).encode())
    written = []
    try:
        # Install server and terrain companions first. WLD publication is the final write.
        for target, old, new, _ in previous_files[1:] + previous_files[:1]:
            target.parent.mkdir(parents=True, exist_ok=True)
            written.append((target, old, new))
            if old is None:
                create_file(target, new)
            else:
                replace_file(target, new)
        if any(read_existing(target) != new for target, _, new in written):
            raise ValueError(appmessage("the_installed_map_files_failed_verification"))
        saved = WorldLayout.open(source)
        pending.rename(folder / "world-install.json")
        sync_folder(folder)
        return saved, folder
    except (OSError, ValueError):
        rollback_world_files(written)
        marker = pending if pending.exists() else folder / "world-install.json"
        if marker.exists():
            marker.rename(folder / "world-rolled-back.json")
            sync_folder(folder)
        raise
