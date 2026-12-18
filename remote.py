# -*- coding: utf-8 -*-
"""📱 CineGo Студиг утаснаас удирдах.
Компьютер дээрх программ гэрийн Wi-Fi дотор жижиг вэб сервер асаана; утаснаас QR уншуулж
нээгээд татах, дубляж хийх, явц харах, үр дүнг үзэх, орчуулга засах боломжтой.
Ажил өөрөө компьютер дээр хийгдэнэ — утас зөвхөн удирдана.
Нэвтрэх түлхүүр (token)-гүй хүсэлтийг хүлээж авахгүй."""
import collections
import json
import mimetypes
import os
import queue
import secrets
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

PORTS = range(8765, 8776)
VIDEO_EXT = (".mp4", ".mkv", ".mov", ".webm", ".m4v", ".avi", ".ts")


def local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        try:
            return socket.gethostbyname(socket.gethostname())
        except Exception:
            return "127.0.0.1"


def all_ips():
    """Компьютерийн бүх IPv4 хаяг (үндсэн нь эхэнд)."""
    out = [local_ip()]
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip not in out and not ip.startswith(("127.", "169.254.")):
                out.append(ip)
    except Exception:
        pass
    return [ip for ip in out if not ip.startswith("127.")] or out


class Remote:
    """GUI-тэй холбоо: app нь `call` хүсэлтийг өөрийн q-аар үндсэн урсгалд гүйцэтгэнэ."""

    def __init__(self, app, token):
        self.app = app
        self.token = token
        self.log = collections.deque(maxlen=400)
        self.lock = threading.Lock()
        self.state = {}
        self.files = []          # үзэх боломжтой файлууд (зөвхөн эдгээрийг өгнө)
        self.srv = None
        self.port = None

    # ---- GUI талаас
    def add_log(self, text):
        with self.lock:
            for ln in text.splitlines():
                if ln.strip():
                    self.log.append(ln)

    def set_state(self, st, files):
        with self.lock:
            self.state = st
            self.files = files

    def call(self, fn, *a, timeout=30):
        box, ev = {}, threading.Event()
        self.app.q.put(("call", (fn, a, box, ev)))
        if not ev.wait(timeout):
            return {"ok": False, "error": "Программ хариу өгсөнгүй (завгүй байж магадгүй)"}
        return box.get("r", {"ok": False, "error": box.get("e", "алдаа")})

    # ---- сервер
    def start(self):
        for p in PORTS:
            try:
                self.srv = ThreadingHTTPServer(("0.0.0.0", p), self._handler())
                self.port = p
                break
            except OSError:
                continue
        if not self.srv:
            raise OSError("8765–8775 порт бүгд завгүй байна")
        self.srv.daemon_threads = True
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        return self.url()

    def stop(self):
        if self.srv:
            try:
                self.srv.shutdown(); self.srv.server_close()
            except Exception:
                pass
            self.srv = None

    def url(self, ip=None):
        return f"http://{ip or local_ip()}:{self.port}/?t={self.token}"

    def _handler(self):
        R = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _ok_token(self, q):
                t = (q.get("t") or [""])[0] or self.headers.get("X-Token", "")
                return secrets.compare_digest(t, R.token)

            def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
                if isinstance(body, (dict, list)):
                    body = json.dumps(body, ensure_ascii=False).encode("utf-8")
                elif isinstance(body, str):
                    body = body.encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(body)

            def do_HEAD(self):
                self.do_GET()

            def do_GET(self):
                u = urlparse(self.path)
                q = parse_qs(u.query)
                if u.path == "/manifest.json":
                    return self._send(200, {"name": "CineGo Студи", "short_name": "CineGo",
                                            "start_url": f"/?t={R.token}", "display": "standalone",
                                            "background_color": "#14161B", "theme_color": "#14161B",
                                            "icons": [{"src": "/icon.svg", "sizes": "any", "type": "image/svg+xml"}]},
                                      "application/manifest+json")
                if u.path == "/icon.svg":
                    return self._send(200, ICON_SVG, "image/svg+xml")
                if not self._ok_token(q):
                    return self._send(403, "<h2 style='font-family:sans-serif'>Нэвтрэх эрхгүй. "
                                           "Компьютер дээрх QR кодыг дахин уншуулна уу.</h2>",
                                      "text/html; charset=utf-8")
                if u.path == "/":
                    return self._send(200, PAGE, "text/html; charset=utf-8")
                if u.path == "/api/state":
                    since = int((q.get("since") or ["0"])[0])
                    with R.lock:
                        st = dict(R.state)
                        logs = list(R.log)
                        st["files"] = [{"id": i, "label": l, "kind": Path(p).suffix.lower()}
                                       for i, (l, p) in enumerate(R.files)]
                    st["log"] = logs[-120:]
                    st["since"] = since
                    return self._send(200, st)
                if u.path == "/api/movies":
                    return self._send(200, R.call(R.app.remote_movies))
                if u.path == "/api/lines":
                    return self._send(200, R.call(R.app.remote_lines))
                if u.path.startswith("/f/"):
                    return self._file(u.path[3:])
                return self._send(404, {"ok": False})

            def do_POST(self):
                u = urlparse(self.path)
                q = parse_qs(u.query)
                if not self._ok_token(q):
                    return self._send(403, {"ok": False, "error": "token"})
                n = int(self.headers.get("Content-Length") or 0)
                try:
                    data = json.loads(self.rfile.read(n).decode("utf-8") or "{}") if n else {}
                except Exception:
                    data = {}
                fn = {"/api/select": R.app.remote_select, "/api/download": R.app.remote_download,
                      "/api/dub": R.app.remote_dub, "/api/trailer": R.app.remote_trailer,
                      "/api/poster": R.app.remote_poster, "/api/stop": R.app.remote_stop,
                      "/api/line": R.app.remote_save_line, "/api/regen": R.app.remote_regen}.get(u.path)
                if not fn:
                    return self._send(404, {"ok": False})
                return self._send(200, R.call(fn, data))

            def _file(self, sid):
                try:
                    with R.lock:
                        path = Path(R.files[int(sid.split("/")[0])][1])
                except Exception:
                    return self._send(404, {"ok": False})
                if not path.is_file():
                    return self._send(404, {"ok": False})
                size = path.stat().st_size
                ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
                rng = self.headers.get("Range")
                start, end = 0, size - 1
                if rng and rng.startswith("bytes="):
                    a, _, b = rng[6:].split(",")[0].partition("-")
                    if a:
                        start = int(a); end = int(b) if b else size - 1
                    elif b:
                        start = max(0, size - int(b))
                    end = min(end, size - 1)
                    if start > end:
                        self.send_response(416)
                        self.send_header("Content-Range", f"bytes */{size}")
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return
                    self.send_response(206)
                    self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                else:
                    self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Length", str(end - start + 1))
                self.end_headers()
                if self.command == "HEAD":
                    return
                try:
                    with open(path, "rb") as f:
                        f.seek(start)
                        left = end - start + 1
                        while left > 0:
                            chunk = f.read(min(256 * 1024, left))
                            if not chunk:
                                break
                            self.wfile.write(chunk)
                            left -= len(chunk)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass
        return H


