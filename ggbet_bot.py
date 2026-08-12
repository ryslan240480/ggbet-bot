from ggbet_common import (
    create_bot,
    fetch_odds,
    get_env,
    is_in_odds_range,
    iter_h2h_pairs,
    make_sender,
    run_loop,
)

API_KEY = get_env('API_KEY', 'ODDS_API_KEY')
SPORT = 'basketball_nba'

bot = create_bot()
send_telegram_message = make_sender(bot)


def find_matches():
    matches = []
    for event, (team1, team2) in iter_h2h_pairs(fetch_odds(SPORT, API_KEY)):
        if is_in_odds_range(team1, team2):
            matches.append(
                f"{event['home_team']} vs {event['away_team']} - {team1['price']} / {team2['price']}"
            )
    return matches


def check_matches():
    matches = find_matches()
    if not matches:
        print("Подходящих матчей не найдено.")
        return
    for match in matches:
        print(f"Найден матч: {match}")
        send_telegram_message(f"Найден матч: {match}")


if __name__ == "__main__":
    run_loop(check_matches)
