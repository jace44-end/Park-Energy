# -*- coding: utf-8 -*-
"""认证与会话模块：登录校验、HMAC 令牌签发/验证、角色权限判定。"""

import hashlib
import hmac
import base64
import json
import time
import pathlib

import yaml

_BASE = pathlib.Path(__file__).resolve().parent.parent      # 项目根目录
_USERS_FILE = _BASE / "data" / "users.json"
_CFG = yaml.safe_load((_BASE / "config.yaml").read_text(encoding="utf-8"))


def _load_users():
    """读取用户表。入参无；出参为用户字典列表；文件缺失或损坏时返回空列表（fail-closed，拒绝一切登录）。"""
    try:
        return json.loads(_USERS_FILE.read_text(encoding="utf-8"))["users"]
    except Exception:
        return []


def _secret():
    """获取签名密钥。出参为字符串；环境变量 HGEN_SECRET 优先，其次 config.yaml。"""
    import os
    return os.environ.get("HGEN_SECRET", _CFG["auth"]["secret"])


def verify_login(username: str, password: str):
    """校验用户名口令。入参为用户名与明文口令；出参为用户字典或 None（未通过）。
    失败行为：用户不存在/被禁用/口令不符均统一返回 None，不区分原因，避免账号枚举。"""
    for u in _load_users():
        if u["username"] != username:
            continue
        if not u.get("enabled", False):
            return None
        digest = hashlib.sha256((u["salt"] + password).encode()).hexdigest()
        # 关键权限校验：只有哈希完全一致才放行；比较用 hmac.compare_digest 防时序侧信道
        if hmac.compare_digest(digest, u["password"]):
            return u
    return None


def issue_token(user: dict) -> str:
    """签发访问令牌。入参为通过校验的用户字典；出参为 base64(payload).base64(sig) 形式字符串。"""
    now = int(time.time())
    ttl = int(_CFG["auth"]["token_ttl_hours"]) * 3600
    payload = {"uid": user["id"], "username": user["username"], "role": user["role"],
               "name": user["name"], "level": user["level"], "exp": now + ttl}
    body = base64.urlsafe_b64encode(json.dumps(payload, ensure_ascii=False).encode()).decode()
    sig = base64.urlsafe_b64encode(
        hmac.new(_secret().encode(), body.encode(), hashlib.sha256).digest()).decode()
    return f"{body}.{sig}"


def check_token(token: str):
    """验证令牌。入参为令牌字符串；出参为 payload 字典或 None（无效/过期/被篡改）。"""
    if not token or token.count(".") != 1:
        return None
    try:
        body, sig = token.split(".")
        expect = base64.urlsafe_b64encode(
            hmac.new(_secret().encode(), body.encode(), hashlib.sha256).digest()).decode()
        if not hmac.compare_digest(sig, expect):     # 签名不符 = 被篡改，直接拒绝
            return None
        payload = json.loads(base64.urlsafe_b64decode(body.encode()))
        if payload.get("exp", 0) < int(time.time()):  # 过期令牌一律拒绝
            return None
        return payload
    except Exception:
        return None


# 各角色允许访问的能力集合；viewer 只读概览与图谱（分层权限核心表）
ROLE_CAPS = {
    "admin":   {"overview", "anomaly", "analyze", "rag", "kb_read", "kb_write", "graph", "admin", "agent"},
    "manager": {"overview", "anomaly", "analyze", "rag", "kb_read", "kb_write", "graph", "agent"},
    "operator": {"overview", "anomaly", "analyze", "rag", "kb_read", "graph", "agent"},
    "viewer":  {"overview", "graph", "kb_read"},   # 访客不含 agent：分层权限演示点
}


def has_cap(role: str, cap: str) -> bool:
    """判断角色是否具备某能力。入参为角色名与能力名；出参为布尔。未知角色一律 False（fail-closed）。"""
    return cap in ROLE_CAPS.get(role, set())
