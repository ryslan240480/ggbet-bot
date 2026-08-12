import json

import pytest

import ggbet_bot_full_strategy as strategy


class FakeResponse:
    def __init__(self, status_code, payload=None):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


def make_event(match_id, home, away, outcomes, market_key="h2h"):
    return {
        "id": match_id,
        "home_team": home,
        "away_team": away,
        "bookmakers": [{"markets": [{"key": market_key, "outcomes": outcomes}]}],
    }


@pytest.fixture(autouse=True)
def prematch_file(tmp_path, monkeypatch):
    path = tmp_path / "prematch_signals.json"
    monkeypatch.setattr(strategy, "PREMATCH_FILE", str(path))
    return path


@pytest.fixture
def sent_messages(monkeypatch):
    sent = []
    monkeypatch.setattr(
        strategy.bot,
        "send_message",
        lambda chat_id, message: sent.append((chat_id, message)),
    )
    return sent


def set_odds_response(monkeypatch, response):
    captured = {}

    def fake_get(url, params=None):
        captured["url"] = url
        captured["params"] = params
        if isinstance(response, Exception):
            raise response
        return response

    monkeypatch.setattr(strategy.requests, "get", fake_get)
    return captured


def test_load_prematch_signals_returns_empty_dict_when_file_missing():
    assert strategy.load_prematch_signals() == {}


def test_save_and_load_prematch_signals_roundtrip(prematch_file):
    data = {"1": {"match": "A vs B", "team": "A", "opponent": "B"}}

    strategy.save_prematch_signals(data)

    assert json.loads(prematch_file.read_text()) == data
    assert strategy.load_prematch_signals() == data


def test_fetch_odds_returns_payload_and_uses_ggbet_bookmaker(monkeypatch):
    captured = set_odds_response(monkeypatch, FakeResponse(200, [{"id": "1"}]))

    assert strategy.fetch_odds() == [{"id": "1"}]
    assert captured["params"]["bookmakers"] == "ggbet"
    assert captured["params"]["apiKey"] == strategy.API_KEY


def test_fetch_odds_returns_empty_list_on_bad_status(monkeypatch, capsys):
    set_odds_response(monkeypatch, FakeResponse(500))

    assert strategy.fetch_odds() == []
    assert "500" in capsys.readouterr().out


def test_fetch_odds_returns_empty_list_on_request_exception(monkeypatch, capsys):
    set_odds_response(monkeypatch, RuntimeError("network down"))

    assert strategy.fetch_odds() == []
    assert "network down" in capsys.readouterr().out


def test_check_strategy_sends_prematch_signal_for_higher_priced_outcome(
    monkeypatch, sent_messages
):
    set_odds_response(
        monkeypatch,
        FakeResponse(
            200,
            [
                make_event(
                    "m1",
                    "Home",
                    "Away",
                    [{"name": "Home", "price": 1.7}, {"name": "Away", "price": 2.3}],
                )
            ],
        ),
    )

    strategy.check_strategy()

    assert len(sent_messages) == 1
    chat_id, message = sent_messages[0]
    assert chat_id == strategy.CHAT_ID
    assert message.startswith("ПРЕДМАТЧ: Home vs Away")
    assert "Away @ 2.3" in message
    assert strategy.load_prematch_signals() == {
        "m1": {"match": "Home vs Away", "team": "Away", "opponent": "Home"}
    }


def test_check_strategy_tracks_home_team_when_it_has_higher_odds(
    monkeypatch, sent_messages
):
    set_odds_response(
        monkeypatch,
        FakeResponse(
            200,
            [
                make_event(
                    "m1",
                    "Home",
                    "Away",
                    [{"name": "Home", "price": 2.3}, {"name": "Away", "price": 1.7}],
                )
            ],
        ),
    )

    strategy.check_strategy()

    assert strategy.load_prematch_signals()["m1"]["team"] == "Home"
    assert strategy.load_prematch_signals()["m1"]["opponent"] == "Away"


