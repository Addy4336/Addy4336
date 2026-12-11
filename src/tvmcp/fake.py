"""A simulated TV speaking just enough ADB to run the server without hardware.

Used by the tests and by `tv-mcp serve --fake`, so you can try the Claude integration
before touching the real TV. It models: power, volume, foreground app, a "who's watching"
profile picker (D-pad focus moves between tiles), and deep links.
"""
from __future__ import annotations

import io

DEFAULT_PACKAGES = [
    "com.google.android.youtube.tv", "com.netflix.ninja",
    "com.amazon.amazonvideo.livingroom", "in.startv.hotstar.dplus.tv",
]


class FakeAdb:
    def __init__(self, packages: list[str] | None = None):
        self.calls: list[tuple[str, ...]] = []
        self.packages = list(packages if packages is not None else DEFAULT_PACKAGES)
        self.awake, self.volume, self.vol_max, self.muted = True, 7, 15, False
        self.foreground = "com.google.android.tvlauncher"
        self.now_playing: str | None = None
        self.pressed: list[int] = []
        # profile picker simulation
        self.gated_packages: set[str] = set()   # apps that ask "who's watching" on first open
        self.profile_names: list[str] = ["Aditya", "Priya", "Kids"]
        self.profile_screen: dict | None = None  # {"focus": int}
        self.selected: str | None = None
        self.link_survives_gate = False          # does the deep link survive the picker?
        self._pending_link: str | None = None

    # ---- Adb protocol -----------------------------------------------------
    async def connect(self) -> str:
        return "connected to fake"

    async def shell(self, *a: str, timeout: float | None = None) -> str:
        self.calls.append(a)
        return self._dispatch(a)

    async def exec_out(self, *a: str, timeout: float | None = None) -> bytes:
        self.calls.append(a)
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (1920, 1080), (20, 20, 40)).save(buf, "PNG")
        return buf.getvalue()

    # ---- simulation -------------------------------------------------------
    def _enter_app(self, pkg: str, link: str | None) -> None:
        self.foreground = pkg
        if pkg in self.gated_packages and self.selected is None:
            self.profile_screen = {"focus": 0}
            self._pending_link = link if self.link_survives_gate else None
            self.now_playing = None
        else:
            self.now_playing = link

    def _key(self, code: int) -> None:
        self.pressed.append(code)
        ps = self.profile_screen
        if code == 224:
            self.awake = True
        elif code == 223:
            self.awake = False
        elif code == 24:
            self.volume = min(self.vol_max, self.volume + 1)
        elif code == 25:
            self.volume = max(0, self.volume - 1)
        elif code == 3:
            self.foreground, self.now_playing = "com.google.android.tvlauncher", None
        elif ps is not None:
            n = len(self.profile_names)
            if code == 22:
                ps["focus"] = min(n - 1, ps["focus"] + 1)
            elif code == 21:
                ps["focus"] = max(0, ps["focus"] - 1)
            elif code == 23:
                self.selected = self.profile_names[ps["focus"]]
                self.profile_screen = None
                self.now_playing = self._pending_link

    def _ui_xml(self) -> str:
        rows = ""
        if self.profile_screen is not None:
            rows += '<node text="Who&apos;s watching?" content-desc="" package="x" focused="false" focusable="false" bounds="[600,150][1300,250]"/>'
            for i, name in enumerate(self.profile_names):
                x = 200 + i * 400
                foc = str(i == self.profile_screen["focus"]).lower()
                rows += (f'<node text="{name}" content-desc="" package="x" focused="{foc}" '
                         f'focusable="true" bounds="[{x},400][{x + 300},650]"/>')
        return f'<?xml version="1.0"?><hierarchy rotation="0">{rows}</hierarchy>'

    def _dispatch(self, a: tuple[str, ...]) -> str:
        if a[:2] == ("input", "keyevent"):
            for c in a[2:]:
                self._key(int(c))
            return ""
        if a[0] == "monkey":
            pkg = a[a.index("-p") + 1]
            if pkg not in self.packages:
                return "** No activities found to run, monkey aborted."
            self._enter_app(pkg, None)
            return "Events injected: 1"
        if a[:2] == ("am", "start"):
            url = a[a.index("-d") + 1] if "-d" in a else None
            pkg = a[-1] if "." in a[-1] and not a[-1].startswith(("http", "-")) else None
            if pkg is None or pkg not in self.packages:
                return "Error: Activity not started, unable to resolve Intent"
            self._enter_app(pkg, url)
            return "Starting: Intent { act=android.intent.action.VIEW }"
        if a[:2] == ("dumpsys", "power"):
            return f"  mWakefulness={'Awake' if self.awake else 'Asleep'}"
        if a[:2] == ("dumpsys", "window"):
            return f"  mCurrentFocus=Window{{4f2a u0 {self.foreground}/{self.foreground}.MainActivity}}"
        if a[:2] == ("dumpsys", "media_session"):
            if self.now_playing:
                return f"  PlaybackState {{state=3(PLAYING), position=0}}\n  description=Fake title, sub"
            return "  PlaybackState {state=0(NONE)}"
        if a[0] == "cmd" and "media_session" in a:
            if "--get" in a:
                return f"volume is {self.volume} in range [0..{self.vol_max}]"
            if "--set" in a:
                self.volume = int(a[a.index("--set") + 1])
            if "--adj" in a:
                self.muted = a[a.index("--adj") + 1] == "mute"
            return ""
        if a[:2] == ("uiautomator", "dump"):
            return "UI hierarchy dumped to: " + a[2]
        if a[0] == "cat":
            return self._ui_xml()
        if a[:2] == ("pm", "list"):
            return "\n".join(f"package:{p}" for p in self.packages)
        if a[:2] == ("pm", "path"):
            return f"package:/data/app/{a[2]}/base.apk" if a[2] in self.packages else ""
        if a[:2] == ("dumpsys", "package"):
            return (f"Activity Resolver Table:\n  Schemes:\n      https:\n"
                    f"        abc {a[2]}/.Main filter def\n          Action: \"android.intent.action.VIEW\"\n"
                    f"          Category: \"android.intent.category.BROWSABLE\"\n          Scheme: \"https\"\n"
                    f"          Authority: \"www.example.com\": -1\n          Path: \"PatternMatcher{{PREFIX: /title/}}\"\n")
        if a[0] == "getprop":
            return {"ro.product.model": "FAKE-TV", "ro.build.version.release": "12",
                    "ro.build.version.sdk": "31", "ro.product.manufacturer": "Fake"}.get(a[1], "")
        return ""
