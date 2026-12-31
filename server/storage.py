"""Where recordings are kept: a folder on this computer, later Azure Blob Storage with the same methods."""

from __future__ import annotations

import asyncio
import shutil
from pathlib import Path
from typing import Protocol


class Storage(Protocol):
    """Files under names like `<call>/recording.flac`."""

    async def save(self, name: str, data: bytes) -> None: ...

    async def save_file(self, name: str, file: Path) -> None: ...

    async def load(self, name: str) -> bytes: ...

    async def names(self, start: str = "") -> list[str]:
        """All names that begin with `start`, in alphabetical order."""

    async def delete(self, name: str) -> None: ...


class Folder:
    def __init__(self, root: Path) -> None:
        self.root = root

    async def save(self, name: str, data: bytes) -> None:
        await asyncio.to_thread(self._write, name, data)

    async def save_file(self, name: str, file: Path) -> None:
        def copy() -> None:
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file, self.root / name)

        await asyncio.to_thread(copy)

    async def load(self, name: str) -> bytes:
        return await asyncio.to_thread((self.root / name).read_bytes)

    async def names(self, start: str = "") -> list[str]:
        def find() -> list[str]:
            files = (path.relative_to(self.root).as_posix() for path in self.root.rglob("*") if path.is_file())
            return sorted(name for name in files if name.startswith(start))

        return await asyncio.to_thread(find)

    async def delete(self, name: str) -> None:
        await asyncio.to_thread((self.root / name).unlink)

    def _write(self, name: str, data: bytes) -> None:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
