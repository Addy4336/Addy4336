"""Thin async wrapper around the `adb` binary.

Every command goes through one lock, so the TV only ever sees one command at a time.
`adb shell` joins its arguments into a single string that the *device* shell parses,
so each argument is quoted with shlex before it is sent.
"""
from __future__ import annotations

import asyncio
import shlex
from typing import Protocol


class AdbError(RuntimeError):
    pass


class Adb(Protocol):
    async def shell(self, *args: str, timeout: float | None = None) -> str: ...
    async def exec_out(self, *args: str, timeout: float | None = None) -> bytes: ...
    async def connect(self) -> str: ...


_RECONNECT_HINTS = ("no devices", "not found", "offline", "closed", "cannot connect")


class SubprocessAdb:
    def __init__(self, addr: str, adb_bin: str = "adb", timeout: float = 6.0):
        self.addr = addr
        self.adb_bin = adb_bin
        self.timeout = timeout
        self._lock = asyncio.Lock()

    async def _exec(self, argv: list[str], timeout: float | None) -> tuple[int, bytes, str]:
        try:
            proc = await asyncio.create_subprocess_exec(
                self.adb_bin, *argv,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            )
        except FileNotFoundError as e:
            raise AdbError(f"'{self.adb_bin}' not found - install Android platform-tools") from e
        try:
            out, err = await asyncio.wait_for(proc.communicate(), timeout or self.timeout)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            raise AdbError(f"adb timed out: {' '.join(argv[:4])}") from None
        return proc.returncode or 0, out, err.decode(errors="replace").strip()

    async def _run(self, argv: list[str], timeout: float | None = None) -> bytes:
        async with self._lock:
            rc, out, err = await self._exec(["-s", self.addr, *argv], timeout)
            if rc != 0 and any(h in err.lower() for h in _RECONNECT_HINTS):
                await self._exec(["connect", self.addr], 5.0)
                rc, out, err = await self._exec(["-s", self.addr, *argv], timeout)
        if rc != 0:
            raise AdbError(err or f"adb exited with {rc}")
        return out

    async def shell(self, *args: str, timeout: float | None = None) -> str:
        out = await self._run(["shell", shlex.join(args)], timeout)
        return out.decode(errors="replace").strip()

    async def exec_out(self, *args: str, timeout: float | None = None) -> bytes:
        return await self._run(["exec-out", shlex.join(args)], timeout or 15.0)

    async def connect(self) -> str:
        async with self._lock:
            rc, out, err = await self._exec(["connect", self.addr], 8.0)
        text = (out.decode(errors="replace") + err).strip()
        if rc != 0 or "failed" in text.lower() or "cannot" in text.lower():
            raise AdbError(text or "adb connect failed")
        return text
