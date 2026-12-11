from tvmcp import ui

XML = """<?xml version='1.0'?><hierarchy>
<node text="Who's watching?" content-desc="" package="p" focused="false" focusable="false" bounds="[600,150][1300,250]"/>
<node text="Aditya" content-desc="" package="p" focused="false" focusable="true" bounds="[200,400][500,650]"/>
<node text="Priya" content-desc="" package="p" focused="true" focusable="true" bounds="[600,400][900,650]"/>
<node text="Kids" content-desc="" package="p" focused="false" focusable="true" bounds="[1000,400][1300,650]"/>
</hierarchy>"""
HINTS = ["who's watching"]


def test_parse_and_detect():
    nodes = ui.parse_hierarchy("garbage before" + XML + "UI hierarchy dumped")
    assert len(nodes) == 4
    assert ui.looks_like_profile_screen(nodes, HINTS)
    assert not ui.looks_like_profile_screen(nodes[1:], HINTS)


def test_curly_apostrophe_still_detected():
    nodes = ui.parse_hierarchy(XML.replace("Who's", "Who’s"))
    assert ui.looks_like_profile_screen(nodes, HINTS)


def test_labels_focus_and_moves():
    nodes = ui.parse_hierarchy(XML)
    labels = ui.profile_labels(nodes, HINTS)
    assert [n.label for n in labels] == ["Aditya", "Priya", "Kids"]
    assert ui.focused_index(nodes, labels) == 1
    assert ui.plan_moves(1, 2) == ["right"]
    assert ui.plan_moves(1, 0) == ["left"]
    assert ui.plan_moves(2, 2) == []


def test_match_label_alias_and_partial():
    labels = ui.profile_labels(ui.parse_hierarchy(XML), HINTS)
    assert ui.match_label(labels, ["Aditya Mishra", "aditya"]).label == "Aditya"
    assert ui.match_label(labels, ["nobody"]) is None


async def test_select_profile_by_text(flows, fake):
    fake.profile_screen = {"focus": 0}
    out = await flows.select_profile("prime", "kids")
    assert out["status"] == "selected" and out["method"] == "text" and out["verified"]
    assert fake.selected == "Kids"


async def test_select_profile_by_alias_with_full_name(flows, fake):
    fake.profile_screen = {"focus": 2}
    out = await flows.select_profile("prime", "Aditya Mishra")
    assert fake.selected == "Aditya" and out["moves"] == ["left", "left"]


async def test_select_uses_default_profile(flows, fake):
    fake.profile_screen = {"focus": 1}
    await flows.select_profile("prime", None)
    assert fake.selected == "Aditya"


async def test_select_profile_index_fallback_when_text_unreadable(flows, fake, monkeypatch):
    fake.profile_screen = {"focus": 0}
    # TV dump has no readable names (custom-drawn UI) but still shows the heading
    monkeypatch.setattr(fake, "profile_names", ["", "", ""])
    out = await flows.select_profile("prime", "Priya")
    assert out["method"] == "index" and fake.pressed[-2:] == [22, 23]


async def test_not_on_profile_screen_does_nothing(flows, fake):
    out = await flows.select_profile("prime", "Kids")
    assert out["status"] == "not_on_profile_screen" and fake.pressed == []


async def test_unknown_person_without_index_asks_for_vision(flows, fake):
    fake.profile_screen = {"focus": 0}
    out = await flows.select_profile("prime", "Dadaji")
    assert out["status"] == "needs_vision" and "Priya" in out["visible"]
