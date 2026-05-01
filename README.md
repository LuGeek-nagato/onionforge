# 🧅 OnionForge

> Host your personal website over Tor — private, self-owned, zero cloud dependency.

```
 ██████╗ ███╗   ██╗██╗ ██████╗ ███╗   ██╗
██╔═══██╗████╗  ██║██║██╔═══██╗████╗  ██║
██║   ██║██╔██╗ ██║██║██║   ██║██╔██╗ ██║
╚██████╔╝██║ ╚████║██║╚██████╔╝██║ ╚████║
 ╚═════╝ ╚═╝  ╚═══╝╚═╝ ╚═════╝ ╚═╝  ╚═══╝
    F O R G E  ·  Personal Tor Hosting
```

## What is this?

OnionForge lets you serve a personal website over the Tor network from your own machine.  
No servers to rent. No domain to buy. No cloud account needed.  
Your `.onion` address is mathematically tied to a key that only you hold.

**Key features:**

| Feature | Detail |
|---|---|
| 🔒 Safe file server | Directory traversal attack prevention built-in |
| 🖼️ EXIF auto-strip | GPS & device metadata removed from images in memory before serving |
| 🔄 Hot reload | Edit files locally → live on Tor immediately, no restart |
| 🌐 SOCKS5 bridge | Route Tor through an existing proxy (Clash / V2Ray) if direct connection is blocked |
| 🎨 Rich CLI | Cyberpunk terminal UI with live status panel |
| 🌏 Auto i18n | Detects system language, switches between English and 中文 automatically |

---

## Requirements

- Python 3.9+
- Tor installed on your system (`brew install tor` / `apt install tor`)

## Install

```bash
git clone https://github.com/LuGeek-nagato/onionforge
cd onionforge
pip install -r requirements.txt
```

## Usage

```bash
# Serve the ./site directory
python onionforge.py ./site

# With a SOCKS5 upstream proxy (e.g. Clash on port 7890)
python onionforge.py ./site --proxy 127.0.0.1:7890

# Custom local port
python onionforge.py ./site --port 8888
```

OnionForge will print your `.onion` address once Tor bootstraps (~30 seconds).  
Put that address in Tor Browser and you'll see your site.

## Project structure

```
onionforge/
├── onionforge.py      # Main tool
├── requirements.txt   # Dependencies
├── site/              # Put your website files here
│   └── index.html
└── .onionforge_data/  # Auto-created: Tor keys & config (keep private!)
```

> ⚠️ **Back up `.onionforge_data/hidden_service/`** — it contains your private key.  
> Lose it and your `.onion` address is gone forever.

## Security notes

- Images served through OnionForge have EXIF/GPS data stripped automatically
- The local web server blocks all `../` path traversal attempts
- Tor keys are stored with strict `700` permissions

## Disclaimer

For personal, educational, and research use only.  
You are responsible for the content you host. Respect local laws.

---

---

# 🧅 OnionForge（中文说明）

> 用 Tor 网络托管你的个人网站 — 完全私有，自己掌控，不依赖任何云服务。

## 这是什么？

OnionForge 让你从自己的电脑上，通过 Tor 网络对外提供个人网站服务。  
不需要租服务器，不需要买域名，不需要注册云账号。  
你的 `.onion` 地址由数学密钥唯一绑定，只有你持有。

**核心功能：**

| 功能 | 说明 |
|---|---|
| 🔒 安全文件服务器 | 内置目录穿越攻击防护 |
| 🖼️ EXIF 自动清洗 | 图片的 GPS 和设备信息在内存中剥离后再响应，不修改原文件 |
| 🔄 热更新 | 本地修改文件 → Tor 端立即生效，无需重启 |
| 🌐 SOCKS5 桥接 | 可通过已有代理（Clash/V2Ray）引导 Tor 流量，解决直连被阻断的问题 |
| 🎨 Rich CLI | 赛博朋克风终端界面，实时状态面板 |
| 🌏 自动语言检测 | 识别系统语言，自动切换中英文界面 |

---

## 环境要求

- Python 3.9+
- 系统已安装 Tor（`brew install tor` 或 `apt install tor`）

## 安装

```bash
git clone https://github.com/LuGeek-nagato/onionforge
cd onionforge
pip install -r requirements.txt
```

## 使用方法

```bash
# 托管 ./site 目录
python onionforge.py ./site

# 通过 SOCKS5 代理（如 Clash 7890 端口）
python onionforge.py ./site --proxy 127.0.0.1:7890

# 指定本地端口
python onionforge.py ./site --port 8888
```

Tor 启动约需 30 秒，完成后终端会显示你的 `.onion` 地址。  
用 Tor 浏览器打开这个地址，就能看到你的网站。

## 目录结构

```
onionforge/
├── onionforge.py      # 主程序
├── requirements.txt   # 依赖列表
├── site/              # 把你的网站文件放这里
│   └── index.html
└── .onionforge_data/  # 自动创建：Tor 密钥和配置（请妥善保管！）
```

> ⚠️ **请备份 `.onionforge_data/hidden_service/` 目录** — 里面是你的私钥。  
> 一旦丢失，你的 `.onion` 地址将永久无法找回。

## 安全说明

- 所有经 OnionForge 响应的图片，EXIF/GPS 元数据已自动清除
- 本地服务器拦截所有 `../` 目录穿越请求
- Tor 密钥目录权限严格设置为 `700`

## 免责声明

本工具仅供个人学习和研究使用。  
你对自己托管的内容负责，请遵守所在地区的法律法规。
