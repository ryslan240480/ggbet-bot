from ggbet_common import (
    MAX_ODDS,
    create_bot,
    fetch_odds,
    get_env,
    is_in_odds_range,
    iter_h2h_pairs,
    load_json,
    make_sender,
    run_loop,
    save_json,
)

API_KEY = get_env('ODDS_API_KEY', 'API_KEY')
SPORT = 'basketball'
BOOKMAKERS = 'ggbet'
PREMATCH_FILE = "prematch_signals.json"

bot = create_bot()
send_telegram_message = make_sender(bot)


def check_strategy():
    data = fetch_odds(SPORT, API_KEY, bookmakers=BOOKMAKERS)
    tracked = load_json(PREMATCH_FILE)
    updated_tracked = tracked.copy()

    for event, (team1, team2) in iter_h2h_pairs(data):
        match_id = event["id"]
        home, away = event["home_team"], event["away_team"]

        if match_id not in tracked:
            if is_in_odds_range(team1, team2):
                if team1["price"] > team2["price"]:
                    chosen, wait_for = team1, team2
                else:
                    chosen, wait_for = team2, team1
                send_telegram_message(
                    f"ПРЕДМАТЧ: {home} vs {away}\nСтавка: {chosen['name']} @ {chosen['price']}"
                )
                updated_tracked[match_id] = {
                    "match": f"{home} vs {away}",
                    "team": chosen["name"],
                    "opponent": wait_for["name"],
                }
        else:
            opponent = tracked[match_id]["opponent"]
            for out in (team1, team2):
                if out["name"] == opponent and out["price"] >= MAX_ODDS:
                    send_telegram_message(
                        f"ЛАЙВ-СИГНАЛ: {home} vs {away}\nСтавка на: {opponent} @ {out['price']}"
                    )
                    break

    save_json(PREMATCH_FILE, updated_tracked)


if __name__ == "__main__":
    run_loop(check_strategy)
