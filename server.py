"""岭南行记 · 独立网页智能体服务。

仅使用 Python 标准库，启动后访问终端打印的本地地址即可。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import traceback
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from agent.agent import TravelAgent
from agent.data import CITIES, CITY_BLURB, SNAPSHOT_DATE, load_attractions
from agent.llm import LLMEnhancer, llm_status

ROOT = Path(__file__).resolve().parent
WEB_DIR = ROOT / "web"
MAX_BODY = 1_500_000
VERSION = "1.0.0"

MIME = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".webmanifest": "application/manifest+json; charset=utf-8",
}

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
        "script-src 'self'; connect-src 'self'; font-src 'self'; base-uri 'self'; form-action 'self'"
    ),
}


class AgentHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], agent: TravelAgent, llm: LLMEnhancer | None) -> None:
        super().__init__(address, Handler)
        self.agent = agent
        self.llm = llm
        self.started_at = datetime.now().isoformat(timespec="seconds")


class Handler(BaseHTTPRequestHandler):
    server: AgentHTTPServer
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003
        stamp = datetime.now().strftime("%H:%M:%S")
        sys.stderr.write(f"[{stamp}] {self.address_string()} {fmt % args}\n")
        sys.stderr.flush()

    def _send(self, status: int, body: bytes, content_type: str, *, head: bool = False, cache: str = "no-store") -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        for key, value in SECURITY_HEADERS.items():
            self.send_header(key, value)
        self.end_headers()
        if not head:
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

    def _json(self, status: int, payload: Any, *, head: bool = False) -> None:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8", head=head)

    def _error(self, status: int, message: str, code: str = "bad_request") -> None:
        self._json(status, {"ok": False, "error": {"code": code, "message": message}})

    def _status_payload(self) -> dict[str, Any]:
        info = llm_status(self.server.llm)
        catalog = []
        for city in CITIES:
            records = load_attractions()[city]
            catalog.append({
                "city": city,
                "count": len(records),
                "recommended_days": CITY_BLURB[city]["recommended_days"],
                "tagline": CITY_BLURB[city]["tagline"],
            })
        return {
            "ok": True,
            "version": VERSION,
            "engine": info,
            "catalog": catalog,
            "snapshot_date": SNAPSHOT_DATE,
            "started_at": self.server.started_at,
        }

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/api/status":
            self._json(200, self._status_payload())
            return
        if path == "/api/health":
            self._json(200, {"ok": True, "service": "lingnan-trip-agent", "version": VERSION})
            return
        self._serve_static(path, head=False)

    def do_HEAD(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/"):
            self._send(405, b"", "text/plain; charset=utf-8", head=True)
            return
        self._serve_static(parsed.path, head=True)

    def _serve_static(self, path: str, *, head: bool) -> None:
        if path in ("/", ""):
            relative = "index.html"
        else:
            relative = path.lstrip("/")
        try:
            target = (WEB_DIR / relative).resolve()
            target.relative_to(WEB_DIR.resolve())
        except (ValueError, OSError):
            self._send(404, b"Not found", "text/plain; charset=utf-8", head=head)
            return
        if not target.is_file():
            self._send(404, b"Not found", "text/plain; charset=utf-8", head=head)
            return
        content_type = MIME.get(target.suffix.lower(), "application/octet-stream")
        self._send(200, target.read_bytes(), content_type, head=head, cache="no-cache")

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path != "/api/chat":
            self._error(404, "没有这个接口。", "not_found")
            return
        length_header = self.headers.get("Content-Length")
        try:
            length = int(length_header or "0")
        except ValueError:
            self._error(400, "请求长度无效。")
            return
        if length <= 0 or length > MAX_BODY:
            self._error(413 if length > MAX_BODY else 400, "请求内容为空或过大。", "invalid_size")
            return
        try:
            raw = self.rfile.read(length)
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._error(400, "请求不是有效的 JSON。", "invalid_json")
            return
        if not isinstance(payload, dict):
            self._error(400, "请求格式不正确。", "invalid_payload")
            return
        message = payload.get("message")
        incoming = payload.get("state")
        if not isinstance(message, str):
            self._error(400, "message 必须是字符串。", "invalid_message")
            return
        if len(message) > 1200:
            self._error(400, "消息太长了，请精简到 1200 字以内。", "message_too_long")
            return
        if incoming is not None and not isinstance(incoming, dict):
            self._error(400, "state 格式不正确。", "invalid_state")
            return
        try:
            response = self.server.agent.handle(message, incoming)
            self._json(200, {"ok": True, **response})
        except Exception:  # pragma: no cover - 防御性兜底，日志保留堆栈
            traceback.print_exc(file=sys.stderr)
            self._error(500, "行程引擎刚刚走神了，请稍后再试一次。", "internal_error")


def create_server(host: str = "127.0.0.1", port: int = 8765, *, use_llm: bool = True) -> AgentHTTPServer:
    llm = LLMEnhancer.from_env() if use_llm else None
    agent = TravelAgent(llm=llm)
    return AgentHTTPServer((host, port), agent, llm)


def main() -> None:
    parser = argparse.ArgumentParser(description="启动岭南行记独立网页智能体")
    parser.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"), help="监听地址，默认仅本机")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8765")), help="监听端口，默认 8765")
    parser.add_argument("--no-llm", action="store_true", help="忽略环境变量中的大模型密钥，仅使用本地引擎")
    parser.add_argument("--open", action="store_true", help="启动后自动在默认浏览器打开网页")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    server = create_server(args.host, args.port, use_llm=not args.no_llm)
    info = llm_status(server.llm)
    shown_host = "127.0.0.1" if args.host in ("0.0.0.0", "::") else args.host
    print("")
    print("  岭南行记 · 湾区行程智能体")
    print(f"  访问地址：http://{shown_host}:{server.server_address[1]}")
    print(f"  运行模式：{info['label']}" + (f"（{info['model']}，仅润色表达）" if info.get("model") else "（无需联网或密钥）"))
    print("  按 Ctrl+C 停止服务")
    print("")
    sys.stdout.flush()
    if args.open:
        url = f"http://{shown_host}:{server.server_address[1]}"
        # 留出很短的启动时间，再唤起默认浏览器；失败不影响服务本身。
        threading.Timer(0.8, lambda: webbrowser.open(url, new=2)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n正在停止服务…")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
