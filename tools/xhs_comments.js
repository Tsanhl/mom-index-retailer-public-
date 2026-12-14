/*
 * 小红书评论区（用户 2026-12-13：评论区很能反映人的想法，情绪强的要加上）。Claude in Chrome，用户自己登录的 Chrome。
 * 在小红书搜索（tools/xhs_extract.js）之后、交档之前，同一个分页做：
 *   1. 选帖：await (new Function(sessionStorage.mompick))()(3)
 *      → 今天搜到的帖里，每组按赞数取前 3 篇（要有 xt＝xsec_token；没有 token 的帖打不开）。
 *      回传 [{sector, keyword, id, url}]，同一帖只取一次。
 *   2. 每篇：navigate 到回传的 url，等 4 秒，跑 await (new Function(sessionStorage.momcfn))()(sector, keyword, id)
 *      → 读帖子正文（#detail-desc）与一级评论（往下卷最多 6 次，约 60 条），只记文字、赞数、相对时间；
 *        不记评论人名字和 IP 属地。存进 sessionStorage.momxhsc。每篇之间多等 8 秒（跟搜索一样防滑块）。
 *      出现滑块：停，请用户自己解，解完重开该帖。
 *   3. 交档：window.name = JSON.stringify({source:'xhs_comments', rows: JSON.parse(sessionStorage.momxhsc)});
 *      再开 http://127.0.0.1:8766/capture.html → data/capture/<日>/xhs_comments.json（按帖 id 合并）。
 * 安装：sessionStorage.mompick ＝ PICK 的函数体字串、sessionStorage.momcfn ＝ GRAB 的函数体字串（各自 return 那段）。
 */

// ---- PICK ----
return (n => {
  const rows = JSON.parse(sessionStorage.momxhs || '[]').filter(r => r.filtered && r.xt);
  const likes = v => { const s = String(v || '').replace(/,/g, ''); const x = parseFloat(s); return /万|w/i.test(s) ? x * 1e4 : (x || 0); };
  const seen = new Set(), out = [];
  for (const s of [...new Set(rows.map(r => r.sector))]) {
    rows.filter(r => r.sector === s && !seen.has(r.id)).sort((a, b) => likes(b.likes) - likes(a.likes)).slice(0, n)
      .forEach(r => { seen.add(r.id); out.push({ sector: s, keyword: r.keyword, id: r.id,
        url: `https://www.rednote.com/explore/${r.id}?xsec_token=${encodeURIComponent(r.xt)}&xsec_source=pc_search` }); });
  }
  return out;
});

// ---- GRAB ----
return (async (S, K, ID) => {
  const sl = ms => new Promise(r => setTimeout(r, ms));
  const sc = document.querySelector('.note-scroller');
  for (let i = 0; i < 6 && sc; i++) { sc.scrollTop = sc.scrollHeight; await sl(1500); }
  const txt = (el, s) => (el?.querySelector(s)?.innerText || '').trim();
  const comments = [...document.querySelectorAll('.parent-comment')].map(p => {
    const c = p.querySelector('.comment-item');
    const like = txt(c, '.like .count');
    return { text: txt(c, '.content'), likes: /\d/.test(like) ? like : '0',
             time: (c?.querySelector('.date span:not(.location)')?.innerText || '').trim() };
  }).filter(c => c.text);
  const row = { id: ID, sector: S, keyword: K, title: (document.querySelector('#detail-title')?.innerText || '').trim(),
                content: (document.querySelector('#detail-desc')?.innerText || '').trim().slice(0, 2000),
                total: txt(document, '.comments-container .total'), comments };
  const today = new Date(Date.now() - new Date().getTimezoneOffset() * 6e4).toISOString().slice(0, 10);
  if (sessionStorage.momxhscday !== today) { sessionStorage.momxhsc = '[]'; sessionStorage.momxhscday = today; }
  const A = JSON.parse(sessionStorage.momxhsc || '[]').filter(r => !(r.id === ID && r.sector === S));
  A.push(row);
  sessionStorage.momxhsc = JSON.stringify(A);
  return { id: ID, n: comments.length, total: row.total, notes: A.length };
});
