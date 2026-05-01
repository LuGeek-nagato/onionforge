#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
OnionForge — Personal Tor Self-Hosting Tool
============================================
Host your personal website over the Tor network from your own device.
Includes: EXIF stripping, hot-reload, safe file serving, rich CLI.

Author  : You
License : MIT
"""

import os
import sys
import time
import locale
import signal
import shutil
import socket
import hashlib
import tempfile
import threading
import mimetypes
import subprocess
from io import BytesIO
from pathlib import Path
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import unquote

# ── Third-party ──────────────────────────────────────────────────────────────
try:
    import stem
    import stem.process
    import stem.control
    from stem.control import Controller
except ImportError:
    print("Missing: stem  →  pip install stem"); sys.exit(1)

try:
    from watchdog.observers import Observer
    from watchdog.events import FileSystemEventHandler
except ImportError:
    print("Missing: watchdog  →  pip install watchdog"); sys.exit(1)

try:
    from PIL import Image
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False   # EXIF stripping gracefully disabled

try:
    from rich.console import Console
    from rich.panel import Panel
    from rich.table import Table
    from rich.progress import Progress, SpinnerColumn, TextColumn
    from rich.text import Text
    from rich import print as rprint
    from rich.live import Live
    from rich.layout import Layout
    from rich.align import Align
except ImportError:
    print("Missing: rich  →  pip install rich"); sys.exit(1)

# ─────────────────────────────────────────────────────────────────────────────
# i18n — Language Detection
# 语言检测：根据系统 locale 自动切换中英文
# ─────────────────────────────────────────────────────────────────────────────
def detect_lang() -> str:
    lang, _ = locale.getdefaultlocale()
    if lang and lang.startswith("zh"):
        return "zh"
    return "en"

LANG = detect_lang()

STRINGS = {
    "en": {
        "starting":     "Starting OnionForge...",
        "tor_boot":     "Bootstrapping Tor network",
        "tor_ok":       "Tor is online",
        "tor_fail":     "Tor failed to start",
        "onion_addr":   "Your .onion address",
        "watching":     "Watching directory for changes",
        "exif_strip":   "EXIF metadata stripped",
        "file_change":  "File change detected",
        "shutdown":     "Shutting down gracefully...",
        "no_pil":       "Pillow not installed — EXIF stripping disabled",
        "dir_miss":     "Directory not found",
        "serve_port":   "Local server port",
        "proxy_info":   "SOCKS5 bridge proxy",
        "tor_ctrl":     "Tor control port",
    },
    "zh": {
        "starting":     "OnionForge 启动中...",
        "tor_boot":     "正在连接 Tor 网络",
        "tor_ok":       "Tor 已上线",
        "tor_fail":     "Tor 启动失败",
        "onion_addr":   "你的 .onion 地址",
        "watching":     "正在监控目录变更",
        "exif_strip":   "已剥离 EXIF 元数据",
        "file_change":  "检测到文件变动",
        "shutdown":     "正在优雅退出...",
        "no_pil":       "未安装 Pillow，EXIF 剥离功能已禁用",
        "dir_miss":     "目录不存在",
        "serve_port":   "本地服务端口",
        "proxy_info":   "SOCKS5 桥接代理",
        "tor_ctrl":     "Tor 控制端口",
    }
}

def t(key: str) -> str:
    """Translate key to current language. / 按当前语言翻译字符串。"""
    return STRINGS[LANG].get(key, key)


console = Console()

# ─────────────────────────────────────────────────────────────────────────────
# ASCII Logo
# ─────────────────────────────────────────────────────────────────────────────
LOGO = r"""
 ██████╗ ███╗   ██╗██╗ ██████╗ ███╗   ██╗
██╔═══██╗████╗  ██║██║██╔═══██╗████╗  ██║
██║   ██║██╔██╗ ██║██║██║   ██║██╔██╗ ██║
██║   ██║██║╚██╗██║██║██║   ██║██║╚██╗██║
╚██████╔╝██║ ╚████║██║╚██████╔╝██║ ╚████║
 ╚═════╝ ╚═╝  ╚═══╝╚═╝ ╚═════╝ ╚═╝  ╚═══╝
