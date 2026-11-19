# -*- coding: utf-8 -*-
"""知识库与 RAG 模块：文档加载、字符级 TF-IDF 检索、LLM 回答（DeepSeek）与抽取式降级。"""

import json
import os
import pathlib
import re
import urllib.request
from collections import defaultdict

import yaml

_BASE = pathlib.Path(__file__).resolve().parent.parent
_KB_DIR = _BASE / "knowledge"
_CFG = yaml.safe_load((_BASE / "config.yaml").read_text(encoding="utf-8"))
_RAG_CFG = _CFG.get("rag", {})
_CHUNK_SIZE = int(_RAG_CFG.get("chunk_size", 400))
_TOP_K = int(_RAG_CFG.get("top_k", 3))
_MIN_SCORE = float(_RAG_CFG.get("min_score", 0.02))


def _tokenize(text: str):
    """中文分词：字符二元组（bigram）+ 英数词。入参为文本；出参为词元列表。
    选择 bigram 是因为不引第三方分词依赖（技术栈约束），且对中文检索足够有效。"""
    text = text.lower()
    words = re.findall(r"[a-z0-9]+", text)                      # 英数按词
    grams = [text[i:i + 2] for i in range(len(text) - 1) if re.match(r"[\u4e00-\u9fff]", text[i])]
    return words + grams


def load_chunks():
    """加载并分块知识库。出参为 [{"doc","title","text","n"}] 列表；目录为空时返回空列表（RAG 无语料仍可用）。"""
    chunks = []
    for p in sorted(_KB_DIR.glob("*.md")):
        title = p.stem
        body = p.read_text(encoding="utf-8")
        # 按 markdown 标题切大段，再按长度滑窗切块，保证块内语义完整
        paras = [x.strip() for x in re.split(r"\n#+\s*", body) if x.strip()]
        for para in paras:
            for i in range(0, len(para), _CHUNK_SIZE):
                piece = para[i:i + _CHUNK_SIZE]
                if len(piece) < 30:
                    continue
                chunks.append({"doc": p.name, "title": title, "text": piece, "n": len(chunks)})
    return chunks


_chunks = load_chunks()
_df = defaultdict(int)                       # 文档频率表
for c in _chunks:
    for t in set(_tokenize(c["text"])):
        _df[t] += 1
_N = max(len(_chunks), 1)


def _vec(text: str):
    """计算 TF-IDF 向量。入参为文本；出参为 {词元: 权重} 字典（L2 归一化后便于余弦相似度）。"""
    tf = defaultdict(int)
    for t in _tokenize(text):
        tf[t] += 1
    v = {t: (cnt / len(tf)) * (1 + _N) / (1 + _df.get(t, 0)) for t, cnt in tf.items()}
    norm = sum(x * x for x in v.values()) ** 0.5 or 1.0
    return {t: w / norm for t, w in v.items()}


def retrieve(question: str):
    """检索最相关片段。入参为问题文本；出参为按相似度降序的片段列表（最多 top_k，低于 min_score 剔除）。"""
    qv = _vec(question)
    scored = []
    for c in _chunks:
        cv = _chunk_vecs.get(c["n"], {})
        score = sum(w * cv.get(t, 0.0) for t, w in qv.items())
        if score >= _MIN_SCORE:
            scored.append((score, c))
    scored.sort(key=lambda x: -x[0])
    return [{"score": round(s, 4), **c} for s, c in scored[:_TOP_K]]


_chunk_vecs = {c["n"]: _vec(c["text"]) for c in _chunks}   # 预计算所有片段向量（启动时一次）


def _llm_answer(question: str, contexts):
    """调用 DeepSeek 生成回答。入参为问题与上下文片段；出参为回答文本或 None（未配置/调用失败时降级）。
    失败行为：任何异常都不抛出——返回 None 让上层走抽取式降级，保证演示永不 500。"""
    api_key = os.environ.get("LLM_API_KEY", _CFG["llm"].get("api_key", ""))
    if not api_key:
        return None
    ctx = "\n\n".join(f"[片段{i+1} · {c['doc']}] {c['text']}" for i, c in enumerate(contexts))
    prompt = (f"你是瀚川工业园能耗智能体系统的知识助手。只依据以下知识库片段回答问题，"
              f"回答末尾注明引用了哪些片段编号；知识库中没有的内容明确说'知识库未覆盖'。\n\n"
              f"知识库片段：\n{ctx}\n\n问题：{question}")
    body = json.dumps({"model": _CFG["llm"]["model"], "messages": [{"role": "user", "content": prompt}],
                       "temperature": 0.3, "max_tokens": 600}).encode()
    req = urllib.request.Request(_CFG["llm"]["base_url"], data=body, headers={
        "Content-Type": "application/json", "Authorization": f"Bearer {api_key}"})
    try:
        with urllib.request.urlopen(req, timeout=int(_CFG["llm"].get("timeout_seconds", 20))) as r:
            data = json.loads(r.read().decode())
            return data["choices"][0]["message"]["content"].strip()
    except Exception as e:
        print(f"[llm] 调用失败，降级为抽取式回答: {e}")
        return None


def _extractive_answer(question: str, contexts):
    """抽取式降级回答：直接拼装最相关片段并标注来源。出参为文本；不调用任何外部服务。"""
    if not contexts:
        return "知识库中未检索到与该问题相关的内容。可尝试询问：系统定位、数据红线、异常事件、业务流程、需求清单、角色权限等主题。"
    parts = [f"[{i+1}]（《{c['doc']}》）{c['text']}" for i, c in enumerate(contexts)]
    return "根据知识库检索结果（抽取模式，未启用 LLM）：\n\n" + "\n\n".join(parts)


def ask(question: str):
    """RAG 问答主入口。入参为问题；出参为 {answer, sources, mode} 字典。
    mode 取 llm（DeepSeek 生成）或 extract（抽取式降级），前端据此展示标签。"""
    contexts = retrieve(question)
    answer = _llm_answer(question, contexts)
    mode = "llm"
    if not answer:
        answer = _extractive_answer(question, contexts)
        mode = "extract"
    return {"answer": answer, "mode": mode,
            "sources": [{"doc": c["doc"], "title": c["title"], "score": c["score"]} for c in contexts]}


def list_docs():
    """知识库文档清单。出参为文件名与大小列表；供管理后台展示。"""
    return [{"name": p.name, "bytes": p.stat().st_size} for p in sorted(_KB_DIR.glob("*.md"))]


def add_doc(name: str, content: str):
    """新增知识文档（仅 admin/manager）。入参为文件名与正文；出参为保存后的文件名。
    失败行为：非法文件名（含路径分隔符）抛 ValueError；写入后重建索引，立即生效。"""
    safe = pathlib.Path(name).name
    if not safe.endswith(".md") or len(safe) < 4:
        raise ValueError("文件名必须以 .md 结尾")
    (_KB_DIR / safe).write_text(content, encoding="utf-8")
    rebuild()
    return safe


def rebuild():
    """重建检索索引。在知识库增删后调用；出参为片段总数。"""
    global _chunks, _chunk_vecs, _df, _N
    _chunks = load_chunks()
    _df = defaultdict(int)
    for c in _chunks:
        for t in set(_tokenize(c["text"])):
            _df[t] += 1
    _N = max(len(_chunks), 1)
    _chunk_vecs = {c["n"]: _vec(c["text"]) for c in _chunks}
    return len(_chunks)
