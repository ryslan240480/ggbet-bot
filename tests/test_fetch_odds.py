import os
from unittest.mock import patch

os.environ.setdefault('TELEGRAM_TOKEN', '123:dummy')
os.environ.setdefault('CHAT_ID', '0')
os.environ.setdefault('API_KEY', 'dummy')

import ggbet_bot


class FakeResponse:
    def __init__(self, status_code, payload=None):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


def make_event(prices, market_key='h2h', home='Lakers', away='Celtics'):
    outcomes = [{'name': f'Team{i}', 'price': price} for i, price in enumerate(prices)]
    return {
        'home_team': home,
        'away_team': away,
        'bookmakers': [{'markets': [{'key': market_key, 'outcomes': outcomes}]}],
    }


def fetch_with(payload, status_code=200):
    with patch('ggbet_bot.requests.get', return_value=FakeResponse(status_code, payload)) as mocked:
        result = ggbet_bot.fetch_odds()
    return result, mocked


def test_balanced_match_is_included_and_formatted():
    result, mocked = fetch_with([make_event([1.8, 2.1])])
    assert result == ['Lakers vs Celtics - 1.8 / 2.1']
    assert mocked.call_count == 1


def test_range_boundaries_are_inclusive():
    result, _ = fetch_with([make_event([1.6, 2.4])])
    assert result == ['Lakers vs Celtics - 1.6 / 2.4']


def test_price_outside_range_is_excluded():
    assert fetch_with([make_event([1.5, 2.1])])[0] == []
    assert fetch_with([make_event([1.8, 2.5])])[0] == []


def test_events_without_bookmakers_are_skipped():
    no_key = {'home_team': 'A', 'away_team': 'B'}
    empty = {'home_team': 'A', 'away_team': 'B', 'bookmakers': []}
    assert fetch_with([no_key, empty])[0] == []


def test_non_h2h_market_is_ignored():
    assert fetch_with([make_event([1.8, 2.1], market_key='totals')])[0] == []


def test_market_without_exactly_two_outcomes_is_ignored():
    assert fetch_with([make_event([1.8])])[0] == []
    assert fetch_with([make_event([1.8, 2.1, 1.9])])[0] == []


def test_non_200_response_returns_error_string():
    result, _ = fetch_with(None, status_code=429)
    assert result == ['Ошибка при запросе коэффициентов: 429']
