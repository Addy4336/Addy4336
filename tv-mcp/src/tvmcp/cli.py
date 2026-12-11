"""tv-mcp serve | probe  (add --fake to use the built-in simulated TV)."""
from __future__ import annotations

import argparse
import asyncio
import json
import sys

from . import config as config_mod
from .adb import SubprocessAdb
from .driver import Tv
from .fake import FakeAdb
from .library import Library
from .probe import probe
from .server import build_server


def _tv(args) -> tuple[Tv, config_mod.Config]:
    cfg = config_mod.load(args.config)
    if args.fake:
        fake = FakeAdb()
        fake.gated_packages = {a.package for a in cfg.apps.values() if a.profiles}
        return Tv(fake, cfg), cfg
    return Tv(SubprocessAdb(cfg.addr, cfg.adb_bin), cfg), cfg


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="tv-mcp")
    p.add_argument("command", nargs="?", default="serve", choices=["serve", "probe"])
    p.add_argument("--config", default=None, help="path to config.yaml (or set TVMCP_CONFIG)")
    p.add_argument("--fake", action="store_true", help="use a simulated TV instead of adb")
    p.add_argument("--out", default="probe-report.json")
    args = p.parse_args(argv)
    tv, cfg = _tv(args)

    if args.command == "probe":
        async def run():
            if not args.fake:
                print(await tv.adb.connect(), file=sys.stderr)
            return await probe(tv, cfg)
        report = asyncio.run(run())
        with open(args.out, "w") as f:
            json.dump(report, f, indent=2)
        print(json.dumps(report, indent=2))
        print(f"\nwritten to {args.out}", file=sys.stderr)
        return

    build_server(tv, cfg, Library.load(cfg.library_path)).run()  # stdio


if __name__ == "__main__":
    main()
