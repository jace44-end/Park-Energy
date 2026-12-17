# -*- coding: utf-8 -*-
"""FastAPI 主入口：统一响应结构、认证依赖、全部 REST API 与静态页托管。"""

import json                                            # 审计日志等接口需要解析 JSON
import os
import pathlib
import sys

_APP_DIR = pathlib.Path(__file__).resolve().parent          # app/ 目录（auth/rag 等模块所在）
_ROOT = _APP_DIR.parent                                     # 项目根目录（config/data/static 所在）
sys.path.insert(0, str(_ROOT))                              # 保证以包方式运行时能找到 config/data
sys.path.insert(0, str(_APP_DIR))                           # 保证 `import auth` 等平级模块在包方式下可用

from fastapi import FastAPI, Request, Depends          # noqa: E402
from fastapi.responses import FileResponse, JSONResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles             # noqa: E402
from pydantic import BaseModel                          # noqa: E402

import agent                                            # noqa: E402  多智能体协作引擎（本次增强）
import auth                                             # noqa: E402
import energy                                           # noqa: E402
import graph as gmod                                    # noqa: E402
import rag                                              # noqa: E402
import redlines                                         # noqa: E402

app = FastAPI(title="园区能耗与异常定位智能体系统", version="1.0.0")
_STATIC = pathlib.Path(__file__).resolve().parent.parent / "static"


def ok(data=None):
    """统一成功响应。出参符合 {"ok": true, "data": ..., "error": null} 约定。"""
    return {"ok": True, "data": data, "error": None}


def err(code: str, msg: str, status: int = 400):
    """统一失败响应。入参为错误码、提示与 HTTP 状态码；结构同上但 ok=false。"""
    return JSONResponse(status_code=status, content={"ok": False, "data": None,
                                                     "error": {"code": code, "msg": msg}})


def current_user(request: Request, cap: str):
    """认证 + 能力校验依赖。入参为请求与所需能力名；出参为用户 payload。
    失败行为：令牌缺失/无效返回 None（由调用方转 401）；无该能力返回 "denied" 字符串。"""
    # 令牌候选顺序：标准 Authorization 头 → 自定义 X-Auth-Token 头 → URL query 参数。
    # 关键坑点：部分网关会把 Authorization 头改写成它自己的 JWT，直接校验必失败，
    # 因此逐个候选尝试校验，直到某个令牌真正通过（而不是"非空即采信"）
    candidates = [request.headers.get("Authorization", "").removeprefix("Bearer ").strip(),
                  request.headers.get("X-Auth-Token", "").strip(),
                  (request.query_params.get("token") or "").strip()]
    payload = None
    for token in candidates:                       # 依序尝试每个令牌来源
        if not token:
            continue                               # 空候选跳过
        payload = auth.check_token(token)          # 校验该候选令牌
        if payload:
            break                                  # 校验通过即采信，不再尝试后续来源
    if not payload:
        return None
    if not auth.has_cap(payload["role"], cap):
        return "denied"
    return payload


class LoginBody(BaseModel):
    username: str
    password: str


@app.post("/api/auth/login")
def api_login(body: LoginBody):
    """登录接口。入参为用户名口令；出参为令牌与用户信息。失败统一 401 不提示具体原因。"""
    user = auth.verify_login(body.username, body.password)
    if not user:
        redlines.audit({"event": "login_fail", "username": body.username})
        return err("AUTH_FAILED", "用户名或口令错误，或账号已停用", 401)
    token = auth.issue_token(user)
    redlines.audit({"event": "login", "username": user["username"], "role": user["role"]})
    return ok({"token": token, "role": user["role"], "name": user["name"], "level": user["level"]})


@app.post("/api/auth/signin")
def api_signin(body: LoginBody):
    """登录接口别名（规避部分浏览器插件按 login 关键字拦截请求）。逻辑与 /api/auth/login 完全一致。"""
    return api_login(body)


