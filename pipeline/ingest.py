"""財務省「国債金利情報」の CSV を取り込み、dbt が読める形に整える。

使い方（リポジトリのルートで）:
    python pipeline/ingest.py

やること:
    1. 1974年〜前月末の CSV と、今月の CSV を取得する（Shift_JIS）
    2. 和暦の日付（例: R8.12.17）を西暦に直し、「-」（値なし）を空欄にする
    3. 検査する。おかしければ、ファイルを書かずに止める（終了コード 1）
    4. data/raw/jgb_yields.csv（UTF-8）と data/raw/_meta.json を書く

出典: 財務省ウェブサイト「国債金利情報」
    https://www.mof.go.jp/jgbs/reference/interest_rate/index.htm
    公共データ利用規約（第1.0版）に基づき、加工して利用している。
"""

from __future__ import annotations

import csv
import io
import json
import re
import sys
import time
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_CSV = ROOT / "data" / "raw" / "jgb_yields.csv"
OUT_META = ROOT / "data" / "raw" / "_meta.json"

BASE = "https://www.mof.go.jp/jgbs/reference/interest_rate/"
URL_HISTORY = BASE + "data/jgbcm_all.csv"  # 1974年9月〜前月末
URL_CURRENT = BASE + "jgbcm.csv"  # 今月分
USER_AGENT = "jgb-yield-pipeline/1.0 (+https://github.com/1090takatoto/jgb-yield-pipeline)"

# CSV の見出し。財務省が列を足したり並べ替えたりしたら、黙って読み違えないように止める
TENORS = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 15, 20, 25, 30, 40]
EXPECTED_HEADER = ["基準日"] + [f"{t}年" for t in TENORS]

# 和暦の元年の前の年。昭和49年 = 1925 + 49 = 1974年
ERA_BASE = {"S": 1925, "H": 1988, "R": 2018}

# 検査の閾値
# 利回り(%)としてあり得る範囲。過去の最高は1970年代の10%台、最低は-0.3%前後なので、
# 余裕を持たせて -5〜30 の外は読み違いとみなす
YIELD_MIN, YIELD_MAX = -5.0, 30.0
# 営業日の間の最大の空き(日)。実データの最大は2019年の10連休の11日なので、14日を超えたら抜けとみなす
MAX_GAP_DAYS = 14
# 最新の基準日がこれより古ければ、更新が止まっているとみなす。年末年始と連休を見込んで14日
MAX_STALE_DAYS = 14

JST = timezone(timedelta(hours=9))


class IngestError(Exception):
    """取り込みを止めるべき問題が見つかった時に投げる。"""


def wareki_to_date(text: str) -> date:
    """和暦の日付（'S49.9.24'、'H31.4.30'、'R8.12.17'）を date に直す。

    財務省の CSV は、元号の頭文字＋年.月.日 の形で書かれている。
    形が違えば IngestError を投げる（推測で読まない）。
    """
    m = re.fullmatch(r"([SHR])(\d{1,2})\.(\d{1,2})\.(\d{1,2})", text.strip())
    if not m:
        raise IngestError(f"和暦の日付として読めない: {text!r}")
    era, y, mo, d = m.group(1), int(m.group(2)), int(m.group(3)), int(m.group(4))
    try:
        return date(ERA_BASE[era] + y, mo, d)
    except ValueError as e:  # 2月30日など
        raise IngestError(f"存在しない日付: {text!r}") from e


def parse_value(text: str) -> float | None:
    """利回りの文字列を数にする。'-' と空欄は「値なし」として None を返す。"""
    text = text.strip()
    if text in ("-", ""):
        return None
    try:
        v = float(text)
    except ValueError as e:
        raise IngestError(f"数として読めない値: {text!r}") from e
    if not (YIELD_MIN <= v <= YIELD_MAX):
        raise IngestError(f"利回りとしてあり得ない値: {v}")
    return v


