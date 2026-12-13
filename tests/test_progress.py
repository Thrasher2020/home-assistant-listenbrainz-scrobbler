"""When a play counts: replays of real WiiM state sequences against a fake clock.

A WiiM sends a new track's title a moment before its duration, album and
position, so for an instant the new title carries the previous track's values.
"""

from __future__ import annotations

import logging
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from custom_components.listenbrainz_scrobbler import scrobbler as mod
from custom_components.listenbrainz_scrobbler.scrobbler import ListenBrainzScrobbler

PLAYER = "media_player.wiim"


class Rig:
    def __init__(self, monkeypatch):
        self.now = 1_000_000.0
        monkeypatch.setattr(mod.time, "time", lambda: self.now)
        self.pending = []
        hass = MagicMock()
        hass.async_create_task.side_effect = self.pending.append
        self.s = ListenBrainzScrobbler(
            hass, {"url": "http://lb", "token": "t", "players": [PLAYER]}
        )
        self.sent = []

        async def submit(listen_type, payload):
            self.sent.append((listen_type, payload))
            return True

        self.s._async_submit = submit

    async def show(self, title, duration, *, state="playing", position=None,
                   album="Lam Toro", artist="Baaba Maal", content_id=None):
        attrs = {"media_title": title, "media_artist": artist,
                 "media_album_name": album, "media_duration": duration,
                 "media_position": position, "media_content_id": content_id}
        await self.s._async_evaluate(PLAYER, SimpleNamespace(
            state=state, attributes=attrs, name="WiiM"))
        while self.pending:
            await self.pending.pop(0)

    async def play(self, title, duration, seconds, *, position_from=None, **kw):
        """Tick every 10s for `seconds`, reporting a position if given."""
        for step in range(0, int(seconds), 10):
            self.now += 10
            pos = None if position_from is None else position_from(step + 10)
            await self.show(title, duration, position=pos, **kw)

    def listens(self):
        return [p[0]["track_metadata"] for kind, p in self.sent if kind == "single"]


@pytest.mark.asyncio
async def test_a_track_change_scrobbles_each_track_once_with_its_own_length(monkeypatch):
    r = Rig(monkeypatch)
    await r.show("Yela", 254, position=0)
    await r.play("Yela", 254, 250, position_from=lambda t: t)
    # The 11:30 sequence: the new title arrives with Yela's length and position.
    await r.show("Yela", 254, state="buffering", position=250)
    await r.show("Yela", 254, position=250)
    await r.show("Toro", 254, position=250)
    await r.show("Toro", 220, position=250)
    await r.show("Toro", 220, state="buffering", position=0)
    await r.show("Toro", 220, position=0)
    await r.play("Toro", 220, 220, position_from=lambda t: t)
    await r.show("Daande Lenol", 355, position=0)
    titles = [m["track_name"] for m in r.listens()]
    assert titles == ["Yela", "Toro"]
    assert r.listens()[1]["additional_info"]["duration_ms"] == 220_000


@pytest.mark.asyncio
async def test_a_stuck_position_still_scrobbles_on_counted_time(monkeypatch):
    r = Rig(monkeypatch)
    await r.show("Hamady Boiro", 221, position=0)
    await r.play("Hamady Boiro", 221, 120, position_from=lambda t: 0)
    assert [m["track_name"] for m in r.listens()] == ["Hamady Boiro"]


@pytest.mark.asyncio
async def test_a_short_track_after_a_long_one_is_scrobbled(monkeypatch):
    r = Rig(monkeypatch)
    await r.show("Long", 480)
    await r.play("Long", 480, 470)
    await r.show("Short", 480)          # title first, still the old length
    await r.show("Short", 180)
    await r.play("Short", 180, 180)
    assert [m["track_name"] for m in r.listens()] == ["Long", "Short"]


@pytest.mark.asyncio
async def test_a_skipped_track_is_not_scrobbled_and_says_why(monkeypatch, caplog):
    caplog.set_level(logging.DEBUG, logger=mod.__name__)
    r = Rig(monkeypatch)
    await r.show("Skipped", 200)
    await r.play("Skipped", 200, 40)
    await r.show("Next", 200)
    assert r.listens() == []
    assert "Not scrobbled 'Skipped'" in caplog.text and "of the 100s needed" in caplog.text


