"""
散户态度 — 主流程（只有一条路，见 method/WORKFLOW.md）
读今日抓取档＋老虎 → 存 raw → 7 天窗口 → 跨日去重 → 规则分析（态度／情绪／看法）
→ 警报（缺来源）→ 宏观收市价 → data/dashboard_data.json、data/run_manifest.json → 清理旧资料

来源（顺序固定，config.COLLECTION_ORDER）：
1. 小红书：今日 Chrome 抓取档 data/capture/<日>/xhs.json（tools/xhs_extract.js，由 Claude in Chrome 抓）。
2. 股吧：今日 Chrome 抓取档 data/capture/<日>/guba.json（tools/guba_extract.js，同上）。
3. 老虎社区：pipeline 自己用 HTTP 读（免登录，不用浏览器）。
没有抓取档的来源记缺来源（MISSING_SOURCE），不补假数据、不当作零情绪。
"""
import sys
import os
import json
import time
from datetime import datetime

# 确保项目根目录在 path 中
sys.path.insert(0, os.path.dirname(__file__))

from collectors.common import load_dotenv

load_dotenv()  # 先读 .env，再 import 各 collector（它们在 import 时读金钥）

from collectors.tiger_collector import collect_all as collect_tiger, LAST_STATS as TIGER_LAST_STATS
from collectors.guba_collector import (from_capture_rows as guba_from_capture,
                                       missing_boards as guba_missing_boards, third_page_stats)

from collectors.common import (
    dedupe_posts,
    dedupe_posts_cross_day,
    load_seen,
    save_raw,
    save_seen,
)
from collectors.capture_collector import capture_path, has_capture, load_capture, load_comments
from collectors.macro_collector import update_macro
from analyzer.rule_analyzer import (
    analyze_all,
)
from analyzer.report import dashboard_base, voices
from collectors.retention import cleanup_old_data, filter_by_age
from config import (COLLECTION_ORDER, COMMENT_QUOTES, CRYPTO_SECTORS, DATA_KEEP_DAYS, DEDUP_TTL_DAYS, EXPECTED_SOURCES,
                    POST_MAX_AGE_DAYS, SEARCH_KEYWORDS, SECTOR_KEYS, SECTOR_NAMES, SECTORS, TIGER_SECTORS,
                    XHS_BAD_KEYWORDS)
from analyzer.flow import (aggregate_comments, aggregate_flow, keyword_yield, overlap as post_overlap, post_symbols,
                           rules_version, ticker_flow, unique_results, word_hits)
import alerts

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")


def _count_posts(all_posts):
    """按来源／板块统计帖数。

    2026-12-04 审查：total／by_source 按 (platform, id) 去重——同一帖在两个板块
    只算一帖（整体只计一次）；by_sector／by_source_sector 仍按板块各计（两边都算），
    sector_sum 为各板块相加（含跨板块重复）。"""
    by_source = {}
    by_sector = {}
    by_source_sector = {}
    total = 0
    sector_sum = 0
    seen = set()
    for sector, posts in all_posts.items():
        by_sector[sector] = len(posts)
        for p in posts:
            sector_sum += 1
            mark = p.get("source_mark") or p.get("platform", "")
            by_source_sector.setdefault(sector, {})
            by_source_sector[sector][mark] = (
                by_source_sector[sector].get(mark, 0) + 1
            )
            key = (p.get("platform"), p.get("id")) if p.get("id") else id(p)
            if key in seen:
                continue
            seen.add(key)
            total += 1
            by_source[mark] = by_source.get(mark, 0) + 1
    return {
        "total": total,
        "sector_sum": sector_sum,
        "by_source": by_source,
        "by_sector": by_sector,
        "by_source_sector": by_source_sector,
    }


def _missing_sources(all_posts):
    """按 config.EXPECTED_SOURCES 检查每板块缺失的来源（写在看板运行资料、摘要与简讯的「问题」）。"""
    missing = []
    for sector, expected in EXPECTED_SOURCES.items():
        present = {
            p.get("source_mark")
            for p in all_posts.get(sector, [])
            if p.get("source_mark")
        }
        for mark in sorted(expected - present):
            missing.append({"sector": sector, "source": mark})
    return missing


