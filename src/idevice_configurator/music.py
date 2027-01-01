# ABOUTME: Copies the music on a device and names the files after the artist, the album and the title.
# ABOUTME: The device stores songs under random names. The readable names are in its library database.
import posixpath
import re
import sqlite3
import tempfile
from collections import Counter
from contextlib import closing
from pathlib import Path

from pymobiledevice3.lockdown import LockdownClient
from pymobiledevice3.services.afc import AfcService

from idevice_configurator.device_files import staged
from idevice_configurator.errors import SupervisorError
from idevice_configurator.local_names import local

LIBRARY = "/iTunes_Control/iTunes/MediaLibrary.sqlitedb"
QUERY = """
    SELECT base.path, extra.location, extra.title, album.album, artist.album_artist, item.track_number
    FROM item JOIN item_extra extra USING (item_pid)
    JOIN base_location base ON base.base_location_id = item.base_location_id
    LEFT JOIN album ON album.album_pid = item.album_pid
    LEFT JOIN album_artist artist ON artist.album_artist_pid = item.album_artist_pid
    WHERE extra.location != '' ORDER BY item.item_pid
"""


def _safe(name: object) -> str:
    """One path component. Names come from the device, and file systems allow at most 255 bytes."""
    cleaned = re.sub(r"[/\\\0-\x1f]", "_", str(name)).strip()
    if cleaned.strip(".") == "":
        return "_"
    return local(cleaned.encode()[:200].decode(errors="ignore"))


def _songs(database: Path) -> list[tuple[str, Path]]:
    """The path on the device and the readable path of each song that is on the device."""
    songs: list[tuple[str, Path, str, str, str]] = []
    with closing(sqlite3.connect(database)) as connection:
        for folder, file, title, album, artist, track in connection.execute(QUERY):
            location = str(file)
            source = f"/{folder.strip('/')}/{location}"
            number = f"{track:02d} " if isinstance(track, int) and track and title else ""
            stem = _safe(f"{number}{title}" if title else Path(location).stem)
            suffix = re.sub(r"[^.\w]", "_", Path(location).suffix)[:10]
            parent = Path(_safe(artist or "Unknown artist"), _safe(album or "Unknown album"))
            # The place on the device is different for each song, and it stays the same.
            place = _safe(f"{Path(folder).name} {Path(location).stem}")[:40]
            songs.append((source, parent, stem, f" ({place})", suffix))
    # Some file systems do not distinguish uppercase and lowercase letters.
    uses = Counter(str(parent / (stem + suffix)).casefold() for _, parent, stem, _, suffix in songs)
    return [
        (source, parent / (stem + (place if uses[str(parent / (stem + suffix)).casefold()] > 1 else "") + suffix))
        for source, parent, stem, place, suffix in songs
    ]


async def pull(lockdown: LockdownClient, destination: Path) -> tuple[int, int]:
    """Copy the songs below `destination`. Returns the numbers of copied files and of files that already exist."""
    async with AfcService(lockdown) as afc:
        if not await afc.exists(LIBRARY):
            raise SupervisorError("The device has no music library.")
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "library"
            database.write_bytes(await afc.get_file_contents(LIBRARY))
            # The newest changes can still be in the write-ahead log.
            if await afc.exists(f"{LIBRARY}-wal"):
                Path(f"{database}-wal").write_bytes(await afc.get_file_contents(f"{LIBRARY}-wal"))
            songs = _songs(database)
        copied = existing = 0
        for source, name in songs:
            target = destination / name
            if target.exists() or target.is_symlink():
                existing += 1
            elif await afc.exists(source):
                target.parent.mkdir(parents=True, exist_ok=True)
                with staged(destination, target, posixpath.basename(source)) as partial:
                    await afc.pull(source, str(partial), progress_bar=False)
                copied += 1
    return copied, existing
