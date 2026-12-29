#!/usr/bin/env python3
"""Unit and regression tests for sync_products.py."""

from __future__ import annotations

import csv
import json
import tempfile
import unittest
from pathlib import Path

from sync_products import run_sync

ROOT = Path(__file__).resolve().parent


class TestSyncProducts(unittest.TestCase):
    def test_sample_20_matches_example_expected_exactly(self) -> None:
        """# sample_20 独立空状态试跑，4 个输出文件与 example_expected 逐字节完全一致"""
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "sample_out"
            run_sync(
                input_path=ROOT / "data" / "sample_20.json",
                out_dir=out_dir,
                state_path=None,
            )

            for filename in ("state.json", "products.csv", "errors.csv", "summary.json"):
                actual = (out_dir / filename).read_text(encoding="utf-8")
                expected = (ROOT / "example_expected" / filename).read_text(encoding="utf-8")
                self.assertEqual(
                    actual,
                    expected,
                    msg=f"Mismatch in {filename} against example_expected/{filename}",
                )

    def test_price_edge_cases_and_100_equals_100_point_0(self) -> None:
        """# 价格边界：100 与 100.0 等价，拦截布尔值 True、字符串及超两位小数 12.345"""
        batch = [
            {
                "record_id": "R1",
                "product_id": "P1",
                "title_en": "Tour A",
                "city": "Bangkok",
                "price": 100,
                "currency": "USD",
                "status": "active",
                "updated_at": "2026-10-28T08:00:00Z",
            },
            # Same timestamp, price 100.0 equals 100 -> unchanged
            {
                "record_id": "R2",
                "product_id": "P1",
                "title_en": "Tour A",
                "city": "Bangkok",
                "price": 100.0,
                "currency": "USD",
                "status": "active",
                "updated_at": "2026-10-28T08:00:00Z",
            },
            # Invalid prices: bool True, string, >2 decimals, 0, negative, null
            {
                "record_id": "R3",
                "product_id": "P1",
                "title_en": "Tour A",
                "city": "Bangkok",
                "price": True,
                "currency": "USD",
                "status": "active",
                "updated_at": "2026-10-29T08:00:00Z",
            },
            {
                "record_id": "R4",
                "product_id": "P1",
                "title_en": "Tour A",
                "city": "Bangkok",
                "price": "100",
                "currency": "USD",
                "status": "active",
                "updated_at": "2026-10-29T08:00:00Z",
            },
            {
                "record_id": "R5",
                "product_id": "P1",
                "title_en": "Tour A",
                "city": "Bangkok",
                "price": 12.345,
                "currency": "USD",
                "status": "active",
                "updated_at": "2026-10-29T08:00:00Z",
            },
            # Valid 2-decimal update
            {
                "record_id": "R6",
                "product_id": "P1",
                "title_en": "Tour A",
                "city": "Bangkok",
                "price": 199.95,
                "currency": "USD",
                "status": "active",
                "updated_at": "2026-10-29T09:00:00Z",
            },
        ]

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            inp = tmp_path / "batch.json"
            inp.write_text(json.dumps(batch), encoding="utf-8")
            out_dir = tmp_path / "out"
            summary = run_sync(inp, out_dir)

            self.assertEqual(summary["input_rows"], 6)
            self.assertEqual(summary["inserted"], 1)
            self.assertEqual(summary["unchanged"], 1)
            self.assertEqual(summary["invalid"], 3)
            self.assertEqual(summary["updated"], 1)
            self.assertEqual(summary["total_products"], 1)

            state = json.loads((out_dir / "state.json").read_text(encoding="utf-8"))
            self.assertEqual(state[0]["price"], 199.95)

    def test_multi_error_single_record_and_invalid_calendar_date(self) -> None:
        """# 多错误码用 | 拼接且 invalid 只计 1 次，拦截 2026-02-30 等非法日期"""
        batch = [
            {
                "record_id": "BAD-MULTI",
                "product_id": "   ",
                "title_en": "",
                "city": None,
                "price": -5,
                "currency": "usd",  # case-sensitive -> invalid
                "status": "soldout",
                "updated_at": "2026-02-30T09:00:00Z",  # nonexistent calendar date
            },
            {
                "record_id": "BAD-DATE-FMT",
                "product_id": "P2",
                "title_en": "Valid Title",
                "city": "Tokyo",
                "price": 50,
                "currency": "USD",
                "status": "active",
                "updated_at": "2026-2-01T09:00:00Z",  # single-digit month -> invalid format
            },
        ]

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            inp = tmp_path / "bad.json"
            inp.write_text(json.dumps(batch), encoding="utf-8")
            out_dir = tmp_path / "out"
            summary = run_sync(inp, out_dir)

            self.assertEqual(summary["input_rows"], 2)
            self.assertEqual(summary["invalid"], 2)
            self.assertEqual(summary["total_products"], 0)

            with (out_dir / "errors.csv").open(encoding="utf-8", newline="") as fh:
                rows = list(csv.DictReader(fh))
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]["product_id"], "")
            self.assertEqual(
                rows[0]["error_codes"],
                "missing_product_id|missing_title_en|missing_city|invalid_price|invalid_currency|invalid_status|invalid_updated_at",
            )
            self.assertEqual(rows[1]["error_codes"], "invalid_updated_at")

    def test_inactive_persistence_prevents_stale_reactivation_and_empty_errors_header(self) -> None:
        """# 保留 inactive 防止旧数据误复活，且无错时 errors.csv 仍保留表头"""
        day1 = [
            {
                "record_id": "D1-1",
                "product_id": "  P-INIT-INACTIVE  ",
                "title_en": "  Sunset \"Boat\", Tour  ",
                "city": "  Bangkok ",
                "price": 299.5,
                "currency": "THB",
                "status": "inactive",
                "updated_at": "2026-10-28T12:00:00Z",
            },
            {
                "record_id": "D1-2",
                "product_id": "p-init-inactive",  # case-sensitive distinct product
                "title_en": "Lowercase Product",
                "city": "Shanghai",
                "price": 120,
                "currency": "CNY",
                "status": "active",
                "updated_at": "2026-10-28T12:00:00Z",
            },
        ]
        # Older active record for P-INIT-INACTIVE must stay stale and NOT reactivate it
        day2 = [
            {
                "record_id": "D2-1",
                "product_id": "P-INIT-INACTIVE",
                "title_en": "Sunset \"Boat\", Tour",
                "city": "Bangkok",
                "price": 299.5,
                "currency": "THB",
                "status": "active",
                "updated_at": "2026-10-28T08:00:00Z",
            }
        ]

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            d1_in = tmp_path / "d1.json"
            d2_in = tmp_path / "d2.json"
            d1_in.write_text(json.dumps(day1), encoding="utf-8")
            d2_in.write_text(json.dumps(day2), encoding="utf-8")

            d1_out = tmp_path / "out1"
            d2_out = tmp_path / "out2"

            s1 = run_sync(d1_in, d1_out)
            self.assertEqual(s1["inserted"], 2)
            self.assertEqual(s1["active_products"], 1)
            self.assertEqual(s1["inactive_products"], 1)
            # No errors -> errors.csv still has header row only
            self.assertEqual(
                (d1_out / "errors.csv").read_text(encoding="utf-8"),
                "source_file,row_number,record_id,product_id,error_codes\n",
            )

            s2 = run_sync(d2_in, d2_out, state_path=d1_out / "state.json")
            self.assertEqual(s2["stale"], 1)
            self.assertEqual(s2["updated"], 0)
            self.assertEqual(s2["active_products"], 1)
            self.assertEqual(s2["inactive_products"], 1)

            state2 = json.loads((d2_out / "state.json").read_text(encoding="utf-8"))
            by_id = {item["product_id"]: item for item in state2}
            self.assertEqual(by_id["P-INIT-INACTIVE"]["status"], "inactive")
            self.assertEqual(by_id["P-INIT-INACTIVE"]["title_en"], 'Sunset "Boat", Tour')
            self.assertEqual(by_id["P-INIT-INACTIVE"]["city"], "Bangkok")
            self.assertEqual(by_id["P-INIT-INACTIVE"]["price"], 299.5)
            # Ensure record_id is not stored in state.json
            for item in state2:
                self.assertNotIn("record_id", item)

    def test_conflict_on_each_field_and_reactivation_and_replay_idempotency(self) -> None:
        """# 同时间戳冲突保留旧版、更新时间戳重新上架、以及重复导入幂等无重复"""
        base = [
            {
                "record_id": "B1",
                "product_id": "P100",
                "title_en": "Night Market Tour",
                "city": "Bangkok",
                "price": 150,
                "currency": "THB",
                "status": "active",
                "updated_at": "2026-10-28T10:00:00Z",
            },
            {
                "record_id": "B2",
                "product_id": "P200",
                "title_en": "Temple Visit",
                "city": "Bangkok",
                "price": 80,
                "currency": "USD",
                "status": "inactive",
                "updated_at": "2026-10-28T10:00:00Z",
            },
        ]
        delta = [
            # Same timestamp, different title -> conflict
            {
                "record_id": "D1",
                "product_id": "P100",
                "title_en": "Night Market Food Tour",
                "city": "Bangkok",
                "price": 150,
                "currency": "THB",
                "status": "active",
                "updated_at": "2026-10-28T10:00:00Z",
            },
            # Newer timestamp reactivates P200 and changes price
            {
                "record_id": "D2",
                "product_id": "P200",
                "title_en": "Temple Visit",
                "city": "Bangkok",
                "price": 95.5,
                "currency": "USD",
                "status": "active",
                "updated_at": "2026-10-29T10:00:00Z",
            },
            # Brand new product
            {
                "record_id": "D3",
                "product_id": "P300",
                "title_en": "River Walk",
                "city": "Shanghai",
                "price": 120,
                "currency": "CNY",
                "status": "active",
                "updated_at": "2026-10-29T10:00:00Z",
            },
        ]

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            f_base = tmp_path / "base.json"
            f_delta = tmp_path / "delta.json"
            f_base.write_text(json.dumps(base), encoding="utf-8")
            f_delta.write_text(json.dumps(delta), encoding="utf-8")

            out1 = tmp_path / "day1"
            out2 = tmp_path / "day2"
            out3 = tmp_path / "replay"

            s1 = run_sync(f_base, out1)
            self.assertEqual(s1["inserted"], 2)
            self.assertEqual(s1["active_products"], 1)
            self.assertEqual(s1["inactive_products"], 1)

            s2 = run_sync(f_delta, out2, state_path=out1 / "state.json")
            self.assertEqual(s2["inserted"], 1)
            self.assertEqual(s2["updated"], 1)
            self.assertEqual(s2["conflict"], 1)
            self.assertEqual(s2["total_products"], 3)
            self.assertEqual(s2["active_products"], 3)
            self.assertEqual(s2["inactive_products"], 0)

            # Replay exact same delta -> 0 inserted, 0 updated, 2 unchanged, 1 conflict
            s3 = run_sync(f_delta, out3, state_path=out2 / "state.json")
            self.assertEqual(s3["inserted"], 0)
            self.assertEqual(s3["updated"], 0)
            self.assertEqual(s3["unchanged"], 2)
            self.assertEqual(s3["conflict"], 1)
            self.assertEqual(
                (out2 / "state.json").read_text(encoding="utf-8"),
                (out3 / "state.json").read_text(encoding="utf-8"),
            )
            self.assertEqual(
                (out2 / "products.csv").read_text(encoding="utf-8"),
                (out3 / "products.csv").read_text(encoding="utf-8"),
            )

    def test_nan_and_infinity_prices_rejected_and_missing_state_raises(self) -> None:
        """# 拦截 NaN/Infinity 非法价格不崩溃，指定不存在的 --state 时明确报错"""
        raw_json = """[
            {"record_id":"N1","product_id":"PX","title_en":"T","city":"C","price":NaN,"currency":"USD","status":"active","updated_at":"2026-10-28T08:00:00Z"},
            {"record_id":"N2","product_id":"PY","title_en":"T","city":"C","price":Infinity,"currency":"USD","status":"active","updated_at":"2026-10-28T08:00:00Z"}
        ]"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            inp = tmp_path / "nonfinite.json"
            inp.write_text(raw_json, encoding="utf-8")
            out = tmp_path / "out"
            summary = run_sync(inp, out)
            self.assertEqual(summary["invalid"], 2)
            self.assertEqual(summary["total_products"], 0)

            with self.assertRaises(FileNotFoundError):
                run_sync(inp, out, state_path=tmp_path / "does_not_exist.json")


if __name__ == "__main__":
    unittest.main(verbosity=2)
