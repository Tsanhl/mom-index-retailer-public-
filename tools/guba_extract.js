/*
 * 东方财富股吧（美股吧）抓取 — 用户自己的 Chrome（Claude in Chrome）。股吧只有这一条路
 * （2026-12-04 用户：「只要一条路」；没有 HTTP 抓取，也不用今日较早 raw 补）。
 *
 * 步骤：
 *   1. 在 Chrome 打开 https://guba.eastmoney.com/list,usQQQ.html ；页面标题若是「身份核实」或弹登录框，
 *      停下请用户自己完成（Claude 不代登录、不代填验证码）。
 *   2. 把下面函数体装进该页：sessionStorage.momgubafn = <函数体字符串>
 *   3. PLAN＝`python3 tools/crawl_plan.py` 输出的 "guba"（[{sector, board, pages}, …]，来自 config）。
 *      运行：await (new Function(sessionStorage.momgubafn))()(PLAN, 4000)
 *      同源 fetch 各吧各页，页与页之间等 4–5.5 秒；遇身份核实立即停，回传 {verify:true, at}；
 *      某页的帖全部超过 7 天就跳过该吧余下的页。行累积在 sessionStorage.momguba（同一分页可分几次跑，
 *      按 吧＋页 去重；换日自动清空，隔天重用分页不会送出昨天的行。每天仍建议开新分页）。
 *      Claude in Chrome 的 javascript 工具约 45 秒逾时：一次给 ≤8 页（例：大盘三吧 6 页，NVDA／AMD／SOXX 共 8 页，
 *      SMH／SOXL 共 4 页，ANT 6 页，IBIT／MSTR 共 4 页）；
 *      若逾时，函数仍在页内跑完——等约 20 秒后读 sessionStorage.momguba 的「吧#页」计数确认，不要重跑（2026-12-05）。
 *   4. 交接（与小红书相同）：
 *      window.name = JSON.stringify({source:'guba', rows: JSON.parse(sessionStorage.momguba)});
 *      然后同一分页打开 http://127.0.0.1:8766/capture.html → 写 data/capture/<日>/guba.json
 *      （收档器默认合并：重送某个吧只替换该吧的行）。
 *   5. pipeline 只读今日 guba.json：没抓到的吧记 guba_missing_boards、整组没抓到记缺来源（不是零情绪）。
 *
 * 每行只留 pipeline 要的字段（股吧页内 article_list.re 同名）：post_id、post_title、post_type、
 * user_nickname、post_click_count、post_comment_count、post_publish_time、stockbar_code，
 * 另加 sector、keyword（吧）、page。散户帖筛选（post_type 0）与 7 天筛选在 Python 端做
 * （collectors/guba_collector.from_capture_rows）。
 */
return (async (PLAN, waitMs) => {
  const sl = ms => new Promise(r => setTimeout(r, ms));
  const wait = waitMs || 4000;
  const cutoff = Date.now() - 7 * 864e5;
  const re = /var\s+article_list\s*=\s*(\{[\s\S]*?\})\s*;\s*var\s/;
  // 2026-12-05 审查：隔天重用分页时，昨天的「吧#页」会被当成已抓而跳过 → 换日就清空（本机日期）。
  const today = new Date(Date.now() - new Date().getTimezoneOffset() * 6e4).toISOString().slice(0, 10);
  if (sessionStorage.momgubaday !== today) { sessionStorage.momguba = '[]'; sessionStorage.momgubaday = today; }
  const A = JSON.parse(sessionStorage.momguba || '[]');
  const have = new Set(A.map(r => r.keyword + '#' + r.page));
  const log = [];
  let first = true;
  for (const job of PLAN) {
    for (let p = 1; p <= (job.pages || 2); p++) {
      if (have.has(job.board + '#' + p)) { log.push([job.board, p, 'cached']); continue; }
      if (!first) await sl(wait + Math.random() * 1500);
      first = false;
      const url = p <= 1 ? `/list,${job.board}.html` : `/list,${job.board}_${p}.html`;
      const html = await (await fetch(url, { credentials: 'include' })).text();
      if (html.includes('身份核实') || html.includes('guba_validate')) {
        sessionStorage.momguba = JSON.stringify(A);
        return { verify: true, at: [job.board, p], rows: A.length, log };
      }
      const m = html.match(re);
      if (!m) { log.push([job.board, p, 'no-list']); continue; }
      const items = (JSON.parse(m[1]).re || []);
      let fresh = 0;
      for (const it of items) {
        const t = Date.parse((it.post_publish_time || '').replace(' ', 'T') + '+08:00');
        if (!isNaN(t) && t >= cutoff) fresh++;
        A.push({
          post_id: it.post_id, post_title: it.post_title, post_type: it.post_type,
          user_nickname: it.user_nickname, post_click_count: it.post_click_count,
          post_comment_count: it.post_comment_count, post_publish_time: it.post_publish_time,
          stockbar_code: it.stockbar_code, sector: job.sector, keyword: job.board, page: p,
        });
      }
      have.add(job.board + '#' + p);
      log.push([job.board, p, items.length, fresh]);
      sessionStorage.momguba = JSON.stringify(A);
      if (items.length && !fresh) break;  // 整页都超过 7 天：后面只会更旧
    }
  }
  return { verify: false, rows: A.length, log };
});