@pytest.mark.asyncio
async def test_a_real_restart_is_a_second_listen(monkeypatch):
    r = Rig(monkeypatch)
    await r.show("Again", 200, position=0)
    await r.play("Again", 200, 150, position_from=lambda t: t)
    await r.show("Again", 200, position=0)      # back to the start after 150s
    await r.play("Again", 200, 120, position_from=lambda t: t)
    assert [m["track_name"] for m in r.listens()] == ["Again", "Again"]


@pytest.mark.asyncio
async def test_radio_is_unchanged(monkeypatch):
    r = Rig(monkeypatch)
    stream = "https://audio.radioparadise.stream/radio/aac-320"
    await r.show("Reunion", None, album="Radio Paradise", artist="Collective Soul", content_id=stream)
    await r.play("Reunion", None, 40, album="Radio Paradise", artist="Collective Soul", content_id=stream)
    [listen] = r.listens()
    assert listen["track_name"] == "Reunion" and "release_name" not in listen


@pytest.mark.asyncio
async def test_a_position_that_arrives_late_is_not_a_restart(monkeypatch, caplog):
    # 13:58 on Billion Dollar Babies: the WiiM kept the previous track's
    # position for 50s before sending the new one.
    caplog.set_level(logging.DEBUG, logger=mod.__name__)
    r = Rig(monkeypatch)
    await r.show("Hello Hooray", 254, position=0)
    await r.play("Hello Hooray", 254, 250, position_from=lambda t: t)
    await r.show("Raped and Freezin'", 254, position=250)
    await r.show("Raped and Freezin'", 199, position=250)
    await r.play("Raped and Freezin'", 199, 50, position_from=lambda t: 250 + t)
    await r.play("Raped and Freezin'", 199, 60, position_from=lambda t: 50 + t)
    assert [m["track_name"] for m in r.listens()] == ["Hello Hooray", "Raped and Freezin'"]
    assert caplog.text.count("Tracking 'Raped and Freezin''") == 1


@pytest.mark.asyncio
async def test_radio_paradise_on_a_wiim(monkeypatch):
    # As the WiiM reported it at 10:01-10:12: every song an ordinary track with
    # its own album and length, each new title first sent with the previous
    # song's length, and a 4-second station break between songs.
    r = Rig(monkeypatch)
    await r.show("Run", 243, state="buffering", album="Final Straw", artist="Snow Patrol")
    await r.show("Run", 351, album="Final Straw", artist="Snow Patrol")
    await r.play("Run", 351, 120, album="Final Straw", artist="Snow Patrol")  # tuned in late
    brk = dict(album=None, artist="Commercial-free")
    await r.show("Listener-supported", 351, state="buffering", **brk)
    await r.show("Listener-supported", 4, **brk)
    r.now += 4
    await r.show("Listener-supported", 4, **brk)  # a 10s tick landing in the break
    r.now += 1
    hs = dict(album="Chills & Fever", artist="Samantha Fish")
    await r.show("Hello Stranger", 4, state="buffering", **hs)
    await r.show("Hello Stranger", 255, **hs)
    await r.play("Hello Stranger", 255, 255, **hs)
    await r.show("Jacaré", 255, state="buffering", album="BREAD", artist="Sofi Tukker")
    music = r.listens()
    assert [m["track_name"] for m in music] == ["Hello Stranger"]
    assert music[0]["release_name"] == "Chills & Fever"
    assert music[0]["additional_info"]["duration_ms"] == 255_000


@pytest.mark.asyncio
async def test_a_track_under_30_seconds_is_never_scrobbled(monkeypatch, caplog):
    caplog.set_level(logging.DEBUG, logger=mod.__name__)
    r = Rig(monkeypatch)
    await r.show("Interlude", 25)
    await r.play("Interlude", 25, 30)
    await r.show("Next", 200)
    assert r.listens() == []
    assert "Not scrobbled 'Interlude' by 'Baaba Maal': shorter than 30s" in caplog.text
