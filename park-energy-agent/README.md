# 园区能耗与异常定位智能体系统

> 一个面向制造业园区的**只读能耗分析多智能体系统**。把 EMS、智能电表网关、物业计费三套独立系统的能耗数据，通过 RAG 知识库、知识图谱与多智能体协作，辅助完成"总分表核对 → 异常定位 → 转人工确认"的闭环。**系统只读，不控设备、不自动计费、不触碰安全负荷。**

---

## 一、业务背景（为什么做）

| 现状痛点 | 证据编号 | 目标 |
|---|---|---|
| 单位产出电耗同比 +14% | f00 | 降到 -8% |
| 异常定位平均 3 天 | f00 | 缩短到半天 |
| 月底人工核对 4 人天 | f12 | 自动核对，账实差异 < 1% |
| 总分表对不上、归属不清 | f10 / f14 | 辅助定位 + 强制转人工 |
| 换表倍率未更新导致电耗放大十倍 | f11 | 规则识别 + 证据引用 |

---

## 二、系统架构

![分层架构图](docs/architecture.svg)

<details>
<summary>文字版架构图（点击展开）</summary>

```
┌─────────────────────────────────────────────────────────────┐
│  前端（自包含单页 standalone.html，零 /static 外链）        │
│  登录 · 能耗总览 · 智能体诊断 · 异常分析 · RAG问答 · 知识库 · 图谱 · 管理 │
└──────────────────────────┬──────────────────────────────────┘
                           │ HTTP/JSON（统一响应 {ok,data,error}）
┌──────────────────────────▼──────────────────────────────────┐
│  FastAPI 应用层（app/main.py）                               │
│  认证鉴权(HMAC) · 角色能力(ROLE_CAPS) · 统一响应 · 审计日志   │
└──────┬──────────────┬──────────────┬──────────────┬─────────┘
       │              │              │              │
┌──────▼──────┐ ┌──────▼──────┐ ┌─────▼───────┐ ┌────▼────────┐
│ 多智能体引擎 │ │ RAG/LLM 模块 │ │ 能耗数据模块 │ │ 知识图谱模块 │
│ agent.py    │ │ rag.py      │ │ energy.py   │ │ graph.py    │
│ 编排/诊断/  │ │ TF-IDF检索  │ │ 总览/分析   │ │ 节点/边查询 │
│ 知识/安全   │ │ +LLM可选增强│ │             │ │             │
│ 4类Agent    │ │             │ │             │ │             │
│ 7个工具     │ │             │ │             │ │             │
└──────┬──────┘ └──────┬──────┘ └─────┬───────┘ └────┬────────┘
       └───────────────┴──────────────┴───────────────┘
                           │
┌──────────────────────────▼──────────────────────────────────┐
│  数据层（替身，可替换为真实 EMS/网关/计费接口）              │
│  data/energy.json · data/graph.json · data/users.json        │
│  knowledge/*.md（RAG 知识库）· data/audit.json（审计日志）    │
└─────────────────────────────────────────────────────────────┘
```

**分层原则**：前端只做展示与权限显隐，后端做最终权限防线与红线校验，数据层全部只读。任何"控制/计费"类动作在 `redlines.check_readonly()` 白名单外，一律拒绝。

</details>

详细的分层职责、数据模型、接口设计见 [`ARCHITECTURE.md`](ARCHITECTURE.md)。

---

## 三、多智能体协作（核心 AI 能力）

![多智能体工作流](docs/agent-flow.svg)

![业务闭环](docs/business-flow.svg)

系统不是简单的 if-else 规则，而是一个**真实执行、可回放**的多智能体工作流：

| 智能体 | 职责 | 调用的工具 |
|---|---|---|
| **Orchestrator** 编排器 | 意图识别、任务规划、结果汇总 | — |
| **DiagnosticAgent** 诊断 | 查电表读数、负荷曲线、KPI | `get_meter_reading` `get_hourly_load` `get_overview_kpi` |
| **KnowledgeAgent** 知识 | RAG 检索证据、查知识图谱 | `search_knowledge` `lookup_graph` |
| **SafetyAgent** 安全 | 只读红线校验、转人工终审 | `check_redline` `check_manual` |

