#!/usr/bin/env python
"""Fetch Zhihu hot list Top 15 and write a dated Markdown summary."""

from __future__ import annotations

import argparse
from http.cookies import SimpleCookie
import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

try:
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
except ImportError:  # pragma: no cover - Python < 3.9 fallback
    ZoneInfo = None
    ZoneInfoNotFoundError = Exception


API_URL = "https://www.zhihu.com/api/v3/feed/topstory/hot-lists/total"
DEFAULT_LIMIT = 15
DEFAULT_OUTPUT_DIR = "output"


@dataclass
class HotItem:
    rank: int
    title: str
    url: str
    heat: str = ""


class ZhihuHotError(RuntimeError):
    """Raised when Zhihu hot list cannot be fetched or parsed."""


def local_now() -> datetime:
    if ZoneInfo is not None:
        try:
            return datetime.now(ZoneInfo("Asia/Shanghai"))
        except ZoneInfoNotFoundError:
            pass
    return datetime.now(timezone(timedelta(hours=8)))


def build_headers(cookie: str = "") -> Dict[str, str]:
    headers = {
        "Accept": "application/json, text/plain, */*",
        "Accept-Encoding": "identity",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Connection": "keep-alive",
        "Host": "www.zhihu.com",
        "Referer": "https://www.zhihu.com/hot",
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/125.0 Safari/537.36"
        ),
    }
    if cookie:
        headers["Cookie"] = cookie
    return headers


def read_cookie(cookie_arg: str = "", cookie_file: str = "") -> str:
    if cookie_arg:
        return cookie_arg.strip()
    env_cookie = os.environ.get("ZHIHU_COOKIE", "").strip()
    if env_cookie:
        return env_cookie
    if cookie_file:
        path = Path(cookie_file)
        if not path.exists():
            raise ZhihuHotError(f"Cookie 文件不存在: {path}")
        return normalize_cookie_text(path.read_text(encoding="utf-8"))
    return ""


def normalize_cookie_text(cookie: str) -> str:
    cookie = cookie.strip()
    if cookie.lower().startswith("cookie:"):
        cookie = cookie.split(":", 1)[1].strip()
    return " ".join(cookie.splitlines()).strip()


def cookie_names(cookie: str) -> List[str]:
    parsed = SimpleCookie()
    try:
        parsed.load(cookie)
        names = list(parsed.keys())
    except Exception:
        names = []

    if names:
        return names

    rough_names = []
    for part in cookie.split(";"):
        if "=" in part:
            rough_names.append(part.split("=", 1)[0].strip())
    return rough_names


def validate_cookie(cookie: str) -> None:
    if not cookie:
        return

    names = set(cookie_names(cookie))
    if "z_c0" not in names:
        raise ZhihuHotError(
            "已读取 Cookie，但没有找到知乎登录态关键字段 z_c0。\n"
            "请从浏览器开发者工具的 Network 请求头中复制完整 Cookie，"
            "不要用 document.cookie 复制。"
        )


def fetch_hot_json(limit: int, cookie: str = "", timeout: int = 20) -> Dict[str, Any]:
    url = f"{API_URL}?limit={limit}&desktop=true"
    req = Request(url, headers=build_headers(cookie))
    try:
        with urlopen(req, timeout=timeout) as response:
            body = response.read().decode("utf-8", errors="replace")
    except HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise ZhihuHotError(format_http_error(exc.code, body)) from exc
    except URLError as exc:
        try:
            body = fetch_hot_json_with_curl(url, cookie, timeout)
        except ZhihuHotError as curl_exc:
            raise ZhihuHotError(
                f"Python 网络请求失败: {exc.reason}\ncurl 兜底也失败: {curl_exc}"
            ) from exc
        if body is None:
            raise ZhihuHotError(f"网络请求失败: {exc.reason}") from exc

    try:
        payload = json.loads(body)
    except json.JSONDecodeError as exc:
        preview = body[:200].replace("\n", " ")
        raise ZhihuHotError(f"知乎返回的内容不是 JSON，前 200 字符: {preview}") from exc

    if isinstance(payload, dict) and "error" in payload:
        error = payload.get("error") or {}
        message = error.get("message") or error.get("name") or str(error)
        raise ZhihuHotError(
            f"知乎接口返回错误: {message}\n"
            "如果提示身份未验证，请在浏览器登录知乎后复制 Cookie，"
            "通过 --cookie 或环境变量 ZHIHU_COOKIE 传入。"
        )

    return payload


