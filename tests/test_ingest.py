"""pipeline/ingest.py の単体テスト。通信はせず、小さな見本の文字列で確かめる。

使い方（リポジトリのルートで）:
    python -m unittest discover -s tests
"""

import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import ingest  # noqa: E402

HEADER = ",".join(ingest.EXPECTED_HEADER)


def sample(*rows: str) -> str:
    """財務省の CSV と同じ形（表題 → 見出し → データ → 空行 → 注記）の文字列を作る。"""
    return "\n".join(["国債金利情報,,,(単位 : %)", HEADER, *rows, ",,,,", "※注記"]) + "\n"


ROW = ",1.0,1.1,1.2,1.3,1.4,1.5,1.6,1.7,1.8,1.9,2.0,2.1,2.2,2.3,2.4"


class TestWareki(unittest.TestCase):
    def test_eras(self):
        self.assertEqual(ingest.wareki_to_date("S49.9.24"), date(1974, 9, 24))
        self.assertEqual(ingest.wareki_to_date("H1.1.9"), date(1989, 1, 9))
        self.assertEqual(ingest.wareki_to_date("H31.4.26"), date(2019, 4, 26))
        self.assertEqual(ingest.wareki_to_date("R1.5.7"), date(2019, 5, 7))
        self.assertEqual(ingest.wareki_to_date("R8.12.17"), date(2026, 12, 17))

    def test_bad_format(self):
        for text in ["2026-12-17", "T1.1.1", "R8/12/17", "R8.2.30"]:
            with self.subTest(text=text), self.assertRaises(ingest.IngestError):
                ingest.wareki_to_date(text)


class TestValue(unittest.TestCase):
    def test_missing_is_none(self):
        self.assertIsNone(ingest.parse_value("-"))
        self.assertIsNone(ingest.parse_value(""))

    def test_negative_ok(self):
        self.assertEqual(ingest.parse_value("-0.29"), -0.29)

    def test_out_of_range(self):
        with self.assertRaises(ingest.IngestError):
            ingest.parse_value("45.0")


class TestParse(unittest.TestCase):
    def test_reads_until_note(self):
        out = ingest.parse_csv(sample("R8.12.1" + ROW, "R8.12.2" + ROW.replace("2.4", "-")), "見本")
        self.assertEqual(list(out), [date(2026, 12, 1), date(2026, 12, 2)])
        self.assertEqual(out[date(2026, 12, 1)][0], 1.0)
        self.assertIsNone(out[date(2026, 12, 2)][-1])

    def test_header_changed(self):
        text = sample("R8.12.1" + ROW).replace("40年", "50年")
        with self.assertRaises(ingest.IngestError):
            ingest.parse_csv(text, "見本")

    def test_duplicate_date(self):
        with self.assertRaises(ingest.IngestError):
            ingest.parse_csv(sample("R8.12.1" + ROW, "R8.12.1" + ROW), "見本")

    def test_empty_month_is_ok(self):
        # 月初は今月分にまだ行がないことがある
        self.assertEqual(ingest.parse_csv(sample(), "見本"), {})


class TestMerge(unittest.TestCase):
    def make_history(self, n: int, start: date):
        """平日だけの、n 日分の見本の履歴を作る。"""
        out, d = {}, start
        while len(out) < n:
            if d.weekday() < 5:
                out[d] = [1.0] * len(ingest.TENORS)
            d += timedelta(days=1)
        return out

    def test_ok_and_current_wins(self):
        hist = self.make_history(10000, date(1985, 1, 1))
        last = max(hist)
        cur = {last: [9.9] * len(ingest.TENORS)}
        items = ingest.merge_and_check(hist, cur, last + timedelta(days=1))
        self.assertEqual(items[-1][1][0], 9.9)

    def test_gap_is_error(self):
        hist = self.make_history(10000, date(1985, 1, 1))
        last = max(hist)
        cur = {last + timedelta(days=30): [1.0] * len(ingest.TENORS)}
        with self.assertRaises(ingest.IngestError):
            ingest.merge_and_check(hist, cur, last + timedelta(days=31))

    def test_stale_is_error(self):
        hist = self.make_history(10000, date(1985, 1, 1))
        with self.assertRaises(ingest.IngestError):
            ingest.merge_and_check(hist, {}, max(hist) + timedelta(days=30))


if __name__ == "__main__":
    unittest.main()
