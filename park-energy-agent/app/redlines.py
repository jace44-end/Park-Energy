# -*- coding: utf-8 -*-
"""数据红线模块：把八条硬约束落成代码级校验，所有分析输出必须经过本模块放行。"""

import hashlib
import json
import time
import pathlib
import yaml

_BASE = pathlib.Path(__file__).resolve().parent.parent
_CFG = yaml.safe_load((_BASE / "config.yaml").read_text(encoding="utf-8"))
_AUDIT_FILE = _BASE / "data" / "audit.json"


def check_readonly(action: str):
    """只读红线（红线①②）：任何"控制类/计费类"动作一律拒绝。
    入参为动作名；出参为 (允许: bool, 理由: str)。这是白名单机制——不在白名单即拒绝。"""
    allowed = {"overview", "analyze", "rag_ask", "kb_read", "kb_write", "graph", "admin"}  # 系统全部能力均为只读或纯信息操作
    if action in allowed:
        return True, "只读能力，放行"
    # 关键安全审查：设备控制/自动计费类动词直接拦截，永远不可能在白名单里
    return False, f"数据红线拦截：动作 [{action}] 属于设备控制或计费类，系统只读不控（红线①②）"


def needs_manual(anomaly: dict):
    """转人工判定（红线⑤）：命中四类情形之一即必须转人工并留痕。
    入参为异常字典（含 flags 列表）；出参为 (是否转人工: bool, 触发原因: str)。"""
    reason_map = {
        "meter_missing": "倍率/生效时间缺失",
        "no_evidence": "资料无依据",
        "version_conflict": "版本冲突",
        "system_down": "系统不可用",
    }
    for f in anomaly.get("flags", []):
        if f in reason_map:
            return True, reason_map[f]
    # 低置信度同样转人工：置信度低于阈值时系统不擅自下结论
    if anomaly.get("confidence", 1.0) < 0.6:
        return True, "低置信度（<0.6），建议不可直接采信"
    return False, ""


def audit(event: dict):
    """写审计日志（红线⑦）：记录业务编号、动作、操作人、触发原因，绝不记录口令类字段。
    入参为事件字典；出参无。写失败时静默跳过（审计不可用不应阻塞业务，但会打印警告）。"""
    event = dict(event)
    event["ts"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    for k in ("password", "token", "secret"):      # 显式剔除敏感字段，防止误写入审计
        event.pop(k, None)
    try:
        logs = json.loads(_AUDIT_FILE.read_text(encoding="utf-8")) if _AUDIT_FILE.exists() else []
        logs.append(event)
        _AUDIT_FILE.write_text(json.dumps(logs, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        print(f"[audit] 写审计日志失败: {e}")


def biz_id(prefix="HG") -> str:
    """生成业务编号（审计链起点）。出参为 前缀-日期-短哈希 形式的字符串。"""
    raw = f"{time.time()}{id(anomaly_frame())}".encode()
    return f"{prefix}-{time.strftime('%Y%m%d')}-{hashlib.sha1(raw).hexdigest()[:6].upper()}"


def anomaly_frame():
    """占位对象，仅用于生成稳定哈希原料；无业务含义。"""
    return {"_": 0}
