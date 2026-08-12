import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("TELEGRAM_TOKEN", "123456789:TESTTESTTESTTESTTESTTESTTESTTESTTES")
os.environ.setdefault("CHAT_ID", "42")
os.environ.setdefault("API_KEY", "test-api-key")
os.environ.setdefault("ODDS_API_KEY", "test-odds-api-key")
