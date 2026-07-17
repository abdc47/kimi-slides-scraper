# Kimi Slides PPT 逆向爬虫完整文档

> **目标**: 抓取 `https://slides.kimi.link/neo-ppt/share/<share_id>` 上的PPT数据
>
> **日期**: 2026-07-17（首次）/ 2026-07-18（复现 & 整理）
>
> **结果**: ✅ 成功获取全部10页幻灯片数据及元信息

---

## 1. 侦察阶段 — 页面结构分析

### 1.1 首次访问

```bash
curl -sL "https://slides.kimi.link/neo-ppt/share/<share_id>"
# HTTP 200
```

### 1.2 HTML 结构

页面是一个 **Vue.js SPA（单页应用）**，无内嵌数据。核心结构：

```html
<!doctype html>
<html lang="zh-CN">
<head>
  <script type="module" src="//statics.moonshot.cn/neo-design/assets/index-CNYDlbJw.js"></script>
  <link rel="modulepreload" href="//statics.moonshot.cn/neo-design/assets/kimi-CLt8SqXz.js">
  <link rel="modulepreload" href="//statics.moonshot.cn/neo-design/assets/kimiDesign-CycTVlK3.js">
  ...
</head>
<body>
  <div id="app"></div>  <!-- Vue 挂载点，空壳 -->
</body>
</html>
```

**关键信息**：
- 域名: `slides.kimi.link`（分享页），静态资源在 `statics.moonshot.cn`（月之暗面 CDN）
- 框架: Vue 3 + Vite/Rolldown 打包
- 所有幻灯片数据通过 JS 驱动的 API 调用动态加载，直接 curl HTML 拿不到任何有效数据
- 页面禁用了右键菜单: `document.oncontextmenu = (e) => e.preventDefault()`

---

## 2. API 端点探测

### 2.1 路径爆破（全部尝试）

| 端点 | 方法 | 状态码 | 结果 |
|------|------|--------|------|
| `/neo-ppt/share/<id>` | GET | 200 | 返回 HTML（SPA入口） |
| `/neo-ppt/share/<id>/data` | GET | 200 | 返回 HTML（非JSON） |
| `/neo-ppt/api/share/<id>` | GET | 200 | 返回 HTML |
| `/api/share/<id>` | GET | 404 | 不存在 |
| `/share/<id>` | GET | 404 | 不存在 |
| `/api/neo-ppt/share/<id>` | GET | 404 | 不存在 |
| `api.moonshot.cn/...` | GET | 404/401 | 需要认证 |
| `kimi.moonshot.cn/api/share/...` | GET | 404 | 路径不对 |

### 2.2 命中！gRPC/Connect 协议端点

```bash
curl -sL "https://slides.kimi.link/apiv2/kimi.gateway.slides.v1.SlidesService/GetSlidesShare" \
  -X POST \
  -H "Content-Type: application/json" \
  -d '{"shareId":"<share_id>"}'
```

**返回结果**:

```json
{
  "title": "示例PPT标题",
  "coverUrl": "https://kimi-img.moonshot.cn/pub/slides/...",
  "payloadUrl": "https://www.kimi.com/apiv2-files/sign-obj/...",
  "shareTime": "2026-07-17T08:25:33.140406Z"
}
```

> **这是整个逆向的核心发现！** Kimi Slides 使用 Connect 协议（gRPC 的 HTTP/JSON 变体），通过标准的 POST + JSON 即可调用。

### 2.3 其他发现的服务端点

| 端点 | 用途 |
|------|------|
| `https://api.kimi.link/gateway/` | API 网关（空返回，可能需要特定路由） |
| `https://gateway.kimi.link/kimi.gateway.slides.v1.SlidesService/GetSlidesShare` | 独立网关（未直接命中） |
| `https://kimi-design.msh.team/pptd/2026` | Kimi 设计系统 PPTD Schema 定义 |
| `https://kimi-img.moonshot.cn/pub/slides/...` | 封面图 CDN |

---

## 3. JS Bundle 分析（辅助路径）

### 3.1 关键 JS 文件

在 HTML 中引用了多个 JS bundle：
```
statics.moonshot.cn/neo-design/assets/
├── index-CNYDlbJw.js        # 主入口
├── kimi-CLt8SqXz.js         # Kimi 核心逻辑（含 base64 编码数据）
├── kimiDesign-CycTVlK3.js   # PPTD 格式渲染引擎
├── vue-NtCObZ5F.js          # Vue 运行时
├── echarts-aKVJ_mLg.js      # ECharts 图表
└── katex-D9bzHzQw.js        # 数学公式渲染
```

### 3.2 `kimi-CLt8SqXz.js` 分析

这个文件包含一个关键函数 `Ar=R(...)`，其中 `R()` 函数包裹了一段 base64 编码的字符串：

