"""Read the on-screen UI (uiautomator dump) and plan D-pad moves over a row of profile tiles."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass

from .config import norm

_BOUNDS = re.compile(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]")


@dataclass(frozen=True)
class Node:
    text: str
    desc: str
    package: str
    focused: bool
    focusable: bool
    bounds: tuple[int, int, int, int]

    @property
    def label(self) -> str:
        return (self.text or self.desc).strip()

    @property
    def cx(self) -> int:
        return (self.bounds[0] + self.bounds[2]) // 2

    @property
    def cy(self) -> int:
        return (self.bounds[1] + self.bounds[3]) // 2

    @property
    def area(self) -> int:
        return max(0, self.bounds[2] - self.bounds[0]) * max(0, self.bounds[3] - self.bounds[1])

    def contains(self, x: int, y: int) -> bool:
        l, t, r, b = self.bounds
        return l <= x <= r and t <= y <= b


def parse_hierarchy(xml: str) -> list[Node]:
    start, end = xml.find("<hierarchy"), xml.rfind("</hierarchy>")
    if start < 0 or end < 0:
        return []
    root = ET.fromstring(xml[start:end + len("</hierarchy>")])
    nodes = []
    for el in root.iter("node"):
        m = _BOUNDS.fullmatch(el.get("bounds", ""))
        if not m:
            continue
        nodes.append(Node(
            text=el.get("text", ""), desc=el.get("content-desc", ""), package=el.get("package", ""),
            focused=el.get("focused") == "true", focusable=el.get("focusable") == "true",
            bounds=tuple(int(g) for g in m.groups()),  # type: ignore[arg-type]
        ))
    return nodes


def looks_like_profile_screen(nodes: list[Node], hints: list[str]) -> bool:
    hs = [norm(h) for h in hints]
    return any(h in norm(n.label) for n in nodes if n.label for h in hs)


def profile_labels(nodes: list[Node], hints: list[str]) -> list[Node]:
    """Labelled nodes that are probably profile tiles: same horizontal band, left to right."""
    hs = [norm(h) for h in hints]
    cand = [n for n in nodes if n.label and len(n.label) <= 30 and not any(h in norm(n.label) for h in hs)]
    if not cand:
        return []
    band = Counter(n.cy // 80 for n in cand).most_common(1)[0][0]
    row = [n for n in cand if abs(n.cy // 80 - band) <= 0 and n.area > 0]
    seen, out = set(), []
    for n in sorted(row, key=lambda n: n.cx):
        if (n.label, n.cx) not in seen:
            seen.add((n.label, n.cx))
            out.append(n)
    return out


def match_label(labels: list[Node], wanted: list[str]) -> Node | None:
    ws = [norm(w) for w in wanted if w]
    for n in labels:
        if norm(n.label) in ws:
            return n
    for n in labels:
        nl = norm(n.label)
        if any(len(w) >= 3 and (w in nl or nl in w) for w in ws):
            return n
    return None


def focused_index(nodes: list[Node], labels: list[Node]) -> int | None:
    """Index (into `labels`) of the tile that currently has D-pad focus, if the dump says."""
    foc = sorted((n for n in nodes if n.focused and n.area > 0), key=lambda n: n.area)
    for f in foc:
        for i, lab in enumerate(labels):
            if f.contains(lab.cx, lab.cy):
                return i
    return None


def plan_moves(current: int, target: int) -> list[str]:
    return ["right"] * (target - current) if target >= current else ["left"] * (current - target)
