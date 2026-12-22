"""Only used in disposable local demos and UI tests, never by the public build."""
from contextlib import closing, contextmanager
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import threading
import time
import urllib.request
from uuid import uuid4

import catalog_store
import server

CLIENT = Path(__file__).resolve().parent
API_PORT = 18765
WEB_PORT = 5191
HOST = "127.0.0.1"
URL = f"http://{HOST}:{WEB_PORT}/"


def credentials(db, *, tests=False):
    """Create independent campus roles; test passwords only exist for the fixed lab."""
    people = [
        ("review_a", "粤海", "粤海审核"),
        ("review_b", "粤海", "粤海复核"),
        ("review_c", "丽湖", "丽湖审核"),
        ("operator_a", "粤海", "账号授权"),
        ("learner", None, "学生账号"),
    ]
    lines = []
    with closing(server.connect(db)) as conn, conn:
        for name, scope, title in people:
            password = "local-demo-only" if tests else secrets.token_hex(8)
            server.create_user(conn, name, password, "maintainer" if scope else "student", campus=scope)
            lines.append(f"{title}   {name:<12}   {password}")
        conn.execute("INSERT INTO admin_operators SELECT uid FROM users WHERE name='operator_a'")
        if not tests:
            from demo_catalog import DISHES, NOON_SCOPE
            sample = next(d for d in DISHES if d.name == "宫保鸡丁")
            row = next(catalog_store.select_items(conn, **NOON_SCOPE, uid=sample.uid))
            catalog_store.create(conn, dict(name="learner", role="student"), {
                "id": str(uuid4()), "operation": "价格变更", "proof": "午餐窗口公示价",
                "item": dict(row, price=13.5, tags=[], knownFree=[], ingredientMode="omit"),
            })
    return "\n".join(lines)


def preflight(*extra_ports):
    node = shutil.which("node")
    if not node or not (CLIENT / "node_modules/vite/bin/vite.js").is_file():
        raise RuntimeError("请先安装 Node.js 并在 console 目录运行 npm ci")
    for port in (WEB_PORT, API_PORT, *extra_ports):
        with socket.socket() as sock:
            try:
                sock.bind((HOST, port))
            except OSError:
                raise RuntimeError(f"本机端口 {port} 已被占用，未更改现有进程。") from None
    return node


@contextmanager
def web(db):
    """Expose exactly this DB over the loopback-only console proxy."""
    node = preflight()
    with server.service(db, API_PORT) as httpd:
        worker = threading.Thread(target=httpd.serve_forever, daemon=True)
        worker.start()
        try:
            command = [node, str(CLIENT / "node_modules/vite/bin/vite.js"), "--host",
                       HOST, "--mode", "lab", "--port", str(WEB_PORT), "--strictPort"]
            with subprocess.Popen(command, cwd=CLIENT, stdout=subprocess.DEVNULL) as vite:
                try:
                    local = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                    deadline = time.monotonic() + 20
                    while time.monotonic() < deadline and vite.poll() is None:
                        try:
                            with local.open(URL, timeout=1) as response:
                                if response.status == 200:
                                    break
                        except OSError:
                            time.sleep(0.15)
                    else:
                        raise RuntimeError("网页服务启动失败，请检查本机端口和 Node.js 版本。")
                    yield URL
                finally:
                    if vite.poll() is None:
                        vite.terminate()
        finally:
            httpd.shutdown()
            worker.join(timeout=5)