```javascript
// JS 中的模式
Ar=R(`<base64_encoded_data>`)
```

对应的 Python 提取代码（`decode_kimi.py`）：

```python
import urllib.request
import re
import base64

req = urllib.request.Request(
    'https://statics.moonshot.cn/neo-design/assets/kimi-CLt8SqXz.js',
    headers={'Referer': 'https://slides.kimi.link/'}
)
content = urllib.request.urlopen(req).read().decode('utf-8', errors='ignore')

# 找到 Ar=R( 后面的反引号字符串
idx = content.find('Ar=R(')
if idx >= 0:
    start = content.find('`', idx) + 1
    end = content.find('`', start)
    b64 = content[start:end]
    decoded = base64.b64decode(b64)
    proto_text = decoded.decode('utf-8', errors='replace')
    print(proto_text)
```

> **注意**: 这个 JS Bundle 路径中的 hash（如 `CLt8SqXz`）是 Vite 的 content hash，**每次部署可能变化**。当前（2026-07-18）的版本是 `index-D5X07sGK.js`（入口文件已更新），但 `kimi-CLt8SqXz.js` 可能仍被缓存。

### 3.3 `kimiDesign-CycTVlK3.js` 分析

包含 **PPTD 格式规范引用**：
- `https://kimi-design.msh.team/pptd/2026` — PPTD v2026 schema
- Office Open XML 命名空间（`.pptx` 底层格式）
- JSZip 引用: `https://stuk.github.io/jszip/documentation/howto/read_zip.html`

这说明 Kimi Slides 的渲染引擎内部将 PPTD 格式转换为 PPTX（Office Open XML），使用 JSZip 打包。

---

## 4. 数据格式解析

### 4.1 Payload 结构

从 `payloadUrl` 下载的是一个 **JSON 数组**，每个元素是一个文件：

```json
[
  {
    "path": "example_.pptd",
    "content": "version: v2\ntitle: 示例PPT标题\n..."
  },
  {
    "path": "pages/1_cover.page",
    "content": "pageType: cover\nbackground:\n..."
  },
  ...
]
```

### 4.2 PPTD 文件格式（`.pptd`）

这是一个类似 YAML 的自定义格式：

```yaml
version: v2
title: 示例PPT标题
size: [960, 540]           # 画布尺寸
theme:
  colors:                   # 主题色板
    bg0: "#0B1026"
    bg1: "#090D1F"
    pink: "#F6A8C9"
    cyan: "#8AD8F8"
    violet: "#B79CFF"
    text: "#EDF1FF"
    sub: "#A9B4D8"
    faint: "#5C678F"
    glass: "#FFFFFF0A"      # 毛玻璃效果背景
    glassBorder: "#FFFFFF1F"
  textStyles:               # 预设文本样式
    pageTitle: {fontSize: 27, color: "$text", bold: true}
    kicker: {fontSize: 10, color: "$cyan", letterSpacing: 3}
    item: {fontSize: 16, color: "$text"}
    subItem: {fontSize: 13, color: "$sub"}
    footer: {fontSize: 9, color: "$faint"}
pages:                       # 页面清单
  - pages/1_cover.page
  - pages/2_intro.page
  ...
```

### 4.3 页面文件格式（`.page`）

每个页面是一个 YAML-like 文档，包含：

```yaml
pageType: cover              # 页面类型: cover/content/thanks
background:                  # 背景定义
  type: gradient
  gradientType: linear
  angle: 135
  stops:
    - {position: 0, color: "#0B1026"}
    - {position: 1, color: "#090D1F"}
notes: 封面动画说明...         # 设计师备注（含动画描述）
elements:                    # 元素列表
  - elementId: glow-pink     # 元素ID
    elementType: shape       # 元素类型: shape/text/image
    bounds: [540, -200, 620, 460]  # [x, y, w, h]
    shapeName: ellipse
    fill: ...
  - elementId: title-main
    elementType: text
    bounds: [80, 160, 800, 72]
    text: "example_"
    textStyle: pageTitle
    animations:              # 动画定义
      - type: flyIn
        direction: right
        duration: 600
```

### 4.4 数据流向总结

```
slides.kimi.link (SPA)
     │
     ├─ HTML 入口 (Vue 挂载点)
     │
     ├─ JS Bundle 加载 (statics.moonshot.cn)
     │    ├─ Vue 运行时
     │    ├─ Kimi 核心 (含 base64 编码的 schema/配置)
     │    └─ PPTD 渲染引擎 (kimiDesign)
     │
     └─ API 调用 (Connect/gRPC)
          │
          POST /apiv2/kimi.gateway.slides.v1.SlidesService/GetSlidesShare
          {"shareId": "<uuid>"}
          │
          └─ 响应: {title, coverUrl, payloadUrl, shareTime}
               │
               └─ GET payloadUrl (签名URL, 来自 kimi.com CDN)
                    │
                    └─ JSON Array [{path, content}, ...]
                         ├─ *.pptd  (主题/布局/页面索引)
                         └─ *.page  (每页元素和动画定义)
```

