"""全部简体（用户 2026-12-06：终端、运行日志、看板、摘要、简讯、logging、说明、注释、测试一律简体）。

扫仓库里所有文字档，不得出现繁体字。帖子原文不在仓库里（data/ 不提交），不受影响。
查到时把那个字改成简体；字集是 2026-12-06 清理时在本项目见过的繁体字，可再加。
"""
import os
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TRAD = set("丟並亞佔來倉個們倫偉備傳僅價億優內兩冊冪別刪則剛劇動務勢匯區卻參問啓單嗎嚴國圍圖執報場塊壓壞夠夾學實寧審寫寬專尋對導層屬帶幣幾庫廢廣強後徑從復態憑應戶拋採換損據擬敗數斷時暫書會東桿條棄極構槓標樣橋機橫檔檢檳檻欄權歲歷氣決沒況減測準滿漲濾瀏為無爾狀猶獨現環產異當疊發盤確碼禮種稱積穩筆範篩簍簡簽紀約紅紋納純紙級細紹組結絕絡給統綁經維網緊緒線編縮總繼續羅義聞聯聲臨與舊萬蓋薦蘇蘋蘭處號虧衝補裝裡製複見規視覽觀計訊討記設許註評詞詢試話該詳認語誤說調談請論諾講證識議讀變讓負財貨貪責買費貼資賣賴購贊贏蹤躍車軟較載輝輪輯輸轉迴這連進運過達遜適選還邊邏郵釋鋸錄錢錯鍵鏈鐘鑰長門閃開間閱關際隨隱雜離電靜響頁頂項順須預頓領頭題額顏類顯飛餅馬驗驟體鬥麥麼黃點齊齡龍")
SELF = os.path.relpath(os.path.abspath(__file__), ROOT)
TEXT = (".py", ".sh", ".md", ".js", ".html", ".json", ".txt", ".example", ".toml", ".cfg")


class SimplifiedOnlyTest(unittest.TestCase):
    def test_no_traditional_chars(self):
        files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split("\n")
        bad = []
        for f in files:
            # 本档的 TRAD 字集本身就是繁体字，跳过自己
            if f == SELF or not f.endswith(TEXT) or not os.path.exists(os.path.join(ROOT, f)):
                continue
            with open(os.path.join(ROOT, f), encoding="utf-8", errors="ignore") as fh:
                for i, line in enumerate(fh, 1):
                    hit = sorted(set(line) & TRAD)
                    if hit:
                        bad.append(f"{f}:{i} {''.join(hit)}")
        self.assertEqual(bad, [], "这些地方有繁体字（一律简体）：\n" + "\n".join(bad[:30]))


if __name__ == "__main__":
    unittest.main()
