"""dbt が作った表（DuckDB）から、公開用のページ docs/index.html を作る。

使い方（リポジトリのルートで。先に ingest.py と dbt build を動かしておく）:
    python pipeline/build_site.py

ページは1枚の HTML で、グラフは中の JavaScript が描く。外部のライブラリは読み込まない
（GitHub Pages にそのまま置けて、壊れる部品が少ないため）。
"""

from __future__ import annotations

import json
import sys
from datetime import date, timedelta
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "warehouse.duckdb"
META = ROOT / "data" / "raw" / "_meta.json"
TEMPLATE = ROOT / "site" / "template.html"
OUT = ROOT / "docs" / "index.html"

# 日次の点をページに入れる期間。これより長い期間は、月末の値で描く（点が多すぎると重くなるため）
DAILY_YEARS = 5


def rows(con, sql: str) -> list[dict]:
    """SQL の結果を、列名つきの dict のリストで返す。日付は 'YYYY-MM-DD' の文字列にする。"""
    cur = con.execute(sql)
    cols = [c[0] for c in cur.description]
    out = []
    for r in cur.fetchall():
        out.append({c: (v.isoformat() if isinstance(v, date) else v) for c, v in zip(cols, r)})
    return out


def change_bp(now: float | None, before: float | None) -> float | None:
    """2つの利回り(%)の差を bp（0.01%）で返す。どちらかが無ければ None。"""
    if now is None or before is None:
        return None
    return round((now - before) * 100, 1)


def build_data(con) -> dict:
    """ページに渡すデータを1つの dict にまとめる。"""
    curve = rows(con, "select snapshot, as_of, tenor_years, yield_pct from mart_yield_curve order by snapshot_order, tenor_years")
    latest_date = date.fromisoformat(curve[0]["as_of"])

    month_end = rows(con, "select base_date, y2, y10, y30, spread_10y_2y_bp from mart_month_end order by month")
    since = (latest_date - timedelta(days=365 * DAILY_YEARS + 2)).isoformat()
    daily = rows(con, f"select base_date, y2, y10, y30, spread_10y_2y_bp from mart_spread_daily where base_date >= '{since}' order by base_date")

    # 数字の札（最新・1か月前・1年前の比較）。イールドカーブの3時点と同じ日を使い、数字がずれないようにする
    by_snapshot: dict[str, dict[int, float]] = {}
    as_of: dict[str, str] = {}
    for r in curve:
        by_snapshot.setdefault(r["snapshot"], {})[r["tenor_years"]] = r["yield_pct"]
        as_of[r["snapshot"]] = r["as_of"]

    def tile(tenor: int) -> dict:
        now = by_snapshot["最新"].get(tenor)
        return {
            "label": f"{tenor}年",
            "value": now,
            "d1m": change_bp(now, by_snapshot["1か月前"].get(tenor)),
            "d1y": change_bp(now, by_snapshot["1年前"].get(tenor)),
        }

    spread_now = daily[-1]["spread_10y_2y_bp"]
    spread_1m = next((r["spread_10y_2y_bp"] for r in daily if r["base_date"] == as_of["1か月前"]), None)
    spread_1y = next((r["spread_10y_2y_bp"] for r in daily if r["base_date"] == as_of["1年前"]), None)

    meta = json.loads(META.read_text(encoding="utf-8"))
    return {
        "latest_date": latest_date.isoformat(),
        "as_of": as_of,
        "fetched_at": meta["fetched_at"],
        "tiles": [tile(10), tile(2), tile(30)],
        "spread_tile": {
            "value": spread_now,
            "d1m": None if spread_1m is None else round(spread_now - spread_1m, 1),
            "d1y": None if spread_1y is None else round(spread_now - spread_1y, 1),
        },
        "curve": curve,
        "month_end": month_end,
        "daily": daily,
        "daily_years": DAILY_YEARS,
    }


def main() -> int:
    if not DB.exists():
        print("data/warehouse.duckdb がない。先に ingest.py と dbt build を動かす", file=sys.stderr)
        return 1
    con = duckdb.connect(str(DB), read_only=True)
    data = build_data(con)
    con.close()

    html = TEMPLATE.read_text(encoding="utf-8")
    marker = "/*__DATA__*/null"
    if html.count(marker) != 1:
        print("テンプレートにデータの目印が1つだけあるはず", file=sys.stderr)
        return 1
    # </script> がデータに紛れても script が閉じないよう、< を逃がしておく
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(html.replace(marker, payload), encoding="utf-8", newline="\n")
    print(f"ページを作った: {OUT.relative_to(ROOT)}（基準日 {data['latest_date']}、{len(payload) // 1024}KB のデータ）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
