"""Persistent, transactional WLD draft revisions."""

from contextlib import closing
from hashlib import sha256
from pathlib import Path
from tempfile import mkdtemp
from sqlite3 import connect
from zlib import compress, decompress

from .install import create_file, replace_file
from .wld import WorldLayout


class WorldDraft:
    def __init__(self, folder, source, original, new_file):
        key = sha256(str(source.resolve()).encode() + b"\0" + (b"new" if new_file else original.raw))
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path = Path(folder) / f"{source.stem}-{key.hexdigest()[:24]}.sqlite"
        with closing(connect(self.path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS revision (id INTEGER PRIMARY KEY, layout BLOB NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS cursor (singleton INTEGER PRIMARY KEY CHECK(singleton = 1), id INTEGER)")
            payload = compress(original.raw, 1)
            db.execute("INSERT OR IGNORE INTO revision VALUES (0, ?)", (payload,))
            db.execute("INSERT OR IGNORE INTO cursor VALUES (1, 0)")
            if new_file:
                db.execute("UPDATE revision SET layout = ? WHERE id = 0 AND NOT EXISTS "
                           "(SELECT 1 FROM revision WHERE id > 0)", (payload,))

    def current(self):
        with closing(connect(self.path)) as db:
            row = db.execute("SELECT layout FROM revision JOIN cursor USING (id)").fetchone()
        return WorldLayout(decompress(row[0]))

    def append(self, data):
        payload = compress(data.raw, 1)
        with closing(connect(self.path, isolation_level="IMMEDIATE")) as db, db:
            db.execute("DELETE FROM revision WHERE id > (SELECT id FROM cursor)")
            db.execute("INSERT INTO revision SELECT id + 1, ? FROM cursor", (payload,))
            db.execute("UPDATE cursor SET id = id + 1")

    def has_edits(self):
        with closing(connect(self.path)) as db:
            return bool(db.execute("SELECT EXISTS(SELECT 1 FROM revision WHERE id > 0)").fetchone()[0])

    def discard(self):
        with closing(connect(self.path, isolation_level="IMMEDIATE")) as db, db:
            db.execute("UPDATE cursor SET id = 0")
            db.execute("DELETE FROM revision WHERE id > 0")

    def move(self, direction):
        with closing(connect(self.path, isolation_level="IMMEDIATE")) as db, db:
            moved = db.execute(
                "UPDATE cursor SET id = id + ? WHERE EXISTS(SELECT 1 FROM revision WHERE revision.id = cursor.id + ?)",
                (direction, direction),
            ).rowcount
            if not moved:
                return None
            raw = db.execute("SELECT layout FROM revision JOIN cursor USING (id)").fetchone()[0]
            return WorldLayout(decompress(raw))


def install_world_draft(source, original, data, new_file, backup_root, draft=None):
    if new_file:
        if source.exists():
            raise FileExistsError(source)
    elif source.read_bytes() != original.raw:
        raise ValueError("The WLD changed on disk. Your draft is still saved.")
    backup_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    folder = Path(mkdtemp(prefix=f"WLD-{source.stem}-", dir=backup_root))
    previous, installed = folder / "previous", folder / "installed"
    if not new_file:
        previous.mkdir()
        create_file(previous / source.name, original.raw)
    installed.mkdir()
    create_file(installed / source.name, data.raw)
    if draft is not None:
        with closing(connect(draft.path)) as history, closing(connect(folder / "history.sqlite")) as copy:
            history.backup(copy)
        with closing(connect(folder / "history.sqlite")) as copy:
            if copy.execute("PRAGMA quick_check").fetchone() != ("ok",):
                raise ValueError(f"Draft backup could not be verified: {folder}")
    if (installed / source.name).read_bytes() != data.raw:
        raise ValueError(f"Installation backup could not be verified: {folder}")
    if new_file:
        create_file(source, data.raw)
    else:
        if (previous / source.name).read_bytes() != original.raw or source.read_bytes() != original.raw:
            raise ValueError(f"Original layout changed during backup: {folder}")
        replace_file(source, data.raw)
    saved = WorldLayout.open(source)
    if saved.raw != data.raw:
        raise ValueError(f"Installed WLD could not be verified: {folder}")
    return saved, folder
