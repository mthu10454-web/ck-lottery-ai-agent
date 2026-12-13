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
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    if not os.path.exists(path):
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["period", "number", "size"])


def load_existing_periods(path: str) -> set[str]:
    existing: set[str] = set()
    if not os.path.exists(path):
        return existing
    with open(path, "r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            p = str(row.get("period") or row.get("round") or "").strip()
            if p:
                existing.add(p)
    return existing


def fetch_records(url: str = FETCH_URL) -> list[dict]:
    """
    API သို့မဟုတ် Website မှ ရလဒ်များကို ယူ၍
    [{"period": "...", "number": "...", "size": "B/S"}, ...] ပုံစံ ပြန်ပေးမည်။
    """
    target_url = (url or "").strip()
    if not target_url:
        print("LOTTERY_SOURCE_URL is not set. Skipping remote fetch.")
        return []

    resp = requests.get(
        target_url,
        timeout=20,
        headers={"User-Agent": "Mozilla/5.0"},
    )
    resp.raise_for_status()

    content_type = resp.headers.get("Content-Type", "").lower()
    records: list[dict] = []

    # Case A: JSON response
    if "application/json" in content_type or resp.text.strip().startswith(("{", "[")):
        payload = resp.json()
        if isinstance(payload, dict):
            items = payload.get("data") or payload.get("items") or payload.get("list") or []
        elif isinstance(payload, list):
            items = payload
        else:
            items = []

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

    # Case B: HTML table fallback
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(resp.text, "html.parser")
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
    new_rows: list[list[str]] = []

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


def send_telegram_message(text: str) -> None:
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        print("TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID not set. Skipping Telegram send.")
        return

    msg = (text or "").strip()
    if not msg:
        return

    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    try:
        resp = requests.post(
            url,
            json={"chat_id": TELEGRAM_CHAT_ID, "text": msg[:4000]},
            timeout=15,
        )
        resp.raise_for_status()
        print("Telegram message sent successfully.")
    except Exception as exc:
        print(f"Failed to send Telegram message: {exc}")


def main() -> None:
    ensure_csv_exists(CSV_PATH)
    fetched = fetch_records(FETCH_URL)
    added_count = append_new_records(CSV_PATH, fetched)

    now_th = datetime.now(TH_TZ).strftime("%Y-%m-%d %H:%M:%S +07:00")
    print(f"[{now_th}] Fetched {len(fetched)} records. Added {added_count} new rows to {CSV_PATH}.")

    summary_text = build_summary(load_results(Path(CSV_PATH)), recent_n=20)
    print()
    print(summary_text)

    if added_count > 0:
        send_telegram_message(f"New rows added: {added_count}\n\n{summary_text}")
    else:
        print("No new rows added. Skipping Telegram notification.")


if __name__ == "__main__":
    main()