def fetch_hot_json_with_curl(url: str, cookie: str, timeout: int) -> Optional[str]:
    curl = shutil.which("curl.exe") or shutil.which("curl")
    if not curl:
        return None

    command = [
        curl,
        "-L",
        "--silent",
        "--show-error",
        "--max-time",
        str(timeout),
        "-H",
        f"User-Agent: {build_headers()['User-Agent']}",
        "-H",
        "Accept: application/json, text/plain, */*",
        "-H",
        "Referer: https://www.zhihu.com/hot",
    ]
    if cookie:
        command.extend(["-H", f"Cookie: {cookie}"])
    command.append(url)

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout + 5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ZhihuHotError(str(exc)) from exc
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()
        raise ZhihuHotError(detail or f"curl 退出码 {result.returncode}")
    return result.stdout


def format_http_error(status: int, body: str) -> str:
    preview = body[:240].replace("\n", " ")
    hint = ""
    if status in (401, 403):
        hint = (
            "\n知乎可能拦截了未登录请求。请在浏览器登录知乎后复制 Cookie，"
            "通过 --cookie 或环境变量 ZHIHU_COOKIE 传入。"
        )
    return f"HTTP {status}: {preview}{hint}"


def parse_hot_items(payload: Dict[str, Any], limit: int) -> List[HotItem]:
    raw_items = payload.get("data")
    if not isinstance(raw_items, list):
        raise ZhihuHotError("未在知乎返回数据中找到 data 列表。")

    items: List[HotItem] = []
    for raw in raw_items:
        if not isinstance(raw, dict):
            continue
        target = raw.get("target") if isinstance(raw.get("target"), dict) else {}
        title = first_text(
            target.get("title"),
            raw.get("title"),
            target.get("question", {}).get("title")
            if isinstance(target.get("question"), dict)
            else "",
        )
        url = normalize_url(first_text(target.get("url"), raw.get("url")), target)
        heat = first_text(raw.get("detail_text"), raw.get("hot_text"), raw.get("excerpt"))

        if title and url:
            items.append(HotItem(rank=len(items) + 1, title=title, url=url, heat=heat))
        if len(items) >= limit:
            break

    if not items:
        raise ZhihuHotError("解析成功但没有得到有效条目，可能是知乎接口结构已变化。")
    return items


def first_text(*values: Any) -> str:
    for value in values:
        if isinstance(value, str) and value.strip():
            return " ".join(value.strip().split())
    return ""


def normalize_url(raw_url: str, target: Dict[str, Any]) -> str:
    question_id = target.get("id")
    target_type = target.get("type")
    if target_type == "question" and question_id:
        return f"https://www.zhihu.com/question/{question_id}"

    if raw_url:
        parsed = urlparse(raw_url)
        if parsed.netloc == "api.zhihu.com" and parsed.path.startswith("/questions/"):
            question_id = parsed.path.rsplit("/", 1)[-1]
            return f"https://www.zhihu.com/question/{question_id}"
        if parsed.scheme in ("http", "https"):
            return raw_url

    return ""


def markdown_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("|", "\\|").replace("\n", " ")


def render_markdown(items: Iterable[HotItem], generated_at: datetime) -> str:
    date_text = generated_at.strftime("%Y-%m-%d")
    time_text = generated_at.strftime("%Y-%m-%d %H:%M:%S %Z")
    lines = [
        f"# 知乎当日最热 Top15 - {date_text}",
        "",
        f"> 生成时间：{time_text}",
        "",
        "| 排名 | 标题 | 热度 | 链接 |",
        "|---:|---|---|---|",
    ]
    for item in items:
        title = markdown_escape(item.title)
        heat = markdown_escape(item.heat or "-")
        lines.append(f"| {item.rank} | {title} | {heat} | [打开]({item.url}) |")
    lines.append("")
    return "\n".join(lines)


def write_markdown(content: str, output_dir: str, date: datetime) -> Path:
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    filename = f"zhihu_hot_top15_{date.strftime('%Y-%m-%d')}.md"
    path = out_dir / filename
    path.write_text(content, encoding="utf-8")
    return path


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="抓取知乎当日最热内容 Top15，并生成 Markdown 表格。"
    )
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT, help="抓取条数，默认 15")
    parser.add_argument(
        "--output-dir", default=DEFAULT_OUTPUT_DIR, help="输出目录，默认 output"
    )
    parser.add_argument("--cookie", default="", help="知乎 Cookie 字符串")
    parser.add_argument("--cookie-file", default="", help="保存知乎 Cookie 的文本文件")
    parser.add_argument("--timeout", type=int, default=20, help="请求超时时间，单位秒")
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(argv)
    if args.limit <= 0:
        print("--limit 必须大于 0", file=sys.stderr)
        return 2

    try:
        cookie = read_cookie(args.cookie, args.cookie_file)
        validate_cookie(cookie)
        payload = fetch_hot_json(args.limit, cookie=cookie, timeout=args.timeout)
        items = parse_hot_items(payload, args.limit)
        now = local_now()
        content = render_markdown(items, now)
        path = write_markdown(content, args.output_dir, now)
    except ZhihuHotError as exc:
        print(f"抓取失败：{exc}", file=sys.stderr)
        return 1

    print(f"已生成：{path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
