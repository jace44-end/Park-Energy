# -*- coding: utf-8 -*-
"""构建脚本：把 CSS 与 JS 全部内联进 index.html，产出一个零外部请求的自包含单页。

这样网关不会拦截任何 /static/* 请求（因为根本没有这类请求），
彻底避免"脚本加载失败导致按钮点击无反应"的问题。
"""
from pathlib import Path  # 路径处理

STATIC = Path(__file__).resolve().parent / "static"  # 静态资源目录

# 读取三个源文件（用 utf-8-sig 兼容可能存在的 BOM）
html = (STATIC / "index.html").read_text(encoding="utf-8-sig")
css = (STATIC / "style.css").read_text(encoding="utf-8-sig")
js = (STATIC / "app.js").read_text(encoding="utf-8-sig")

# 移除 head 里的外链样式（如果存在）
html = html.replace('<link rel="stylesheet" href="/static/style.css?v=8">', "")
html = html.replace('<link rel="stylesheet" href="/static/style.css?v=7">', "")
html = html.replace('<link rel="stylesheet" href="/static/style.css?v=6">', "")
html = html.replace('<link rel="stylesheet" href="/static/style.css?v=5">', "")

# 移除 body 里的内联引导脚本块（动态注入 style/app.js 的那段）——用起止标记定位
start = html.find("  <!-- 内联引导")
end_marker = "  </script>"
if start != -1:
    end = html.find(end_marker, start)
    if end != -1:
        html = html[:start] + html[end + len(end_marker):]

# 注入内联 CSS、favicon 与 JS
# 内联 favicon（data URI）：浏览器不再请求 /favicon.ico，控制台零 404
favicon = ("<link rel=\"icon\" href=\"data:image/svg+xml,"
           "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'>"
           "<rect width='100' height='100' rx='20' fill='%231565C0'/>"
           "<text x='50' y='70' font-size='52' text-anchor='middle' "
           "fill='white' font-family='Arial'>HG</text></svg>\">\n")
html = html.replace("</head>", favicon + "<style>\n" + css + "\n</style>\n</head>")
html = html.replace("</body>", "<script>\n" + js + "\n</script>\n</body>")

# 写出自包含版本（新文件，保留原 index.html 便于维护）
out = STATIC / "standalone.html"
out.write_text(html, encoding="utf-8")

# 简单自检：不应残留任何 /static/ 外链
leftover = html.count("/static/")
print("独立单页已生成:", out)
print("字符数:", len(html))
print("残留 /static/ 外链数:", leftover)
