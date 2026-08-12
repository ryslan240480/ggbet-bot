import json
import logging
import os
import time

import requests
import telebot

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("ggbet_bot_full_strategy")

REQUEST_TIMEOUT = 30
POLL_INTERVAL = 60
PREMATCH_FILE = "prematch_signals.json"


def require_env(name):
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"Не задана обязательная переменная окружения {name}")
    return value


TELEGRAM_TOKEN = require_env('TELEGRAM_TOKEN')
CHAT_ID = require_env('CHAT_ID')
API_KEY = require_env('ODDS_API_KEY')

bot = telebot.TeleBot(TELEGRAM_TOKEN)


def load_prematch_signals():
    if not os.path.exists(PREMATCH_FILE):
        return {}
    try:
        with open(PREMATCH_FILE, "r") as f:
            return json.load(f)
    except (json.JSONDecodeError, UnicodeDecodeError):
        backup = f"{PREMATCH_FILE}.corrupt"
        os.replace(PREMATCH_FILE, backup)
        logger.exception(
            "Файл %s повреждён, сохранён как %s, состояние сброшено",
            PREMATCH_FILE,
            backup,
        )
        return {}


def save_prematch_signals(data):
    tmp_path = f"{PREMATCH_FILE}.tmp"
    with open(tmp_path, "w") as f:
        json.dump(data, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp_path, PREMATCH_FILE)


def fetch_odds():
    url = 'https://api.the-odds-api.com/v4/sports/basketball/odds'
    params = {
        'regions': 'eu',
        'markets': 'h2h',
        'oddsFormat': 'decimal',
        'bookmakers': 'ggbet',
        'apiKey': API_KEY
    }
    response = requests.get(url, params=params, timeout=REQUEST_TIMEOUT)
    response.raise_for_status()
    try:
        return response.json()
    except ValueError as exc:
        raise RuntimeError("Некорректный JSON в ответе API коэффициентов") from exc


def process_event(event, tracked, updated_tracked):
    match_id = event["id"]
    home = event["home_team"]
    away = event["away_team"]
    if not event.get("bookmakers"):
        return

    for bookmaker in event["bookmakers"]:
        for market in bookmaker.get("markets", []):
            if market.get("key") != "h2h":
                continue
            outcomes = market.get("outcomes") or []
            if len(outcomes) != 2:
                continue

            team1, team2 = outcomes
            odds1, odds2 = team1["price"], team2["price"]

            if match_id not in tracked:
                if not (1.6 <= odds1 <= 2.4 and 1.6 <= odds2 <= 2.4):
                    continue
                if odds1 > odds2:
                    chosen, wait_for = team1, team2
                else:
                    chosen, wait_for = team2, team1
                msg = f"ПРЕДМАТЧ: {home} vs {away}\nСтавка: {chosen['name']} @ {chosen['price']}"
                # Матч попадает в отслеживаемые только после успешной отправки,
                # иначе лайв-сигнал пришёл бы без предматчевого.
                bot.send_message(CHAT_ID, msg)
                updated_tracked[match_id] = {
                    "match": f"{home} vs {away}",
                    "team": chosen["name"],
                    "opponent": wait_for["name"]
                }
            else:
                opponent = tracked[match_id]["opponent"]
                for out in outcomes:
                    if out["name"] == opponent and out["price"] >= 2.4:
                        msg = f"ЛАЙВ-СИГНАЛ: {home} vs {away}\nСтавка на: {opponent} @ {out['price']}"
                        bot.send_message(CHAT_ID, msg)
                        break


def check_strategy():
    data = fetch_odds()
    tracked = load_prematch_signals()
    updated_tracked = tracked.copy()

    failures = 0
    for event in data:
        try:
            process_event(event, tracked, updated_tracked)
        except Exception:
            failures += 1
            logger.exception("Ошибка обработки события %s", event.get("id"))

    save_prematch_signals(updated_tracked)

    if failures:
        raise RuntimeError(f"Не удалось обработать событий: {failures}")


if __name__ == "__main__":
    logger.info("Бот запущен и работает...")
    while True:
        try:
            check_strategy()
        except Exception:
            logger.exception("Ошибка в цикле")
        time.sleep(POLL_INTERVAL)
