/*
 * XHS (rednote.com) search-page extractor for the on-demand crawl (Claude in Chrome).
 * Recovered from the 2026-12-03 crawl that captured 239+ rows; author field added 2026-12-03.
 * Author checked on the live page 2026-12-04: the name sits in `.name-time-wrapper > .name`
 * ('.author .name' does not match; the '.name' fallback does). '.time' and '.count' also match.
 *
 * Click positions DEPEND ON THE WINDOW SIZE: never trust fixed numbers. Each run, read them first:
 *   [...document.querySelectorAll('body *')].filter(e => !e.children.length && e.textContent.trim()==='最新')
 *     .map(e => e.getBoundingClientRect())   // use the VISIBLE (second) match for 最新／一周内
 * then scale CSS px to the screenshot frame (screenshot width / innerWidth). JS .click() on 最新／一周内
 * does NOT apply the filter (checked 2026-12-04): use real clicks.
 * For reference: 2026-12-03 window: Filter (1022,108), 最新 (802,204), 一周内 (940,430);
 *                2026-12-04 window (frame 1456x814): Filter (1376,100), 最新 (1173,193), 一周内 (1274,402).
 * Security check (slider puzzle): on 2026-12-04 it appeared at keyword 11 when keywords ran back to back
 * (~10s apart). With an extra 8s pause between keywords the other 9 ran with no check. So:
 *   - wait 8s between keywords;
 *   - save a checkpoint every ~4 keywords with the MERGE hand-off below (keeps what is on disk);
 *   - if the check appears: stop, drop rows of that keyword (f=false), save a checkpoint, ask the user
 *     to solve it (Claude does not solve CAPTCHAs), then resume in the same or a new tab.
 *   After the user solves it, RELOAD that keyword's search URL before clicking Filter: on the page where
 *   the check was solved the Filter panel does not open and the list shows "No results" (2026-12-05).
 *   2026-12-05 run: the check came at keyword 15 with 8s pauses; 10s pauses for the last 9 ran clean.
 * Cards with no title (the poster left it blank; text only inside the note) cannot be read from the
 * search page; a background fetch of /explore/<id> does not return the note either (checked 2026-12-04).
 * They are dropped by load_capture and counted as capture_drop_detail.empty in the run manifest.
 *
 * Steps per keyword (list: python3 tools/crawl_plan.py → "xhs"), user's own logged-in Chrome:
 *   1. navigate https://www.rednote.com/search_result?keyword=<kw>&source=web_search_result_notes ; wait 4s
 *   2. click Filter TWICE (first click after load is ignored), 1s apart
 *   3. click 最新, wait 2s; click 一周内, wait 2s
 *   4. run this function: await (new Function(sessionStorage.momfn))()(sector, keyword)
 *      -> returns {K, f, n, t}; f=true means the 'Filtered' label is on (filter applied).
 *      If f is false, redo step 2-3 for that keyword before trusting the rows.
 *   Rows pile up in sessionStorage.momxhs (same tab; cleared automatically when the local date changes,
 *   so a tab reused the next day never re-sends yesterday's rows). Use a fresh tab for each daily run anyway.
 * Hand-off (the site's CSP and big tool outputs block direct transfer):
 *   window.name = JSON.stringify({source:'xhs', rows: JSON.parse(sessionStorage.momxhs).filter(r => r.filtered)});
 *   The receiver MERGES by default (adds to today's file, replaces only the keywords sent again; re-sending
 *   all rows is safe). To overwrite the day's file instead, send {replace:true}.
 *   then navigate the same tab to http://127.0.0.1:8766/capture.html (receiver: tools/capture_receiver.py)
 *   -> writes data/capture/<YYYY-MM-DD>/xhs.json. Then the comment step (tools/xhs_comments.js, 2026-12-13)
 *   in the SAME tab (it reads sessionStorage.momxhs), then guba, then run_daily.sh.
 *
 * Install the function in the tab once (sessionStorage.momfn = <the body below as a string>).
 */
return (async (S, K) => {
  const sl = ms => new Promise(r => setTimeout(r, ms));
  const lf = t => [...document.querySelectorAll('body *')].find(e => !e.children.length && e.textContent.trim() === t);
  const f = !!lf('Filtered');
  const m = new Map();
  for (let i = 0; i < 4; i++) {
    for (const s of document.querySelectorAll('section.note-item')) {
      const us = [...s.querySelectorAll('a')].map(x => new URL(x.href))
        .filter(u => /^\/(search_result|explore)\/[0-9a-f]{24}$/.test(u.pathname));
      if (!us.length) continue;
      const a = us[0].pathname;
      const q = c => (s.querySelector(c)?.innerText || '').trim();
      m.set(a.slice(-24), {
        id: a.slice(-24), title: q('.title'), time: q('.time'), likes: q('.count'),
        author: q('.author .name') || q('.name'),
        // xsec_token：评论区那步（tools/xhs_comments.js）开帖要用；pipeline 不存进帖子（2026-12-13）
        xt: (us.find(u => u.searchParams.get('xsec_token')) || us[0]).searchParams.get('xsec_token') || '',
      });
    }
    scrollBy(0, 2200);
    await sl(1600);
  }
  // 2026-12-05 审查：同一分页隔天再用，昨天的行会被当成今天送出 → 换日就清空（本机日期）。
  const today = new Date(Date.now() - new Date().getTimezoneOffset() * 6e4).toISOString().slice(0, 10);
  if (sessionStorage.momxhsday !== today) { sessionStorage.momxhs = '[]'; sessionStorage.momxhsday = today; }
  const A = JSON.parse(sessionStorage.momxhs || '[]');
  for (const p of m.values()) A.push({ ...p, sector: S, keyword: K, filtered: f });
  sessionStorage.momxhs = JSON.stringify(A);
  return { K, f, n: m.size, t: A.length };
});
