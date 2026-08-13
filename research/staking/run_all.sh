#!/usr/bin/env bash
# Reproduce every scenario used in the report.
set -euo pipefail
cd "$(dirname "$0")"

python3 download_data.py

# 1. Positive-edge stream on real archives: fair price from the de-margined
#    average close, bet taken at the best available closing price.
python3 backtest.py --tag europe_value --price max --prob-source market \
  --edge-threshold 0.02 --mc-runs 200

# 2. Same bet stream trimmed to the article's 4 624 events (random draw,
#    chronology preserved) - the sample size the article reports on.
cp results/bets_europe_value.csv results/bets_europe_value_4624.csv
python3 backtest.py --tag europe_value_4624 --reuse-bets --sample-size 4624 \
  --sample-mode random --mc-runs 300

# 3. Same rule, but only low-odds selections (<= 2.5): shows how much of the
#    drawdown depends on the odds profile rather than on the staking percentage.
python3 backtest.py --tag europe_value_lowodds --price max --prob-source market \
  --edge-threshold 0.02 --max-odds 2.5 --mc-runs 200

# 4. Greek Super League only, same selection rule (thin, slightly negative edge).
python3 backtest.py --tag greece_value --leagues G1 --price max --prob-source market \
  --edge-threshold 0.02 --mc-runs 300

# 5. Greek Super League with a naive in-house Poisson model at average closing
#    prices - a realistically bad model (strongly negative edge).
python3 backtest.py --tag greece_poisson --leagues G1 --price avg --prob-source poisson \
  --edge-threshold 0.02 --mc-runs 300

# 6. Controlled +2% edge on the real odds distribution (isolates the staking rule).
cp results/bets_europe_value.csv results/bets_synthetic2pct.csv
python3 backtest.py --tag synthetic2pct --reuse-bets --sample-size 4624 \
  --sample-mode random --edge-mode synthetic --target-edge 0.02 --mc-runs 300

python3 edge_scan.py --tag greece --leagues G1
python3 edge_scan.py --tag europe --thresholds 0.02

# Мар'їн's edge-vs-price hypothesis: is the realised edge proportional to
# sqrt(k - 1), as his stake formula assumes?
python3 maryin_check.py --tag europe --price max --prob-source market
python3 maryin_check.py --tag greece --leagues G1 --price max --prob-source market

python3 report.py
