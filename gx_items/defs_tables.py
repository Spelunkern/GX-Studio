"""Status, experience and class-progression tables of the GX server.

Three small numeric tables share one editor: PS_GameDefs_StatusDefs (base HP/SP/MP by
level and class), PS_GameDefs_ExpDefs (cumulative experience per level) and
PS_GameDefs_ClassStats (starting attributes and per-level gains by race and class).
The rules mirror what GX World checks when it loads them at startup.
"""

from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from sqlite3 import connect
from tempfile import mkdtemp

from .appmessage import Message, appmessage
from .install import backup_sqlite, sync_folder
from .workspace import assert_safe_table, quote, read_database

RACES = (Message("human"), Message("elf"), Message("deatheater"), Message("vail"))
JOBS = (Message("fighter_warrior"), Message("defender_guardian"), Message("ranger_assassin"), Message("archer_hunter"), Message("mage_pagan"), Message("priest_oracle"))


@dataclass(frozen=True)
class Column:
    name: str
    label: str
    low: int = 0
    high: int = 2**31 - 1
    key: bool = False  # shown read-only; identifies the row
    names: tuple = ()  # optional labels for a small enumeration


@dataclass(frozen=True)
class Spec:
    table: str
    title: str
    info: str
    columns: tuple
    order: str
    group: str = ""  # column used by the filter box
    group_names: tuple = ()
    grows: bool = False  # rows can be appended/removed at the end of a group
    hidden: tuple = ()  # stored columns the editor keeps but does not show

    @property
    def stored(self):
        return tuple(c.name for c in self.columns) if not self.hidden else self.hidden + tuple(c.name for c in self.columns)

    def index(self, name):
        return [c.name for c in self.columns].index(name)


STATUS = Spec(
    "PS_GameDefs_StatusDefs", Message("status_defs"),
    Message("base_maximum_hp_sp_and_mp_for_each_class"),
    (Column("Level", Message("level"), 1, 65535, key=True), Column("Job", Message("class"), 0, 5, key=True, names=JOBS),
     Column("HP", Message("hp")), Column("SP", Message("sp")), Column("MP", Message("mp"))),
    "RowID", group="Job", group_names=JOBS, grows=True, hidden=("RowID",))
EXP = Spec(
    "PS_GameDefs_ExpDefs", Message("experience_defs"),
    Message("cumulative_experience_needed_to_leave_each_level_the_last"),
    (Column("Level", Message("level"), 1, 65535, key=True), Column("Exp", Message("experience"), 1, 4294967295)),
    "Level", grows=True)
CLASS = Spec(
    "PS_GameDefs_ClassStats", Message("class_stats"),
    Message("starting_attributes_including_the_racial_bonus_automatic_gains_per"),
    (Column("Race", Message("race_2"), 0, 3, key=True, names=RACES), Column("Job", Message("class"), 0, 5, key=True, names=JOBS),
     *(Column(f"Base{s}", f"Base {s}", 0, 32767) for s in ("Str", "Dex", "Rec", "Int", "Wis", "Luc")),
     *(Column(f"Level{s}", f"{s} / level", 0, 32767) for s in ("Str", "Dex", "Rec", "Int", "Wis", "Luc")),
     Column("StatPointsPerLevel", Message("stat_points"), 0, 32767), Column("SkillPointsPerLevel", Message("skill_points"), 0, 32767)),
    "Race, Job")
SPECS = {"status": STATUS, "exp": EXP, "class": CLASS}


def read_rows(path, spec):
    with closing(read_database(path)) as database:
        if not database.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name=? COLLATE NOCASE",
                                (spec.table,)).fetchone():
            raise ValueError(appmessage("the_database_has_no_0_table", f'{spec.table}'))
        columns = ", ".join(quote(n) for n in spec.stored)
        return [tuple(int(v) for v in r) for r in database.execute(
            f"SELECT {columns} FROM {quote(spec.table)} ORDER BY {spec.order}")]