---

## 5. 完整复现步骤

### 5.1 最小化脚本（推荐）

```python
#!/usr/bin/env python3
"""Kimi Slides PPT 爬虫 — 最小可用版本"""
import requests
import json
import os
import sys

SHARE_ID = "<share_id>"
OUTPUT_DIR = "kimi_slides_output"

# Step 1: 调用 Connect/gRPC 端点获取元数据
API_URL = "https://slides.kimi.link/apiv2/kimi.gateway.slides.v1.SlidesService/GetSlidesShare"
resp = requests.post(API_URL, json={"shareId": SHARE_ID})
resp.raise_for_status()
meta = resp.json()

print(f"标题: {meta['title']}")
print(f"分享时间: {meta['shareTime']}")
print(f"封面图: {meta['coverUrl']}")

# Step 2: 下载 payload
payload_url = meta["payloadUrl"]
print(f"Payload: {payload_url}")

payload = requests.get(payload_url)
payload.raise_for_status()
files = payload.json()

# Step 3: 保存所有文件
os.makedirs(OUTPUT_DIR, exist_ok=True)
for f in files:
    path = os.path.join(OUTPUT_DIR, f["path"])
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(f["content"])
    print(f"  ✓ {f['path']} ({len(f['content'])} bytes)")

print(f"\n完成! 共 {len(files)} 个文件保存到 {OUTPUT_DIR}/")
```

### 5.2 使用方式

```bash
pip install requests
python3 kimi_scraper.py
```

### 5.3 输出示例

```
标题: 示例PPT标题
分享时间: 2026-07-17T08:25:33.140406Z
封面图: https://kimi-img.moonshot.cn/pub/slides/...
Payload: https://www.kimi.com/apiv2-files/sign-obj/...
  ✓ example_.pptd (1094 bytes)
  ✓ pages/1_cover.page (4205 bytes)
  ✓ pages/2_intro.page (5757 bytes)
  ✓ pages/3_free.page (6209 bytes)
  ✓ pages/4_platform.page (5495 bytes)
  ✓ pages/5_tech.page (4639 bytes)
  ✓ pages/6_quality.page (5992 bytes)
  ✓ pages/7_features.page (5981 bytes)
  ✓ pages/8_usage.page (5602 bytes)
  ✓ pages/9_afterword.page (5169 bytes)
  ✓ pages/10_thanks.page (3756 bytes)

完成! 共 11 个文件保存到 kimi_slides_output/
```

### 5.4 纯 Shell 版本（无 Python 依赖）

```bash
#!/bin/bash
SHARE_ID="<share_id>"

# Step 1: 获取元数据
META=$(curl -sX POST "https://slides.kimi.link/apiv2/kimi.gateway.slides.v1.SlidesService/GetSlidesShare" \
  -H "Content-Type: application/json" \
  -d "{\"shareId\":\"$SHARE_ID\"}")

echo "Meta: $META"

# Step 2: 提取 payloadUrl 并下载
PAYLOAD_URL=$(echo "$META" | python3 -c "import sys,json; print(json.load(sys.stdin)['payloadUrl'])")
curl -sL "$PAYLOAD_URL" -o payload.json

# Step 3: 解析并保存
python3 -c "
import json, os
files = json.load(open('payload.json'))
os.makedirs('output', exist_ok=True)
for f in files:
    path = os.path.join('output', f['path'])
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as fh:
        fh.write(f['content'])
    print(f'OK: {f[\"path\"]}')
"
```

---

## 6. JS Bundle 解析路径（备选方案）

当 gRPC 端点不可用时，可以从 JS Bundle 中提取数据：

### 6.1 获取当前 JS Bundle 列表

```bash
curl -sL "https://slides.kimi.link/neo-ppt/share/<SHARE_ID>" | \
  grep -oP 'src="([^"]+)"' | grep -E 'index-.*\.js'
```

### 6.2 下载并分析 kimi bundle

```bash
# 注意: hash 值可能变化，需从 HTML 中提取最新值
curl -sL "https://statics.moonshot.cn/neo-design/assets/kimi-CLt8SqXz.js" \
  -H "Referer: https://slides.kimi.link/" \
  -o kimi_bundle.js

# 搜索 base64 编码块
grep -oP '`[A-Za-z0-9+/=]{100,}`' kimi_bundle.js | head -5
```

### 6.3 Python 解码脚本

