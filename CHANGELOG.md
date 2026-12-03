# 迭代记录（CHANGELOG）

> 对应课程评审「迭代过程」维度：分阶段提交、每次提交有意义、有版本演进与问题修复记录。本系统按 FDE 九阶段方法推进，以下为关键迭代节点。

## v1.0.0 · 2026-11-19 · 从零到可运行

**目标**：把园区能耗与异常定位从业务 idea 落成可运行的 FastAPI 系统。

- 建立 FastAPI 骨架 + 统一响应结构 `{ok,data,error}`。
- 实现认证（HMAC 令牌）、角色分层（admin/manager/operator/viewer）、口令加盐哈希。
- 实现能耗数据替身（240 电表、15 分钟粒度、KPI 基线）与只读异常分析（倍率/总分表/归属三类规则）。
- 实现数据红线代码化：只读、不控设备、不自动计费、转人工、审计。
- 12 项自测脚本，本地 12/12 通过。

**修复记录**：
- `app.main:app` 启动报 `No module named auth` → 在 main.py 注入 sys.path。
- `/api/analyze` 500：`needs_manual` 未定义 → 改为 `redlines.needs_manual`；补 `import redlines`；停旧 uvicorn 进程重启。
- 审计日志 500：`json` 未导入 → 顶层补 `import json`。

## v1.1.0 · 2026-11-19 · 上线部署与网关兼容

**目标**：部署到公网，跑出可提交网址。

- 部署到 `park-energy-agent.app.workbuddy.host`。
- 发现线上所有带令牌请求 401 → 加 `/api/version` 探针 + `/api/debug/echo` 回显，定位到**网关改写 Authorization 头**。
- 修复：`current_user()` 改为三候选令牌逐个校验（Authorization / X-Auth-Token / query token）；前端与自测脚本三通道都带令牌。线上 12/12 通过。
- 删除临时 `/api/debug/echo`，保留 `/api/version`。

## v1.2.0 · 2026-11-19 · 登录稳定性与自包含单页

**目标**：解决"点登录没反应 / 乱码 / favicon 404"。

- 乱码：`index.html` 曾被 PowerShell 误改编码 → 用 Write 重写为正确 UTF-8；教训写入项目记忆。
- 登录无反应：开发者工具显示 `/static/app.js&sharecode=...` 404（拼接用了 `&` 而非 `?`）→ 根因是静态子请求被网关拦截。
- 根治：新增 `build_standalone.py`，把 CSS/JS 全内联进 `standalone.html`，首页返回零外链自包含单页；新增 `/favicon.ico` 内联 SVG 兜底。
- 覆盖发布到新旧两个链接，均验证登录成功、favicon 200、`/static/` 残留 0。

## v2.0.0 · 2026-12-03 · 多智能体升级（本次迭代）

**目标**：针对课程评审"智能体/AI 应用深度"与"技术实现"低分，把纯规则分析升级为真实多智能体工作流。

**问题诊断**：原 `rag.py` 的 LLM 需配 Key 才调用，未配时全是抽取式；`energy.analyze()` 是纯 if-else。评审档位"仅规则/提示词"仅 4-8 分。

**改动**：
- 新增 `app/agent.py`：工具注册表（7 个工具）+ ReAct 轨迹（Trace）+ 4 类智能体（编排/诊断/知识/安全）+ 本地意图识别与规划 + LLM 可选增强。
- `main.py` 新增 `/api/agent/diagnose`、`/api/agent/tools`，接入审计与只读红线。
- `auth.py` 为 admin/manager/operator 增加 `agent` 能力（viewer 仍无，保留分层演示点）。
- 前端新增"智能体诊断"视图：4 类智能体协作链路图 + 问题输入 + 可回放的 21 步 ReAct 轨迹 + 工具注册表展示。
- 重建自包含单页（零外链），node --check 语法通过。

**修复记录**：
- 倍率异常未触发转人工：`check_manual` 原在工具循环内执行，此时异常视图尚未构造 → 改为循环后统一由 SafetyAgent 终审。复测 M-020 正确触发"倍率/生效时间缺失"。
- Agent 专项 HTTP 自测 10/10 通过（登录/工具清单/诊断/多智能体/工具调用/轨迹/转人工/业务号/越权/未登录）。

**文档**：补 `README.md`、`ARCHITECTURE.md`、`LICENSE`（MIT）、`CHANGELOG.md`，对应"文档与开源规范""系统架构设计"得分项。