@app.get("/api/energy/overview")
def api_overview(request: Request):
    """能耗总览（所有登录角色可见）。"""
    u = current_user(request, "overview")
    if u is None:
        return err("UNAUTH", "未登录或令牌失效", 401)
    if u == "denied":
        return err("DENIED", "当前角色无权访问该功能", 403)
    return ok(energy.overview())


@app.get("/api/energy/meters")
def api_meters(request: Request):
    """电表清单。"""
    u = current_user(request, "anomaly")
    if u is None:
        return err("UNAUTH", "未登录或令牌失效", 401)
    if u == "denied":
        return err("DENIED", "当前角色无权访问该功能", 403)
    return ok(energy.meters())


@app.post("/api/energy/analyze")
def api_analyze(request: Request, body: dict):
    """异常分析（只读辅助定位，红线内建）。入参为电表编号；输出建议 + 证据 + 转人工判定。"""
    u = current_user(request, "analyze")
    if u is None:
        return err("UNAUTH", "未登录或令牌失效", 401)
    if u == "denied":
        return err("DENIED", "当前角色无权执行分析", 403)
    allow, reason = redlines.check_readonly("analyze")   # 每次分析前过红线白名单
    if not allow:
        return err("REDLINE", reason, 403)
    result = energy.analyze(body.get("meter_id", ""))
    if result is None:
        return err("NOT_FOUND", "电表编号不存在", 404)
    result["biz_id"] = redlines.biz_id()                 # 每条建议生成审计业务编号
    result["signer"] = None                              # 签核人留空：最终确认必须由具名责任人完成（红线④）
    redlines.audit({"event": "analyze", "user": u["username"], "meter": body.get("meter_id"),
                    "biz_id": result["biz_id"], "manual_required": result["manual_required"],
                    "manual_reason": result["manual_reason"]})
    return ok(result)


@app.post("/api/rag/ask")
def api_rag_ask(request: Request, body: dict):
    """知识库 RAG 问答。viewer 角色无此能力（分层权限演示点）。"""
    u = current_user(request, "rag")
    if u is None:
        return err("UNAUTH", "未登录或令牌失效", 401)
    if u == "denied":
        return err("DENIED", "当前角色（访客）无知识库问答权限", 403)
    q = (body.get("question") or "").strip()
    if not q:
        return err("EMPTY_Q", "问题不能为空")
    result = rag.ask(q)
    redlines.audit({"event": "rag_ask", "user": u["username"], "question": q[:100],
                    "mode": result["mode"], "hits": len(result["sources"])})
    return ok(result)


class AgentBody(BaseModel):
    """智能体诊断请求体。question 为自然语言问题；meter_id 可选（指定分析目标电表）。"""
    question: str
    meter_id: str = ""


@app.post("/api/agent/diagnose")
def api_agent_diagnose(request: Request, body: AgentBody):
    """多智能体协同诊断（核心 AI 能力）。编排器规划 → 诊断/知识/安全三类智能体真实调用工具 → 生成可回放轨迹。
    权限：需 agent 能力（admin/manager/operator）；viewer 不可。所有调用写审计日志（红线⑦）。"""
    u = current_user(request, "agent")
    if u is None:
        return err("UNAUTH", "未登录或令牌失效", 401)
    if u == "denied":
        return err("DENIED", "当前角色无权使用智能体诊断", 403)
    q = (body.question or "").strip()
    if not q:
        return err("EMPTY_Q", "问题不能为空")
    allow, reason = redlines.check_readonly("analyze")   # 诊断前过只读红线（与 analyze 同口径）
    if not allow:
        return err("REDLINE", reason, 403)
    result = agent.diagnose(q, body.meter_id)            # 执行多智能体协作
    result["biz_id"] = redlines.biz_id()                 # 生成审计业务编号
    result["signer"] = None                              # 签核人留空，最终确认须具名责任人（红线④）
    redlines.audit({"event": "agent_diagnose", "user": u["username"], "question": q[:100],
                    "run_id": result["trace"]["run_id"], "intent": result["intent"],
                    "tools": result["tools_called"], "manual_required": result["manual_required"],
                    "biz_id": result["biz_id"]})
    return ok(result)


