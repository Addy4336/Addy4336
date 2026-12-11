import pytest

from tvmcp.config import AppCfg, Config, Person, ProfileCfg
from tvmcp.driver import Tv
from tvmcp.fake import FakeAdb
from tvmcp.flows import Flows
from tvmcp.library import Entry, Library


async def _nosleep(_):  # tests never wait
    return None


def make_cfg() -> Config:
    people = {
        "Aditya": Person("Aditya", ["aditya mishra", "adi"], index=0),
        "Priya": Person("Priya", [], index=1),
        "Kids": Person("Kids", [], index=2),
    }
    prof = ProfileCfg(default="Aditya", refire_link=True, people=people)
    return Config(apps={
        "youtube": AppCfg("youtube", "com.google.android.youtube.tv", ["youtube"]),
        "prime": AppCfg("prime", "com.amazon.amazonvideo.livingroom", ["prime video", "prime"], prof),
        "netflix": AppCfg("netflix", "com.netflix.ninja", ["netflix"], ProfileCfg(default="Aditya", people=people)),
    })


@pytest.fixture
def fake():
    f = FakeAdb()
    f.gated_packages = {"com.amazon.amazonvideo.livingroom"}
    return f


@pytest.fixture
def cfg():
    return make_cfg()


@pytest.fixture
def tv(fake, cfg):
    return Tv(fake, cfg, sleep=_nosleep)


@pytest.fixture
def library():
    return Library([Entry("Panchayat season 4 episode 1", "prime",
                          "https://app.primevideo.com/detail?gti=X1", ["panchayat s4e1"])])


@pytest.fixture
def flows(tv, cfg, library):
    return Flows(tv, cfg, library, sleep=_nosleep, poll=0.0)
