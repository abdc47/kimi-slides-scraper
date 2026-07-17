#!/usr/bin/env python3
"""
Kimi Slides PPT 爬虫 - 完整可运行版本
用法: python3 kimi_scraper.py <share_id 或 URL>
示例:
  python3 kimi_scraper.py xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx
  python3 kimi_scraper.py --url https://slides.kimi.link/neo-ppt/share/<share_id>

2026-07-18 - 基于逆向分析编写
"""

import requests
import json
import os
import sys
import re
import argparse
import time

# Windows GBK 编码兼容
sys.stdout.reconfigure(encoding='utf-8')

# ============ 配置 ============
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Referer": "https://slides.kimi.link/",
    "Content-Type": "application/json",
}

# Connect/gRPC 端点
API_GATEWAY = "https://slides.kimi.link/apiv2/kimi.gateway.slides.v1.SlidesService/GetSlidesShare"

# ============ 工具函数 ============

def extract_share_id(url_or_id: str) -> str:
    """从 URL 或纯 ID 中提取 share ID"""
    # 匹配 UUID v4 格式
    uuid_pattern = r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}'
    match = re.search(uuid_pattern, url_or_id, re.IGNORECASE)
    if match:
        return match.group(0).lower()
    raise ValueError(f"无法从 '{url_or_id}' 中提取有效的 share ID")

def fetch_metadata(share_id: str) -> dict:
    """Step 1: 通过 Connect/gRPC 端点获取元数据"""
    print(f"[1/3] 获取元数据...")
    print(f"      POST {API_GATEWAY}")
    print(f"      shareId: {share_id}")

    resp = requests.post(API_GATEWAY, json={"shareId": share_id}, headers=HEADERS, timeout=30)
    resp.raise_for_status()
    meta = resp.json()

    print(f"      ✓ 标题: {meta.get('title', 'N/A')}")
    print(f"      ✓ 分享时间: {meta.get('shareTime', 'N/A')}")
    if meta.get('coverUrl'):
        print(f"      ✓ 封面图: {meta['coverUrl'][:80]}...")
    return meta

def fetch_payload(meta: dict) -> list:
    """Step 2: 下载 payload（PPT 数据文件）"""
    payload_url = meta.get("payloadUrl")
    if not payload_url:
        raise ValueError("元数据中没有 payloadUrl")

    print(f"\n[2/3] 下载 payload...")
    print(f"      GET {payload_url[:80]}...")

    resp = requests.get(payload_url, headers={"User-Agent": HEADERS["User-Agent"]}, timeout=60)
    resp.raise_for_status()

    files = resp.json()
    print(f"      ✓ 下载成功 ({len(resp.content)} bytes, {len(files)} 个文件)")

    # 校验
    if not isinstance(files, list):
        raise ValueError(f"Payload 格式错误: 期望 JSON 数组，实际为 {type(files)}")
    if len(files) == 0:
        raise ValueError("Payload 为空数组")

    return files

def save_files(files: list, output_dir: str) -> None:
    """Step 3: 保存所有文件到本地"""
    print(f"\n[3/3] 保存文件到 '{output_dir}'...")
    os.makedirs(output_dir, exist_ok=True)

    saved = 0
    total_size = 0

    for f in files:
        path = f.get("path", "")
        content = f.get("content", "")

        if not path:
            print(f"      ⚠ 跳过无路径条目")
            continue

        full_path = os.path.join(output_dir, path)
        os.makedirs(os.path.dirname(full_path), exist_ok=True)

        with open(full_path, "w", encoding="utf-8") as fh:
            fh.write(content)

        saved += 1
        total_size += len(content)
        print(f"      ✓ {path} ({len(content):,} bytes)")

    print(f"\n  完成! 共 {saved} 个文件, {total_size:,} bytes 保存到 {os.path.abspath(output_dir)}/")

def analyze_content(files: list) -> None:
    """分析 PPT 内容结构"""
    pptd = None
    pages = []

    for f in files:
        path = f.get("path", "")
        if path.endswith(".pptd"):
            pptd = f
        elif path.endswith(".page"):
            pages.append(f)

    if pptd:
        print(f"\n{'='*50}")
        print(f"  PPTD 主文件: {pptd['path']}")
        print(f"{'='*50}")
        # 提取关键信息
        content = pptd["content"]
        for line in content.split("\n"):
            line = line.strip()
            if line.startswith("title:") or line.startswith("version:") or line.startswith("size:"):
                print(f"  {line}")

    print(f"\n  页面列表 ({len(pages)} 页):")
    for p in sorted(pages, key=lambda x: x["path"]):
        path = p["path"]
        # 提取页面类型
        content = p["content"]
        page_type = "unknown"
        for line in content.split("\n"):
            if line.strip().startswith("pageType:"):
                page_type = line.split(":", 1)[1].strip()
                break
        print(f"    {path} ({page_type})")

# ============ 主流程 ============

def main():
    parser = argparse.ArgumentParser(
        description="Kimi Slides PPT 爬虫 — 从 https://slides.kimi.link 抓取共享PPT",
        epilog="示例: python3 kimi_scraper.py xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
    )
    parser.add_argument(
        "input", nargs="?",
        default=None,
        help="Share ID (UUID 格式) 或完整的分享 URL"
    )
    parser.add_argument("-o", "--output", default=None, help="输出目录 (默认: 以PPT标题命名)")
    parser.add_argument("--analyze", action="store_true", help="下载后分析内容结构")
    parser.add_argument("--url", dest="input_url", help="从 URL 中提取 share ID（与位置参数二选一）")

    args = parser.parse_args()

    # 处理输入
    raw_input = args.input_url or args.input
    if not raw_input:
        parser.print_help()
        print("\n错误: 请提供 share ID 或分享链接")
        sys.exit(1)
    share_id = extract_share_id(raw_input)
    print(f"Share ID: {share_id}\n")

    try:
        # Step 1: 获取元数据
        meta = fetch_metadata(share_id)

        # Step 2: 下载 payload
        files = fetch_payload(meta)

        # Step 3: 保存
        output_dir = args.output or re.sub(r'[<>:"/\\|?*]', '_', meta.get("title", "kimi_slides"))
        save_files(files, output_dir)

        # 分析
        if args.analyze:
            analyze_content(files)

        print(f"\n✅ 全部完成!")

    except requests.exceptions.HTTPError as e:
        print(f"\n❌ HTTP 错误: {e}")
        if e.response is not None:
            print(f"   状态码: {e.response.status_code}")
            print(f"   响应: {e.response.text[:500]}")
        sys.exit(1)
    except requests.exceptions.RequestException as e:
        print(f"\n❌ 网络错误: {e}")
        sys.exit(1)
    except ValueError as e:
        print(f"\n❌ 参数错误: {e}")
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ 未知错误: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

if __name__ == "__main__":
    main()
