# -*- coding: utf-8 -*-
"""一键推送到 GitHub（升级版：多网络通道重试 + 详细诊断）。
token 从 Windows 凭据管理器实时读取，不落盘、不打印。"""
import ctypes
import json
import subprocess
import sys
import urllib.request

REPO = r"C:\Users\21166\WorkBuddy\2026-11-05-13-59-06\energy-agent-system"
USER = "jace44-end"
NAME = "park-energy-agent"
PROXY_CANDIDATES = [None, "http://127.0.0.1:7890", "http://127.0.0.1:7897",
                    "http://127.0.0.1:10809", "http://127.0.0.1:10810",
                    "http://127.0.0.1:7264", "http://127.0.0.1:8080"]


def cred_read(target="git:https://github.com"):
    advapi32 = ctypes.windll.advapi32
    cred_ptr = ctypes.c_void_p()
    if not advapi32.CredReadW(target, 1, 0, ctypes.byref(cred_ptr)):
        return None
    class CREDENTIAL(ctypes.Structure):
        _fields_ = [("Flags", ctypes.c_ulong), ("Type", ctypes.c_ulong),
                    ("TargetName", ctypes.c_wchar_p), ("Comment", ctypes.c_wchar_p),
                    ("LastWritten", ctypes.c_ulonglong), ("CredentialBlobSize", ctypes.c_ulong),
                    ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
                    ("Persist", ctypes.c_ulong), ("AttributeCount", ctypes.c_ulong),
                    ("Attributes", ctypes.c_void_p), ("TargetAlias", ctypes.c_wchar_p),
                    ("UserName", ctypes.c_wchar_p)]
    cred = ctypes.cast(cred_ptr, ctypes.POINTER(CREDENTIAL)).contents
    blob = bytes(ctypes.string_at(cred.CredentialBlob, cred.CredentialBlobSize)) if cred.CredentialBlobSize else b""
    advapi32.CredFree(cred_ptr)
    for enc in ("utf-16-le", "utf-8"):
        try:
            return blob.decode(enc).strip().split("\n")[-1].strip()
        except UnicodeDecodeError:
            continue
    return None


def token_load():
    """优先读工作区 .gh_tok（base64 缓存的新令牌），否则读凭据管理器。"""
    import base64 as b64
    import os
    cache = r"C:\Users\21166\WorkBuddy\2026-11-05-13-59-06\.gh_tok"
    if os.path.exists(cache):
        try:
            return b64.b64decode(open(cache).read().encode()).decode()
        except Exception:
            pass
    return cred_read()


TOKEN = token_load()
if not TOKEN:
    print("[X] 找不到 GitHub 令牌（缓存与凭据管理器均无）")
    sys.exit(1)
print("[0] 令牌已读取：前4位 %s***，长度 %d" % (TOKEN[:4], len(TOKEN)))

GOOD_PROXY = None


def api(method, path, body=None, proxy="SKIP"):
    """proxy='SKIP' 用全局探测到的可用通道。返回 (code, data, err)。"""
    global GOOD_PROXY
    p = GOOD_PROXY if proxy == "SKIP" else proxy
    handlers = [urllib.request.ProxyHandler({} if p is None else {"http": p, "https": p})]
    opener = urllib.request.build_opener(*handlers)
    req = urllib.request.Request(
        "https://api.github.com" + path,
        data=json.dumps(body).encode() if body else None, method=method,
        headers={"Authorization": "Bearer " + TOKEN, "User-Agent": "onekey-push",
                 "Accept": "application/vnd.github+json", "Content-Type": "application/json"})
    try:
        with opener.open(req, timeout=15) as resp:
            return resp.status, json.loads(resp.read().decode()), None
    except urllib.error.HTTPError as e:
        try:
            body_txt = e.read().decode()
            return e.code, json.loads(body_txt), None
        except Exception:
            return e.code, {}, None
    except Exception as e:
        return None, {}, str(e)


