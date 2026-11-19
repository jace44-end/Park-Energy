# -*- coding: utf-8 -*-
"""知识图谱模块：读取 data/graph.json，供 Wiki 页可视化与节点详情查询。"""

import json
import pathlib

_BASE = pathlib.Path(__file__).resolve().parent.parent
_GRAPH_FILE = _BASE / "data" / "graph.json"


def graph():
    """读取知识图谱。出参为 {nodes, edges}；文件损坏时返回空图（前端显示占位）。"""
    try:
        return json.loads(_GRAPH_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"nodes": [], "edges": []}


def node_detail(node_id: str):
    """查询单节点详情及其关联边。入参为节点 id；出参为 {node, edges} 或 None（不存在）。"""
    g = graph()
    node = next((n for n in g["nodes"] if n["id"] == node_id), None)
    if not node:
        return None
    related = [e for e in g["edges"] if e["from"] == node_id or e["to"] == node_id]
    return {"node": node, "edges": related}
