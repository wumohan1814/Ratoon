"""Run with python3 -m ratoon_index. The protocol itself never starts this service."""
import argparse
import json
import os
import secrets
import subprocess
import threading
import time
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from ratoon_tools import ROOT, require

from .catalog import SKIP, LOG, folder, settings, snapshot, text
from .changes import plan, store
from .tasks import apply_tasks, details, task_plan

STATIC = Path(__file__).parent
ASSETS = {"/": ("index.html", "text/html"), "/index.html": ("index.html", "text/html"),
          "/app.js": ("app.js", "text/javascript"), "/style.css": ("style.css", "text/css")}
DEFAULT = {"root": str(ROOT), "roots": [], "external": []}


class Workspace:
    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        self.known = set()
        self.pending = None
        self.config = DEFAULT
        if path.exists():
            raw = json.loads(text(path))
            require(isinstance(raw, dict) and isinstance(raw.get("root"), str)
                    and all(isinstance(raw.get(k), list) and all(isinstance(p,str) for p in raw[k])
                            for k in ("roots", "external")), "本机设置格式异常")
            self.config = {k: raw[k] for k in DEFAULT}

    def refresh(self):
        state = snapshot(self.config)
        self.known = {p["path"] for p in state["projects"]}
        return state

    def handle(self, action, data):
        if action == "browse":
            p = folder(data["path"] or str(Path.home()))
            dirs, files = [], []
            with os.scandir(p) as entries:
                for e in entries:
                    if e.is_symlink() or e.name in SKIP or (e.name.startswith(".") and e.name != LOG):
                        continue
                    if e.is_dir(follow_symlinks=False):
                        dirs.append(e.name)
                    elif data.get("files") and e.name.lower().endswith(".jsonl") and e.is_file():
                        files.append(e.name)
            return dict(path=str(p), up=str(p.parent), dirs=sorted(dirs, key=str.casefold), files=sorted(files))
        if action == "save":
            updated = settings(data)
            store(self.path, updated)
            self.config = updated
            self.pending = None
        elif action == "task-detail":
            return details(data, self.config, self.known)
        elif action in ("preview","task-preview"):
            moment = datetime.now().astimezone().isoformat(timespec="seconds")
            if action == "task-preview":
                change = task_plan(data, self.config, self.known, moment)
                summary = change.summary
            else:
                change = plan(data, self.config, self.path, self.known)
                summary = change.summary()
            token = secrets.token_urlsafe(24)
            self.pending = token, time.monotonic(), data, change, action, moment
            return dict(token=token, **summary)
        elif action in ("apply","task-apply"):
            require(self.pending and data.get("token") == self.pending[0], "预览已失效，请重新预览")
            _, stamp, original, change, kind, moment = self.pending
            self.pending = None
            require(kind.replace("preview","apply") == action, "预览类型不符")
            require(time.monotonic() - stamp < 300, "预览已超过五分钟，请重新检查")
            if action == "task-apply":
                apply_tasks(change, original, self.config, self.known, moment)
                return {"count":len(original["items"])}
            require(plan(original, self.config, self.path, self.known) == change, "文件已变化，请重新预览")
            change.apply(self.path)
            self.config = change.config
            return {"path": str(change.project)}
        else:
            require(action == "state", "未知操作")
        return self.refresh()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(15)

    def reply(self, code, body, content_type="application/json"):
        raw = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", content_type+"; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; "
                         "object-src 'none'; base-uri 'none'; form-action 'none'; img-src 'self' data:")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.headers.get("Host") != self.server.host or self.path not in ASSETS:
            return self.reply(404, {})
        name, mime = ASSETS[self.path]
        self.reply(200, (STATIC / name).read_bytes(), mime)

    def do_POST(self):
        server = self.server
        if (self.headers.get("Host") != server.host or self.headers.get("Origin") != "http://"+server.host
                or self.headers.get("X-Ratoon-Token") != server.token
                or self.headers.get_content_type() != "application/json" or not self.path.startswith("/api/")):
            return self.reply(403, {"error": "本机访问凭据已失效，请使用启动窗口中的完整链接。"})
        try:
            size = int(self.headers.get("Content-Length", "-1"))
            require(0 <= size <= 65536, "请求过大")
            data = json.loads(self.rfile.read(size))
            require(isinstance(data, dict), "请求格式错误")
            with server.workspace.lock:
                if self.path == "/api/stop":
                    self.reply(200, {})
                    return server.shutdown()
                result = server.workspace.handle(self.path[5:], data)
        except (KeyError, AttributeError, TypeError, RecursionError, UnicodeError):
            return self.reply(400, {"error": "路径或文件格式错误，请检查 UTF-8 编码。"})
        except (ValueError, OSError, RuntimeError, subprocess.SubprocessError) as e:
            return self.reply(400, {"error": str(e)})
        self.reply(200, result)


def build_server(config_path, port=0):
    workspace = Workspace(config_path)
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    # Always finish an in-flight reviewed write on normal exit (including Ctrl+C).
    server.daemon_threads = False
    server.host = f"127.0.0.1:{server.server_port}"
    server.token = secrets.token_urlsafe(32)
    server.workspace = workspace
    return server


def main():
    parser = argparse.ArgumentParser(description="Ratoon Index · 本机项目浏览器")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--config", type=Path, default=Path.home()/".config/ratoon-index/settings.json")
    args = parser.parse_args()
    try:
        with build_server(args.config.expanduser().resolve(), args.port) as server:
            url = "http://" + server.host + "/#" + server.token
            print(f"Ratoon Index · 本机专用，链接请勿分享\n{url}\n按 Control+C 退出。", flush=True)
            if not args.no_browser:
                webbrowser.open(url)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    except (ValueError, OSError) as e:
        parser.exit(1, f"无法启动 · {e}\n")


if __name__ == "__main__":
    main()
