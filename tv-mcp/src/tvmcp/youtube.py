"""YouTube search (yt-dlp, no API key) and deep-link building."""
from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from typing import Callable

YT_PACKAGE = "com.google.android.youtube.tv"
VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
PLAYLIST_ID = re.compile(r"^[A-Za-z0-9_-]{13,64}$")


@dataclass(frozen=True)
class Video:
    id: str
    title: str
    channel: str | None
    duration: int | None
    is_live: bool


def watch_url(video_id: str | None = None, playlist_id: str | None = None) -> str:
    if video_id and not VIDEO_ID.match(video_id):
        raise ValueError(f"not a YouTube video id: {video_id!r}")
    if playlist_id and not PLAYLIST_ID.match(playlist_id):
        raise ValueError(f"not a YouTube playlist id: {playlist_id!r}")
    if video_id and playlist_id:
        return f"https://www.youtube.com/watch?v={video_id}&list={playlist_id}"
    if video_id:
        return f"https://www.youtube.com/watch?v={video_id}"
    if playlist_id:
        return f"https://www.youtube.com/playlist?list={playlist_id}"
    raise ValueError("need a video id or a playlist id")


def _ytdlp_search(query: str, limit: int) -> list[Video]:
    import yt_dlp  # imported lazily: slow to import, and not needed for non-YouTube tools

    opts = {"quiet": True, "no_warnings": True, "extract_flat": True, "skip_download": True}
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(f"ytsearch{limit}:{query}", download=False)
    out = []
    for e in (info or {}).get("entries", []):
        vid = e.get("id")
        if not vid or not VIDEO_ID.match(vid):
            continue
        dur = e.get("duration")
        out.append(Video(
            id=vid, title=e.get("title") or "", channel=e.get("channel") or e.get("uploader"),
            duration=int(dur) if dur else None,
            is_live=e.get("live_status") == "is_live" or dur is None,
        ))
    return out


async def search(query: str, limit: int = 5,
                 backend: Callable[[str, int], list[Video]] = _ytdlp_search) -> list[Video]:
    return await asyncio.to_thread(backend, query, limit)


def pick(results: list[Video], prefer_live: bool = False) -> Video | None:
    if not results:
        return None
    if prefer_live:
        live = [v for v in results if v.is_live]
        if live:
            return live[0]
    return results[0]
