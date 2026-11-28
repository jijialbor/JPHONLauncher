"""ZIP extraction that cannot write outside the target folder.

Rejects: absolute paths, drive letters, ``..`` components, symlinks pointing outside, too many
entries and archives that expand far beyond their size (zip bombs).
"""
from __future__ import annotations

import os
import shutil
import stat
import zipfile
from pathlib import Path, PurePosixPath

MAX_ENTRIES = 50_000
MAX_TOTAL_BYTES = 8 * 1024 ** 3      # 8 GB uncompressed
MAX_RATIO = 200                       # uncompressed / compressed


class UnsafeArchiveError(Exception):
    pass


def _safe_member_path(name: str) -> PurePosixPath:
    n = name.replace("\\", "/")
    p = PurePosixPath(n)
    if n.startswith("/") or (len(n) > 1 and n[1] == ":") or any(part == ".." for part in p.parts):
        raise UnsafeArchiveError(f"Unsafe path in archive: {name}")
    return p


def check_archive(zf: zipfile.ZipFile) -> None:
    infos = zf.infolist()
    if len(infos) > MAX_ENTRIES:
        raise UnsafeArchiveError("Archive has too many entries")
    total = sum(i.file_size for i in infos)
    compressed = max(1, sum(i.compress_size for i in infos))
    if total > MAX_TOTAL_BYTES or total / compressed > MAX_RATIO:
        raise UnsafeArchiveError("Archive expands to an unsafe size")
    for i in infos:
        _safe_member_path(i.filename)


def safe_extract(zip_path: Path, target: Path) -> list[Path]:
    """Extract into target (created). Returns the extracted top-level entries."""
    target = Path(target).resolve()
    target.mkdir(parents=True, exist_ok=True)
    tops: set[Path] = set()
    with zipfile.ZipFile(zip_path) as zf:
        check_archive(zf)
        for info in zf.infolist():
            rel = _safe_member_path(info.filename)
            if not rel.parts:
                continue
            dest = (target / Path(*rel.parts)).resolve()
            if os.path.commonpath([str(target), str(dest)]) != str(target):
                raise UnsafeArchiveError(f"Unsafe path in archive: {info.filename}")
            mode = (info.external_attr >> 16) & 0xFFFF
            if stat.S_ISLNK(mode):
                link_target = zf.read(info).decode("utf-8", "replace")
                resolved = (dest.parent / link_target).resolve()
                if os.path.commonpath([str(target), str(resolved)]) != str(target):
                    raise UnsafeArchiveError(f"Symlink escapes the target folder: {info.filename}")
                dest.parent.mkdir(parents=True, exist_ok=True)
                if dest.exists() or dest.is_symlink():
                    dest.unlink()
                os.symlink(link_target, dest)
            elif info.is_dir():
                dest.mkdir(parents=True, exist_ok=True)
            else:
                dest.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as src, open(dest, "wb") as out:
                    shutil.copyfileobj(src, out, 1024 * 1024)
                if mode and os.name != "nt":
                    os.chmod(dest, mode & 0o755)
            tops.add(target / rel.parts[0])
    return sorted(tops)