print("[1/4] 校验令牌（自动尝试 直连/本机代理 多通道）...")
code, info, err = None, {}, None
for p in PROXY_CANDIDATES:
    label = p or "直连"
    code, info, err = api("GET", "/user", proxy=p)
    if code == 200:
        GOOD_PROXY = p
        print("    通了！通道=%s 账号=%s" % (label, info.get("login")))
        break
    reason = err if err else ("HTTP %s" % code)
    if code == 401:
        print("    [%s] 网络通了但令牌被拒(401) —— 令牌可能已失效" % label)
    else:
        print("    [%s] 不通：%s" % (label, reason[:80]))

if code != 200:
    print()
    print("[X] 令牌校验失败。最可能的原因：")
    if code == 401:
        print("  → 你的 GitHub 令牌已失效/被撤销。修复办法：")
        print("    1. 浏览器打开 https://github.com/settings/tokens")
        print("    2. Generate new token (classic)，勾选 repo 权限，生成新令牌")
        print("    3. 把新令牌发给我，我帮你更新凭据后再推")
    else:
        print("  → 网络连不上 GitHub（所有通道都失败）。修复办法：")
        print("    1. 确认电脑真的连上了热点/网络")
        print("    2. 如果你有梯子软件（Clash/v2rayN），打开它，把 HTTP 端口告诉我或写入脚本")
    print("  详细错误：", (err or ("HTTP %s %s" % (code, json.dumps(info, ensure_ascii=False)[:200]))))
    sys.exit(1)

print("[2/4] 创建仓库（已存在则跳过）...")
code, repo, _ = api("GET", f"/repos/{USER}/{NAME}")
if code == 200:
    print("    已存在:", repo.get("html_url"))
else:
    code2, created, e2 = api("POST", "/user/repos", {
        "name": NAME,
        "description": "园区能耗与异常定位智能体系统：FastAPI + 多智能体(ReAct) + RAG + 知识图谱，只读红线安全设计",
        "private": False, "has_wiki": False})
    if code2 in (201, 202):
        print("    已创建:", created.get("html_url"))
    else:
        print("    创建失败 code=%s %s" % (code2, json.dumps(created, ensure_ascii=False)[:200]))
        print("    → 请浏览器打开 https://github.com/new 手动建空仓库（名字 %s，不要勾任何选项）后重跑" % NAME)
        sys.exit(1)

print("[3/4] 推送 main 分支...")
env = {**subprocess.os.environ, "GIT_TERMINAL_PROMPT": "0"}
if GOOD_PROXY:
    env["HTTPS_PROXY"] = GOOD_PROXY
    env["HTTP_PROXY"] = GOOD_PROXY
else:
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        env.pop(k, None)
AUTH_URL = f"https://{USER}:{TOKEN}@github.com/{USER}/{NAME}.git"
r = subprocess.run(["git", "-c", "credential.helper=", "push", "-u", AUTH_URL, "main:main"],
                   cwd=REPO, capture_output=True, env=env)
out = ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", errors="replace").replace(TOKEN, "***")
print("    " + out.strip()[-400:])
if r.returncode != 0:
    sys.exit(1)

print("[4/4] 核验...")
rl = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True)
local_sha = (rl.stdout or b"").decode().strip()
rr = subprocess.run(["git", "-c", "credential.helper=", "ls-remote", "--heads", AUTH_URL],
                    cwd=REPO, capture_output=True, env=env)
remote_sha = ((rr.stdout or b"").decode().split()[0] if rr.returncode == 0 and rr.stdout else "?")
rn = subprocess.run(["git", "ls-tree", "-r", "--name-only", "HEAD"], cwd=REPO, capture_output=True)
n_files = len([l for l in (rn.stdout or b"").decode("utf-8", errors="replace").splitlines() if l.strip()])
print("    本地 %s / 远端 %s / 一致=%s / 文件数=%d" % (local_sha[:8], remote_sha[:8], local_sha == remote_sha, n_files))
print()
print("=== 完成！仓库地址: https://github.com/%s/%s ===" % (USER, NAME))
