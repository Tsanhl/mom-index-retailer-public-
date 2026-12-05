"""HTTP server with no-cache headers for dashboard development."""
import http.server
import os
from functools import partial
from urllib.parse import unquote, urlsplit

FRONTEND_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(os.path.dirname(FRONTEND_DIR), "data")
PUBLIC_DATA_FILES = {"dashboard_data.json"}  # 看板只读这一个档
# 单一数据源：/data/<file> 只映射到项目根目录 data/，不再读 frontend/data/ 复本。
# xhs_posts.json 已移出白名单：该文件不存在、看板未使用，不再同步、不再提供。

class NoCacheHandler(http.server.SimpleHTTPRequestHandler):
    def translate_path(self, path):
        request_path = unquote(urlsplit(path).path)
        if request_path.startswith("/data/"):
            filename = os.path.basename(request_path)
            if filename in PUBLIC_DATA_FILES:
                return os.path.join(DATA_DIR, filename)
        return super().translate_path(path)

    def end_headers(self):
        self.send_header('Cache-Control', 'no-cache, no-store, must-revalidate')
        self.send_header('Pragma', 'no-cache')
        self.send_header('Expires', '0')
        super().end_headers()

def make_server(port=8765, host=None):
    """只綁本機（2026-12-03 審查待決 4 號）：舊版經 http.server.test 監聽全部網卡並帶 CORS *，
    同一網絡可讀看板數據。要開放給其他機器須明確設 MOTIVE_HOST。"""
    host = host or os.environ.get("MOTIVE_HOST", "127.0.0.1")
    handler = partial(NoCacheHandler, directory=FRONTEND_DIR)
    return http.server.ThreadingHTTPServer((host, port), handler)


if __name__ == '__main__':
    import sys
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    with make_server(port) as httpd:
        print(f"Retail Investor Motive 看板: http://{httpd.server_address[0]}:{httpd.server_address[1]}/dashboard.html")
        httpd.serve_forever()
