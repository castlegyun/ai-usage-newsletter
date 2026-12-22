"""봇에게 아무 말이나 한 번 보낸 뒤 실행하면, 받는 사람 번호(chat id)를 찾아 .env 에 적는다. 토큰은 출력하지 않는다."""
import os, re, sys
from pathlib import Path

import requests
from dotenv import load_dotenv

sys.stdout.reconfigure(encoding="utf-8")
ENV = Path(__file__).resolve().parent / ".env"
load_dotenv(ENV)
token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
if not token:
    sys.exit("TELEGRAM_BOT_TOKEN이 비어 있습니다.")
try:
    r = requests.get(f"https://api.telegram.org/bot{token}/getUpdates", timeout=20)
except requests.RequestException as e:
    sys.exit(f"연결 실패({type(e).__name__})")
if r.status_code != 200:
    sys.exit(f"텔레그램이 거절함(HTTP {r.status_code}). 토큰을 확인하세요.")
people = {u["message"]["chat"]["id"]: u["message"]["chat"].get("first_name", "") for u in r.json()["result"] if u.get("message", {}).get("chat", {}).get("type") == "private"}
if len(people) != 1:
    sys.exit("봇이 받은 메시지가 없습니다. 텔레그램에서 봇에게 아무 말이나 보낸 뒤 다시 실행하세요." if not people else f"말을 건 사람이 {len(people)}명이라 고르지 못했습니다. .env에 직접 적어 주세요.")
ENV.write_text(re.sub(r"(?m)^TELEGRAM_CHAT_ID=.*$", f"TELEGRAM_CHAT_ID={next(iter(people))}", ENV.read_text(encoding="utf-8-sig")), encoding="utf-8")
print("받는 사람 번호를 .env에 적었습니다.")