@app.get("/api/agent/tools")
def api_agent_tools(request: Request):
    """工具注册表：列出智能体可调用的全部工具（前端展示 AI 能力用）。"""
    u = current_user(request, "agent")
    if u is None:
        return err("UNAUTH", "未登录或令牌失效", 401)
    if u == "denied":
        return err("DENIED", "当前角色无权查看工具清单", 403)
    return ok({"tools": agent.list_tools(), "agents": ["Orchestrator", "DiagnosticAgent",
                                                       "KnowledgeAgent", "SafetyAgent"]})


@app.get("/api/kb/docs")
def api_kb_list(request: Request):
    """知识库文档清单。"""
    u = current_user(request, "kb_read")
    if u is None:
        return err("UNAUTH", "未登录或令牌失效", 401)
    if u == "denied":
        return err("DENIED", "无权查看知识库", 403)
    return ok(rag.list_docs())


class DocBody(BaseModel):
    name: str
    content: str


@app.post("/api/kb/docs")
def api_kb_add(request: Request, body: DocBody):
    """新增知识文档（admin/manager）。写入后索引即时重建。"""
    u = current_user(request, "kb_write")
    if u is None:
        return err("UNAUTH", "未登录或令牌失效", 401)
    if u == "denied":
        return err("DENIED", "仅管理员与经理可维护知识库", 403)
    try:
        name = rag.add_doc(body.name, body.content)
    except ValueError as e:
        return err("BAD_NAME", str(e))
    redlines.audit({"event": "kb_add", "user": u["username"], "doc": name})
    return ok({"name": name, "chunks": rag.rebuild()})


@app.get("/api/graph")
def api_graph(request: Request):
    """知识图谱数据（所有登录角色可见）。"""
    u = current_user(request, "graph")
    if u is None:
        return err("UNAUTH", "未登录或令牌失效", 401)
    if u == "denied":
        return err("DENIED", "无权访问图谱", 403)
    return ok(gmod.graph())


@app.get("/api/graph/node/{node_id}")
def api_graph_node(node_id: str, request: Request):
    """节点详情与关联边。"""
    u = current_user(request, "graph")
    if u is None:
        return err("UNAUTH", "未登录或令牌失效", 401)
    detail = gmod.node_detail(node_id)
    if not detail:
        return err("NOT_FOUND", "节点不存在", 404)
    return ok(detail)


@app.get("/api/admin/users")
def api_admin_users(request: Request):
    """用户列表（仅 admin）。"""
    u = current_user(request, "admin")
    if u is None:
        return err("UNAUTH", "未登录或令牌失效", 401)
    if u == "denied":
        return err("DENIED", "仅管理员可访问", 403)
    users = [{k: v for k, v in x.items() if k != "password"} for x in auth._load_users()]
    return ok(users)


