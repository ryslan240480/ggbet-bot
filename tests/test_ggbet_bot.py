import pytest

import ggbet_bot


class FakeResponse:
    def __init__(self, status_code, payload=None):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


def make_event(home, away, price1, price2, market_key="h2h", bookmakers=None):
    if bookmakers is None:
        bookmakers = [
            {
                "markets": [
                    {
                        "key": market_key,
                        "outcomes": [
                            {"name": home, "price": price1},
                            {"name": away, "price": price2},
                        ],
                    }
                ]
            }
        ]
    return {"home_team": home, "away_team": away, "bookmakers": bookmakers}


@pytest.fixture
def captured_request(monkeypatch):
    calls = {}

    def fake_get(url, params=None):
        calls["url"] = url
        calls["params"] = params
        return calls["response"]

    monkeypatch.setattr(ggbet_bot.requests, "get", fake_get)
    return calls


def test_fetch_odds_returns_matches_within_odds_range(captured_request):
    captured_request["response"] = FakeResponse(
        200, [make_event("Lakers", "Bulls", 1.6, 2.4)]
    )

    assert ggbet_bot.fetch_odds() == ["Lakers vs Bulls - 1.6 / 2.4"]
    assert captured_request["url"].endswith("/sports/basketball_nba/odds")
    assert captured_request["params"]["markets"] == "h2h"
    assert captured_request["params"]["apiKey"] == ggbet_bot.API_KEY


@pytest.mark.parametrize(
    "price1,price2",
    [(1.5, 2.0), (2.0, 2.5), (1.01, 1.02), (3.0, 1.9)],
)
def test_fetch_odds_skips_matches_outside_odds_range(captured_request, price1, price2):
    captured_request["response"] = FakeResponse(
        200, [make_event("Lakers", "Bulls", price1, price2)]
    )

    assert ggbet_bot.fetch_odds() == []


def test_fetch_odds_skips_events_without_bookmakers(captured_request):
    captured_request["response"] = FakeResponse(
        200,
        [
            {"home_team": "A", "away_team": "B", "bookmakers": []},
            {"home_team": "C", "away_team": "D"},
        ],
    )

    assert ggbet_bot.fetch_odds() == []


def test_fetch_odds_ignores_non_h2h_markets(captured_request):
    captured_request["response"] = FakeResponse(
        200, [make_event("Lakers", "Bulls", 2.0, 2.0, market_key="totals")]
    )

    assert ggbet_bot.fetch_odds() == []


def test_fetch_odds_ignores_markets_without_two_outcomes(captured_request):
    event = make_event(
        "Lakers",
        "Bulls",
        2.0,
        2.0,
        bookmakers=[
            {
                "markets": [
                    {
                        "key": "h2h",
                        "outcomes": [
                            {"name": "Lakers", "price": 2.0},
                            {"name": "Bulls", "price": 2.0},
                            {"name": "Draw", "price": 2.0},
                        ],
                    }
                ]
            }
        ],
    )
    captured_request["response"] = FakeResponse(200, [event])

    assert ggbet_bot.fetch_odds() == []


def test_fetch_odds_collects_one_entry_per_matching_bookmaker(captured_request):
    market = {
        "key": "h2h",
        "outcomes": [
            {"name": "Lakers", "price": 1.9},
            {"name": "Bulls", "price": 2.0},
        ],
    }
    event = make_event(
        "Lakers",
        "Bulls",
        1.9,
        2.0,
        bookmakers=[{"markets": [market]}, {"markets": [market]}],
    )
    captured_request["response"] = FakeResponse(200, [event])

    assert ggbet_bot.fetch_odds() == ["Lakers vs Bulls - 1.9 / 2.0"] * 2


def test_fetch_odds_returns_error_message_on_bad_status(captured_request):
    captured_request["response"] = FakeResponse(429)

    matches = ggbet_bot.fetch_odds()

    assert len(matches) == 1
    assert "429" in matches[0]


def test_send_telegram_message_sends_to_configured_chat(monkeypatch):
    sent = []
    monkeypatch.setattr(
        ggbet_bot.bot,
        "send_message",
        lambda chat_id, message: sent.append((chat_id, message)),
    )

    ggbet_bot.send_telegram_message("hello")

    assert sent == [(ggbet_bot.CHAT_ID, "hello")]


def test_send_telegram_message_swallows_errors(monkeypatch, capsys):
    def boom(chat_id, message):
        raise RuntimeError("telegram down")

    monkeypatch.setattr(ggbet_bot.bot, "send_message", boom)

    ggbet_bot.send_telegram_message("hello")

    assert "telegram down" in capsys.readouterr().out