def _write_manifest(manifest):
    """写 data/run_manifest.json（最新一次），并追加一行至历史档。"""
    os.makedirs(DATA_DIR, exist_ok=True)
    path = os.path.join(DATA_DIR, "run_manifest.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    history_path = os.path.join(DATA_DIR, "run_manifest_history.jsonl")
    with open(history_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(manifest, ensure_ascii=False) + "\n")
    return path


def _manifest_summary(manifest):
    """dashboard_data.json 内附的最新运行摘要（只含看板需要的栏位）。"""
    counts = manifest.get("counts", {})
    return {
        "run_id": manifest.get("run_id"),
        "started_at": manifest.get("started_at"),
        "status": manifest.get("status"),
        "total_posts": counts.get("total"),
        # 每来源条数（看板运行资讯区显示分拆）。
        "by_source": counts.get("by_source", {}),
        "missing_sources": manifest.get("missing_sources", []),
        "guba_missing_boards": manifest.get("guba_missing_boards", {}),   # 股吧没抓到的吧（多半遇身份核实）
        "collection_errors": manifest.get("collection_errors", {}),       # 抓取／存档出错（看板与摘要都列出）
        "source_modes": manifest.get("source_modes", {}),   # 各来源抓法：chrome_capture／http／missing
        "age_window": manifest.get("age_window", {}),         # 2026-12-04：只算 N 天内的帖
        "sector_sum": counts.get("sector_sum"),
        "dedup_cross_day": (manifest.get("dedup_cross_day") or {}).get("filtered_total", 0),
        "macro_status": manifest.get("macro_status"),
        "macro_file": manifest.get("macro_file"),
        "alerts_fired": manifest.get("alerts_fired"),
        "alerts_enabled": manifest.get("alerts_enabled"),
        "raw_file": manifest.get("raw_file"),
        # 小红书抓取档丢弃数（无正文、日内重复、未知板块、停用词）。
        "capture_drop_detail": manifest.get("capture_drop_detail", {}),
        "guba_stats": manifest.get("guba_stats", {}),
        "guba_page3": manifest.get("guba_page3", {}),
        "keyword_yield": manifest.get("keyword_yield", {}),
        "overlap": manifest.get("overlap", {}),
        "crawl_funnel": manifest.get("crawl_funnel", {}),   # 2026-12-05：抓回／有效／新帖／有表态
        "xhs_missing_keywords": manifest.get("xhs_missing_keywords", {}),   # 小红书中途停：没抓到的搜索词
        "tiger_stats": manifest.get("tiger_stats", {}),
    }


def _flow_brief(f):
    """运行纪录里每组只留数字与标签（原文只在看板数据）。"""
    return {**{k: f[k] for k in ("label", "rush_share", "counts", "did", "excluded", "last48h")},
            "emotion": {k: f["emotion"][k] for k in ("label", "greed", "fear", "calm", "greed_share")},
            "stance": {k: f["stance"][k] for k in ("label", "bull", "bear", "bull_share")}}


def _comments_brief(c):
    """评论区：运行纪录只留数字与标签。"""
    return {k: c[k] for k in ("comments", "notes", "label", "counts", "emotion", "stance")}


def run_macro_step(manifest, data_dir=DATA_DIR):
    """宏观收市价对照：
    取价 → 存 data/macro/<YYYY-MM-DD>.json；离线或取不到时只记
    缺失（manifest macro_status="missing" 及原因），绝不抛错、
    绝不令 pipeline 失败。回传 (status, reason)。"""
    try:
        _data, status, reason = update_macro(data_dir)
    except Exception as e:  # 防守：update_macro 本身已承诺不抛错
        status, reason = "missing", f"宏观步骤异常: {e}"
    manifest["macro_status"] = status
    manifest["macro_reason"] = reason
    manifest["macro_file"] = (
        f"{_data['date']}.json" if status == "ok" and _data else None
    )
    if status == "ok":
        print(f"  宏观收市价已取: {reason}")
    else:
        print(f"  宏观数据缺失（不影响 pipeline）: {reason}")
    return status, reason


def run_pipeline():
    """执行完整的数据读取→分析→看板数据流程"""
    started = datetime.now()
    start_mono = time.monotonic()
    run_id = started.strftime("%Y%m%dT%H%M%S")
    manifest = {
        "run_id": run_id,
        "started_at": started.isoformat(),
        "ended_at": None,
        "duration_seconds": None,
        "status": "running",
        "failed_step": None,
        "error": None,
        "alerts_enabled": alerts.ALERTS_ENABLED,
        "counts": {"total": 0,
                   "by_source": {}, "by_sector": {}, "by_source_sector": {}},
        "missing_sources": [],
        "collection_errors": {},
        "guba_missing_boards": {},
        "macro_status": None,
        "macro_reason": None,
        "macro_file": None,
        "raw_file": None,
        "alerts_fired": 0,
        "dedup_cross_day": {},
        "source_modes": {"xhs": "missing", "guba": "missing", "tiger": "missing"},
        "guba_stats": {},
        "keyword_yield": {},
        "flow": {},
        "overlap": {},
        # 小红书抓取档丢弃数（分项）。
        "capture_drop_detail": {},
    }
    stage = "collect"
    try:
        print("=" * 65)
        print("   👩‍👧 散户态度 · 数据读取与分析")
        print(f"   {started.strftime('%Y-%m-%d %H:%M:%S')}  run_id={run_id}")
        print("=" * 65)

        # ===== 第1步: 读今日抓取档＋老虎（顺序见 config.COLLECTION_ORDER） =====
        print("\n📡 第1步: 数据采集（小红书 → 股吧 → 老虎社区）")

        all_posts = {}
        _crawled = {"xhs": 0, "guba": 0, "tiger": 0}   # 抓回的总条数（看板「抓取总数」，各组合计）
        _crawled_crypto = {"xhs": 0, "guba": 0, "tiger": 0}   # 其中加密货币组的（整体只算美股：看板整体格要扣掉）

        # 小红书 — 第一来源：今日 Chrome 抓取档（data/capture/<日>/xhs.json）。
        # 无抓取档 → 小红书缺来源（没有 API 后备）。
        print("  [小红书 · 第一来源]")
        comment_posts = {}   # 小红书评论区（2026-12-13）：{板块: [评论帖]}，单独算，不并进帖子
        manifest["comments"] = {"notes": 0, "comments": 0}
        try:
            if has_capture("xhs", data_dir=DATA_DIR):
                _xhs_stats = {}
                xhs_data = load_capture("xhs", data_dir=DATA_DIR, stats=_xhs_stats)
                manifest["source_modes"]["xhs"] = "chrome_capture"
                _crawled["xhs"] = sum(len(v) for v in xhs_data.values()) + sum(
                    _xhs_stats.get(k, 0) for k in ("dropped_unknown_sector", "dropped_empty", "deduped", "dropped_bad_keyword"))
                _crawled_crypto["xhs"] = sum(n for s, n in _xhs_stats.get("rows_by_sector", {}).items() if s in CRYPTO_SECTORS)
                # 分开记「无正文」（真正损失，如小红书无标题卡片）与「日内重复」（无害）。
                manifest["capture_drop_detail"]["xhs"] = {
                    "unknown_sector": _xhs_stats.get("dropped_unknown_sector", 0),
                    "empty": _xhs_stats.get("dropped_empty", 0),
                    "deduped": _xhs_stats.get("deduped", 0),
                    "bad_keyword": _xhs_stats.get("dropped_bad_keyword", 0),
                }
                print(f"  使用今日 Chrome 抓取：{sum(len(v) for v in xhs_data.values())} 条"
                      f"（丢弃 {sum(manifest['capture_drop_detail']['xhs'].values())}："
                      f"无正文 {_xhs_stats.get('dropped_empty', 0)}、日内重复 {_xhs_stats.get('deduped', 0)}、"
                      f"未知板块 {_xhs_stats.get('dropped_unknown_sector', 0)}、停用词 {_xhs_stats.get('dropped_bad_keyword', 0)}）")
                # 2026-12-05 审查：小红书中途停（多半滑块）时，有抓到的组里没抓到的搜索词要列出来（整组没抓到另记缺来源）。
                _have = {}
                for _s, _ps in xhs_data.items():
                    for _p in _ps:
                        _have.setdefault(_s, set()).update([_p.get("keyword")] + list(_p.get("found_keywords") or []))
                _miss = {_s: [_k for _k in _ks if _k not in XHS_BAD_KEYWORDS and _k not in _have[_s]]
                         for _s, _ks in SEARCH_KEYWORDS["xiaohongshu"].items() if _s in _have}
                manifest["xhs_missing_keywords"] = {_s: _v for _s, _v in _miss.items() if _v}
                for _s, _v in manifest["xhs_missing_keywords"].items():
                    print(f"  ⚠️ 小红书-{SECTOR_NAMES.get(_s, _s)} {len(_v)} 个搜索词没有帖（没抓到或一周内没帖）：{'、'.join(_v)}")
            else:
                xhs_data = {}
                print("  ⚠️ 今日无小红书 Chrome 抓取档（data/capture/<日>/xhs.json），小红书缺来源")
            # 评论区（tools/xhs_comments.js → xhs_comments.json）：开过的热帖顺便补上正文，评论另成一份。
            # 评论档出错只记 collection_errors["xhs_comments"]，不影响小红书的帖。
            try:
                if has_capture("xhs_comments", data_dir=DATA_DIR):
                    _cst = {}
                    comment_posts, _bodies = load_comments(data_dir=DATA_DIR, stats=_cst)
                    _filled = 0
                    for _s, _ps in xhs_data.items():
                        for _p in _ps:
                            if not _p.get("content") and _bodies.get((_s, _p.get("id"))):
                                _p["content"] = _bodies[(_s, _p["id"])]
                                _filled += 1
                    manifest["comments"] = {"notes": _cst["notes"], "comments": _cst["comments"],
                                            "by_sector": _cst["by_sector"], "bodies_filled": _filled}
                    print(f"  评论区：{_cst['notes']} 篇热帖、{_cst['comments']} 条评论（补上正文 {_filled} 帖）")
                else:
                    print("  今日没有评论区档（data/capture/<日>/xhs_comments.json），评论区不算")
            except Exception as e:
                comment_posts = {}
                manifest["collection_errors"]["xhs_comments"] = str(e)
                print(f"  评论区读取失败（小红书帖照算）: {e}")
            for sector, posts in xhs_data.items():
                all_posts[sector] = all_posts.get(sector, []) + posts
        except Exception as e:
            manifest["collection_errors"]["xhs"] = str(e)
            print(f"  小红书采集跳过: {e}")

        # 东方财富股吧（美股吧）— 第二来源：只用今日 Chrome 抓取档（tools/guba_extract.js →
        # data/capture/<日>/guba.json）。2026-12-04 用户「只要一条路」：没有 HTTP 后备，也不拿较早 raw 补；
        # 没抓到的组记缺来源（MISSING_SOURCE），没抓到的吧记 guba_missing_boards（多半遇身份核实中途停）。
        if "guba" in COLLECTION_ORDER:
            print("  [东方财富股吧 · 第二来源]")
            try:
                if has_capture("guba", data_dir=DATA_DIR):
                    with open(capture_path("guba", data_dir=DATA_DIR), encoding="utf-8") as _gf:
                        _grows = json.load(_gf).get("rows", [])
                    _gstats = {}
                    guba_data = guba_from_capture(_grows, now=started, stats=_gstats)
                    _crawled["guba"] = len(_grows)
                    _crawled_crypto["guba"] = sum(1 for _r in _grows if _r.get("sector") in CRYPTO_SECTORS)
                    manifest["source_modes"]["guba"] = "chrome_capture"
                    manifest["guba_stats"] = _gstats
                    manifest["guba_missing_boards"] = guba_missing_boards(_grows)
                    print("  使用今日 Chrome 股吧抓取：" + "、".join(
                        f"{SECTOR_NAMES.get(_s, _s)} {len(_p)} 条" for _s, _p in guba_data.items()))
                    for _s, _b in manifest["guba_missing_boards"].items():
                        print(f"  ⚠️ 股吧-{SECTOR_NAMES.get(_s, _s)} 没抓到：{'、'.join(_b)}")
                    for sector, posts in guba_data.items():
                        all_posts[sector] = all_posts.get(sector, []) + posts
                else:
                    print("  ⚠️ 今日无股吧 Chrome 抓取档（data/capture/<日>/guba.json），股吧缺来源")
            except Exception as e:
                manifest["collection_errors"]["guba"] = str(e)
                print(f"  股吧采集跳过: {e}")

        # 老虎社区 — 第三来源（2026-12-04 用户：免费、不用登录就加）。HTTP JSON，无须浏览器。
        if "tiger" in COLLECTION_ORDER:
            print("  [老虎社区 · 第三来源]")
            try:
                tiger_data = collect_tiger()
                for sector, posts in tiger_data.items():
                    all_posts[sector] = all_posts.get(sector, []) + posts
                manifest["tiger_stats"] = dict(TIGER_LAST_STATS)
                _crawled["tiger"] = sum(v.get("seen", 0) for v in TIGER_LAST_STATS.values())
                _crawled_crypto["tiger"] = sum(v.get("seen", 0) for k, v in TIGER_LAST_STATS.items() if k in CRYPTO_SECTORS)
                manifest["source_modes"]["tiger"] = "http"
                # 2026-12-05 审查：每个代码各自接住错误，整个老虎连不上也不会抛错 → 这里数错误，记进 collection_errors。
                _t_err = sum(v.get("errors", 0) for v in TIGER_LAST_STATS.values())
                _t_all = sum(len(v["symbols"]) for v in TIGER_SECTORS.values())
                if _t_err:
                    manifest["collection_errors"]["tiger"] = f"{_t_err}/{_t_all} 个代码取不到（老虎社区连不上或改版）"
                    if _t_err >= _t_all:
                        manifest["source_modes"]["tiger"] = "missing"
                    print(f"  ⚠️ 老虎社区 {_t_err}/{_t_all} 个代码取不到")
            except Exception as e:
                manifest["collection_errors"]["tiger"] = str(e)
                print(f"  老虎社区采集跳过: {e}")

        # 只留设定内的板块（采集指引／样本可能仍带已删板块，如 nvda）。
        for _sector in list(all_posts):
            if _sector not in SECTOR_KEYS:
                del all_posts[_sector]
        all_posts = {k: all_posts[k] for k in SECTOR_KEYS if k in all_posts}  # 设定顺序

        # 分析前先去重并存 raw，供复核／重跑时不用重新抓取。
        for _sector in list(all_posts):
            all_posts[_sector] = dedupe_posts(all_posts[_sector])
        counts = _count_posts(all_posts)
        manifest["counts"] = counts
        manifest["missing_sources"] = _missing_sources(all_posts)
        total_collected = counts["total"]
        print(f"\n  共采集 {total_collected} 条帖子\n")
        if manifest["missing_sources"]:
            for _m in manifest["missing_sources"]:
                print(f"  ⚠️ 缺失来源：{_m['sector']} 缺 {_m['source']}")
        raw_path = None
        try:
            raw_path = save_raw(all_posts, DATA_DIR)
            manifest["raw_file"] = os.path.basename(raw_path)
            print(f"  原始帖子已存: {raw_path}")
        except Exception as e:
            manifest["collection_errors"]["save_raw"] = str(e)
            print(f"  原始帖子存档失败（继续分析）: {e}")

        # ===== 时间窗口（2026-12-04 用户）：只分析发帖 POST_MAX_AGE_DAYS 天内的帖 =====
        # raw 已照存全部采集；这里只筛供分析的帖。时间认不出的保留。
        _too_old = {}
        for _sector in list(all_posts):
            all_posts[_sector], _too_old[_sector] = filter_by_age(all_posts[_sector], POST_MAX_AGE_DAYS)
        manifest["age_window"] = {"max_age_days": POST_MAX_AGE_DAYS, "dropped_by_sector": _too_old,
                                  "dropped_total": sum(_too_old.values())}
        _in_window = _count_posts(all_posts)["total"]
        if manifest["age_window"]["dropped_total"]:
            print(f"  {POST_MAX_AGE_DAYS} 天窗口外的旧帖去掉 {manifest['age_window']['dropped_total']} 条：{_too_old}")

        # ===== 跨日去重：放在存 raw 之后、分析之前 =====
        # raw first：raw 记当日全部采集，不因去重而缺；此处只过滤供分析
        # 的帖文。
        # 单次运行内 dedupe_posts 保持不变（仍在存 raw 之前）。
        try:
            _seen = load_seen(DATA_DIR)
            _filtered = {}
            for _sector in list(all_posts):
                _before = len(all_posts[_sector])
                _kept, _seen = dedupe_posts_cross_day(all_posts[_sector], _seen)
                all_posts[_sector] = _kept
                _filtered[_sector] = _before - len(_kept)
            for _sector in list(comment_posts):   # 前几天算过的评论不再算
                comment_posts[_sector], _seen = dedupe_posts_cross_day(comment_posts[_sector], _seen)
            save_seen(DATA_DIR, _seen)
            manifest["dedup_cross_day"] = {
                "filtered_by_sector": _filtered,
                "filtered_total": sum(_filtered.values()),
                "ttl_days": DEDUP_TTL_DAYS,
                "expired_readmitted_total": _seen.get("expired_readmitted", 0),
                "seen_ids": len(_seen["seen_ids"]),
                "seen_titles": len(_seen["seen_titles"]),
            }
            if manifest["dedup_cross_day"]["filtered_total"]:
                print(f"  跨日去重滤掉 {manifest['dedup_cross_day']['filtered_total']} 条重复真实帖：{_filtered}")
        except Exception as e:
            manifest["collection_errors"]["dedup_cross_day"] = str(e)
            print(f"  跨日去重失败（继续分析，不过滤）: {e}")

        if manifest["source_modes"].get("guba") == "chrome_capture" and "dedup_cross_day" not in manifest["collection_errors"]:
            manifest["guba_page3"] = third_page_stats(_grows, all_posts, started)

        # 缺来源口径：看板与摘要「问题」的缺来源看去重后的帖，
        # manifest 也用去重后；去重前的结果另存 missing_sources_collected 供核对。
        manifest["missing_sources_collected"] = manifest["missing_sources"]
        manifest["missing_sources"] = _missing_sources(all_posts)
        for _m in manifest["missing_sources"]:
            if _m not in manifest["missing_sources_collected"]:
                print(f"  ⚠️ 跨日去重后缺来源：{_m['sector']} 缺 {_m['source']}")

        # ===== 第2步: 规则分析 =====
        stage = "analyze"
        print("🧠 第2步: 规则多维度分析")
        analysis_results = analyze_all(all_posts)
        # 评论区：加密货币组里原帖没提币（模糊搜索带回来的美股帖）的评论不算
        _off = {r.post_id for rs in analysis_results.values() for r in rs if r.flow_excluded == "off_topic"}
        comment_results = {s: [r for r in rs if r.parent_id not in _off]
                           for s, rs in (analyze_all(comment_posts) if comment_posts else {}).items()}

        for sector, results in analysis_results.items():
            print(f"  [{SECTOR_NAMES.get(sector, sector)}] 共分析 {len(results)} 条")

        # ===== 第3步: 态度／情绪／看法 =====
        stage = "flow"
        print("\n🏃 第3步: 散户态度：冲进／逃出＋情绪＋看法（只计个人帖，新闻／教程不计；币帖只在加密货币组计）")
        # 整体＝美股各组合并（用户 2026-12-06：整体只算美股，加密货币单独一组），同一帖只计一次。
        _us_results = {k: v for k, v in analysis_results.items() if k not in CRYPTO_SECTORS}
        _us_unique = unique_results(_us_results)
        _all_flow = aggregate_flow(_us_unique, quotes=8)
        # 漏斗（抓取总数）是各组合计，含加密货币。
        _unique = unique_results(analysis_results)
        _every = aggregate_flow(_unique) if len(_unique) != len(_us_unique) else _all_flow
        sector_views = {}
        # 2026-12-05 用户：「抓了多少帖」也给参考。抓回 → 有效（去空帖、重复、股吧资讯、窗口外）→ 今天新帖 → 有表态。
        # 小红书／老虎的新闻、教程、推广在分析时才剔除（算在「新帖」里、不算「有表态」）。
        _c, _e, _st = _every["counts"], _every["emotion"], _every["stance"]
        _crawled_us = {k: _crawled[k] - _crawled_crypto[k] for k in _crawled}
        manifest["crawl_funnel"] = {
            "crawled": {**_crawled, "total": sum(_crawled.values())},
            "crawled_overall": {**_crawled_us, "total": sum(_crawled_us.values())},   # 看板整体格（美股）用
            "valid": _in_window,
            "new": len(_unique),
            "seen_before": max(_in_window - len(_unique), 0),
            "personal": _every["counted"],
            "signals": {"attitude": _c["rush"] + _c["flush"] + _c["ask"], "emotion": _e["greed"] + _e["fear"],
                        "stance": _st["bull"] + _st["bear"]},
        }
        _cf = manifest["crawl_funnel"]
        print(f"  抓回 {_cf['crawled']['total']} 条（小红书 {_crawled['xhs']}／股吧 {_crawled['guba']}／老虎 {_crawled['tiger']}）"
              f" → 有效 {_cf['valid']} → 今天新帖 {_cf['new']}（另 {_cf['seen_before']} 条前几天已算过）"
              f" → 有表态：态度 {_cf['signals']['attitude']}、情绪 {_cf['signals']['emotion']}、看法 {_cf['signals']['stance']}")
        print(f"  整体·美股（{len(_us_unique)} 帖，去重后）：{_all_flow['label']}（冲进 {_all_flow['counts']['rush']}／逃出 {_all_flow['counts']['flush']}）"
              + f"；情绪 {_all_flow['emotion']['label']}（贪婪 {_all_flow['emotion']['greed']}／恐慌 {_all_flow['emotion']['fear']}）"
              + f"；看法 {_all_flow['stance']['label']}（看多 {_all_flow['stance']['bull']}／看空 {_all_flow['stance']['bear']}）")
        for sector, results in analysis_results.items():
            _fl = aggregate_flow(results, quotes=6)
            sector_views[sector] = {"flow": _fl, "voices": voices(results)}
            manifest["flow"][sector] = _flow_brief(_fl)
            if comment_results.get(sector):
                _cm = aggregate_comments(comment_results[sector], COMMENT_QUOTES)
                sector_views[sector]["comments"] = _cm
                manifest["comments"].setdefault("flow", {})[sector] = _comments_brief(_cm)
            # 子项（加密货币组的 BTC、ETH；用户 2026-12-06）：提到该代码的帖另算一份，带自己的原文。
            _subs = SECTORS.get(sector, {}).get("subsections") or []
            if _subs:
                sector_views[sector]["subs"] = {
                    sym: aggregate_flow([r for r in results if sym in post_symbols(r)], quotes=6) for sym in _subs}
                manifest["flow"][sector]["subs"] = {sym: _flow_brief(v) for sym, v in sector_views[sector]["subs"].items()}
            print(f"  {SECTOR_NAMES.get(sector, sector):6s} {_fl['label']}（冲进 {_fl['counts']['rush']}／逃出 {_fl['counts']['flush']}"
                  f"／犹豫 {_fl['counts']['ask']}；已做：冲 {_fl['did']['rush']} 逃 {_fl['did']['flush']}；不计 {sum(_fl['excluded'].values())}）"
                  f"；情绪 {_fl['emotion']['label']}（贪婪 {_fl['emotion']['greed']}／恐慌 {_fl['emotion']['fear']}）"
                  f"；看法 {_fl['stance']['label']}（看多 {_fl['stance']['bull']}／看空 {_fl['stance']['bear']}）")
        manifest["flow"]["_all"] = _flow_brief(_all_flow)
        _us_comments = unique_results({k: v for k, v in comment_results.items() if k not in CRYPTO_SECTORS})
        _comments_all = aggregate_comments(_us_comments, COMMENT_QUOTES) if _us_comments else None
        if _comments_all:
            manifest["comments"].setdefault("flow", {})["_all"] = _comments_brief(_comments_all)
            print(f"  评论区·美股（{_comments_all['comments']} 条）：情绪 {_comments_all['emotion']['label']}"
                  f"（贪婪 {_comments_all['emotion']['greed']}／恐慌 {_comments_all['emotion']['fear']}）"
                  f"；看法 {_comments_all['stance']['label']}（看多 {_comments_all['stance']['bull']}／看空 {_comments_all['stance']['bear']}）")
        _named = [sym for v in SECTORS.values() for sym in v.get("symbols", []) if not sym.startswith("^")]
        _tickers = ticker_flow(analysis_results, named=_named)
        # 点名个股（回测按个股对照各自收市用）：只留数字与标签。
        manifest["tickers"] = {t["symbol"]: {k: t[k] for k in ("label", "rush_share", "rush", "flush", "emotion", "stance")}
                               for t in _tickers if t["named"]}
        manifest["rule_version"] = rules_version()
        _kw_yield = keyword_yield(analysis_results)
        # 标出不在现行搜索词表里的词（如同日早前抓取用的旧词），看板与摘要另行标示。
        _cur = {w for ws in SEARCH_KEYWORDS.get("xiaohongshu", {}).values() for w in ws}
        for _k in _kw_yield:
            _k["current"] = _k["source"] != "XHS" or _k["keyword"] in _cur
        manifest["keyword_yield"] = _kw_yield
        manifest["overlap"] = post_overlap(all_posts)
        if manifest["overlap"]["posts"]:
            print(f"  同一帖出现在多个板块：{manifest['overlap']['posts']} 帖（每个板块都计入）{manifest['overlap']['pairs']}")

        # ===== 第4步: 警报（极度看多／极度看空，严格：三项都是最强一级；用户 2026-12-04） =====
        stage = "alerts"
        print("\n🔔 第4步: 警报检查（极度看多／极度看空）")
        _targets = alerts.targets_from(_all_flow, {k: v["flow"] for k, v in sector_views.items()}, SECTOR_NAMES, _tickers)
        fired = alerts.run_alerts(_targets, data_dir=DATA_DIR)
        manifest["alerts_fired"] = len(fired)
        if fired:
            for a in fired:
                print(f"  [{a['type']}] {a['message']}")
        elif alerts.ALERTS_ENABLED:
            print("  今日暂无警报")

        # ===== 第5步: 宏观收市价对照 =====
        stage = "macro"
        print("\n📈 第5步: 宏观收市价对照")
        run_macro_step(manifest)

        # ===== 第6步: 输出前端数据 =====
        stage = "output"
        # 先把本次运行定为成功，摘要写入看板时状态才正确。
        manifest["status"] = "success"
        manifest["ended_at"] = datetime.now().isoformat()
        manifest["duration_seconds"] = round(time.monotonic() - start_mono, 2)
        dashboard = dashboard_base(sector_views, started.strftime("%Y-%m-%d"), DATA_DIR)
        dashboard["alerts"] = fired
        dashboard["flow_all"] = _all_flow
        dashboard["comments_all"] = _comments_all
        dashboard["ticker_flow"] = _tickers
        dashboard["keyword_yield"] = _kw_yield
        dashboard["word_hits"] = word_hits(analysis_results)   # 每日 logging 用；公开版不带（publish_public）
        dashboard["overlap"] = manifest["overlap"]
        dashboard["run_manifest"] = _manifest_summary(manifest)
        os.makedirs(DATA_DIR, exist_ok=True)
        dashboard_file = os.path.join(DATA_DIR, "dashboard_data.json")
        with open(dashboard_file, 'w', encoding='utf-8') as f:
            json.dump(dashboard, f, ensure_ascii=False, indent=2)
        print(f"  数据已保存: {dashboard_file}")

        # 看板只读 data/dashboard_data.json（frontend/server.py 把 /data/ 映射到 data/）。

        # ===== 总结 =====
        print("\n" + "=" * 65)
        print("   ✅ 分析完成!")
        print(f"   整体（美股）：{_all_flow['label']}，情绪{_all_flow['emotion']['label']}，看法{_all_flow['stance']['label']}")
        for sector, v in sector_views.items():
            f = v["flow"]
            print(f"   {SECTOR_NAMES.get(sector, sector)}：{f['label']}，情绪{f['emotion']['label']}，看法{f['stance']['label']}")
        print("=" * 65)

        # 旧资料清理（2026-12-04 用户：>7 天自动删）：移到废纸篓，不硬删；失败只记录。
        try:
            _clean = cleanup_old_data(DATA_DIR, DATA_KEEP_DAYS)
            manifest["data_cleanup"] = _clean
            if _clean["moved"]:
                print(f"  超过 {DATA_KEEP_DAYS} 天的资料移到废纸篓：{len(_clean['moved'])} 个")
            for _p, _e in _clean["errors"].items():
                print(f"  ⚠️ 清理失败 {_p}: {_e}")
        except Exception as e:
            manifest["collection_errors"]["data_cleanup"] = str(e)

        _write_manifest(manifest)
        print(f"  运行纪录已写: data/run_manifest.json (run_id={run_id})")
        return dashboard
    except Exception as e:
        manifest["status"] = "failed"
        manifest["failed_step"] = stage
        manifest["error"] = f"{type(e).__name__}: {e}"
        manifest["ended_at"] = datetime.now().isoformat()
        manifest["duration_seconds"] = round(time.monotonic() - start_mono, 2)
        try:
            _write_manifest(manifest)
            print(f"  运行失败，已写 manifest（步骤：{stage}，{e}）")
        except Exception as me:
            print(f"  运行失败，且 manifest 写入亦失败：{me}")
        raise


if __name__ == "__main__":
    run_pipeline()