class Tunnel:
    """🌍 Гадуур: Cloudflare-ийн үнэгүй «quick tunnel» — https://xxxx.trycloudflare.com холбоос.
    Бүртгэл, утсан дээр суулгах зүйл хэрэггүй. Хаяг нь программ дахин асах бүрт өөрчлөгдөнө."""
    URLS = {"win32": "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe",
            "linux": "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64"}

    def __init__(self, port, here, log, on_url):
        import sys
        self.port, self.here, self.log, self.on_url = port, Path(here), log, on_url
        self.win = sys.platform == "win32"
        self.exe = self.here / ("cloudflared.exe" if self.win else "cloudflared")
        self.proc = None
        self.want = False
        self.url = None
        self.status = ""
        self.check = ""
        self.lasterr = ""

    def _download(self):
        import shutil, urllib.request
        if self.exe.exists() and self.exe.stat().st_size > 1_000_000:
            return True
        sysw = shutil.which("cloudflared")
        if sysw:
            self.exe = Path(sysw)
            return True
        self.status = "⏳ Cloudflare хэрэгсэл татаж байна (~60 MB, нэг удаа)..."
        self.log(self.status + "\n")
        tmp = self.exe.with_suffix(".part")
        try:
            with urllib.request.urlopen(self.URLS["win32" if self.win else "linux"], timeout=60) as r, open(tmp, "wb") as f:
                total = int(r.headers.get("Content-Length") or 0)
                got, last = 0, 0
                while True:
                    b = r.read(1 << 20)
                    if not b:
                        break
                    f.write(b)
                    got += len(b)
                    if total and got * 100 // total >= last + 10:
                        last = got * 100 // total
                        self.status = f"⏳ Cloudflare хэрэгсэл татаж байна... {last}%"
            os.replace(tmp, self.exe)
            if not self.win:
                os.chmod(self.exe, 0o755)
            return True
        except Exception as e:
            self.status = f"❌ Татаж чадсангүй: {e}"
            self.log(self.status + "\n")
            return False

    def start(self):
        if self.want:
            return
        self.want = True
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        import re, subprocess
        if not self._download():
            self.want = False
            self.on_url(None)
            return
        fails = 0
        while self.want:
            self.status = "⏳ Интернет холбоос үүсгэж байна..."
            try:
                self.proc = subprocess.Popen(
                    [str(self.exe), "tunnel", "--no-autoupdate", "--protocol", "http2", "--edge-ip-version", "4",
                     "--url", f"http://127.0.0.1:{self.port}"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                    creationflags=0x08000000 if self.win else 0)
            except Exception as e:
                self.status = f"❌ Эхлүүлж чадсангүй: {e}"
                self.want = False
                break
            pending = None
            for ln in self.proc.stderr:
                m = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", ln)
                if m:
                    pending = m.group(0)
                    self.status = "⏳ Cloudflare-тай холбогдож байна..."
                if " ERR " in ln or "error=" in ln:
                    self.lasterr = ln.strip()[-160:]
                if pending and "Registered tunnel connection" in ln and pending != self.url:
                    self.url = pending
                    self.check = "⏳ Интернетээр нээгдэж буйг шалгаж байна..."
                    self.status = "✅ Интернетээр нээлттэй"
                    fails = 0
                    self.on_url(self.url)
                    threading.Thread(target=self._verify, args=(self.url,), daemon=True).start()
            self.proc.wait()
            if self.url:
                self.url = None
                self.on_url(None)
            if not self.want:
                break
            fails += 1
            self.status = "⚠ Холбоо тасарлаа — дахин холбогдож байна..."
            time.sleep(min(60, 5 * fails))

    def _verify(self, url):
        """Нийтийн хаягаар өөрийгөө нээж шалгана (DNS шинэ хаягийг түгээх хүртэл хэдэн секунд болдог)."""
        import urllib.request
        for i in range(12):
            if url != self.url:
                return
            try:
                urllib.request.urlopen(url + "/manifest.json", timeout=8).read()
                self.check = "✅ Интернетээс шалгахад нээгдэж байна"
                self.on_url(url)
                return
            except Exception as e:
                self.check = f"⏳ Шалгаж байна... ({i + 1}/12)"
                err = str(e)
            time.sleep(5)
        self.check = ("⚠ Компьютер өөрөө энэ хаягийг нээж чадсангүй. Таны интернет Cloudflare-ийг хааж "
                      "байж магадгүй — «Дахин үүсгэх» дарж үзнэ үү." + (f"\n({err[:120]})" if err else ""))
        self.on_url(url)

    def restart(self):
        p = self.proc
        self.url = None
        if p and p.poll() is None:
            try:
                p.terminate()
            except Exception:
                pass

    def stop(self):
        self.want = False
        p, self.proc = self.proc, None
        if p and p.poll() is None:
            try:
                p.terminate()
            except Exception:
                pass
        self.url = None
        self.status = ""


def keep_awake(on):
    """Windows: программ асаалттай үед компьютерийг унтуулахгүй (дэлгэц унтарч болно)."""
    try:
        import ctypes
        ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
        ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0))
        return True
    except Exception:
        return False