def check_rows(spec, rows):
    """Raise ValueError unless the rows would load in GX World."""
    skip = len(spec.hidden)
    for row in rows:
        if len(row) != len(spec.stored):
            raise ValueError(appmessage("0_malformed_row", f'{spec.title}'))
        for column, value in zip(spec.columns, row[skip:]):
            if not column.low <= value <= column.high:
                raise ValueError(appmessage("0_1_2_is_outside_3_4", f'{spec.title}', f'{column.label}', f'{value}', f'{column.low}', f'{column.high}'))
    keys = [tuple(r[skip + i] for i, c in enumerate(spec.columns) if c.key) for r in rows]
    if len(set(keys)) != len(keys):
        raise ValueError(appmessage("0_duplicate_rows", f'{spec.title}'))
    if spec is EXP:
        previous = [0, 0]
        for n, (level, exp) in enumerate(rows, 1):
            if level != n:
                raise ValueError(appmessage("experience_levels_must_be_consecutive_from_1"))
            if exp < previous[1] or (level > 2 and previous[1] == previous[0]):
                raise ValueError(appmessage("experience_at_level_0_must_not_fall_and_may", f'{level}'))
            previous = [previous[1], exp]
        if not rows:
            raise ValueError(appmessage("the_experience_table_cannot_be_empty"))
    if spec is STATUS:
        for job in {r[2] for r in rows}:
            levels = sorted(r[1] for r in rows if r[2] == job)
            if levels != list(range(1, len(levels) + 1)):
                raise ValueError(appmessage("0_levels_must_be_consecutive_from_1", f'{JOBS[job]}'))
    if spec is CLASS and not rows:
        raise ValueError(appmessage("the_class_table_cannot_be_empty"))


def save_rows(path, spec, baseline, edited, backup_root):
    """Replace the table with the edited rows, atomically, after a backup and a concurrency check."""
    if list(baseline) == list(edited):
        raise ValueError(appmessage("no_0_edits_to_save", f'{spec.title}'))
    check_rows(spec, edited)
    path = path.resolve(strict=True)
    columns = ", ".join(quote(n) for n in spec.stored)

    def current(database):
        return [tuple(int(v) for v in r) for r in database.execute(
            f"SELECT {columns} FROM {quote(spec.table)} ORDER BY {spec.order}")]

    with closing(connect(path.as_uri() + "?mode=rw", uri=True, timeout=5)) as database, database:
        database.execute("PRAGMA trusted_schema=OFF")
        database.execute("PRAGMA synchronous=FULL")
        database.execute("BEGIN IMMEDIATE")
        assert_safe_table(database, spec.table)
        stored = current(database)
        if stored != list(baseline):
            raise ValueError(appmessage("0_changed_in_sqlite_reload_it_and_apply_your", f'{spec.title}'))
        backup_root.mkdir(mode=0o700, parents=True, exist_ok=True)
        folder = Path(mkdtemp(prefix=datetime.now().strftime("%Y%m%d-%H%M%S-") + spec.title.replace(" ", "") + "-",
                              dir=backup_root))
        backup_sqlite(path, folder / "rapture.sqlite", lambda copy: current(copy) == stored)
        sync_folder(folder)
        sync_folder(backup_root)
        database.execute(f"DELETE FROM {quote(spec.table)}")
        marks = ", ".join("?" * len(spec.stored))
        for row in edited:
            database.execute(f"INSERT INTO {quote(spec.table)}({columns}) VALUES({marks})", row)
        if [r[len(spec.hidden):] for r in current(database)] != [r[len(spec.hidden):] for r in edited]:
            raise ValueError(appmessage("could_not_save_0", f'{spec.title}'))
    return folder, read_rows(path, spec)


def apply_per_level(rows, jobs, rules):
    """Set stat = start + step * (level - 1) on every level of the given classes.

    rules maps a Status column name (HP, SP, MP) to (start, step). Returns the new rows;
    raises ValueError when a result leaves the column's range.
    """
    names = [c.name for c in STATUS.columns]
    out = []
    for row in rows:
        row = list(row)
        if row[2] in jobs:
            for name, (start, step) in rules.items():
                column, value = STATUS.columns[names.index(name)], start + step * (row[1] - 1)
                if not column.low <= value <= column.high:
                    raise ValueError(appmessage("0_at_level_1_would_be_2_outside_3", f'{name}', f'{row[1]}', f'{value:,}', f'{column.low:,}', f'{column.high:,}'))
                row[1 + names.index(name)] = value
        out.append(tuple(row))
    return out
