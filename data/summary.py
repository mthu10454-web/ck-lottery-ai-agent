import csv
from collections import Counter
from pathlib import Path

CSV_PATH = Path(__file__).resolve().parent / "results.csv"


def load_results(csv_path: Path = CSV_PATH) -> list[dict[str, str]]:
    if not csv_path.exists():
        return []
    with csv_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        rows = []
        for row in reader:
            period = (row.get("period") or "").strip()
            number = (row.get("number") or "").strip()
            size = (row.get("size") or "").strip().upper()
            if period and number:
                rows.append({"period": period, "number": number, "size": size})
        return rows


def build_summary(rows: list[dict[str, str]], recent_n: int = 20) -> str:
    if not rows:
        return "No records found in results.csv."

    total = len(rows)
    latest = rows[-1]
    recent = rows[-recent_n:] if total >= recent_n else rows

    size_counts = Counter(r["size"] for r in recent if r["size"])
    recent_len = len(recent)
    b_count = size_counts.get("B", 0)
    s_count = size_counts.get("S", 0)
    b_pct = (b_count / recent_len * 100) if recent_len else 0.0
    s_pct = (s_count / recent_len * 100) if recent_len else 0.0

    # Last consecutive size streak
    last_size = latest["size"]
    streak = 0
    for r in reversed(rows):
        if r["size"] == last_size and last_size:
            streak += 1
        else:
            break

    num_counts = Counter(r["number"] for r in recent)
    top_numbers = ", ".join(
        f"{num}({cnt}x)" for num, cnt in num_counts.most_common(5)
    )

    lines = [
        "=== RESULTS SUMMARY ===",
        f"Total records : {total}",
        f"Latest period : {latest['period']} | Number: {latest['number']} | Size: {latest['size'] or '-'}",
        f"Last {recent_len} draws : B={b_count} ({b_pct:.1f}%) | S={s_count} ({s_pct:.1f}%)",
        f"Current streak: {last_size or '-'} x {streak}",
        f"Top numbers (last {recent_len}): {top_numbers or '-'}",
    ]
    return "\n".join(lines)


def main() -> None:
    rows = load_results()
    print(build_summary(rows, recent_n=20))


if __name__ == "__main__":
    main()