def qr_image(text, box=8):
    """QR зураг (PIL). qrcode сан байхгүй бол None."""
    try:
        import qrcode
    except ImportError:
        return None
    q = qrcode.QRCode(border=2, box_size=box)
    q.add_data(text)
    q.make(fit=True)
    return q.make_image(fill_color="black", back_color="white").get_image().convert("RGB")


ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512"><rect width="512" height="512" rx="110"
fill="#14161B"/><circle cx="256" cy="256" r="150" fill="#E4572E"/><path d="M215 180v152l120-76z" fill="#fff"/></svg>"""

PAGE = r"""<!DOCTYPE html>
<html lang="mn"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#14161B"><meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-title" content="CineGo">
<link rel="manifest" href="/manifest.json"><link rel="icon" href="/icon.svg"><link rel="apple-touch-icon" href="/icon.svg">
<title>CineGo Студи</title>
<style>
:root{--bg:#14161B;--card:#1E2129;--card2:#262A34;--acc:#E4572E;--dim:#8B93A5;--good:#3DBE7A;--bad:#E5484D;--txt:#ECEEF2}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
body{margin:0;background:var(--bg);color:var(--txt);font:15px/1.4 -apple-system,"Segoe UI",Roboto,sans-serif;padding-bottom:calc(72px + env(safe-area-inset-bottom))}
header{position:sticky;top:0;z-index:5;background:var(--bg);padding:calc(10px + env(safe-area-inset-top)) 16px 8px;display:flex;align-items:center;gap:10px;border-bottom:1px solid #22252E}
header .dot{width:14px;height:14px;border-radius:50%;background:var(--acc)} header b{font-size:17px;letter-spacing:.5px}
header #conn{margin-left:auto;font-size:12px;color:var(--dim)}
main{padding:12px 14px} .page{display:none} .page.on{display:block}
.card{background:var(--card);border-radius:16px;padding:14px;margin-bottom:12px}
h3{margin:0 0 10px;font-size:15px} .dim{color:var(--dim);font-size:13px}
button{font:inherit;border:0;border-radius:12px;padding:12px 14px;background:var(--card2);color:var(--txt);width:100%;margin-top:8px}
button.acc{background:var(--acc);font-weight:600} button.good{background:var(--good);color:#06210f;font-weight:600} button.bad{background:#3a2024;color:#ff8a8d}
button:disabled{opacity:.45}
input,textarea,select{font:inherit;width:100%;background:var(--card2);color:var(--txt);border:1px solid #303544;border-radius:12px;padding:11px 12px;margin-top:6px}
textarea{resize:vertical;min-height:62px}
.seg{display:flex;background:var(--card2);border-radius:12px;padding:3px;margin-top:6px;gap:3px}
.seg span{flex:1;text-align:center;padding:9px 4px;border-radius:9px;font-size:13px;color:var(--dim)}
.seg span.on{background:var(--acc);color:#fff;font-weight:600}
.bar{height:8px;background:var(--card2);border-radius:6px;overflow:hidden;margin:10px 0 6px}.bar i{display:block;height:100%;width:0;background:var(--acc);transition:width .4s}
#step{font-weight:600} #log{background:#0E0F13;border-radius:12px;padding:10px;font:12px/1.45 ui-monospace,Consolas,monospace;max-height:230px;overflow:auto;white-space:pre-wrap;color:#c9ced8;margin-top:8px}
.movie{display:flex;gap:12px;align-items:center;padding:12px;border-radius:12px;background:var(--card2);margin-top:8px}
.movie .ic{width:42px;height:42px;border-radius:10px;background:#323745;display:grid;place-items:center;font-size:20px;flex:none}
.movie .nm{font-weight:600;word-break:break-word} .movie.sel{outline:2px solid var(--acc)}
.chip{display:inline-block;font-size:11px;padding:2px 8px;border-radius:20px;background:#1d3b2b;color:var(--good);margin:4px 4px 0 0}
video{width:100%;border-radius:12px;background:#000;max-height:46vh} img.res{width:100%;border-radius:12px;margin-top:8px}
.line{padding:10px;border-radius:12px;background:var(--card2);margin-top:8px}.line.now{outline:2px solid var(--acc)}
.line .t{font-size:12px;color:var(--dim)} .line .o{font-size:13px;color:var(--dim);margin:3px 0}
.line textarea{min-height:44px;margin-top:4px}.line.saved textarea{border-color:var(--good)}
nav{position:fixed;left:0;right:0;bottom:0;background:#101217;display:flex;border-top:1px solid #22252E;padding-bottom:env(safe-area-inset-bottom);z-index:6}
nav a{flex:1;text-align:center;padding:9px 0 8px;color:var(--dim);font-size:11px;text-decoration:none}
nav a .e{display:block;font-size:21px;line-height:1.2} nav a.on{color:var(--acc)}
.toast{position:fixed;left:50%;bottom:90px;transform:translateX(-50%);background:#2b2f3a;padding:10px 16px;border-radius:12px;font-size:14px;opacity:0;transition:.3s;z-index:9;max-width:90%}
.toast.show{opacity:1} .warn{color:#E8B04A;font-size:12px;margin-top:8px}
.row{display:flex;gap:8px}.row>*{flex:1}
</style></head><body>
<header><span class="dot"></span><b>CINEGO СТУДИ</b><span id="conn">…</span></header>
<main>
<section class="page on" id="p-home">
  <div class="card"><div class="dim">Сонгосон кино</div><div id="movie" style="font-weight:600;font-size:16px;margin-top:2px">—</div>
    <div id="chips"></div>
    <div class="bar"><i id="barv"></i></div><div id="step">Бэлэн</div><div class="dim" id="pct"></div>
    <button class="bad" id="stopb" onclick="post('stop')" style="display:none">■ Зогсоох</button></div>
  <div class="card"><h3>🎙 Монгол дубляж</h3>
    <div class="dim">Хэмжээ</div><div class="seg" id="s-len"><span class="on">Туршилт 10 мин</span><span>Бүтэн кино</span></div>
    <div class="dim" style="margin-top:8px">Киноны хэл</div><div class="seg" id="s-lang"><span class="on">Автомат</span><span>Англи</span><span>Хятад</span></div>
    <button class="acc" id="dubb" onclick="dub()">▶ Дубляж хийх</button></div>
  <div class="card"><h3>🎬 Үр дүн</h3><div id="files" class="dim">Одоогоор алга</div><div id="viewer"></div></div>
  <div class="card"><h3>📄 Явц</h3><div id="log"></div></div>
</section>
<section class="page" id="p-dl">
  <div class="card"><h3>📥 Холбоосоор татах</h3><div class="dim">YouTube эсвэл Telegram холбоос</div>
    <input id="url" placeholder="https://youtu.be/...  ·  https://t.me/суваг/123" inputmode="url">
    <button onclick="pasteUrl()">📋 Буулгах</button>
    <div class="dim" style="margin-top:10px">Чанар</div><div class="seg" id="s-q"><span class="on">1080p</span><span>720p</span><span>480p</span></div>
    <button class="acc" onclick="download()">⬇ Татах</button>
    <div class="warn">⚠ Зөвхөн эрх бүхий видео татна уу. Бусдын киног зөвшөөрөлгүй татаж зарах нь зохиогчийн эрх зөрчинө.</div></div>
</section>
<section class="page" id="p-movies">
  <div class="card"><h3>🎞 Кинонууд</h3><div class="dim">Сонгоход компьютер дээр ч сонгогдоно</div><div id="mlist">Ачаалж байна…</div></div>
  <div class="card"><h3>✂ Трейлер</h3><div class="seg" id="s-tl"><span>30 сек</span><span class="on">60 сек</span><span>90 сек</span><span>2 мин</span></div>
    <div class="seg" id="s-ta"><span>Хэвтээ 16:9</span><span class="on">Босоо 9:16</span><span>1:1</span></div>
    <button onclick="trailer()">Трейлер гаргах</button></div>
  <div class="card"><h3>🖼 Постер</h3><input id="ptitle" placeholder="Киноны нэр (монголоор)"><button onclick="poster()">Постер гаргах</button></div>
</section>
<section class="page" id="p-edit">
  <div class="card"><h3>✎ Орчуулга засах</h3><div class="dim">Мөр дээр дарвал тэр хэсэг тоглоно. Зассан мөр автоматаар хадгалагдана.</div>
    <video id="ev" controls playsinline preload="metadata"></video>
    <button class="acc" onclick="post('regen').then(()=>go('home'))">🔊 Зассан мөрүүдийн дууг шинэчлэх</button></div>
  <div id="lines" class="dim">Ачаалж байна…</div>
</section>
</main>
<nav><a href="#" data-p="home" class="on"><span class="e">🏠</span>Нүүр</a><a href="#" data-p="dl"><span class="e">📥</span>Татах</a>
<a href="#" data-p="movies"><span class="e">🎞</span>Кино</a><a href="#" data-p="edit"><span class="e">✎</span>Орчуулга</a></nav>
<div class="toast" id="toast"></div>
<script>
const P=new URLSearchParams(location.search);let T=P.get('t')||localStorage.getItem('cg_t')||'';if(T)localStorage.setItem('cg_t',T);
const $=id=>document.getElementById(id);
function toast(m){const t=$('toast');t.textContent=m;t.classList.add('show');clearTimeout(t._h);t._h=setTimeout(()=>t.classList.remove('show'),2600)}
async function api(p){const r=await fetch(p+(p.includes('?')?'&':'?')+'t='+encodeURIComponent(T));return r.json()}
async function post(p,d){try{const r=await fetch('/api/'+p+'?t='+encodeURIComponent(T),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(d||{})});const j=await r.json();toast(j.ok?(j.msg||'✓ Боллоо'):('✕ '+(j.error||'Алдаа')));refresh();return j}catch(e){toast('✕ Компьютертэй холбогдсонгүй')}}
document.querySelectorAll('.seg').forEach(s=>s.querySelectorAll('span').forEach(x=>x.onclick=()=>{s.querySelectorAll('span').forEach(y=>y.classList.remove('on'));x.classList.add('on')}));
const segv=id=>$(id).querySelector('.on').textContent;
document.querySelectorAll('nav a').forEach(a=>a.onclick=e=>{e.preventDefault();go(a.dataset.p)});
function go(p){document.querySelectorAll('nav a').forEach(a=>a.classList.toggle('on',a.dataset.p==p));document.querySelectorAll('.page').forEach(x=>x.classList.toggle('on',x.id=='p-'+p));
 if(p=='movies')movies();if(p=='edit')lines();window.scrollTo(0,0)}
let ST={},lastFiles='';
async function refresh(){try{const s=await api('/api/state');ST=s;$('conn').textContent='● холбогдсон';$('conn').style.color='var(--good)';
 $('movie').textContent=s.video_name||'— Кино сонгоогүй —';$('chips').innerHTML=(s.chips||[]).map(c=>'<span class="chip">'+c+'</span>').join('');
 $('barv').style.width=Math.round((s.bar||0)*100)+'%';$('step').textContent=s.step||'Бэлэн';$('step').style.color=s.step_color||'';$('pct').textContent=s.pct||'';
 $('stopb').style.display=s.running?'block':'none';$('dubb').disabled=!!s.running;
 const lg=$('log');const atEnd=lg.scrollTop+lg.clientHeight>=lg.scrollHeight-20;lg.textContent=(s.log||[]).join('\n');if(atEnd)lg.scrollTop=lg.scrollHeight;
 const fk=JSON.stringify(s.files);if(fk!=lastFiles){lastFiles=fk;$('files').innerHTML=(s.files||[]).length?s.files.map(f=>'<button onclick="view('+f.id+',\''+f.kind+'\')">'+(f.kind=='.png'?'🖼 ':'▶ ')+esc(f.label)+'</button>').join(''):'Одоогоор алга'}
}catch(e){$('conn').textContent='○ холбоо тасарсан';$('conn').style.color='var(--bad)'}}
function esc(s){return String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
function furl(id){return '/f/'+id+'?t='+encodeURIComponent(T)+'&v='+Date.now()}
function view(id,k){$('viewer').innerHTML=k=='.png'?'<img class="res" src="'+furl(id)+'">':'<video controls playsinline autoplay src="'+furl(id)+'"></video><div class="dim" style="margin-top:6px">MKV тоглохгүй бол компьютер дээр MP4 болгоно уу.</div>'}
function dub(){post('dub',{full:segv('s-len').startsWith('Бүтэн'),lang:segv('s-lang')})}
async function pasteUrl(){try{$('url').value=await navigator.clipboard.readText()}catch(e){toast('Холбоосыг гараар буулгана уу')}}
function download(){const u=$('url').value.trim();if(!/^https?:\/\//.test(u))return toast('Холбоос буруу байна');post('download',{url:u,quality:segv('s-q')}).then(j=>j&&j.ok&&go('home'))}
function trailer(){post('trailer',{length:segv('s-tl'),aspect:segv('s-ta')}).then(j=>j&&j.ok&&go('home'))}
function poster(){const t=$('ptitle').value.trim();if(!t)return toast('Киноны нэрийг бичнэ үү');post('poster',{title:t}).then(j=>j&&j.ok&&go('home'))}
async function movies(){const m=await api('/api/movies');if(!m.ok){$('mlist').textContent=m.error;return}
 $('mlist').innerHTML=m.items.length?m.items.map((x,i)=>'<div class="movie'+(x.sel?' sel':'')+'" onclick="pick('+i+')"><div class="ic">'+(x.dub?'🎙':'🎬')+'</div><div><div class="nm">'+esc(x.name)+'</div><div class="dim">'+x.info+'</div></div></div>').join(''):'<div class="dim">Татсан кино алга</div>';window._m=m.items}
function pick(i){post('select',{path:window._m[i].path}).then(j=>j&&j.ok&&go('home'))}
let LN=[];
async function lines(){const d=await api('/api/lines');if(!d.ok){$('lines').innerHTML='<div class="card dim">'+esc(d.error)+'</div>';$('ev').removeAttribute('src');return}
 LN=d.lines;if(d.video!=null&&$('ev').dataset.v!=d.video_key){$('ev').src=furl(d.video);$('ev').dataset.v=d.video_key}
 $('lines').innerHTML=LN.map((l,k)=>'<div class="line" id="ln'+k+'"><div class="t" onclick="seek('+k+')">▶ '+l.ts+' · '+esc(l.speaker||'')+'</div><div class="o">'+esc(l.orig)+'</div><textarea data-k="'+k+'" onchange="saveLine(this)">'+esc(l.mn)+'</textarea></div>').join('')}
function seek(k){const v=$('ev');if(!v.src)return;v.currentTime=LN[k].start;v.play()}
async function saveLine(el){const k=+el.dataset.k;const j=await post('line',{i:LN[k].i,mn:el.value});if(j&&j.ok){LN[k].mn=el.value;$('ln'+k).classList.add('saved')}}
$('ev').ontimeupdate=()=>{const t=$('ev').currentTime;LN.forEach((l,k)=>{const e=$('ln'+k);if(e)e.classList.toggle('now',t>=l.start&&t<l.end)})};
refresh();setInterval(refresh,1500);
</script></body></html>"""
