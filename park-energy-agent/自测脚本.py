# -*- coding: utf-8 -*-
"""
园区能耗与异常定位智能体系统 —— 一键自测脚本
用法：python 自测脚本.py [服务地址]
不传服务地址时默认测本地 http://127.0.0.1:8000；
也可以传入公网地址（需带 sharecode 参数）测线上环境。
"""
import json
import sys
import urllib.parse   # 令牌写进 URL 时需要转义
import urllib.request  # 标准库即可，无需第三方依赖
import urllib.error    # 用于捕获 HTTP 错误

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"  # 服务根地址
# 若 BASE 带查询参数（如 ?sharecode=xxx），拆分为根地址 + 附加参数，避免拼 URL 时错位
_root, _, _qs = BASE.partition("?")                                    # 根地址与查询串分离
EXTRA_QS = ("?" + _qs) if _qs else ""                                  # 附加查询参数
PASS, FAIL = [], []  # 记录通过/失败项


def call(method, path, token=None, body=None):
    """调用接口并返回 (状态码, 响应JSON)。method=方法，path=路径，token=令牌，body=请求体字典。"""
    url = _root + path + EXTRA_QS                                      # 根地址 + 路径 + 附加参数
    if token:                                                          # 网关兼容：令牌同时走 query 兜底
        url += ("&" if EXTRA_QS else "?") + "token=" + urllib.parse.quote(token)
    data = json.dumps(body).encode("utf-8") if body is not None else None  # 请求体转 UTF-8 字节
    req = urllib.request.Request(url, data=data, method=method)           # 构造请求
    if data:
        req.add_header("Content-Type", "application/json; charset=utf-8")  # 中文必须 UTF-8
    if token:
        req.add_header("Authorization", "Bearer " + token)                 # 标准令牌头
        req.add_header("X-Auth-Token", token)                              # 兼容头：部分网关会剥离 Authorization
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:              # 发送请求
            return resp.status, json.loads(resp.read().decode("utf-8"))    # 返回解析结果
    except urllib.error.HTTPError as e:                                    # HTTP 错误也要读 body
        raw = e.read().decode("utf-8", errors="replace")                   # 原始响应文本
        try:
            return e.code, json.loads(raw)                                 # 尝试按 JSON 解析
        except Exception:
            return e.code, {"raw": raw}                                    # 非 JSON（如网关错误页）时保留原文


def check(name, cond, detail=""):
    """登记一条测试结果。cond=True 记通过，否则记失败并附细节。"""
    (PASS if cond else FAIL).append((name, detail))
    print(("  [PASS] " if cond else "  [FAIL] ") + name + ("  " + detail if detail else ""))


print("== 自测目标:", BASE)

# 1. 登录：管理员
code, res = call("POST", "/api/auth/login", body={"username": "admin", "password": "demo123"})
check("管理员登录", code == 200 and res.get("ok") and res["data"]["role"] == "admin", "code=%s" % code)
admin_token = res["data"]["token"] if res.get("ok") else ""

# 2. 登录：访客（用于权限拦截测试）
code, res2 = call("POST", "/api/auth/login", body={"username": "guest", "password": "demo123"})
check("访客登录", code == 200 and res2.get("ok"), "code=%s" % code)
guest_token = res2["data"]["token"] if res2.get("ok") else ""

# 3. 能耗总览（需登录）
code, res = call("GET", "/api/energy/overview", token=admin_token)
kpi = res["data"]["kpi"] if res.get("ok") else {}
check("能耗总览", code == 200 and res.get("ok"), "code=%s" % code)
check("KPI 基线正确", kpi.get("month_check_man_days") == 4 and kpi.get("budget_total_wan") == 18, str(kpi))

# 4. 未登录访问总览应被拦截（401）
code, res = call("GET", "/api/energy/overview")
check("未登录拦截(401)", code == 401, "code=%s" % code)

