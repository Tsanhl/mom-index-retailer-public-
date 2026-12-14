"""Local receiver for posts captured in the user's Chrome (Claude in Chrome crawl).

Listens on 127.0.0.1:8766 only. POST /capture/xhs with a JSON array body writes
data/capture/<YYYY-MM-DD>/xhs.json. Since the 2026-12-04 review the DEFAULT is merge: rows are
added to today's file and only the keywords sent again are replaced (a crawl split by a security
check or a closed tab never loses its checkpoint). Overwriting the day's file needs ?replace=1
(window.name {replace:true}). X was removed on 2026-12-04. Accepted: "xhs", and since 2026-12-04
(user: 股吧改用 Chrome) "guba" — rows from tools/guba_extract.js, keyword = board (usANT…);
since 2026-12-13 "xhs_comments" — one row per opened note (tools/xhs_comments.js), merged by note id.
Requests must be Content-Type application/json and, when the browser sends an Origin, come from
this receiver's own page (blocks other web pages from posting into the capture file). GET /capture.html serves a tiny page that forwards window.name to
this receiver, so a crawl tab can carry its data here without crossing site CSP.
"""
import json
import os
import re
import sys
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CAPTURE_DIR = os.path.join(ROOT, "data", "capture")
PAGE = b"""<!doctype html><meta charset="utf-8"><title>capture</title><pre id="o">...</pre><script>
(async()=>{const o=document.getElementById('o');try{const d=JSON.parse(window.name||'{}');
const r=await fetch('/capture/'+d.source+(d.replace?'?replace=1':''),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(d.rows||[])});
o.textContent='saved '+(d.rows||[]).length+' rows: '+r.status+' '+await r.text();window.name='';}catch(e){o.textContent='error '+e}})();
</script>"""


def save_capture(source, rows, merge=False, capture_dir=CAPTURE_DIR, now=None):
    """Write the day's capture file; return (path, rows_in_file, rows_replaced).

    merge=True keeps the rows already in today's file, except those whose keyword
    appears in the new rows (a keyword crawled again replaces its old rows).
    xhs_comments rows are one note each: merged by (sector, id) instead of keyword.
    """
    now = now or datetime.now()
    out_dir = os.path.join(capture_dir, now.strftime("%Y-%m-%d"))
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"{source}.json")
    old_rows, batches, replaced = [], [], 0
    if merge and os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            old = json.load(f)
        key = (lambda r: (r.get("sector"), r.get("id"))) if source == "xhs_comments" else (lambda r: r.get("keyword"))
        new_kw = {key(r) for r in rows if isinstance(r, dict)}
        kept = [r for r in old.get("rows", []) if key(r) not in new_kw]
        replaced = len(old.get("rows", [])) - len(kept)
        old_rows = kept
        batches = old.get("batches") or [{"captured_at": old.get("captured_at"),
                                          "rows": len(old.get("rows", []))}]
    stamp = now.isoformat(timespec="seconds")
    all_rows = old_rows + list(rows)
    batches = batches + [{"captured_at": stamp, "rows": len(rows), "merge": bool(merge),
                          "replaced": replaced}]
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"source": source, "captured_at": stamp, "method": "claude-in-chrome",
                   "batches": batches, "rows": all_rows}, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)
    return path, len(all_rows), replaced


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="text/plain; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.split("?")[0] == "/capture.html":
            return self._send(200, PAGE, "text/html; charset=utf-8")
        self._send(404, b"not found")

    def do_POST(self):
        path, _, query = self.path.partition("?")
        m = re.fullmatch(r"/capture/(xhs|xhs_comments|guba)", path)
        if not m:
            return self._send(404, b"not found")
        origin = self.headers.get("Origin")
        host = self.headers.get("Host", "")
        if origin and origin not in (f"http://{host}", "http://127.0.0.1:8766", "http://localhost:8766"):
            return self._send(403, b"forbidden origin")
        if not (self.headers.get("Content-Type") or "").startswith("application/json"):
            return self._send(415, b"json only")
        merge = "replace=1" not in query.split("&")
        n = int(self.headers.get("Content-Length", 0))
        if n > 20_000_000:
            return self._send(413, b"too large")
        try:
            rows = json.loads(self.rfile.read(n).decode("utf-8"))
            assert isinstance(rows, list)
        except Exception as e:
            return self._send(400, f"bad json: {e}".encode())
        out, total, replaced = save_capture(m.group(1), rows, merge=merge)
        msg = f"{len(rows)} rows -> {os.path.relpath(out, ROOT)}"
        if merge:
            msg += f" (merged: {total} rows in file, {replaced} old rows replaced)"
        self._send(200, msg.encode())

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8766
    print(f"capture receiver on http://127.0.0.1:{port}")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