def parse_csv(text: str, source: str) -> dict[date, list[float | None]]:
    """財務省の CSV の本文を読み、{基準日: [1年, 2年, ..., 40年]} を返す。

    1行目は表題、2行目が見出し。データの後ろには空行と「※」で始まる注記があるので、
    基準日の列が空か「※」で始まったところで読み終える。
    """
    rows = list(csv.reader(io.StringIO(text)))
    if len(rows) < 2:
        raise IngestError(f"{source}: 行が足りない")
    header = [c.strip() for c in rows[1]]
    if header != EXPECTED_HEADER:
        raise IngestError(f"{source}: 見出しが想定と違う: {header}")

    out: dict[date, list[float | None]] = {}
    for row in rows[2:]:
        first = row[0].strip() if row else ""
        if first == "" or first.startswith("※"):
            break
        if len(row) != len(EXPECTED_HEADER):
            raise IngestError(f"{source}: 列の数が違う行: {row}")
        d = wareki_to_date(first)
        if d in out:
            raise IngestError(f"{source}: 基準日が重複している: {d}")
        out[d] = [parse_value(v) for v in row[1:]]
    return out


def fetch_text(url: str, retries: int = 3) -> str:
    """URL の CSV を取得し、Shift_JIS(cp932) として文字列にする。失敗したら数回やり直す。"""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    for i in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=60) as res:
                return res.read().decode("cp932")
        except Exception as e:  # 通信の一時的な失敗に備える
            if i == retries - 1:
                raise IngestError(f"取得に失敗した: {url}: {e}") from e
            time.sleep(5 * (i + 1))
    raise AssertionError("ここには来ない")


def merge_and_check(history: dict, current: dict, today: date) -> list[tuple[date, list]]:
    """過去分と今月分を合わせ、日付順に並べて検査する。

    同じ日が両方にあれば今月分を正とする（訂正が入った場合に備える）。
    """
    merged = {**history, **current}
    items = sorted(merged.items())
    if len(items) < 10000:  # 1974年からで1万3千行ほどある。大きく減ったら取得の失敗とみなす
        raise IngestError(f"行が少なすぎる: {len(items)}行")

    for (d1, _), (d2, _) in zip(items, items[1:]):
        if (d2 - d1).days > MAX_GAP_DAYS:
            raise IngestError(f"基準日が {d1} から {d2} まで空いている（月の境目の取り込み漏れの可能性）")

    latest = items[-1][0]
    if (today - latest).days > MAX_STALE_DAYS:
        raise IngestError(f"最新の基準日 {latest} が古い（今日は {today}）")
    if latest > today:
        raise IngestError(f"未来の基準日がある: {latest}")
    return items


def write_outputs(items: list[tuple[date, list]], fetched_at: datetime) -> None:
    """検査を通ったデータだけを書く。途中で落ちても古いファイルが壊れないよう、一時ファイルから置き換える。"""
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT_CSV.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["date"] + [f"y{t}" for t in TENORS])
        for d, vals in items:
            w.writerow([d.isoformat()] + ["" if v is None else v for v in vals])
    tmp.replace(OUT_CSV)

    meta = {
        "fetched_at": fetched_at.isoformat(timespec="seconds"),
        "rows": len(items),
        "first_date": items[0][0].isoformat(),
        "latest_date": items[-1][0].isoformat(),
        "sources": [URL_HISTORY, URL_CURRENT],
    }
    OUT_META.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    now = datetime.now(JST)
    try:
        history = parse_csv(fetch_text(URL_HISTORY), "過去分")
        # 2つのファイルを続けて取りに行かないよう、少し間をあける
        time.sleep(2)
        current = parse_csv(fetch_text(URL_CURRENT), "今月分")
        items = merge_and_check(history, current, now.date())
    except IngestError as e:
        print(f"取り込みを止めた: {e}", file=sys.stderr)
        return 1
    write_outputs(items, now)
    print(f"取り込み完了: {len(items)}行、{items[0][0]} 〜 {items[-1][0]}（今月分 {len(current)}行）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
