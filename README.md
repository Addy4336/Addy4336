# tv-mcp

An MCP server that lets Claude (Claude Desktop / Claude Code, and later a voice agent) drive an
Android TV / Google TV over ADB: power, volume, navigation, apps, YouTube search-and-play,
screenshots, and getting past "Who's watching?" profile pickers to play a saved title.

Everything here is free and local. Python 3.11+, [`uv`](https://docs.astral.sh/uv/), the `adb` binary.

**Status:** built and tested against a simulated TV only (39 tests, no audio hardware). It has not been run on a real TV yet.
Several ADB commands are standard Android but unverified on a Sony Bravia, so run `tv-mcp probe` first.

## Quick start

```bash
uv sync
uv run pytest                              # no TV needed
uv run tv-mcp serve --fake                 # try the server against a simulated TV
```

On the TV: Settings -> System -> About -> tap *Build* 7 times -> Developer options -> enable
**Network debugging** (or Wireless debugging; the fixed port 5555 is easier). Reserve the TV's IP in your router.

```bash
adb connect <tv-ip>:5555                   # accept the prompt on the TV, tick "Always allow"
cp config.example.yaml config.yaml         # set tv.addr, profile names
cp library.example.yaml library.yaml
uv run tv-mcp probe                        # reads (never presses) and writes probe-report.json
```

Claude Code: `claude mcp add tv -- uv run --project /abs/path/to/this/repo tv-mcp serve`
Claude Desktop: add the same command under `mcpServers` in its config.

## Windows (PowerShell)

```powershell
winget install --id astral-sh.uv -e ; winget install --id Git.Git -e
winget install --id Google.PlatformTools -e       # adb (or unzip Google's platform-tools and add to PATH)
git clone -b claude/youthful-knuth-5dqmop https://github.com/Addy4336/Addy4336.git tv-mcp
cd tv-mcp ; uv sync --extra voice ; uv run pytest -q
```
One-shot alternative: `powershell -ExecutionPolicy Bypass -File scripts\setup-windows.ps1` (add `-Voice` for the voice extras).

The repo pins Python 3.12 (`.python-version`) because PyAudio has no Windows wheel for 3.13 yet.
When registering with Claude, pass an absolute config path, since Claude starts the server from another folder:
`claude mcp add tv -- uv run --project "$PWD" tv-mcp serve --config "$PWD\config.yaml"`

## Tools

| Tool | What it does |
|---|---|
| `tv_status` | power, foreground app, volume, playback |
| `tv_power` | `on` / `off` (idempotent, never a toggle) |
| `tv_volume` | set percent, up/down steps, mute; capped by `volume.max_percent` |
| `tv_key` | up to 10 remote buttons from a fixed list |
| `tv_media` | play/pause/next/previous/seek |
| `tv_open_app` | open an app; passes the profile picker if one appears |
| `tv_select_profile` | choose a profile on a "Who's watching?" screen |
| `tv_play_title` | play a title from `library.yaml` as a given profile |
| `tv_youtube_search` / `tv_youtube_play` | search and play via yt-dlp + deep link, no API key |
| `tv_type_text`, `tv_ui_text`, `tv_screenshot`, `tv_inspect_app` | reading and typing helpers |

There is deliberately no raw `adb shell` tool and no install/uninstall.

## Profiles and exact episodes (Prime / Netflix / Hotstar)

No streaming app offers an API for "select this profile" or "play this episode", and Google Assistant
only gets as far as opening the app. So this project drives the real UI:

1. **Deep link** straight to the title/episode (from `library.yaml`). Reliable once you have the link.
2. **Profile picker**: read the names off the screen with `uiautomator`, press the D-pad the right
   number of times, verify the picker is gone. If the app draws its UI without readable text, fall back to
   the tile `index` you configured, and failing that return the visible names plus a screenshot so Claude can choose.
3. **Unknown titles** are never guessed; `tv_play_title` says `not_in_library`, and Claude can navigate
   the app with `tv_key` / `tv_screenshot` instead (slower, less reliable).

Open questions only your TV can answer (`tv-mcp probe` and a few manual tries):
- does each app's deep link survive the profile picker, or must it be re-sent (`refire_link`)?
- can `uiautomator` read the profile names in Prime / Hotstar / Netflix, or is the UI custom-drawn?
- what are the real Hotstar package name and each app's accepted link formats?

## Network notes (Jio AirFiber)

The router is not controlled by this project. The TV is just a client on its Wi-Fi, so the laptop and TV
must be on the same network (guest networks and client isolation block ADB). AirFiber uses carrier NAT, so
nothing here is reachable from outside your home; control is LAN-only. Reserve the TV's IP in the router if
its admin page allows, otherwise re-run `adb connect` after the IP changes.

## Security

ADB over the network is a full shell on the TV for any approved key. Keep the TV on a trusted network,
approve one laptop, and turn network debugging off when away. The server exposes narrow tools only.
Titles and screenshots are untrusted input to the model.

## Voice

```bash
brew install portaudio            # macOS; Debian/Ubuntu: apt install portaudio19-dev
uv sync --extra voice
ollama pull qwen2.5:7b-instruct   # free local LLM; any tool-calling model works
uv run tv-mcp voice --dry-run     # downloads the Whisper + Kokoro models and checks the wiring
uv run tv-mcp voice --person Aditya
```

Mic -> faster-whisper -> LLM -> Kokoro -> speaker, built on Pipecat. The LLM calls the **same tools** as Claude
does, in-process, so the volume cap and allowlists apply. Default is **push-to-talk** (press Enter, speak), because
the TV's own sound otherwise feeds back into the mic; use `--open-mic` only with a headset.

- `--llm ollama:<model>` (free, local) or `--llm anthropic:<model>` (needs `ANTHROPIC_API_KEY`, paid per token).
- `--person Aditya` tells the agent whose profile to use by default.
- TTS is Kokoro (permissive licence). Pipecat's in-process Piper needs the GPL-3.0 `piper-tts` package, so it is
  not used here.
- Not verified yet: real microphone/speaker behaviour, latency with your LLM, and whether the push-to-talk gate
  closes cleanly at the end of your sentence (it also closes after 15 s). Small local models call tools less
  reliably than Claude; if yours misfires, try a larger model.

## Roadmap

- real-TV verification and fixing what `probe` shows
- tune the voice loop on real hardware (latency, wake word instead of push-to-talk)
- speaker -> profile mapping, volume ducking while listening, Sony IP-control wake from standby if ADB can't
