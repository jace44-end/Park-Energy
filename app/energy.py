# -*- coding: utf-8 -*-
"""能耗数据模块：只读三套系统的替身数据，提供总览、异常清单与异常分析。"""

import json
import pathlib

import redlines   # 复用数据红线模块的转人工判定（红线⑤）

_BASE = pathlib.Path(__file__).resolve().parent.parent
_ENERGY_FILE = _BASE / "data" / "energy.json"


def _load():
    """读取消耗数据替身。出参为字典；文件缺失时返回空结构（不抛异常，保证接口不 500）。"""
    try:
        return json.loads(_ENERGY_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"meters": [], "buildings": [], "hourly_load": [], "monthly_kpi": {}, "update_interval_minutes": 15}


def overview():
    """能耗总览。出参包含 KPI、建筑、分总表差异清单与 24 小时负荷曲线数据。"""
    d = _load()
    diffs = []
    # 分总表比对：branch_sum 与总表读数差异超 1% 即记为差异（对应验收口径：账实差异<1%）
    for m in d.get("meters", []):
        if m.get("type") == "total" and m.get("branch_sum_kwh") is not None:
            total = m["today_kwh"]
            diff_pct = abs(total - m["branch_sum_kwh"]) / max(total, 1) * 100
            diffs.append({"meter": m["id"], "name": m["name"], "total_kwh": total,
                          "branch_sum_kwh": m["branch_sum_kwh"], "diff_pct": round(diff_pct, 2),
                          "within_1pct": diff_pct < 1.0})
    return {"kpi": d.get("monthly_kpi", {}), "buildings": d.get("buildings", []),
            "diffs": diffs, "hourly_load": d.get("hourly_load", []),
            "update_interval_minutes": d.get("update_interval_minutes", 15),
            "updated_at": d.get("updated_at", "")}


def meters():
    """电表清单。出参为电表列表；含状态字段（normal / ratio_error）。"""
    return _load().get("meters", [])


def analyze(meter_id: str):
    """异常分析（只读辅助定位）。入参为电表编号；出参为分析结果字典。
    失败行为：找不到电表返回 None；分析永远只给建议不给控制指令（红线①②）。
    分析逻辑：总分表差、倍率异常、归属不明 → 组装结论 + 证据引用 + 置信度 + 转人工判定。"""
    m = next((x for x in meters() if x["id"] == meter_id), None)
    if not m:
        return None
    flags, evidence, conf = [], [], 0.9
    conclusion = ""
    # 规则一：倍率异常（对应证据 f11 的换表倍率未更新事件）
    if m.get("status") == "ratio_error":
        flags.append("meter_missing")
        evidence.append("f11 换表后倍率未更新，电耗被放大十倍")
        conclusion = f"{m['name']} 读数与分表合计严重偏离，疑似换表后倍率({m.get('ratio')})未同步更新，属表计参数问题而非设备真超耗。"
        conf = 0.85
    # 规则二：总分表差异超 1%
    elif m.get("type") == "total" and m.get("branch_sum_kwh") is not None:
        diff_pct = abs(m["today_kwh"] - m["branch_sum_kwh"]) / max(m["today_kwh"], 1) * 100
        if diff_pct >= 1.0:
            flags.append("version_conflict")
            evidence.append(f"f10 总分表读数对不上，差异 {diff_pct:.1f}%")
            conclusion = f"{m['name']} 总分表差异 {diff_pct:.1f}%，超过 1% 验收线，需先核对倍率、回路归属与生效时间。"
            conf = 0.7
        else:
            conclusion = f"{m['name']} 总分表差异 {diff_pct:.2f}%，在 1% 验收线内，暂无异常。"
    # 规则三：分表无异常
    else:
        conclusion = f"{m['name']} 今日 {m['today_kwh']} kWh，曲线平稳，未见异常。"
    if m.get("type") == "branch" and m.get("building") == "P1":
        evidence.append("f14 归属说明留便签不随单据交接，空调/生产归属需人工确认")
        conf = min(conf, 0.65)   # 归属不明压低置信度
    result = {"meter": m, "conclusion": conclusion, "evidence": evidence,
              "confidence": conf, "flags": flags,
              "action": "仅输出建议；执行控制类操作请联系值班流程，系统只读（红线①②）",
              "manual_required": False, "manual_reason": "", "handler": "", "handled_at": ""}
    # 关键安全审查：转人工判定必须在返回前完成并写入留痕字段（红线⑤）
    manual, reason = redlines.needs_manual(result)
    result["manual_required"], result["manual_reason"] = manual, reason
    if manual:
        result["handler"] = "唐映秋（节能项目专员）核对" if "meter_missing" in flags else "秦芮（计量数据工程师）核对"
        result["handled_at"] = "待确认"
    return result
