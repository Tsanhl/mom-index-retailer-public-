"""第 3 批測試：17 號跨日去重（＋TTL）。

只用記憶體內帖文與臨時目錄，不觸發真實採集。
（15 號權重敏感度測試與合成帖豁免：2026-12-04 宝妈指数與合成樣本已刪，測試一併移除。）
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import date

# 2026-12-02 審查：以下跨日測試原以同一真實日期連呼兩次模擬「隔日」，
# 實際測的是同日重跑（正是被修正的缺陷）；改為注入 D1／D2 兩個日期。
D1, D2 = date(2026, 12, 1), date(2026, 12, 2)

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from collectors.common import (
    dedupe_posts_cross_day,
    load_seen,
    save_seen,
)
from config import DEDUP_TTL_DAYS


def _post(platform, post_id, title):
    return {"platform": platform, "id": post_id, "title": title, "content": ""}


class CrossDayDedupeTests(unittest.TestCase):
    def test_same_real_post_counted_once_across_days(self):
        """同一真實帖文連續兩日出現只計一次（第二日被濾）。"""
        seen = load_seen(tempfile.mkdtemp())
        post = _post("guba", "guba_1", "黃金大漲")
        kept_day1, seen = dedupe_posts_cross_day([post], seen, today=D1)
        self.assertEqual(len(kept_day1), 1)
        kept_day2, seen = dedupe_posts_cross_day([dict(post)], seen, today=D2)
        self.assertEqual(len(kept_day2), 0)

    def test_different_posts_unaffected(self):
        seen = load_seen(tempfile.mkdtemp())
        day1 = [_post("guba", "guba_1", "黃金大漲"),
                _post("guba", "guba_2", "黃金大跌")]
        kept, seen = dedupe_posts_cross_day(day1, seen)
        self.assertEqual(len(kept), 2)
        day2 = [_post("guba", "guba_3", "黃金橫盤"),
                _post("x", "x_1", "NVDA 新高")]
        kept, _ = dedupe_posts_cross_day(day2, seen)
        self.assertEqual(len(kept), 2)

    def test_same_id_different_platform_not_deduped(self):
        """鍵含 platform：同一 id 在不同平台不算重複。"""
        seen = load_seen(tempfile.mkdtemp())
        _, seen = dedupe_posts_cross_day(
            [_post("guba", "same_id", "同標題")], seen)
        kept, _ = dedupe_posts_cross_day(
            [_post("x", "same_id", "同標題")], seen)
        self.assertEqual(len(kept), 1)

    def test_title_fallback_without_id(self):
        """無 id 的真實帖以後備鍵 (platform, title) 去重。"""
        seen = load_seen(tempfile.mkdtemp())
        _, seen = dedupe_posts_cross_day(
            [_post("guba", "", "黃金大漲")], seen, today=D1)
        kept, _ = dedupe_posts_cross_day(
            [_post("guba", "", "黃金大漲")], seen, today=D2)
        self.assertEqual(len(kept), 0)
        kept, _ = dedupe_posts_cross_day(
            [_post("guba", "", "黃金大跌")], seen, today=D2)
        self.assertEqual(len(kept), 1)

    def test_only_kept_real_posts_update_seen(self):
        """更新 seen 時只寫入被保留的真實帖：被濾帖的新標題不入 seen。"""
        seen = load_seen(tempfile.mkdtemp())
        _, seen = dedupe_posts_cross_day(
            [_post("guba", "guba_1", "舊標題")], seen, today=D1)
        # 同 id、不同標題：按 id 被濾，新標題不應寫入 seen_titles。
        _, seen = dedupe_posts_cross_day(
            [_post("guba", "guba_1", "新標題")], seen, today=D2)
        self.assertNotIn(("guba", "新標題"), seen["seen_titles"])
        self.assertIn(("guba", "舊標題"), seen["seen_titles"])

    def test_seen_file_persists(self):
        """seen 檔持久化：寫檔後重讀仍有效（模擬隔日運行）。"""
        with tempfile.TemporaryDirectory() as tmp:
            seen = load_seen(tmp)
            _, seen = dedupe_posts_cross_day(
                [_post("guba", "guba_1", "黃金大漲")], seen, today=D1)
            path = save_seen(tmp, seen, today=D1)
            with open(path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            self.assertIn("updated", raw)
            self.assertIn("seen_ids", raw)
            self.assertIn("seen_titles", raw)
            self.assertEqual(raw.get("ttl_days"), DEDUP_TTL_DAYS)
            # 新格式：[platform, id, 首次見到日期]，日期為首見日 D1。
            self.assertEqual(len(raw["seen_ids"]), 1)
            self.assertEqual(raw["seen_ids"][0], ["guba", "guba_1", "2026-12-01"])
            # 模擬隔日新進程：重讀後同一帖仍被濾。
            seen2 = load_seen(tmp)
            kept, _ = dedupe_posts_cross_day(
                [_post("guba", "guba_1", "黃金大漲")], seen2, today=D2)
            self.assertEqual(len(kept), 0)

    def test_load_seen_missing_or_corrupt_returns_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(load_seen(tmp)["seen_ids"], {})
            with open(os.path.join(tmp, "dedup_seen.json"),
                      "w", encoding="utf-8") as f:
                f.write("{not json")
            self.assertEqual(load_seen(tmp)["seen_ids"], {})


# ------------------------------------------------------------------
# 跨日去重 TTL（2026-12-02 定 3 日；2026-12-04 用戶改 8 日）
# 語義：首次見到 D，D+1…D+TTL-1 仍被濾，D+TTL 起可重新計入。
# ------------------------------------------------------------------
class DedupTTLTests(unittest.TestCase):
    def test_ttl_value_is_eight_days(self):
        # 2026-12-04 用戶改 8 日（> 7 天抓取窗口）
        self.assertEqual(DEDUP_TTL_DAYS, 8)

    def test_day1_kept_until_ttl_then_readmitted(self):
        """第 1 日計入、之後到 TTL-1 日都過濾、滿 TTL 日重新計入。"""
        from datetime import date, timedelta

        d0 = date(2026, 12, 1)
        seen = load_seen(tempfile.mkdtemp())
        post = _post("guba", "guba_1", "黃金大漲")
        kept, seen = dedupe_posts_cross_day([post], seen, today=d0)
        self.assertEqual(len(kept), 1)
        for k in (1, DEDUP_TTL_DAYS - 1):
            kept, seen = dedupe_posts_cross_day(
                [dict(post)], seen, today=d0 + timedelta(days=k))
            self.assertEqual(len(kept), 0, k)
        kept, seen = dedupe_posts_cross_day(
            [dict(post)], seen, today=d0 + timedelta(days=DEDUP_TTL_DAYS))
        self.assertEqual(len(kept), 1)
        self.assertEqual(seen["expired_readmitted"], 1)

    def test_readmitted_post_filtered_again_next_day(self):
        """重新計入後首次見到日期更新為當日，翌日再次被濾。"""
        from datetime import date, timedelta

        d0 = date(2026, 12, 1)
        seen = load_seen(tempfile.mkdtemp())
        post = _post("guba", "guba_1", "黃金大漲")
        dedupe_posts_cross_day([post], seen, today=d0)
        back = d0 + timedelta(days=DEDUP_TTL_DAYS)
        kept, seen = dedupe_posts_cross_day([dict(post)], seen, today=back)
        self.assertEqual(len(kept), 1)
        kept, _ = dedupe_posts_cross_day(
            [dict(post)], seen, today=back + timedelta(days=1))
        self.assertEqual(len(kept), 0)

    def test_expired_entries_pruned_on_save(self):
        """寫入 seen 檔時清理已過期條目，未過期者保留。"""
        from datetime import date

        with tempfile.TemporaryDirectory() as tmp:
            seen = load_seen(tmp)
            old = _post("guba", "guba_old", "舊帖")
            new = _post("guba", "guba_new", "新帖")
            from datetime import timedelta
            later = date(2026, 12, 1) + timedelta(days=DEDUP_TTL_DAYS)
            dedupe_posts_cross_day([old], seen, today=date(2026, 12, 1))
            dedupe_posts_cross_day([new], seen, today=later)
            path = save_seen(tmp, seen, today=later)
            with open(path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            ids = [row[:2] for row in raw["seen_ids"]]
            self.assertNotIn(["guba", "guba_old"], ids)
            self.assertIn(["guba", "guba_new"], ids)
            self.assertEqual(raw.get("ttl_days"), DEDUP_TTL_DAYS)

    def test_old_format_seen_file_loads_with_updated_date(self):
        """舊格式（無日期的二元條目）可讀，首次見到日期取 updated。"""
        from datetime import date

        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "dedup_seen.json"),
                      "w", encoding="utf-8") as f:
                json.dump({
                    "updated": "2026-12-01T10:00:00",
                    "seen_ids": [["guba", "guba_1"]],
                    "seen_titles": [["guba", "黃金大漲"]],
                }, f)
            seen = load_seen(tmp)
            post = _post("guba", "guba_1", "黃金大漲")
            # updated 為 12-01，當日 12-02（相差 1 日）仍被濾。
            kept, _ = dedupe_posts_cross_day(
                [dict(post)], seen, today=date(2026, 12, 2))
            self.assertEqual(len(kept), 0)
            # 相差 TTL 日重新計入。
            from datetime import timedelta
            kept, _ = dedupe_posts_cross_day(
                [dict(post)], seen, today=date(2026, 12, 1) + timedelta(days=DEDUP_TTL_DAYS))
            self.assertEqual(len(kept), 1)



if __name__ == "__main__":
    unittest.main()
