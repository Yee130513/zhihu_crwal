# 知乎当日热榜 Top15 爬取工具

这个工具会抓取知乎当日最热内容 Top15，并在 `output` 文件夹下生成带日期的 Markdown 表格，内容包含排名、标题、热度和链接。

## 运行环境

- Python 3.9+
- 无需安装第三方依赖

## 快速开始

```powershell
python .\zhihu_hot_top15.py
```

生成文件示例：

```text
output/zhihu_hot_top15_2026-05-13.md
```

## 如果知乎提示身份未验证

获取cookie
1. 打开知乎热榜页：https://www.zhihu.com/hot
2. 按 F12 打开开发者工具。
3. 进入 Network / 网络并刷新网络
4. 找一个 www.zhihu.com 的请求，最好是 hot-lists、api/v3 或页面主请求。在 Request Headers / 请求标头 里找到 Cookie:。复制 Cookie: 后面的完整内容，保存到 zhihu_cookie.txt。

知乎有时会拦截未登录请求。可以在浏览器登录知乎后，复制请求 Cookie，再用下面任一方式运行：

```powershell
python .\zhihu_hot_top15.py --cookie "你的知乎Cookie"
```

或先设置环境变量：

```powershell
$env:ZHIHU_COOKIE="你的知乎Cookie"
python .\zhihu_hot_top15.py
```

也可以把 Cookie 保存为文本文件：

```powershell
python .\zhihu_hot_top15.py --cookie-file .\zhihu_cookie.txt
```

## 常用参数

```powershell
python .\zhihu_hot_top15.py --limit 15 --output-dir output --timeout 20
```

- `--limit`：抓取条数，默认 `15`
- `--output-dir`：输出目录，默认 `output`
- `--timeout`：请求超时时间，默认 `20` 秒
- `--cookie` / `--cookie-file`：用于知乎登录态受限时传入 Cookie

## 输出格式

Markdown 文件内会生成这样的表格：

```markdown
| 排名 | 标题 | 热度 | 链接 |
|---:|---|---|---|
| 1 | 示例标题 | 1000 万热度 | [打开](https://www.zhihu.com/question/...) |
```
