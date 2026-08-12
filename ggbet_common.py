"""Shared utilities for the GGBet Telegram bots."""

import json
import os
import time

import requests
import telebot

ODDS_API_URL_TEMPLATE = 'https://api.the-odds-api.com/v4/sports/{sport}/odds'
MIN_ODDS = 1.6
MAX_ODDS = 2.4


def get_env(*names, default=None):
    """Return the first non-empty value among the given environment variables."""
    for name in names:
        value = os.environ.get(name)
        if value:
            return value
    return default


def create_bot(token=None):
    return telebot.TeleBot(token or get_env('TELEGRAM_TOKEN'))


def make_sender(bot, chat_id=None):
    """Build a function sending a message to chat_id, logging failures."""
    chat_id = chat_id or get_env('CHAT_ID')

    def send(message):
        try:
            bot.send_message(chat_id, message)
        except Exception as exc:
            print(f"Ошибка отправки сообщения: {exc}")

    return send


def fetch_odds(sport, api_key, bookmakers=None, regions='eu', markets='h2h',
               odds_format='decimal'):
    """Fetch odds from the-odds-api, returning [] on any error."""
    params = {
        'regions': regions,
        'markets': markets,
        'oddsFormat': odds_format,
        'apiKey': api_key,
    }
    if bookmakers:
        params['bookmakers'] = bookmakers
    try:
        response = requests.get(ODDS_API_URL_TEMPLATE.format(sport=sport), params=params)
    except Exception as exc:
        print(f"Ошибка получения данных: {exc}")
        return []
    if response.status_code != 200:
        print(f"Ошибка запроса: {response.status_code}")
        return []
    return response.json()


def iter_h2h_pairs(events, market_key='h2h'):
    """Yield (event, (outcome1, outcome2)) for every two-way market of events."""
    for event in events:
        if not event.get('bookmakers'):
            continue
        for bookmaker in event['bookmakers']:
            for market in bookmaker['markets']:
                if market['key'] != market_key:
                    continue
                outcomes = market['outcomes']
                if len(outcomes) != 2:
                    continue
                yield event, tuple(outcomes)


def is_in_odds_range(*outcomes, minimum=MIN_ODDS, maximum=MAX_ODDS):
    return all(minimum <= outcome['price'] <= maximum for outcome in outcomes)


def load_json(path, default=None):
    if os.path.exists(path):
        with open(path, 'r') as handle:
            return json.load(handle)
    return {} if default is None else default


def save_json(path, data):
    with open(path, 'w') as handle:
        json.dump(data, handle)


def run_loop(step, interval=60, banner="Бот запущен и работает..."):
    """Run step() forever, logging exceptions and sleeping between runs."""
    print(banner)
    while True:
        try:
            step()
        except Exception as exc:
            print(f"Ошибка в основном цикле: {exc}")
        time.sleep(interval)
