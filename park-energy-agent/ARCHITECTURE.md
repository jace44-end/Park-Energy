# 架构设计说明（ARCHITECTURE）

> 本文档说明系统的分层、模块划分、数据模型、接口设计与关键设计决策，对应课程评审「系统架构与设计」维度。

## 1. 架构风格：四层 + 一条红线总线

系统采用**清晰的分层架构**，自上而下四层，横切一条"数据红线总线"：

| 层 | 目录/文件 | 职责 | 不做什么 |
|---|---|---|---|
| 表现层 | `static/` | 登录、各功能视图、轨迹可视化 | 不做权限判定（仅做菜单显隐），不做业务逻辑 |
| 接口层 | `app/main.py` | REST 路由、统一响应、认证鉴权、审计入口 | 不含复杂业务算法 |
| 领域层 | `app/agent.py` `rag.py` `energy.py` `graph.py` | 多智能体协作、检索、分析、图谱 | 不直接读写前端、不绕过认证 |
| 数据层 | `data/*.json` `knowledge/*.md` | 数据替身与知识库 | 只读，不写外部系统 |
| 红线总线 | `app/redlines.py` | 所有输出必经的只读校验与转人工判定 | 不可被任何层绕过 |

**关键决策**：表现层的权限显隐（`hasCap`）只是体验优化，接口层 `current_user()` + `ROLE_CAPS` 才是最终防线；领域层所有分析输出都经 `redlines` 放行。这保证"前端被绕过也越不了权、改不了设备"。

## 2. 数据模型

- **电表（meter）**：`{id, name, type(total/branch), building, today_kwh, branch_sum_kwh, status, ratio}`。`status=ratio_error` 表示换表倍率未更新（证据 f11）。
- **知识片段（chunk）**：`{doc, title, text, n}`，由 `knowledge/*.md` 按标题 + 滑窗切块生成。
- **图谱（graph）**：`{nodes:[{id,label,...}], edges:[{from,to,...}]}`，18 节点 17 边。
- **用户（user）**：`{id, username, salt, password(sha256), role, level, enabled}`。
- **审计事件（audit）**：`{ts, event, user, biz_id, ...}`，剔除口令/令牌/密钥字段。
- **Agent 轨迹（trace）**：`{run_id, started, steps:[{seq,agent,kind,content,payload}]}`。

## 3. 接口设计（统一响应）

所有接口统一返回：
```json
{ "ok": true, "data": ..., "error": null }
{ "ok": false, "data": null, "error": { "code": "...", "msg": "..." } }
```

核心端点：

| 方法 | 路径 | 说明 | 权限 |
|---|---|---|---|
| POST | `/api/auth/login` `/api/auth/signin` | 登录（双别名） | 公开 |
| GET | `/api/energy/overview` | 能耗总览 + KPI + 分总表差异 | overview |
| GET | `/api/energy/meters` | 电表清单 | anomaly |
| POST | `/api/energy/analyze` | 单电表异常分析（只读） | analyze |
| **POST** | **`/api/agent/diagnose`** | **多智能体协同诊断 + ReAct 轨迹** | **agent** |
| **GET** | **`/api/agent/tools`** | **工具注册表** | **agent** |
| POST | `/api/rag/ask` | RAG 问答 | rag |
| GET/POST | `/api/kb/docs` | 知识库列表/新增 | kb_read / kb_write |
| GET | `/api/graph` `/api/graph/node/{id}` | 图谱与节点详情 | graph |
| GET/POST | `/api/admin/users` | 用户管理 | admin |
| POST | `/api/admin/users/{uid}/toggle` | 启用/停用用户 | admin |
| GET | `/api/admin/audit` | 审计日志 | admin |
| GET | `/api/version` | 版本探针 | 公开 |

**网关兼容设计**：部署网关会改写 `Authorization` 头，故 `current_user()` 依次尝试 Authorization / X-Auth-Token / query token 三个来源；前端请求三者都带，杜绝 401 误判。

## 4. 多智能体工作流设计

编排器根据意图识别结果规划工具调用序列：

```
用户问题 → 意图识别(anomaly/redline/graph/qa)
        → Orchestrator 生成 plan
        → 逐个工具：Thought → Action(真实调用) → Observation
        → 组装异常视图 → SafetyAgent 终审(红线 + 转人工)
        → 结论(LLM 可选) → 完整 trace 返回前端回放
```

**为何不自研调度框架而手写**：技术栈约束要求不引入未要求的中间件；手写 200 行的 `Trace` + 工具注册表即可满足"真实调用 + 可回放"，且完全可控、可注释、可审计。

## 5. 安全设计

- **认证**：HMAC 签名令牌（base64 payload + HMAC-SHA256），12 小时有效期，签名不符/过期一律拒绝。
- **口令**：`sha256(salt + password)` 落盘，恒定时比较 `hmac.compare_digest`。
- **越权**：fail-closed，未知角色/未知能力一律 False。
- **红线**：白名单机制，不在白名单的动作（控制/计费）直接拒绝。
- **审计**：敏感字段显式剔除；写失败静默降级不阻塞业务。

## 6. 可复现性

- `requirements.txt` 锁定依赖范围；`启动.bat` 一键启动；`自测脚本.py` 12 项 + Agent 专项 10 项断言；
- 首页构建为自包含单页（`build_standalone.py`），零 `/static/` 外链，规避网关静态资源拦截；
- 所有配置集中在 `config.yaml`，密钥/地址支持环境变量覆盖。
