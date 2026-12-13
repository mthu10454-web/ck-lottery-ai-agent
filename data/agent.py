import os
import sys
import csv
from pathlib import Path
from datetime import datetime, timezone, timedelta
import requests

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from data.summary import build_summary, load_results

CSV_PATH = "data/results.csv"
FETCH_URL = os.environ.get("LOTTERY_SOURCE_URL", "").strip()
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "").strip()

# Thai time (+07:00) helper
TH_TZ = timezone(timedelta(hours=7))


def derive_size(number_str: str, raw_size: str = "") -> str:
    """
    raw_size တွင် B / S (သို့မဟုတ် Big / Small) ပါလျှင် ယူမည်။
    မပါပါက ထွက်ဂဏန်း (0-9) ကို ကြည့်ပြီး 5 နှင့်အထက်ဆို 'B'၊ 5 အောက်ဆို 'S' ဟု အလိုအလျောက် တွက်မည်။
    """
    s = str(raw_size or "").strip().upper()
    if s in ("B", "BIG"):
        return "B"
    if s in ("S", "SMALL"):
        return "S"

    digits = "".join(ch for ch in str(number_str) if ch.isdigit())
    if digits:
        val = int(digits[-1])
        return "B" if val >= 5 else "S"
    return "S"


def ensure_csv_exists(path: str) -> None:
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    if not os.path.exists(path):
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["period", "number", "size"])


def load_existing_periods(path: str) -> set[str]:
    existing = set()
    if not os.path.exists(path):
        return existing
    with open(path, "r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            p = str(row.get("period") or row.get("round") or "").strip()
            if p:
                existing.add(p)
    return existing


def fetch_latest_records(url: str) -> list[dict]:
    """
    API သို့မဟုတ် Website မှ ရလဒ်များကို ယူ၍
    [{"period": "20261213100020233", "number": "5", "size": "B"}, ...] ပုံစံ ပြန်ပေးမည်။
    """
    if not url:
        print("LOTTERY_SOURCE_URL is not set. Skipping remote fetch.")
        return []

    resp = requests.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0"})
    resp.raise_for_status()

    content_type = resp.headers.get("Content-Type", "").lower()

    # Case A: JSON API response
    if "application/json" in content_type or resp.text.strip().startswith(("{", "[")):
        payload = resp.json()
        items = payload.get("data") if isinstance(payload, dict) else payload
        records = []
        if isinstance(items, list):
            for item in items:
                if not isinstance(item, dict):
                    continue
                period_id = str(
                    item.get("period")
                    or item.get("round")
                    or item.get("issue")
                    or item.get("id")
                    or ""
                ).strip()
                number = str(
                    item.get("number")
                    or item.get("result")
                    or item.get("win_number")
                    or ""
                ).strip()
                raw_size = str(
                    item.get("size")
                    or item.get("bs")
                    or item.get("big_small")
                    or ""
                ).strip()

                if period_id and number:
                    records.append({
                        "period": period_id,
                        "number": number,
                        "size": derive_size(number, raw_size),
                    })
        return records

    # Case B: HTML Website table fallback
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(resp.text, "html.parser")
    records = []
    for tr in soup.select("table tr"):
        cols = [td.get_text(strip=True) for td in tr.find_all(["td", "th"])]
        if len(cols) >= 2 and cols[0].isdigit():
            period_id = cols[0]
            number = cols[1]
            raw_size = cols[2] if len(cols) >= 3 else ""
            records.append({
                "period": period_id,
                "number": number,
                "size": derive_size(number, raw_size),
            })
    return records


def append_new_records(path: str, records: list[dict]) -> int:
    existing_periods = load_existing_periods(path)
    new_rows = []

    for rec in records:
        p = str(rec.get("period", "")).strip()
        n = str(rec.get("number", "")).strip()
        s = derive_size(n, str(rec.get("size", "")).strip())

        if p and n and p not in existing_periods:
            new_rows.append([p, n, s])
            existing_periods.add(p)

    if new_rows:
        with open(path, "a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerows(new_rows)

    return len(new_rows)


def send_telegram_message(message: str) -> None:
    """
    TELEGRAM_BOT_TOKEN နှင့် TELEGRAM_CHAT_ID ကို အသုံးပြု၍ Telegram သို့ message ပို့မည်။
    """
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        print("TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID is not set. Skipping Telegram send.")
        return

    text = (message or "").strip()
    if not text:
        print("Summary message is empty. Skipping Telegram send.")
        return

    # Telegram message limit is 4096 chars
    if len(text) > 4000:
        text = text[:4000] + "\n..."

    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": text,
        "disable_web_page_preview": True,
    }

    try:
        resp = requests.post(url, data=payload, timeout=20)
        resp.raise_for_status()
        data = resp.json()
        if data.get("ok"):
            print("Telegram message sent successfully.")
        else:
            print(f"Telegram API error: {data}")
    except Exception as e:
        print(f"Failed to send Telegram message: {e}")


def main() -> None:
    ensure_csv_exists(CSV_PATH)
    records = fetch_latest_records(FETCH_URL)
    added_count = append_new_records(CSV_PATH, records)
    now_th = datetime.now(TH_TZ).strftime("%Y-%m-%d %H:%M:%S +07:00")
    print(f"[{now_th}] Fetched {len(records)} records. Added {added_count} new rows to {CSV_PATH}.")
    print()

    summary_text = build_summary(load_results(), recent_n=20)
    print(summary_text)

    if added_count > 0:
        send_telegram_message(summary_text)
    else:
        print("No new rows added. Skipping Telegram notification.")


if __name__ == "__main__":
    main()