# 5. 电表清单（data 直接是数组）
code, res = call("GET", "/api/energy/meters", token=admin_token)
check("电表清单", code == 200 and res.get("ok") and isinstance(res["data"], list) and len(res["data"]) > 0, "code=%s" % code)

# 6. 异常分析 M-020：倍率异常应触发转人工（红线⑤）
code, res = call("POST", "/api/energy/analyze", token=admin_token, body={"meter_id": "M-020"})
d = res["data"] if res.get("ok") else {}
check("异常分析 M-020", code == 200 and res.get("ok"), "code=%s" % code)
check("转人工触发", d.get("manual_required") is True, str(d.get("manual_reason", "")))

# 7. RAG 问答：命中知识库
code, res = call("POST", "/api/rag/ask", token=admin_token, body={"question": "换表倍率异常怎么处理"})
d = res["data"] if res.get("ok") else {}
check("RAG 问答", code == 200 and res.get("ok") and len(d.get("sources", [])) >= 1,
      "mode=%s sources=%s" % (d.get("mode"), len(d.get("sources", []))))

# 8. 知识图谱
code, res = call("GET", "/api/graph", token=admin_token)
check("知识图谱", code == 200 and res.get("ok"), "nodes=%s" % (len(res["data"]["nodes"]) if res.get("ok") else 0))

# 9. 访客访问管理后台应被拒绝（403）
code, res = call("GET", "/api/admin/users", token=guest_token)
check("访客越权拦截(403)", code == 403, "code=%s" % code)

# 10. 管理员可读审计日志
code, res = call("GET", "/api/admin/audit", token=admin_token)
check("审计日志", code == 200 and res.get("ok"), "code=%s" % code)

# ===== 多智能体（Agent）专项测试 10 项 =====
print("\n-- 多智能体诊断专项 --")
_st, _r = call("POST", "/api/agent/diagnose", token=admin_token, body={"question": "分析 M-020 电耗异常，是不是倍率问题？", "meter_id": "M-020"})
check("13. Agent诊断接口", _st == 200 and _r.get("ok"), str(_st))            # 诊断接口可用
_ad = _r.get("data") or {}
check("14. 四类智能体参与", len(_ad.get("agents", [])) >= 4, str(_ad.get("agents")))  # 编排/诊断/知识/安全
check("15. 工具真实调用", len(_ad.get("tools_called", [])) >= 5, str(_ad.get("tools_called")))  # 至少5个工具被调用
check("16. ReAct轨迹完整", len(_ad.get("trace", {}).get("steps", [])) >= 15, "steps=%d" % len(_ad.get("trace", {}).get("steps", [])))
check("17. 红线转人工", _ad.get("manual_required") is True, _ad.get("manual_reason", ""))  # M-020倍率异常必须转人工
check("18. 审计业务编号", bool(_ad.get("biz_id")), _ad.get("biz_id", ""))     # 生成业务编号
_st, _r = call("GET", "/api/agent/tools", token=admin_token)
check("19. 工具注册表", _st == 200 and len((_r.get("data") or {}).get("tools", [])) >= 7, str(_st))
_st, _r = call("POST", "/api/agent/diagnose", token=guest_token, body={"question": "测试越权"})
check("20. 访客越权拦截", _st == 403, str(_st))                               # viewer 无 agent 能力
_st, _r = call("POST", "/api/agent/diagnose", body={"question": "未登录测试"})
check("21. Agent未登录拦截", _st == 401, str(_st))                            # 无令牌拒绝
_st, _r = call("GET", "/api/version")
check("22. 版本探针", _st == 200 and (_r.get("data") or {}).get("version"), str(_st))

# 汇总
print("\n== 结果: 通过 %d 项 / 失败 %d 项" % (len(PASS), len(FAIL)))
if FAIL:
    for name, detail in FAIL:
        print("  失败项: %s (%s)" % (name, detail))
    sys.exit(1)  # 有失败则以非零码退出，便于脚本化判断
print("== 全部通过 ✓")