**ReAct 轨迹**：每一步记录 `Thought → Action → Observation → Conclusion`，前端可完整回放 21 步执行链路（示例："分析 M-020 电耗异常"）。工具调用、多智能体协作全程真实执行；配置 `LLM_API_KEY` 后由 LLM 生成自然语言结论，未配置时用本地确定性推理兜底，但工具链不打折。

---

## 四、数据红线（八条硬约束，代码级落实）

1. 只读：不写 EMS / 网关 / 计费系统
2. 不控设备：一切控制类动词被 `check_readonly()` 白名单拦截
3. 不自动计费：账单只核对、不生成
4. 签核留空：`signer=null`，最终确认须具名责任人（红线④）
5. 强制转人工：倍率缺失 / 无依据 / 版本冲突 / 系统不可用 / 低置信度（红线⑤）
6. 数据新鲜度：超过 15 分钟标"待刷新"
7. 全程审计：业务编号 + 操作人 + 触发原因，绝不记录口令
8. 失败降级：LLM/审计异常不阻塞业务

---

## 五、角色与权限（分层）

| 角色 | 能力 |
|---|---|
| admin（SaaS管理员） | 全部，含用户管理、知识库写入、Agent 诊断 |
| manager | 分析、RAG、知识库写入、Agent 诊断 |
| operator | 分析、RAG、Agent 诊断、知识库只读 |
| viewer（访客） | 仅总览、图谱、知识库只读（**无 Agent / 分析权限**） |

演示账号：`admin` / `guminglan` / `linyizhou` / `tangyingqiu` / `guest`，口令统一 `demo123`。

---

## 六、技术栈与约束

- **后端**：FastAPI + Uvicorn + PyYAML（标准库 urllib 调 LLM，无额外 SDK）
- **前端**：原生 HTML/CSS/JS，无框架；构建为自包含单页
- **检索**：中文 bigram + 英数词元的 TF-IDF（不引第三方分词/向量库）
- **LLM**：DeepSeek OpenAI-compatible API，可选，未配置自动降级
- **Agent**：自研多智能体引擎（**未引入 LangChain/AutoGen 等第三方框架**）
- **配置**：所有可变参数集中在 `config.yaml`

---

## 七、快速开始

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. 本地启动（Windows 双击 启动.bat，或命令行）
python -m uvicorn app.main:app --port 8000

# 3. 自测（12 项基础 + Agent 专项）
python 自测脚本.py

# 4. 打开浏览器
http://localhost:8000   # 用 admin / demo123 登录

# 可选：启用真 LLM（否则 RAG 走抽取式、Agent 走本地推理）
set LLM_API_KEY=sk-你的密钥   # Windows
```

> 生产部署由平台注入 `PORT` 环境变量；`HGEN_SECRET` 可覆盖签名密钥，`LLM_BASE_URL` 可覆盖模型地址。

---

## 八、在线演示

- 稳定版：`https://park-energy-stable.app.workbuddy.host/?sharecode=Q5BW4IELNX`
- 备用版：`https://park-energy-agent.app.workbuddy.host/?sharecode=KCC2ARHVHT`

---

## 九、目录结构

```
energy-agent-system/
├── app/
│   ├── main.py        # FastAPI 主入口、全部 REST API
│   ├── agent.py       # 多智能体引擎（编排/诊断/知识/安全 + 工具注册表 + ReAct轨迹）
│   ├── auth.py        # 认证、令牌、角色能力表
│   ├── energy.py      # 能耗数据与异常分析
│   ├── rag.py         # RAG 检索 + LLM 可选增强
│   ├── graph.py       # 知识图谱
│   └── redlines.py    # 数据红线代码化
├── data/              # 数据替身（energy/graph/users/audit）
├── knowledge/         # RAG 知识库 Markdown
├── static/            # 前端（index/style/app + 自包含 standalone）
├── docs/              # 架构图（分层架构 / 多智能体流程 / 业务闭环）
├── config.yaml        # 全局配置
├── requirements.txt   # 依赖
├── 启动.bat            # 一键启动
├── 自测脚本.py          # 12 项自测
├── build_standalone.py # 构建自包含单页
├── README.md / ARCHITECTURE.md / CHANGELOG.md / LICENSE
```
