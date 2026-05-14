import csv
import io
from collections import Counter
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_OUTPUT_DIR = _PROJECT_ROOT / "output"

COLUMNS = ["stock_name", "action", "target_price", "stop_loss", "timeframe", "analyst_name", "rationale", "confidence"]


def sort_recommendations(recs: list[dict]) -> list[dict]:
    return sorted(
        recs,
        key=lambda r: (r.get("analyst_name", "").lower(), r.get("stock_name", "").lower()),
    )


def format_duration(seconds: int) -> str:
    seconds = max(0, int(seconds))
    h = seconds // 3600
    m = (seconds % 3600) // 60
    s = seconds % 60
    if h:
        return f"{h}h {m:02d}m {s:02d}s"
    return f"{m}m {s:02d}s"


def build_header(meta: dict, recs: list[dict]) -> str:
    action_counts = Counter(r.get("action", "UNKNOWN").upper() for r in recs)
    breakdown = ", ".join(f"{count} {action}" for action, count in sorted(action_counts.items()))
    duration_str = format_duration(int(meta.get("duration", 0)))
    lines = [
        f"# Stock Recommendations — {meta.get('title', 'Unknown')}",
        "",
        f"- **URL:** {meta.get('url', '')}",
        f"- **Duration:** {duration_str}",
        f"- **Total Recommendations:** {len(recs)}",
        f"- **Breakdown:** {breakdown}",
        "",
    ]
    return "\n".join(lines)


def format_markdown_table(meta: dict, recs: list[dict]) -> str:
    sorted_recs = sort_recommendations(recs)
    header = build_header(meta, recs)
    col_headers = ["Stock", "Action", "Target (INR)", "Stop Loss (INR)", "Timeframe", "Analyst", "Rationale", "Confidence"]
    separator = "|" + "|".join(["---"] * len(col_headers)) + "|"
    header_row = "| " + " | ".join(col_headers) + " |"
    rows = [header_row, separator]
    for r in sorted_recs:
        row = "| " + " | ".join([
            str(r.get("stock_name") or ""),
            str(r.get("action") or ""),
            str(r.get("target_price") or "—"),
            str(r.get("stop_loss") or "—"),
            str(r.get("timeframe") or "—"),
            str(r.get("analyst_name") or ""),
            str(r.get("rationale") or "").replace("|", "\\|"),
            str(r.get("confidence") or ""),
        ]) + " |"
        rows.append(row)
    return header + "\n".join(rows) + "\n"


def format_csv(recs: list[dict]) -> str:
    sorted_recs = sort_recommendations(recs)
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=COLUMNS, extrasaction="ignore")
    writer.writeheader()
    for r in sorted_recs:
        writer.writerow({col: r.get(col, "") for col in COLUMNS})
    return output.getvalue()


def write_outputs(meta: dict, recs: list[dict]) -> tuple[Path, Path, str]:
    _OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    video_id = meta["video_id"]
    md_path = _OUTPUT_DIR / f"{video_id}.md"
    csv_path = _OUTPUT_DIR / f"{video_id}.csv"
    md_content = format_markdown_table(meta, recs)
    md_path.write_text(md_content, encoding="utf-8")
    csv_path.write_text(format_csv(recs), encoding="utf-8")
    return md_path, csv_path, md_content
