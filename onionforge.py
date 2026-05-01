#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
OnionForge - Personal Tor Self-Hosting Tool
============================================
Host your personal website over the Tor network from your own device.
Windows / macOS / Linux compatible.
Features: EXIF stripping, hot-reload, safe file serving, rich CLI, i18n.
"""

import os
import sys
import time
import locale
import signal
import shutil
import socket
import threading
import mimetypes
import subprocess
from io import BytesIO
from pathlib import Path
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import unquote

# ── Third-party ──────────────────────────────────────────────────────────────
try:
    from watchdog.observers import Observer
    from watchdog.events import FileSystemEventHandler
except ImportError:
    print("Missing: watchdog  ->  pip install watchdog"); sys.exit(1)

try:
    from PIL import Image
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False

try:
    from rich.console import Console
    from rich.panel import Panel
    from rich.table import Table
    from rich.progress import Progress, SpinnerColumn, TextColumn
    from rich.text import Text
    from rich.align import Align
except ImportError:
    print("Missing: rich  ->  pip install rich"); sys.exit(1)


# ─────────────────────────────────────────────────────────────────────────────
# i18n
# ─────────────────────────────────────────────────────────────────────────────
def detect_lang() -> str:
    try:
        lang = locale.getlocale()[0] or ""
    except Exception:
        lang = ""
    return "zh" if lang.startswith("zh") else "en"

LANG = detect_lang()

STRINGS = {
    "en": {
        "starting":    "Starting OnionForge...",
        "tor_boot":    "Bootstrapping Tor",
        "tor_ok":      "Tor is online",
        "tor_fail":    "Tor failed to start",
        "tor_missing": "Tor binary not found. Download: https://www.torproject.org",
        "onion_addr":  "Your .onion address",
        "watching":    "Watching for changes",
        "exif_strip":  "EXIF stripped",
        "file_change": "File changed",
        "shutdown":    "Shutting down...",
        "no_pil":      "Pillow not installed - EXIF stripping disabled",
        "dir_miss":    "Directory not found, creating sample...",
        "serve_port":  "Local port",
        "proxy_info":  "SOCKS5 proxy",
        "keys_dir":    "Keys dir (BACK THIS UP)",
        "backup_warn": "Losing this directory = losing your .onion address forever",
    },
    "zh": {
        "starting":    "OnionForge 启动中...",
        "tor_boot":    "正在连接 Tor 网络",
        "tor_ok":      "Tor 已上线",
        "tor_fail":    "Tor 启动失败",
        "tor_missing": "未找到 Tor，请下载：https://www.torproject.org",
        "onion_addr":  "你的 .onion 地址",
        "watching":    "正在监控文件变更",
        "exif_strip":  "已清洗 EXIF",
        "file_change": "文件变更",
        "shutdown":    "正在退出...",
        "no_pil":      "未安装 Pillow，EXIF 清洗已禁用",
        "dir_miss":    "目录不存在，正在创建示例...",
        "serve_port":  "本地端口",
        "proxy_info":  "SOCKS5 代理",
        "keys_dir":    "密钥目录（请务必备份！）",
        "backup_warn": "丢失此目录 = 永久丢失你的 .onion 地址",
    }
}

def t(key: str) -> str:
    return STRINGS[LANG].get(key, key)


console = Console()

LOGO = r"""
  ___  _  _ ___ ___  _  _ ___ ___  ___ ___ ___
 / _ \| \| |_ _/ _ \| \| | __/ _ \| _ \ __/ __|
| (_) | .` || | (_) | .` | _| (_) |   / _|\__ \
 \___/|_|\_|___\___/|_|\_|_| \___/|_|_\___|___/
        F O R G E  -  Personal Tor Hosting
