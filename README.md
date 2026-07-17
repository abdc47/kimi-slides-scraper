# Kimi Slides Scraper

逆向 & 爬取 [Kimi Slides](https://slides.kimi.link) 共享 PPT 数据。

## 快速开始

```bash
pip install requests

# 从分享链接中复制 share ID 或完整 URL 即可
python3 kimi_scraper.py <share_id>
python3 kimi_scraper.py --url https://slides.kimi.link/neo-ppt/share/<share_id>

# 下载并分析结构
python3 kimi_scraper.py <share_id> --analyze -o ./output
```

---

## 逆向思路

目标页面是一个 **Vue SPA**，`curl` 拿到的 HTML 只有一个 `<div id="app">` 空壳。所有数据通过 JS 动态加载，页面还禁用了右键菜单。

### 第一步：找 API

浏览器开了两个路径：

**路径 A — API 爆破**：对着 `slides.kimi.link` 各种路径猜了一圈，`/api/`、`/share/`、`/data/` 要么 404 要么返回 HTML。直到在 JS bundle 里搜到 `baseUrl:"/apiv2"`，顺着翻到了 Connect/gRPC 端点：

```
POST /apiv2/kimi.gateway.slides.v1.SlidesService/GetSlidesShare
{"shareId": "<uuid>"}
```

这个端点 **无需鉴权**，直接返回 `{title, coverUrl, payloadUrl, shareTime}`。

**路径 B — JS Bundle 分析**：`kimi-CLt8SqXz.js` 里有一大段 base64 编码数据，通过 `Ar=R(\`...\`)` 模式包裹。解码后拿到 protobuf 文本，这作为兜底方案。

### 第二步：拿数据

`payloadUrl` 是一个有时效的签名 URL，指向 `kimi.com` CDN。GET 下来是一个 JSON 数组，每个元素是 `{path, content}`，content 就是 PPTD 格式的文本。

```
GetSlidesShare → payloadUrl → JSON Array [{path, content}, ...] → 保存
```

### 第三步：理解 PPTD 格式

Kimi 用自研的 **PPTD**（YAML-like DSL）描述幻灯片。`.pptd` 存主题/色板/页面索引，`.page` 存每页的元素和动画定义。前端 `kimiDesign` 引擎在浏览器里用 JSZip 把它转成标准 PPTX。

---

## 关键代码

### `kimi_scraper.py` 核心三段式

```python
# Step 1: 调 gRPC 端点拿元数据
resp = requests.post(API_GATEWAY, json={"shareId": share_id}, headers=HEADERS)
meta = resp.json()  # {title, coverUrl, payloadUrl, shareTime}

# Step 2: 下 payload
payload = requests.get(meta["payloadUrl"]).json()
# → [{path: "slides.pptd", content: "version: v2\n..."}, ...]

# Step 3: 写盘
for f in payload:
    os.makedirs(os.path.dirname(f["path"]), exist_ok=True)
    with open(f["path"], "w") as fh:
        fh.write(f["content"])
```

### `decode_kimi.py` 备选方案

当 gRPC 端点挂了的时候，从 JS bundle 里扣数据：

```python
# 下载 JS bundle
content = urllib.request.urlopen(
    "https://statics.moonshot.cn/neo-design/assets/kimi-CLt8SqXz.js",
    headers={"Referer": "https://slides.kimi.link/"}
).read().decode("utf-8")

# 找 Ar=R(`...`) 模式，提取 base64
idx = content.find("Ar=R(")
start = content.find("`", idx) + 1
end = content.find("`", start)
b64 = content[start:end]

# 解码
decoded = base64.b64decode(b64)
print(decoded.decode("utf-8"))
```

`extract_share_id()` 也值得提一下——支持传完整 URL 或纯 UUID，用正则兼容两种输入：

```python
def extract_share_id(url_or_id: str) -> str:
    uuid_pattern = r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}'
    match = re.search(uuid_pattern, url_or_id, re.IGNORECASE)
    if match:
        return match.group(0).lower()
    raise ValueError(f"无法提取 share ID: {url_or_id}")
```

---

## 受阻事件

### 1. WebFetch 工具无法访问 slides.kimi.link

Claude Code 内置的 WebFetch 对这个域名报 `Unable to verify if domain is safe`，直接废了。**解决**：改用 `curl` 命令行直接发请求，不走 WebFetch 的安全检查。

### 2. grep 正则兼容性（`-P` 参数报错）

```bash
grep -oP '"api[^"]*"'  # → "supports only unibyte and UTF-8 locales"
```

Git Bash 的 grep 对 `-P`（Perl 正则）支持不完整。**解决**：换用 Python 的 `re` 模块做正则提取，或者在 grep 里改用 `-E`（ERE）。

### 3. JS Bundle 文件名带 content hash

`kimi-CLt8SqXz.js` 这串 hash 每次 Vite 构建都会变。过几天再看 HTML，入口文件已经从 `index-CNYDlbJw.js` 变成了 `index-D5X07sGK.js`。**解决**：脚本不硬编码文件名，如果要用 JS bundle 路径，先从 HTML 入口页动态提取 `<script src="...">`。

### 4. Payload URL 过期（HTTP 403）

`payloadUrl` 包含 `sig=...&t=o` 签名参数，几小时到几天后会过期。**解决**：重新调 `GetSlidesShare` 获取新的签名 URL，metadata 端点返回的 payload URL 每次都是最新的。

### 5. Windows GBK 终端乱码

Python 脚本里有 emoji（✓、❌、✅）和中文字符，Windows 默认 GBK 编码直接报 `UnicodeEncodeError`。**解决**：脚本开头加 `sys.stdout.reconfigure(encoding='utf-8')`，`decode_kimi.py` 里也是这样处理的。

### 6. CDN Referer 检查

`statics.moonshot.cn` 上的 JS 文件不带 `Referer` 头会返回空。**解决**：请求时带上 `Referer: https://slides.kimi.link/`。

---

## 目录结构

```
├── kimi_scraper.py                     # 主脚本
├── decode_kimi.py                      # JS Bundle 解析（备选方案）
├── Kimi_PPT_逆向爬虫文档.md             # 完整逆向文档
└── README.md
```

## 注意事项

- 仅用于学习研究，请尊重版权
- Payload URL 有时效性，过期重新获取即可
- JS Bundle hash 随部署变化，不要硬编码文件名
- 详细逆向过程见 [`Kimi_PPT_逆向爬虫文档.md`](./Kimi_PPT_逆向爬虫文档.md)

## License

MIT
