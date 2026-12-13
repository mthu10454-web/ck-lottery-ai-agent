import csv
import os
from collections import Counter
from datetime import datetime, timezone, timedelta
from pathlib import Path
import requests

BASE_DIR = Path(__file__).resolve().parent
CSV_PATH = BASE_DIR / "results.csv"

FETCH_SOURCE_URL = os.getenv("FETCH_SOURCE_URL", "").strip()
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()

TZ_PLUS_7 = timezone(timedelta(hours=7))


def now_str() -> str:
    return datetime.now(TZ_PLUS_7).strftime("%Y-%m-%d %H:%M:%S %z")


def classify_size(num: int) -> str:
    return "B" if num >= 5 else "S"


def load_results(csv_path: Path) -> list[dict]:
    if not csv_path.exists():
        return []
    rows = []
    with csv_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for r in reader:
            period = str(r.get("period", "")).strip()
            if not period:
                continue
            try:
                number = int(str(r.get("number", "")).strip())
            except ValueError:
                continue
            size = str(r.get("size", "")).strip().upper() or classify_size(number)
            rows.append({"period": period, "number": number, "size": size})
    return rows


def save_results(csv_path: Path, rows: list[dict]) -> None:
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["period", "number", "size"])
        writer.writeheader()
        for r in rows:
            writer.writerow({
                "period": str(r["period"]),
                "number": int(r["number"]),
                "size": str(r["size"]),
            })


def extract_records(payload: object) -> list[dict]:
    """
    API response ထဲက list/records ကို ယူပြီး {"period", "number", "size"} ပုံစံ ပြောင်းသည်။
    Source API response structure ပြောင်းရင် ဒီ function ကို ညှိနိုင်သည်။
    """
    raw_items = []
    if isinstance(payload, list):
        raw_items = payload
    elif isinstance(payload, dict):
        for key in ("list", "records", "items", "rows", "data"):
            val = payload.get(key)
            if isinstance(val, list):
                raw_items = val
                break
            if isinstance(val, dict):
                for sub_key in ("list", "records", "items", "rows"):
                    if isinstance(val.get(sub_key), list):
                        raw_items = val[sub_key]
                        break
                if raw_items:
                    break

    parsed = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        period = (
            item.get("period")
            or item.get("issueNumber")
            or item.get("issue")
            or item.get("expect")
            or item.get("draw_id")
        )
        number_raw = (
            item.get("number")
            if item.get("number") is not None
            else item.get("openCode")
            if item.get("openCode") is not None
            else item.get("code")
        )
        if period is None or number_raw is None:
            continue

        # ဂဏန်းတစ်လုံး (သို့မဟုတ် comma/string ထဲက နောက်ဆုံးဂဏန်း) ကို ယူသည်
        digits = "".join(ch for ch in str(number_raw) if ch.isdigit())
        if not digits:
            continue
        number = int(digits[-1])
        size = str(item.get("size") or classify_size(number)).strip().upper()
        if size not in ("B", "S"):
            size = classify_size(number)

        parsed.append({
            "period": str(period).strip(),
            "number": number,
            "size": size,
        })

    # Period အစဉ်အတိုင်း (အဟောင်း -> အသစ်) စီသည်
    parsed.sort(key=lambda x: x["period"])
    return parsed


def fetch_records() -> list[dict]:
    if not FETCH_URL:
        raise RuntimeError("FETCH_URL environment variable is not set.")
    headers = {
        "User-Agent": "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/120.0.0.0 Mobile Safari/537.36",
        "Accept": "application/json, text/plain, */*",
    }
    resp = requests.get(FETCH_URL, headers=headers, timeout=20)
    resp.raise_for_status()
    data = resp.json()
    return extract_records(data)


def build_summary(rows: list[dict], recent: int = 20) -> str:
    total = len(rows)
    if total == 0:
        return "=== RESULTS SUMMARY ===\nTotal records : 0"

    latest = rows[-1]
    last_n = rows[-recent:]
    b_count = sum(1 for r in last_n if r["size"] == "B")
    s_count = sum(1 for r in last_n if r["size"] == "S")
    n_len = len(last_n)
    b_pct = (b_count / n_len) * 100
    s_pct = (s_count / n_len) * 100

    # Streak calculation
    streak_size = latest["size"]
    streak_count = 0
    for r in reversed(rows):
        if r["size"] == streak_size:
            streak_count += 1
        else:
            break

    num_counts = Counter(r["number"] for r in last_n)
    top_nums = ", ".join(f"{num}({cnt}x)" for num, cnt in num_counts.most_common(5))

    return "\n".join([
        "=== RESULTS SUMMARY ===",
        f"Total records : {total}",
        f"Latest period : {latest['period']} | Number: {latest['number']} | Size: {latest['size']}",
        f"Last {n_len} draws : B={b_count} ({b_pct:.1f}%) | S={s_count} ({s_pct:.1f}%)",
        f"Current streak: {streak_size} x {streak_count}",
        f"Top numbers (last {n_len}): {top_nums}",
    ])


def send_telegram_message(text: str) -> None:
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        print("Telegram credentials missing. Skipping Telegram send.")
        return
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": text,
    }
    resp = requests.post(url, json=payload, timeout=15)
    resp.raise_for_status()
    print("Telegram message sent successfully.")


def main() -> None:
    existing_rows = load_results(CSV_PATH)
    existing_periods = {r["period"] for r in existing_rows}

    fetched = fetch_records()
    new_rows = []
    for item in fetched:
        if item["period"] not in existing_periods:
            new_rows.append(item)
            existing_periods.add(item["period"])

    new_count = len(new_rows)
    if new_count > 0:
        all_rows = existing_rows + new_rows
        save_results(CSV_PATH, all_rows)
        rows_for_summary = all_rows
    else:
        rows_for_summary = existing_rows

    print(f"[{now_str()}] Fetched {len(fetched)} records. Added {new_count} new rows to data/results.csv.")
    print("")
    summary_text = build_summary(rows_for_summary, recent=20)
    print(summary_text)

    if new_count > 0:
        send_telegram_message(summary_text)
    else:
        print("No new rows added. Skipping Telegram notification.")


if __name__ == "__main__":
    main()