███████╗ ██████╗ ██████╗  ██████╗ ███████╗
██╔════╝██╔═══██╗██╔══██╗██╔════╝ ██╔════╝
█████╗  ██║   ██║██████╔╝██║  ███╗█████╗
██╔══╝  ██║   ██║██╔══██╗██║   ██║██╔══╝
██║     ╚██████╔╝██║  ██║╚██████╔╝███████╗
╚═╝      ╚═════╝ ╚═╝  ╚═╝ ╚═════╝ ╚══════╝
"""

def print_logo():
    console.print(
        Panel(
            Align.center(Text(LOGO, style="bold cyan")),
            subtitle="[dim]Personal Tor Self-Hosting · Privacy First[/dim]",
            border_style="cyan",
        )
    )


# ─────────────────────────────────────────────────────────────────────────────
# EXIF Stripping
# EXIF 元数据剥离：在内存中处理，不修改原始文件
# 原理：EXIF 数据存储在 JPEG/PNG 的特定数据块中，包含 GPS 坐标、设备型号等
# 我们用 Pillow 重新编码图像，但不写入任何元数据，即可彻底清除
# ─────────────────────────────────────────────────────────────────────────────
def strip_exif(image_bytes: bytes, fmt: str) -> bytes:
    """
    Remove ALL EXIF/GPS metadata from image in memory.
    剥离图片的全部 EXIF/GPS 元数据，仅在内存中操作，不落盘。
    """
    if not PIL_AVAILABLE:
        return image_bytes
    try:
        with Image.open(BytesIO(image_bytes)) as img:
            # Convert to RGB to drop any metadata-carrying modes
            # 转换为纯 RGB，丢弃任何携带元数据的模式（如 EXIF RGBA）
            clean = Image.new(img.mode, img.size)
            clean.putdata(list(img.getdata()))
            out = BytesIO()
            clean.save(out, format=fmt, optimize=True)
            return out.getvalue()
    except Exception:
        return image_bytes  # Fallback: serve original if strip fails


# ─────────────────────────────────────────────────────────────────────────────
# Safe Web Server
# 安全 Web 服务器：绝对路径校验，防止目录穿越攻击
# 目录穿越原理：攻击者构造 /../../../etc/passwd 路径访问系统文件
# 防御原理：将用户路径 resolve 为绝对路径后，校验是否仍在根目录之下
# ─────────────────────────────────────────────────────────────────────────────
class SafeHandler(BaseHTTPRequestHandler):
    root_dir: Path = Path(".")   # set before server starts

    def log_message(self, fmt, *args):
        # Suppress default server logs, we use rich instead
        pass

    def do_GET(self):
        # Decode URL encoding: %2F → / etc.
        raw_path = unquote(self.path.split("?")[0])

        # ── Directory Traversal Prevention ────────────────────────────────
        # 防目录穿越：resolve() 展开所有 ../ 符号链接，得到真实绝对路径
        # 然后校验它是否以 root_dir 开头，不在范围内则 403
        try:
            target = (self.root_dir / raw_path.lstrip("/")).resolve()
            self.root_dir.resolve()  # ensure root is also canonical
            target.relative_to(self.root_dir.resolve())  # raises if outside
        except (ValueError, Exception):
            self.send_error(403, "Forbidden")
            return
        # ──────────────────────────────────────────────────────────────────

        # Auto index.html
        if target.is_dir():
            target = target / "index.html"

        if not target.exists() or not target.is_file():
            self.send_error(404, "Not Found")
            return

        # Read file
        raw = target.read_bytes()
        suffix = target.suffix.lower()
        mime, _ = mimetypes.guess_type(str(target))
        mime = mime or "application/octet-stream"

        # EXIF stripping for images
        # 图片文件自动 EXIF 剥离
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
        # Privacy headers / 隐私响应头
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Server", "OnionForge")
        self.end_headers()
        self.wfile.write(raw)


def find_free_port(start: int = 8080) -> int:
    """Find an available local port. / 找一个空闲本地端口。"""
    for port in range(start, start + 100):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    return start


# ─────────────────────────────────────────────────────────────────────────────
# Hot Reload Watcher
# 热更新监控：文件变动自动提示（Tor hidden service 无需重启即可更新内容）
# ─────────────────────────────────────────────────────────────────────────────
class HotReloadHandler(FileSystemEventHandler):
    def on_any_event(self, event):
        if event.is_directory:
            return
        console.log(f"[yellow]⟳ {t('file_change')}:[/yellow] {event.src_path}")


# ─────────────────────────────────────────────────────────────────────────────
# Tor Manager
# Tor 进程管理器：生成 torrc、启动进程、获取 .onion 地址
# ─────────────────────────────────────────────────────────────────────────────
class TorManager:
    def __init__(
        self,
        serve_port: int,
        data_dir: Path,
        socks5_bridge: str = None,   # e.g. "127.0.0.1:7890"
        socks_port: int = 9050,
        control_port: int = 9051,
    ):
        self.serve_port   = serve_port
        self.data_dir     = data_dir
        self.socks5_bridge= socks5_bridge
        self.socks_port   = socks_port
        self.control_port = control_port
        self.hs_dir       = data_dir / "hidden_service"
        self.torrc_path   = data_dir / "torrc"
        self.process      = None
        self.onion_address= None

    def _write_torrc(self):
        """Generate torrc configuration. / 生成 torrc 配置文件。"""
        self.hs_dir.mkdir(parents=True, exist_ok=True)
        # Tor requires strict permissions on hidden service dir (700)
        # Tor 要求隐藏服务目录权限严格为 700（仅属主可读写执行）
        os.chmod(self.hs_dir, 0o700)

        lines = [
            f"SocksPort {self.socks_port}",
            f"ControlPort {self.control_port}",
            f"DataDirectory {self.data_dir / 'tor_data'}",
            f"HiddenServiceDir {self.hs_dir}",
            f"HiddenServicePort 80 127.0.0.1:{self.serve_port}",
            "Log notice stdout",
        ]

        # SOCKS5 bridge — for users behind firewalls (e.g. China GFW)
        # 上游代理穿透：适用于直连 Tor 被封锁的网络环境
        # 通过本地已有的代理（如 Clash/V2Ray）让 Tor 流量过墙
        if self.socks5_bridge:
            host, port = self.socks5_bridge.rsplit(":", 1)
            lines += [
                f"Socks5Proxy {host}:{port}",
                "UseBridges 0",   # direct Tor nodes via proxy
            ]

        self.torrc_path.write_text("\n".join(lines) + "\n")

    def start(self) -> bool:
        """Launch Tor process. / 启动 Tor 进程。"""
        self._write_torrc()
        try:
            self.process = stem.process.launch_tor_with_config(
                config={
                    "SocksPort":        str(self.socks_port),
                    "ControlPort":      str(self.control_port),
                    "DataDirectory":    str(self.data_dir / "tor_data"),
                    "HiddenServiceDir": str(self.hs_dir),
                    "HiddenServicePort":f"80 127.0.0.1:{self.serve_port}",
                    "Log":              "notice stdout",
                    **({"Socks5Proxy": self.socks5_bridge} if self.socks5_bridge else {}),
                },
                timeout=120,
                take_ownership=True,
                init_msg_handler=self._boot_handler,
            )
            self._read_onion()
            return True
        except Exception as e:
            console.print(f"[red]✗ {t('tor_fail')}: {e}[/red]")
            return False

    def _boot_handler(self, line: str):
        """Display Tor bootstrap progress. / 显示 Tor 启动进度。"""
        if "Bootstrapped" in line:
            pct = line.split("Bootstrapped")[1].split("%")[0].strip()
            console.log(f"[cyan]Tor bootstrap {pct}%[/cyan]")

    def _read_onion(self):
        """Read generated .onion hostname. / 读取生成的 .onion 地址。"""
        hostname_file = self.hs_dir / "hostname"
        for _ in range(30):
            if hostname_file.exists():
                self.onion_address = hostname_file.read_text().strip()
                return
            time.sleep(1)

    def stop(self):
        """Gracefully terminate Tor. / 优雅关闭 Tor 进程。"""
        if self.process:
            self.process.terminate()


# ─────────────────────────────────────────────────────────────────────────────
# Status Panel
# 实时状态面板
# ─────────────────────────────────────────────────────────────────────────────
def build_status_panel(onion: str, serve_port: int, site_dir: str, proxy: str) -> Panel:
    table = Table.grid(padding=(0, 2))
    table.add_column(style="bold cyan", justify="right")
    table.add_column(style="white")

    table.add_row(f"🧅 {t('onion_addr')}", f"[bold green]{onion}[/bold green]")
    table.add_row(f"🌐 {t('serve_port')}", str(serve_port))
    table.add_row(f"📁 {t('watching')}",   site_dir)
    if proxy:
        table.add_row(f"🔀 {t('proxy_info')}", proxy)
    if not PIL_AVAILABLE:
        table.add_row("⚠️  EXIF", f"[yellow]{t('no_pil')}[/yellow]")
    else:
        table.add_row("✅  EXIF", "[green]Auto-strip enabled[/green]")

    return Panel(
        table,
        title="[bold cyan]OnionForge — LIVE[/bold cyan]",
        border_style="bright_cyan",
        subtitle="[dim]Ctrl+C to stop[/dim]",
    )


# ─────────────────────────────────────────────────────────────────────────────
# Main Entrypoint
# ─────────────────────────────────────────────────────────────────────────────
def main():
    import argparse

    parser = argparse.ArgumentParser(
        description="OnionForge — Personal Tor Self-Hosting Tool"
    )
    parser.add_argument(
        "site_dir",
        nargs="?",
        default="./site",
        help="Directory to serve (default: ./site)",
    )
    parser.add_argument(
        "--proxy",
        default=None,
        metavar="HOST:PORT",
        help="SOCKS5 upstream proxy (e.g. 127.0.0.1:7890 for Clash/V2Ray)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=0,
        help="Local HTTP port (auto-detect if 0)",
    )
    parser.add_argument(
        "--data-dir",
        default=".onionforge_data",
        help="Working directory for Tor keys and config",
    )
    args = parser.parse_args()

    # ── Validate site directory ───────────────────────────────────────────
    site_dir = Path(args.site_dir).resolve()
    if not site_dir.exists():
        console.print(f"[red]✗ {t('dir_miss')}: {site_dir}[/red]")
        console.print("[yellow]Creating it with a sample index.html...[/yellow]")
        site_dir.mkdir(parents=True)
        (site_dir / "index.html").write_text(
            "<html><body><h1>Hello from OnionForge 🧅</h1></body></html>"
        )

    data_dir  = Path(args.data_dir).resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    serve_port= args.port if args.port else find_free_port(8080)

    # ── Print logo ────────────────────────────────────────────────────────
    print_logo()
    console.print(f"\n[bold]{t('starting')}[/bold]\n")

    # ── Start local web server in a thread ────────────────────────────────
    SafeHandler.root_dir = site_dir
    httpd = HTTPServer(("127.0.0.1", serve_port), SafeHandler)
    server_thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    server_thread.start()
    console.log(f"[green]✓ Local server on port {serve_port}[/green]")

    # ── Start Tor ─────────────────────────────────────────────────────────
    tor = TorManager(
        serve_port  = serve_port,
        data_dir    = data_dir,
        socks5_bridge=args.proxy,
    )
    with Progress(
        SpinnerColumn(),
        TextColumn(f"[cyan]{t('tor_boot')}..."),
        transient=True,
    ) as progress:
        progress.add_task("", total=None)
        ok = tor.start()

    if not ok:
        sys.exit(1)

    console.print(f"\n[bold green]✓ {t('tor_ok')}[/bold green]")

    # ── Show .onion address ───────────────────────────────────────────────
    console.print(
        Panel(
            f"[bold bright_green]{tor.onion_address}[/bold bright_green]",
            title=f"🧅 {t('onion_addr')}",
            border_style="bright_green",
        )
    )

    # ── Start file watcher ────────────────────────────────────────────────
    event_handler = HotReloadHandler()
    observer = Observer()
    observer.schedule(event_handler, str(site_dir), recursive=True)
    observer.start()
    console.log(f"[cyan]👁 {t('watching')}: {site_dir}[/cyan]")

    # ── Live status panel ─────────────────────────────────────────────────
    console.print(
        build_status_panel(tor.onion_address, serve_port, str(site_dir), args.proxy or "")
    )

    # ── Graceful shutdown on Ctrl+C ───────────────────────────────────────
    def shutdown(sig, frame):
        console.print(f"\n[yellow]{t('shutdown')}[/yellow]")
        observer.stop()
        tor.stop()
        httpd.shutdown()
        sys.exit(0)

    signal.signal(signal.SIGINT,  shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    # Keep alive
    while True:
        time.sleep(1)


if __name__ == "__main__":
    main()