"""

def print_logo():
    console.print(Panel(
        Align.center(Text(LOGO, style="bold cyan")),
        subtitle="[dim]Personal Tor Self-Hosting  |  Privacy First[/dim]",
        border_style="cyan",
    ))


# ─────────────────────────────────────────────────────────────────────────────
# EXIF Stripping
# 图片 EXIF 清洗 - 在内存中处理，不修改原始文件
# 原理：Pillow 重新编码图像时不写入元数据，GPS/设备信息被彻底清除
# ─────────────────────────────────────────────────────────────────────────────
def strip_exif(image_bytes: bytes, fmt: str) -> bytes:
    if not PIL_AVAILABLE:
        return image_bytes
    try:
        with Image.open(BytesIO(image_bytes)) as img:
            clean = Image.new(img.mode, img.size)
            clean.putdata(list(img.getdata()))
            out = BytesIO()
            clean.save(out, format=fmt, optimize=True)
            return out.getvalue()
    except Exception:
        return image_bytes


# ─────────────────────────────────────────────────────────────────────────────
# Safe Web Server
# 安全文件服务器 - 防目录穿越攻击
#
# 攻击：GET /../../../etc/passwd  尝试读取系统文件
# 防御：Path.resolve() 展开所有 ../ 得到真实路径
#       relative_to() 验证路径仍在根目录内，否则返回 403
# ─────────────────────────────────────────────────────────────────────────────
class SafeHandler(BaseHTTPRequestHandler):
    root_dir: Path = Path(".")

    def log_message(self, fmt, *args):
        pass  # rich handles all output

    def do_GET(self):
        raw_path = unquote(self.path.split("?")[0])
        try:
            root   = self.root_dir.resolve()
            target = (root / raw_path.lstrip("/")).resolve()
            target.relative_to(root)  # ValueError if outside root
        except Exception:
            self.send_error(403, "Forbidden")
            return

        if target.is_dir():
            target = target / "index.html"

        if not target.exists() or not target.is_file():
            self.send_error(404, "Not Found")
            return

        raw    = target.read_bytes()
        suffix = target.suffix.lower()
        mime, _ = mimetypes.guess_type(str(target))
        mime   = mime or "application/octet-stream"

        if suffix in (".jpg", ".jpeg"):
            raw = strip_exif(raw, "JPEG")
            if PIL_AVAILABLE:
                console.log(f"[green]✓ {t('exif_strip')}:[/green] {target.name}")
        elif suffix == ".png":
            raw = strip_exif(raw, "PNG")
            if PIL_AVAILABLE:
                console.log(f"[green]✓ {t('exif_strip')}:[/green] {target.name}")

        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Server", "OnionForge/1.0")
        self.end_headers()
        self.wfile.write(raw)


def find_free_port(start: int = 8080) -> int:
    for port in range(start, start + 100):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    return start


# ─────────────────────────────────────────────────────────────────────────────
# Hot Reload Watcher
# ─────────────────────────────────────────────────────────────────────────────
class HotReloadHandler(FileSystemEventHandler):
    def on_any_event(self, event):
        if not event.is_directory:
            console.log(f"[yellow]>> {t('file_change')}:[/yellow] {Path(event.src_path).name}")


# ─────────────────────────────────────────────────────────────────────────────
# Tor Manager - Windows Compatible
# 直接用 subprocess 启动 Tor，Windows / macOS / Linux 全部兼容
# 不使用 stem 的 launch_tor_with_config（Windows 上 timeout 参数不支持）
# ─────────────────────────────────────────────────────────────────────────────
class TorManager:
    def __init__(self, serve_port: int, data_dir: Path,
                 socks5_bridge: str = None,
                 socks_port: int = 9050, control_port: int = 9051):
        self.serve_port    = serve_port
        self.data_dir      = data_dir
        self.socks5_bridge = socks5_bridge
        self.socks_port    = socks_port
        self.control_port  = control_port
        self.hs_dir        = data_dir / "hidden_service"
        self.torrc_path    = data_dir / "torrc"
        self.process       = None
        self.onion_address = None

    def _write_torrc(self):
        self.hs_dir.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(self.hs_dir, 0o700)
        except Exception:
            pass  # Windows: chmod has no effect, Tor will warn but still run

        # Tor on Windows prefers forward slashes in paths
        hs_str   = str(self.hs_dir).replace("\\", "/")
        data_str = str(self.data_dir / "tor_data").replace("\\", "/")

        lines = [
            f"SocksPort {self.socks_port}",
            f"ControlPort {self.control_port}",
            f"DataDirectory {data_str}",
            f"HiddenServiceDir {hs_str}",
            f"HiddenServicePort 80 127.0.0.1:{self.serve_port}",
            "Log notice stdout",
        ]

        # SOCKS5 upstream proxy
        # 上游 SOCKS5 代理：让 Tor 流量经过 Clash/V2Ray 出去
        # 适用于直连 Tor 节点被封锁的网络环境（如中国大陆）
        if self.socks5_bridge:
            lines.append(f"Socks5Proxy {self.socks5_bridge}")

        self.torrc_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def start(self) -> bool:
        self._write_torrc()

        tor_bin = shutil.which("tor")
        if not tor_bin:
            console.print(f"[red]✗ {t('tor_missing')}[/red]")
            return False

        try:
            self.process = subprocess.Popen(
                [tor_bin, "-f", str(self.torrc_path)],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
        except Exception as e:
            console.print(f"[red]✗ {t('tor_fail')}: {e}[/red]")
            return False

        # Wait for 100% bootstrap (max 120s)
        deadline = time.time() + 120
        for line in self.process.stdout:
            line = line.strip()
            if "Bootstrapped" in line:
                try:
                    pct = line.split("Bootstrapped")[1].split("%")[0].strip()
                    console.log(f"[cyan]Tor bootstrap {pct}%[/cyan]")
                    if pct == "100":
                        break
                except Exception:
                    pass
            if time.time() > deadline:
                console.print("[red]Tor bootstrap timed out (120s)[/red]")
                return False

        # Keep draining stdout so the pipe never blocks
        threading.Thread(target=self._drain, daemon=True).start()
        self._read_onion()
        return self.onion_address is not None

    def _drain(self):
        try:
            for _ in self.process.stdout:
                pass
        except Exception:
            pass

    def _read_onion(self):
        hostname_file = self.hs_dir / "hostname"
        for _ in range(30):
            if hostname_file.exists():
                self.onion_address = hostname_file.read_text(encoding="utf-8").strip()
                return
            time.sleep(1)

    def stop(self):
        if self.process:
            self.process.terminate()


# ─────────────────────────────────────────────────────────────────────────────
# Status Panel
# ─────────────────────────────────────────────────────────────────────────────
def status_panel(onion, serve_port, site_dir, proxy, keys_dir) -> Panel:
    g = Table.grid(padding=(0, 2))
    g.add_column(style="bold cyan", justify="right")
    g.add_column(style="white")
    g.add_row(t("onion_addr"),  f"[bold bright_green]{onion}[/bold bright_green]")
    g.add_row(t("serve_port"),  str(serve_port))
    g.add_row(t("watching"),    site_dir)
    g.add_row(t("keys_dir"),    f"[yellow]{keys_dir}[/yellow]")
    if proxy:
        g.add_row(t("proxy_info"), proxy)
    g.add_row("EXIF",
        f"[green]ON[/green]" if PIL_AVAILABLE else f"[yellow]{t('no_pil')}[/yellow]"
    )
    g.add_row("[yellow]![/yellow]", f"[dim]{t('backup_warn')}[/dim]")
    return Panel(g, title="[bold cyan]OnionForge  LIVE[/bold cyan]",
                 border_style="bright_cyan", subtitle="[dim]Ctrl+C to stop[/dim]")


# ─────────────────────────────────────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────────────────────────────────────
def main():
    import argparse
    p = argparse.ArgumentParser(description="OnionForge - Personal Tor Self-Hosting")
    p.add_argument("site_dir", nargs="?", default="./site",
                   help="Directory to serve (default: ./site)")
    p.add_argument("--proxy", default=None, metavar="HOST:PORT",
                   help="SOCKS5 upstream proxy e.g. 127.0.0.1:7890")
    p.add_argument("--port", type=int, default=0,
                   help="Local HTTP port (auto-detect if 0)")
    p.add_argument("--data-dir", default=".onionforge_data",
                   help="Working directory for Tor keys and torrc")
    args = p.parse_args()

    site_dir = Path(args.site_dir).resolve()
    if not site_dir.exists():
        console.print(f"[yellow]{t('dir_miss')}[/yellow]")
        site_dir.mkdir(parents=True)
        (site_dir / "index.html").write_text(
            "<!DOCTYPE html><html><head><meta charset='utf-8'></head>"
            "<body><h1>Hello from OnionForge</h1>"
            "<p>Edit files in your site/ folder and they update live.</p>"
            "</body></html>",
            encoding="utf-8"
        )

    data_dir   = Path(args.data_dir).resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    serve_port = args.port if args.port else find_free_port(8080)

    print_logo()
    console.print(f"\n[bold]{t('starting')}[/bold]\n")

    # Local HTTP server
    SafeHandler.root_dir = site_dir
    httpd = HTTPServer(("127.0.0.1", serve_port), SafeHandler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    console.log(f"[green]Local server: 127.0.0.1:{serve_port}[/green]")

    # Tor
    tor = TorManager(serve_port=serve_port, data_dir=data_dir,
                     socks5_bridge=args.proxy)
    with Progress(SpinnerColumn(), TextColumn(f"[cyan]{t('tor_boot')}..."),
                  transient=True) as prog:
        prog.add_task("", total=None)
        ok = tor.start()

    if not ok:
        sys.exit(1)

    console.print(f"\n[bold green]✓ {t('tor_ok')}[/bold green]")
    console.print(Panel(
        f"[bold bright_green]{tor.onion_address}[/bold bright_green]",
        title=t("onion_addr"), border_style="bright_green"
    ))

    # File watcher
    obs = Observer()
    obs.schedule(HotReloadHandler(), str(site_dir), recursive=True)
    obs.start()

    console.print(status_panel(
        tor.onion_address, serve_port, str(site_dir),
        args.proxy or "", str(data_dir / "hidden_service")
    ))

    def shutdown(sig=None, frame=None):
        console.print(f"\n[yellow]{t('shutdown')}[/yellow]")
        obs.stop(); tor.stop(); httpd.shutdown()
        sys.exit(0)

    signal.signal(signal.SIGINT,  shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    while True:
        time.sleep(1)


if __name__ == "__main__":
    main()
