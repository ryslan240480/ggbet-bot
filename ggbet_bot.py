import logging
import os
import time

import requests
import telebot

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("ggbet_bot")

REQUEST_TIMEOUT = 30
POLL_INTERVAL = 60


def require_env(name):
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"Не задана обязательная переменная окружения {name}")
    return value


TELEGRAM_TOKEN = require_env('TELEGRAM_TOKEN')
API_KEY = require_env('API_KEY')
CHAT_ID = require_env('CHAT_ID')

bot = telebot.TeleBot(TELEGRAM_TOKEN)


def fetch_odds():
    url = 'https://api.the-odds-api.com/v4/sports/basketball_nba/odds'
    params = {
        'regions': 'eu',
        'markets': 'h2h',
        'oddsFormat': 'decimal',
        'apiKey': API_KEY
    }
    response = requests.get(url, params=params, timeout=REQUEST_TIMEOUT)
    response.raise_for_status()
    try:
        data = response.json()
    except ValueError as exc:
        raise RuntimeError("Некорректный JSON в ответе API коэффициентов") from exc

    matches = []
    for event in data:
        if not event.get('bookmakers'):
            logger.debug("Событие %s без букмекеров, пропущено", event.get('id'))
            continue
        for bookmaker in event['bookmakers']:
            for market in bookmaker.get('markets', []):
                if market.get('key') != 'h2h':
                    continue
                outcomes = market.get('outcomes') or []
                if len(outcomes) != 2:
                    continue
                team1, team2 = outcomes
                if 1.6 <= team1['price'] <= 2.4 and 1.6 <= team2['price'] <= 2.4:
                    matches.append(
                        f"{event['home_team']} vs {event['away_team']} - {team1['price']} / {team2['price']}"
                    )
    return matches


def send_telegram_message(message):
    bot.send_message(CHAT_ID, message)


if __name__ == "__main__":
    logger.info("Бот запущен и работает...")
    while True:
        try:
            matches = fetch_odds()
        except Exception:
            logger.exception("Не удалось получить коэффициенты")
            matches = []

        if not matches:
            logger.info("Подходящих матчей не найдено.")

        for match in matches:
            logger.info("Найден матч: %s", match)
            try:
                send_telegram_message(f"Найден матч: {match}")
            except Exception:
                logger.exception("Не удалось отправить сообщение о матче %s", match)

        time.sleep(POLL_INTERVAL)
