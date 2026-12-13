"""Shared fixtures: the scrobbler never opens a real HTTP session in tests."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from custom_components.listenbrainz_scrobbler import scrobbler


@pytest.fixture(autouse=True)
def no_real_session(monkeypatch):
    monkeypatch.setattr(scrobbler, "async_get_clientsession", lambda hass: MagicMock())