@app.post("/api/admin/users")
def api_admin_add(request: Request, body: dict):
    """新增用户（仅 admin）。入参为用户名/口令/角色/姓名；口令加盐哈希落盘。"""
    u = current_user(request, "admin")
    if u is None:
        return err("UNAUTH", "未登录或令牌失效", 401)
    if u == "denied":
        return err("DENIED", "仅管理员可访问", 403)
    import hashlib, pathlib
    if body.get("role") not in auth.ROLE_CAPS:
        return err("BAD_ROLE", "角色必须为 admin/manager/operator/viewer")
    users = auth._load_users()
    if any(x["username"] == body.get("username") for x in users):
        return err("DUP", "用户名已存在")
    import uuid
    new = {"id": "u" + uuid.uuid4().hex[:6], "username": body["username"],
           "salt": uuid.uuid4().hex[:4], "role": body["role"], "name": body.get("name", body["username"]),
           "level": {"admin": 4, "manager": 3, "operator": 2, "viewer": 1}[body["role"]], "enabled": True}
    # 关键权限校验：口令绝不明文落盘，sha256(salt+pwd) 后写入
    new["password"] = hashlib.sha256((new["salt"] + body["password"]).encode()).hexdigest()
    users.append(new)
    (pathlib.Path(auth._USERS_FILE)).write_text(
        json.dumps({"users": users}, ensure_ascii=False, indent=2), encoding="utf-8")
    redlines.audit({"event": "user_add", "by": u["username"], "new_user": new["username"], "role": new["role"]})
    return ok({k: v for k, v in new.items() if k != "password"})


@app.post("/api/admin/users/{uid}/toggle")
def api_admin_toggle(uid: str, request: Request):
    """启用/停用用户（仅 admin）。停用后立即无法登录（verify_login 实时读文件）。"""
    u = current_user(request, "admin")
    if u is None:
        return err("UNAUTH", "未登录或令牌失效", 401)
    if u == "denied":
        return err("DENIED", "仅管理员可访问", 403)
    import pathlib
    users = auth._load_users()
    target = next((x for x in users if x["id"] == uid), None)
    if not target:
        return err("NOT_FOUND", "用户不存在", 404)
    target["enabled"] = not target.get("enabled", True)
    (pathlib.Path(auth._USERS_FILE)).write_text(
        json.dumps({"users": users}, ensure_ascii=False, indent=2), encoding="utf-8")
    redlines.audit({"event": "user_toggle", "by": u["username"], "target": target["username"],
                    "enabled": target["enabled"]})
    return ok({"id": uid, "enabled": target["enabled"]})


@app.get("/api/admin/audit")
def api_admin_audit(request: Request):
    """审计日志（仅 admin，倒序）。"""
    u = current_user(request, "admin")
    if u is None:
        return err("UNAUTH", "未登录或令牌失效", 401)
    if u == "denied":
        return err("DENIED", "仅管理员可访问", 403)
    f = pathlib.Path(redlines._AUDIT_FILE)
    logs = json.loads(f.read_text(encoding="utf-8")) if f.exists() else []
    return ok(list(reversed(logs[-200:])))


@app.get("/api/version")
def api_version():
    """版本探针：返回构建标签，用于确认线上沙箱实际运行的代码版本。"""
    return ok({"version": "v3-query-token", "build": "2026-11-19-1430"})


@app.get("/favicon.ico")
def favicon():
    """网站图标兜底：返回内联 SVG，避免控制台出现 /favicon.ico 404。"""
    from fastapi.responses import Response  # 本地导入，避免影响其他路由
    svg = ("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'>"
           "<rect width='100' height='100' rx='20' fill='#1565C0'/>"
           "<text x='50' y='70' font-size='52' text-anchor='middle' "
           "fill='white' font-family='Arial'>HG</text></svg>")
    return Response(content=svg, media_type="image/svg+xml")


@app.get("/")
def index():
    """首页 → 零外部请求的自包含单页（CSS/JS 全部内联，网关不会拦截任何静态子请求）。"""
    return FileResponse(_STATIC / "standalone.html", headers={"Cache-Control": "no-store"})


app.mount("/static", StaticFiles(directory=_STATIC), name="static")


def main():
    """启动入口：读取 config.yaml 与 PORT 环境变量（部署平台注入优先）。"""
    import uvicorn
    import yaml
    cfg = yaml.safe_load((pathlib.Path(__file__).resolve().parent.parent / "config.yaml").read_text(encoding="utf-8"))
    port = int(os.environ.get("PORT", cfg["server"]["port"]))
    uvicorn.run(app, host=cfg["server"]["host"], port=port)


if __name__ == "__main__":
    main()
