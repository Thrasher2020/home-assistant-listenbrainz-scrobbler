"""Tests for the scrobbling conditions gate."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

from custom_components.listenbrainz_scrobbler.scrobbler import ListenBrainzScrobbler
from custom_components.listenbrainz_scrobbler.const import CONF_CHECK_ENTITIES


def _scrobbler(check_entities, states):
    hass = MagicMock()
    hass.states.get.side_effect = lambda entity_id: states.get(entity_id)
    config = {
        "url": "http://localhost:9078",
        "token": "t",
        "players": ["media_player.kitchen"],
        CONF_CHECK_ENTITIES: check_entities,
    }
    return ListenBrainzScrobbler(hass, config)


def _state(value):
    return SimpleNamespace(state=value)


def test_no_conditions_always_allows():
    assert _scrobbler([], {})._conditions_met() is True


def test_person_must_be_home():
    s = _scrobbler(["person.alice"], {"person.alice": _state("home")})
    assert s._conditions_met() is True
    s = _scrobbler(["person.alice"], {"person.alice": _state("not_home")})
    assert s._conditions_met() is False


def test_switch_and_input_boolean_must_be_on():
    states = {"switch.studio": _state("on"), "input_boolean.guest": _state("off")}
    assert _scrobbler(["switch.studio"], states)._conditions_met() is True
    assert _scrobbler(["input_boolean.guest"], states)._conditions_met() is False


def test_missing_state_blocks():
    assert _scrobbler(["switch.gone"], {})._conditions_met() is False


def test_all_conditions_must_pass():
    states = {"person.alice": _state("home"), "switch.studio": _state("off")}
    s = _scrobbler(["person.alice", "switch.studio"], states)
    assert s._conditions_met() is False


def test_unsupported_domain_blocks():
    s = _scrobbler(["sensor.thing"], {"sensor.thing": _state("on")})
    assert s._conditions_met() is False