```python
import re, base64

with open('kimi_bundle.js', 'r', encoding='utf-8') as f:
    content = f.read()

# 找到 Ar=R(`...`) 模式
match = re.search(r'Ar=R\(`([^`]+)`\)', content)
if match:
    b64 = match.group(1)
    decoded = base64.b64decode(b64)
    print(decoded.decode('utf-8', errors='replace'))
else:
    # 回退: 寻找所有长 base64 字符串
    for m in re.finditer(r'`([A-Za-z0-9+/=]{500,})`', content):
        try:
            decoded = base64.b64decode(m.group(1))
            text = decoded.decode('utf-8', errors='replace')
            if 'version' in text or 'pageType' in text:
                print(text)
                break
        except:
            continue
```

---

## 7. PPTD 格式转换为 PPTX

`kimiDesign-CycTVlK3.js` 中包含完整的 PPTD→PPTX 转换逻辑。如果你需要：

### 7.1 理论路线

1. PPTD 是 Kimi 的内部 DSL，通过 JSZip 打包为 PPTX
2. PPTX 本质是 ZIP 文件，内含 XML 文件（Office Open XML 标准）
3. `kimiDesign` bundle 中引用了 `http://schemas.openxmlformats.org/presentationml/2006/main` 等命名空间

### 7.2 手动转换思路

```python
# 伪代码
from pptx import Presentation
from pptx.util import Inches, Pt

prs = Presentation()
prs.slide_width = Inches(13.333)   # 960px @ 72dpi
prs.slide_height = Inches(7.5)     # 540px @ 72dpi

for page_file in page_files:
    page = parse_pptd_page(page_file)
    slide = prs.slides.add_slide(prs.slide_layouts[6])  # blank
    for element in page['elements']:
        if element['elementType'] == 'text':
            # 添加文本框
            ...
        elif element['elementType'] == 'shape':
            # 添加形状
            ...
```

> **简化做法**: 直接用 PPTD JSON 数据在前端用 HTML/CSS 渲染（如已有的网站方案），不必强制转 PPTX。

---

## 8. 注意事项 & 踩坑记录

### 8.1 域名限制

| 域名 | 可访问性 |
|------|----------|
| `slides.kimi.link` | ✅ 公开 |
| `statics.moonshot.cn` | ✅ 公开（需 Referer） |
| `kimi-img.moonshot.cn` | ✅ 公开（CDN） |
| `www.kimi.com/apiv2-files/sign-obj/` | ✅ 签名URL，限时有效 |
| `api.kimi.link` | ⚠️ 空返回，可能需要特定 header |
| `api.moonshot.cn` | ❌ 需要 Authorization |
| `kimi.moonshot.cn` | ❌ 需要登录 |

### 8.2 Payload URL 签名过期

`payloadUrl` 包含 `sig=<signature>&t=o` 参数，这是**有时间限制的签名URL**。如果返回 403，需要重新调用 `GetSlidesShare` 获取新的签名URL。

### 8.3 JS Bundle Hash 变化

Vite/Rolldown 的 content hash 每次构建都会变化：
- `index-CNYDlbJw.js` → 今天变为 `index-D5X07sGK.js`
- **不要硬编码 JS 文件名**，应该从 HTML 中动态提取

### 8.4 Referer 检查

CDN 上的 JS 文件（`statics.moonshot.cn`）会检查 `Referer` 头。不带 Referer 可能返回空或 403。

### 8.5 User-Agent 建议

使用标准的浏览器 UA，避免被识别为爬虫：
```python
headers = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 ...",
    "Referer": "https://slides.kimi.link/",
}
```

### 8.6 频率限制

连续大量请求可能触发限流。合理添加延迟：
```python
import time
time.sleep(1)  # 请求间隔
```

---

## 9. 总结

### 逆向路径

```
SPA 页面 → Connect/gRPC 端点 → Payload URL → JSON 数据 → PPTD 文件
```

### 核心发现

**Kimi Slides 的「秘密通道」是 Connect 协议端点**：
```
POST /apiv2/kimi.gateway.slides.v1.SlidesService/GetSlidesShare
```

这个端点没有做任何鉴权，只需传入 `shareId` 即可获取完整的 PPT 数据。

### 数据格式

Kimi 使用自研的 **PPTD 格式**（YAML-like DSL），前端通过 `kimiDesign` 引擎将其渲染为 Office Open XML（PPTX），使用 JSZip 在浏览器端打包。

### 关键教训

1. **SPA 要追 API，不要只看 HTML** — 空壳页面只能说明数据是动态加载的
2. **gRPC/Connect 端点可能没有标准 REST 那么显眼** — 但同样可以通过 POST JSON 访问
3. **JS Bundle 分析是兜底策略** — 当 API 路径不明确时，打包的 JS 文件里往往藏着答案
4. **Hash 文件名是 Vite 的特征** — 意味着文件名动态变化，需要从 HTML 入口提取
