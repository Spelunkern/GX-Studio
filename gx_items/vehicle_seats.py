"""Race-specific seat bindings keyed by the zero-based Vehicle.MON model index."""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import re
from tempfile import mkdtemp

from .appmessage import appmessage
from .install import create_file, replace_file
from .mon_catalog import MonCatalog, read_mon

RACES = {"hu": "Human", "el": "Elf", "vi": "Vail", "de": "DeathEater"}
HEADER = b"; Racial MON index = rider bone, passenger bone (-1 for single seat).\n"
INTEGER = re.compile(r"[+-]?[0-9]+")


def vehicle_race(path: Path):
    match = re.fullmatch(r"vehicle_(hu|el|vi|de)_[0-9]+", path.stem.casefold())
    return RACES[match[1]] if match else None


@dataclass(frozen=True)
class Seats:
    rider: int
    passenger: int = -1

    def validate(self, count=1024):
        if not 0 <= self.rider < count or not -1 <= self.passenger < count:
            raise ValueError(appmessage("seat_bones_must_be_in_the_range_0_0", f'{count - 1}'))
        if self.rider == self.passenger:
            raise ValueError(appmessage("rider_and_passenger_must_use_different_bones"))


class VehicleBones:
    def __init__(self, raw: bytes | None):
        self.raw = raw
        self.lines = (raw if raw is not None else HEADER).decode("latin-1").splitlines(keepends=True)
        self.sections = {}
        self.rows = {}
        self.values = {}
        current = None
        for line_index, text in enumerate(self.lines):
            line = text.strip()
            if not line or line.startswith((";", "#")):
                continue
            try:
                if line.startswith("[") and line.endswith("]"):
                    current = line[1:-1]
                    if current not in RACES.values() or current in self.sections:
                        raise ValueError(appmessage("unknown_or_duplicate_race_section"))
                    self.sections[current] = line_index
                    continue
                index, raw_seats = line.split("=", 1)
                parts = (index, *raw_seats.split(","))
                if len(parts) not in (2, 3) or not all(INTEGER.fullmatch(value.strip()) for value in parts):
                    raise ValueError(appmessage("expected_index_rider_passenger"))
                index, rider, *passenger = map(int, parts)
                key = current, index
                if current is None or not 0 <= index <= 255 or key in self.rows:
                    raise ValueError(appmessage("invalid_or_duplicate_model_index"))
                seats = Seats(rider, *passenger)
                seats.validate()
            except ValueError as error:
                raise ValueError(appmessage("bones_ini_line_0_1", f'{line_index + 1}', f'{error}')) from error
            self.rows[key] = line_index
            self.values[key] = seats

    def encode(self, values):
        if values == self.values:
            return self.raw
        newline = "\r\n" if any(line.endswith("\r\n") for line in self.lines) else "\n"
        lines = list(self.lines)
        for key, index in self.rows.items():
            seats = values.get(key)
            if seats != self.values[key]:
                lines[index] = f"{key[1]}={seats.rider},{seats.passenger}{newline}" if seats else ""
        new_sections = []
        for race in RACES.values():
            entries = [(index, seats) for (name, index), seats in sorted(values.items())
                       if name == race and (name, index) not in self.rows]
            if not entries:
                continue
            text = "".join(f"{index}={seats.rider},{seats.passenger}{newline}" for index, seats in entries)
            if race in self.sections:
                index = self.sections[race]
                if not lines[index].endswith(("\r", "\n")):
                    lines[index] += newline
                lines[index] += text
            else:
                new_sections.append(f"{newline}[{race}]{newline}{text}")
        raw = ("".join(lines + new_sections)).encode("latin-1")
        if VehicleBones(raw).values != values:
            raise ValueError(appmessage("bones_ini_failed_round_trip_verification"))
        return raw


def read_bones(path):
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def save_vehicle_tables(source, catalog, records, signature, bones_path, bones, seats, backups):
    """Write the staged MON and INI as a pair, retaining originals for recovery."""
    raw_mon = catalog.encode(records, signature)
    raw_bones = bones.encode(seats)
    if read_mon(source) != catalog.raw or read_bones(bones_path) != bones.raw:
        raise ValueError(appmessage("vehicle_mon_or_bones_ini_changed_on_disk_reload"))
    backups.mkdir(mode=0o700, parents=True, exist_ok=True)
    folder = Path(mkdtemp(prefix=datetime.now().strftime("%Y%m%d-%H%M%S-Vehicle-"), dir=backups))
    replace_file(folder / source.name, catalog.raw, allow_create=True)
    if bones.raw is not None:
        replace_file(folder / bones_path.name, bones.raw, allow_create=True)
    if read_mon(folder / source.name) != catalog.raw or read_bones(folder / bones_path.name) != bones.raw:
        raise ValueError(appmessage("could_not_verify_the_backup_backup_folder_0", f'{folder}'))
    if read_mon(source) != catalog.raw or read_bones(bones_path) != bones.raw:
        raise ValueError(appmessage("vehicle_mon_or_bones_ini_changed_on_disk_reload"))

    wrote_mon = wrote_bones = False
    try:
        if raw_mon != catalog.raw:
            wrote_mon = True
            replace_file(source, raw_mon)
        if raw_bones != bones.raw:
            if read_bones(bones_path) != bones.raw:
                raise ValueError(appmessage("bones_ini_changed_on_disk_during_the_save"))
            wrote_bones = True
            if bones.raw is None:
                try:
                    create_file(bones_path, raw_bones)
                except FileExistsError:
                    wrote_bones = False
                    raise
            else:
                replace_file(bones_path, raw_bones)
        saved = MonCatalog.open(source)
        if saved.raw != raw_mon or read_bones(bones_path) != raw_bones:
            raise ValueError(appmessage("could_not_verify_the_saved_vehicle_files"))
    except Exception as error:
        recovery_errors = []
        for path, wrote, before, after in (
            (bones_path, wrote_bones, bones.raw, raw_bones),
            (source, wrote_mon, catalog.raw, raw_mon),
        ):
            if not wrote:
                continue
            try:
                current = read_bones(path)
                if current == after:
                    if before is None:
                        path.unlink()
                    else:
                        replace_file(path, before)
                elif current != before:
                    recovery_errors.append(f"{path.name} changed again during recovery.")
            except OSError as recovery_error:
                recovery_errors.append(str(recovery_error))
        detail = "\n".join((str(error), *recovery_errors, f"Backup folder\n{folder}"))
        raise ValueError(detail) from error
    return saved, folder