@pytest.mark.parametrize(
    "outcomes",
    [
        [{"name": "Home", "price": 1.5}, {"name": "Away", "price": 2.0}],
        [{"name": "Home", "price": 2.0}, {"name": "Away", "price": 2.5}],
    ],
)
def test_check_strategy_ignores_matches_outside_odds_range(
    monkeypatch, sent_messages, outcomes
):
    set_odds_response(
        monkeypatch, FakeResponse(200, [make_event("m1", "Home", "Away", outcomes)])
    )

    strategy.check_strategy()

    assert sent_messages == []
    assert strategy.load_prematch_signals() == {}


def test_check_strategy_ignores_non_h2h_markets_and_events_without_bookmakers(
    monkeypatch, sent_messages
):
    event_without_bookmakers = {
        "id": "m0",
        "home_team": "A",
        "away_team": "B",
        "bookmakers": [],
    }
    set_odds_response(
        monkeypatch,
        FakeResponse(
            200,
            [
                event_without_bookmakers,
                make_event(
                    "m1",
                    "Home",
                    "Away",
                    [{"name": "Home", "price": 2.0}, {"name": "Away", "price": 2.0}],
                    market_key="totals",
                ),
            ],
        ),
    )

    strategy.check_strategy()

    assert sent_messages == []


def test_check_strategy_ignores_markets_without_two_outcomes(
    monkeypatch, sent_messages
):
    set_odds_response(
        monkeypatch,
        FakeResponse(
            200,
            [
                make_event(
                    "m1",
                    "Home",
                    "Away",
                    [
                        {"name": "Home", "price": 2.0},
                        {"name": "Draw", "price": 2.0},
                        {"name": "Away", "price": 2.0},
                    ],
                )
            ],
        ),
    )

    strategy.check_strategy()

    assert sent_messages == []


def test_check_strategy_sends_live_signal_when_opponent_odds_rise(
    monkeypatch, sent_messages
):
    strategy.save_prematch_signals(
        {"m1": {"match": "Home vs Away", "team": "Away", "opponent": "Home"}}
    )
    set_odds_response(
        monkeypatch,
        FakeResponse(
            200,
            [
                make_event(
                    "m1",
                    "Home",
                    "Away",
                    [{"name": "Home", "price": 2.5}, {"name": "Away", "price": 1.4}],
                )
            ],
        ),
    )

    strategy.check_strategy()

    assert len(sent_messages) == 1
    assert sent_messages[0][1].startswith("ЛАЙВ-СИГНАЛ: Home vs Away")
    assert "Home @ 2.5" in sent_messages[0][1]


def test_check_strategy_keeps_tracked_signal_after_live_signal(
    monkeypatch, sent_messages
):
    tracked = {"m1": {"match": "Home vs Away", "team": "Away", "opponent": "Home"}}
    strategy.save_prematch_signals(tracked)
    set_odds_response(
        monkeypatch,
        FakeResponse(
            200,
            [
                make_event(
                    "m1",
                    "Home",
                    "Away",
                    [{"name": "Home", "price": 2.5}, {"name": "Away", "price": 1.4}],
                )
            ],
        ),
    )

    strategy.check_strategy()

    assert strategy.load_prematch_signals() == tracked


def test_check_strategy_does_not_send_live_signal_below_threshold(
    monkeypatch, sent_messages
):
    strategy.save_prematch_signals(
        {"m1": {"match": "Home vs Away", "team": "Away", "opponent": "Home"}}
    )
    set_odds_response(
        monkeypatch,
        FakeResponse(
            200,
            [
                make_event(
                    "m1",
                    "Home",
                    "Away",
                    [{"name": "Home", "price": 2.39}, {"name": "Away", "price": 1.6}],
                )
            ],
        ),
    )

    strategy.check_strategy()

    assert sent_messages == []


def test_check_strategy_handles_empty_odds_payload(monkeypatch, sent_messages):
    set_odds_response(monkeypatch, FakeResponse(200, []))

    strategy.check_strategy()

    assert sent_messages == []
    assert strategy.load_prematch_signals() == {}
