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


def _voice(server, args) -> None:
    try:
        from .voice.agent import VoiceOptions, build_task, run
    except ImportError as e:
        raise SystemExit(f"voice extras missing ({e}). Run: uv sync --extra voice  (and install PortAudio)")
    opts = VoiceOptions(llm=args.llm, stt_model=args.stt_model, voice=args.voice,
                        open_mic=args.open_mic, person=args.person)
    if args.dry_run:
        async def dry():
            task, _ = await build_task(server, opts)
            names = sorted(t.name for t in await server.list_tools())
            print(f"pipeline built OK. llm={opts.llm} stt={opts.stt_model} voice={opts.voice} "
                  f"mic={'open' if opts.open_mic else 'push-to-talk'}")
            print("tools given to the LLM:", ", ".join(n for n in names if n != "tv_screenshot"))
        asyncio.run(dry())
        return
    asyncio.run(run(server, opts))


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="tv-mcp")
    p.add_argument("command", nargs="?", default="serve", choices=["serve", "probe", "voice"])
    p.add_argument("--config", default=None, help="path to config.yaml (or set TVMCP_CONFIG)")
    p.add_argument("--fake", action="store_true", help="use a simulated TV instead of adb")
    p.add_argument("--out", default="probe-report.json")
    v = p.add_argument_group("voice")
    v.add_argument("--llm", default="ollama:qwen2.5:7b-instruct", help="ollama:<model> or anthropic:<model>")
    v.add_argument("--stt-model", default="small", help="faster-whisper size: tiny/base/small/medium")
    v.add_argument("--voice", default="af_heart", help="Kokoro voice")
    v.add_argument("--person", default=None, help="profile to use by default, e.g. Aditya")
    v.add_argument("--open-mic", action="store_true", help="always listen (use a headset); default is push-to-talk")
    v.add_argument("--dry-run", action="store_true", help="build the pipeline, print it, don't open the mic")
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

    server = build_server(tv, cfg, Library.load(cfg.library_path))
    if args.command == "voice":
        _voice(server, args)
        return
    server.run()  # stdio


if __name__ == "__main__":
    main()
