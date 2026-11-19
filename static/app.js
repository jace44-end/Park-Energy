/* 园区能耗与异常定位智能体系统 · 前端逻辑（原生 JS，无框架） */
const $ = (id) => document.getElementById(id);

/* 与后端 auth.ROLE_CAPS 对应的前端菜单显隐表（分层权限） */
const MENUS = [
  { id: "overview", cap: "overview", label: "能耗总览", icon: "▦" },
  { id: "agent",    cap: "agent",    label: "智能体诊断", icon: "✧" },
  { id: "analyze",  cap: "analyze",  label: "异常分析", icon: "◈" },
  { id: "rag",      cap: "rag",      label: "知识库问答", icon: "✦" },
  { id: "kb",       cap: "kb_read",  label: "知识库管理", icon: "▤" },
  { id: "graph",    cap: "graph",    label: "知识图谱 Wiki", icon: "◉" },
  { id: "admin",    cap: "admin",    label: "管理后台", icon: "⚙" },
];

let STATE = { token: "", user: null };
// 从当前页面 URL 提取 sharecode（网关访问码）；后续所有请求显式携带，不依赖网关 Cookie
const SHARECODE = new URLSearchParams(location.search).get("sharecode") || "";
function withShare(path) {
  /** 给任意接口路径附加 sharecode 参数；已有 query 时用 & 连接。 */
  return SHARECODE ? path + (path.includes("?") ? "&" : "?") + "sharecode=" + encodeURIComponent(SHARECODE) : path;
}

/* ---------- 通用工具 ---------- */
async function api(path, method = "GET", body = null) {
  /** 统一请求封装：带令牌、解析统一响应结构；失败时抛出后端 msg。
      401 时自动清会话回登录页（解决失效令牌卡死在"加载中"的问题）。 */
  // 网关兼容：请求头可能被剥离，令牌同时走 query 参数兜底
  let url = path;                                                      // 基础路径
  if (STATE.token) url += (url.includes("?") ? "&" : "?") + "token=" + encodeURIComponent(STATE.token);  // 令牌兜底
  url = withShare(url);                                                // 访问码兜底：不依赖网关 Cookie
  const opt = { method, headers: { Authorization: "Bearer " + STATE.token,
                                   "X-Auth-Token": STATE.token } };  // 双头兼容：部分网关会剥离 Authorization
  if (body) { opt.headers["Content-Type"] = "application/json"; opt.body = JSON.stringify(body); }
  const r = await fetch(url, opt);
  let j;
  try { j = await r.json(); }                                       // 正常情况：后端返回 JSON
  catch (e) { throw new Error("服务响应异常（HTTP " + r.status + "），请刷新页面重试"); }
  if (!j.ok) {
    // 令牌失效/过期：清会话回登录页，避免带着死令牌卡在加载页
    if (r.status === 401 || (j.error && j.error.code === "UNAUTH")) {
      toLogin("登录已失效，请重新登录");
      throw new Error("登录已失效，请重新登录");
    }
    throw new Error(j.error ? j.error.msg : "请求失败");
  }
  return j.data;
}
function toLogin(msg) {
  /** 清空会话回到登录视图；msg 为可选提示（显示在登录框错误位）。 */
  STATE = { token: "", user: null };
  sessionStorage.clear();
  $("app-view").hidden = true; $("login-view").hidden = false;
  if (msg) { const el = $("login-err"); el.textContent = msg; el.hidden = false; }
}
function toast(msg) {
  const t = $("toast"); t.textContent = msg; t.hidden = false;
  clearTimeout(t._tm); t._tm = setTimeout(() => t.hidden = true, 3000);
}
function hasCap(cap) {
  /** 前端权限判断：与后端保持一致的菜单显隐（后端仍是最终防线）。 */
  const role = STATE.user ? STATE.user.role : "";
  const table = { admin: 5, manager: 4, operator: 3, viewer: 1 };
  const need = { overview: 1, anomaly: 2, analyze: 2, rag: 2, kb_read: 1, kb_write: 4, graph: 1, admin: 5, agent: 3 };
  return (table[role] || 0) >= (need[cap] || 99);
}

/* ---------- 登录 / 退出 ---------- */
async function doLogin() {
  const btn = $("login-btn"); btn.disabled = true; btn.textContent = "登录中…";
  const controller = new AbortController();                            // 超时控制器：防止请求永久挂起
  const timer = setTimeout(() => controller.abort(), 12000);           // 12 秒后主动中断请求
  try {
    const r = await fetch(withShare("/api/auth/signin"), { method: "POST", signal: controller.signal,
      headers: { "Content-Type": "application/json" },
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username: $("login-user").value.trim(), password: $("login-pass").value }) });
    let j;
    try { j = await r.json(); }                                       // 正常情况：后端返回统一 JSON
    catch (e) { throw new Error("登录服务响应异常（HTTP " + r.status + "）。请确认使用完整链接打开（末尾含 sharecode 参数）"); }
    if (!j.ok) throw new Error(j.error ? j.error.msg : "登录失败，请重试");
    STATE.token = j.data.token; STATE.user = j.data;
    sessionStorage.setItem("hg_token", STATE.token);
    sessionStorage.setItem("hg_user", JSON.stringify(STATE.user));
    enterApp();
  } catch (e) {
    const msg = e.name === "AbortError" ? "登录请求超时，请检查网络或代理设置后重试" : e.message;
    const el = $("login-err"); el.textContent = msg; el.hidden = false;
  } finally { clearTimeout(timer); btn.disabled = false; btn.textContent = "登 录"; }
}
function logout() {
  /** 退出：清会话并回到登录页。 */
  toLogin();
}
function enterApp() {
  $("login-view").hidden = true; $("app-view").hidden = false;
  $("user-name").textContent = STATE.user.name;
  renderNav();
  go(MENUS.some(m => hasCap(m.cap)) ? "overview" : "graph");
}
function renderNav() {
  $("nav").innerHTML = MENUS.filter(m => hasCap(m.cap))
    .map((m, i) => `<a data-v="${m.id}" onclick="go('${m.id}')">${m.icon} ${m.label}</a>`).join("");
}

/* ---------- 视图路由 ---------- */
function go(view) {
  document.querySelectorAll("#nav a").forEach(a => a.classList.toggle("active", a.dataset.v === view));
  const fn = { overview: viewOverview, agent: viewAgent, analyze: viewAnalyze, rag: viewRag, kb: viewKb, graph: viewGraph, admin: viewAdmin }[view];
  if (fn) Promise.resolve(fn()).catch(e => {
    // 视图加载失败时在主区域给出可见错误，绝不静默卡在"加载中"
    $("main").innerHTML = "<h1 class='page'>加载失败</h1><p class='muted'>" + (e.message || e) + "</p>";
  });
}

/* ---------- 能耗总览 ---------- */
async function viewOverview() {
  $("main").innerHTML = "<h1 class='page'>能耗总览</h1><p class='sub'>只读三套系统数据替身 · 每 15 分钟一个更新周期（红线⑥）</p><p class='muted'>加载中…</p>";
  const d = await api("/api/energy/overview");
  const k = d.kpi;
  const kpis = [
    { b: (k.target_drop_pct || 8) + "%", s: "单位产出电耗目标降幅" },
    { b: "+" + (k.unit_output_kwh_trend_pct || 14) + "%", s: "电耗同比现状" },
    { b: k.locate_days_current + "天→" + k.locate_days_target + "天", s: "异常定位目标" },
    { b: k.month_check_man_days + " 人天/月", s: "月底核对工时基线" },
  ];
  const diffRows = d.diffs.map(x => `<tr>
    <td>${x.meter}</td><td>${x.name}</td><td>${x.total_kwh}</td><td>${x.branch_sum_kwh}</td>
    <td>${x.diff_pct}%</td>
    <td><span class="badge ${x.within_1pct ? "b-ok" : "b-bad"}">${x.within_1pct ? "达标 <1%" : "超验收线"}</span></td></tr>`).join("");
  const maxLoad = Math.max(...d.hourly_load, 1);
  const bars = d.hourly_load.map((v, i) => {
    const h = Math.round(v / maxLoad * 120);
    return `<rect x="${20 + i * 24}" y="${150 - h}" width="16" height="${h}" rx="3" fill="${v > 2000 ? "#C62828" : "#1565C0"}"><title>${i}:00 · ${v} kWh</title></rect>
      <text x="${28 + i * 24}" y="165" font-size="9" text-anchor="middle" fill="#616161">${i}</text>`;
  }).join("");
  $("main").innerHTML = `
    <h1 class="page">能耗总览</h1><p class="sub">只读数据替身 · 更新周期 ${d.update_interval_minutes} 分钟 · 更新于 ${d.updated_at || "-"}</p>
    <div class="kpi-grid">${kpis.map(x => `<div class="kpi"><b>${x.b}</b><span>${x.s}</span></div>`).join("")}</div>
    <div class="card"><h3>总分表差异核对（验收口径：账实差异 &lt; 1%）</h3>
      <table class="tbl"><tr><th>表号</th><th>名称</th><th>总表 kWh</th><th>分表合计 kWh</th><th>差异</th><th>判定</th></tr>${diffRows}</table></div>
    <div class="card"><h3>今日 24 小时负荷曲线（kWh）</h3>
      <svg viewBox="0 0 620 180" width="100%">${bars}</svg></div>`;
}

/* ---------- 多智能体协同诊断（Agent） ---------- */
async function viewAgent() {
  /** 智能体诊断首页：展示 4 类专业智能体协作链路 + 问题输入 + 7 个可调用工具清单。 */
  $("main").innerHTML = `<h1 class="page">智能体诊断</h1>
    <p class="sub">多智能体协作：编排器规划任务 → 诊断/知识/安全智能体真实调用工具 → ReAct 轨迹可回放 · 全程只读（红线①②）</p>
    <div class="card"><div class="ag-flow">
      <div class="ag-node orchestrator"><b>✧ 编排器</b><span>意图识别 · 任务规划 · 结果汇总</span></div>
      <div class="ag-arrow">→</div>
      <div class="ag-node diagnostic"><b>◈ 诊断智能体</b><span>电表读数 · 负荷曲线 · KPI</span></div>
      <div class="ag-arrow">→</div>
      <div class="ag-node knowledge"><b>✦ 知识智能体</b><span>RAG 检索 · 知识图谱</span></div>
      <div class="ag-arrow">→</div>
      <div class="ag-node safety"><b>⛨ 安全智能体</b><span>红线校验 · 转人工终审</span></div>
    </div></div>
    <div class="card"><div class="row">
      <input id="ag-q" style="flex:1" placeholder="例如：分析 M-020 电耗异常，是不是倍率问题？" onkeydown="if(event.key==='Enter')doAgentDiagnose()">
      <input id="ag-meter" style="width:130px" placeholder="电表号(可选)" value="M-020">
      <button class="primary" onclick="doAgentDiagnose()">开始诊断</button>
    </div>
    <div class="row" style="margin-top:8px">
      <button class="ghost" onclick="quickAsk('分析 M-020 电耗异常，是不是倍率问题？','M-020')">倍率异常诊断</button>
      <button class="ghost" onclick="quickAsk('数据红线能不能让我远程控制电表？','')">红线校验</button>
      <button class="ghost" onclick="quickAsk('查一下 M-020 在知识图谱里的关系','M-020')">图谱查询</button>
    </div>
    <div id="ag-result"></div></div>
    <div class="card"><h3>可调用工具注册表（Agent 自主选择）</h3><div id="ag-tools" class="muted">加载中…</div></div>`;
  try {
    const d = await api("/api/agent/tools");
    $("ag-tools").innerHTML = d.tools.map(t =>
      `<span class="tool-chip"><b>${t.name}</b><small>${t.agent} · ${t.desc}</small></span>`).join("");
  } catch (e) { $("ag-tools").textContent = "工具清单加载失败：" + e.message; }
}
function quickAsk(q, meter) {
  /** 点击示例问题：填入输入框并立即发起诊断。 */
  $("ag-q").value = q; $("ag-meter").value = meter; doAgentDiagnose();
}
async function doAgentDiagnose() {
  /** 发起多智能体诊断，渲染结论 + 可回放的 ReAct 执行轨迹。 */
  const q = $("ag-q").value.trim(); if (!q) return toast("请输入问题");
  const box = $("ag-result");
  box.innerHTML = "<p class='muted'>多智能体协作诊断中：编排器规划 → 工具调用 → 安全终审…</p>";
  try {
    const r = await api("/api/agent/diagnose", "POST", { question: q, meter_id: $("ag-meter").value.trim() });
    const badges = `<span class="badge b-info">${r.mode === "agent-llm" ? "LLM + Agent" : "Agent 本地推理"}</span>
      <span class="badge b-info">${r.agents.length} 类智能体</span>
      <span class="badge b-info">${r.tools_called.length} 次工具调用</span>
      ${r.manual_required ? `<span class="badge b-warn">转人工：${r.manual_reason}</span>` : `<span class="badge b-ok">只读辅助建议</span>`}`;
    const steps = (r.trace.steps || []).map(s => {
      const kindCls = { thought: "th", action: "ac", observation: "ob", conclusion: "co" }[s.kind] || "th";
      const icon = { thought: "💭", action: "⚙", observation: "👁", conclusion: "✔" }[s.kind] || "•";
      return `<div class="trace-row ${kindCls}">
        <span class="trace-seq">${s.seq}</span>
        <span class="trace-kind">${icon} ${s.kind}</span>
        <span class="trace-agent">${s.agent}</span>
        <span class="trace-content">${escapeHtml(s.content)}</span>
      </div>`;
    }).join("");
    box.innerHTML = `<div class="an-box ${r.manual_required ? "manual" : ""}">
      <div class="row" style="margin-bottom:8px;flex-wrap:wrap">${badges}<span class="muted">${r.trace.run_id} · ${r.biz_id}</span></div>
      <div class="answer">${escapeHtml(r.answer)}</div>
      ${r.manual_required ? `<div class="ev">→ 建议转交：<b>${r.handler}</b>；签核人待定，最终确认须具名责任人完成（红线④）。</div>` : ""}
      <details class="trace-details" open><summary>ReAct 执行轨迹（${r.trace.steps.length} 步 · 点击折叠/展开）</summary>
        <div class="trace-box">${steps}</div></details>
    </div>`;
  } catch (e) { box.innerHTML = `<p class='muted' style="color:#C62828">诊断失败：${e.message}</p>`; }
}
function escapeHtml(s) {
  /** HTML 转义：防止智能体输出中的尖括号破坏页面结构。 */
  return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

/* ---------- 异常分析 ---------- */
async function viewAnalyze() {
  $("main").innerHTML = `<h1 class="page">异常分析</h1><p class="sub">只读辅助定位 · 系统仅给建议不给控制指令（红线①②）· 低置信/缺据强制转人工（红线⑤）</p>
    <div class="card"><div class="row"><select id="meter-sel"></select><button class="primary" onclick="doAnalyze()">开始分析</button></div>
    <div id="an-result"></div></div>`;
  const meters = await api("/api/energy/meters");
  $("meter-sel").innerHTML = meters.map(m =>
    `<option value="${m.id}">${m.id} · ${m.name}${m.status === "ratio_error" ? "（⚠ 倍率异常）" : ""}</option>`).join("");
}
async function doAnalyze() {
  const box = $("an-result"); box.innerHTML = "<p class='muted'>分析中…</p>";
  const r = await api("/api/energy/analyze", "POST", { meter_id: $("meter-sel").value });
  const badges = [`<span class="badge b-info">置信度 ${r.confidence}</span>`,
    r.manual_required ? `<span class="badge b-warn">转人工：${r.manual_reason}</span>` : `<span class="badge b-ok">系统可直接采信</span>`];
  box.innerHTML = `<div class="an-box ${r.manual_required ? "manual" : ""}">
    <div class="row" style="margin-bottom:8px">${badges.join("")}<span class="muted">业务编号 ${r.biz_id}</span></div>
    <div class="answer"><b>${r.meter.name}</b>：${r.conclusion}</div>
    ${r.evidence.map(e => `<div class="ev">📎 ${e}</div>`).join("")}
    <div class="ev">${r.action}</div>
    ${r.manual_required ? `<div class="ev">→ 建议转交：<b>${r.handler}</b>（${r.handled_at}）；签核人待定，最终确认须由具名责任人完成（红线④）。</div>` : ""}
  </div>`;
}

/* ---------- 知识库问答（RAG） ---------- */
async function viewRag() {
  $("main").innerHTML = `<h1 class="page">知识库问答</h1><p class="sub">RAG 检索 + LLM 生成 · 回答仅基于知识库，未覆盖内容会明确说明</p>
    <div class="card"><div class="row"><input id="rag-q" style="flex:1" placeholder="例如：换表后倍率未更新怎么处理？数据红线有哪些？" onkeydown="if(event.key==='Enter')doAsk()">
    <button class="primary" onclick="doAsk()">提问</button></div><div id="rag-result"></div></div>`;
}
async function doAsk() {
  const q = $("rag-q").value.trim(); if (!q) return toast("请输入问题");
  const box = $("rag-result"); box.innerHTML = "<p class='muted'>检索中…</p>";
  const r = await api("/api/rag/ask", "POST", { question: q });
  box.innerHTML = `<div class="an-box">
    <div class="row" style="margin-bottom:6px"><span class="badge ${r.mode === "llm" ? "b-ok" : "b-warn"}">${r.mode === "llm" ? "LLM 生成（DeepSeek）" : "抽取模式（未配置 LLM Key）"}</span></div>
    <div class="answer">${r.answer.replace(/</g, "&lt;")}</div>
    <div style="margin-top:10px">${r.sources.map(s => `<span class="src">📄 ${s.doc} · 相关度 ${s.score}</span>`).join("") || "<span class='src'>无命中片段</span>"}</div>
  </div>`;
}

/* ---------- 知识库管理 ---------- */
async function viewKb() {
  const docs = await api("/api/kb/docs");
  const canWrite = hasCap("kb_write");
  $("main").innerHTML = `<h1 class="page">知识库管理</h1><p class="sub">共 ${docs.length} 篇文档 · 新增后自动重建 RAG 索引${canWrite ? "" : " · 当前角色只读"}</p>
    <div class="card"><h3>文档清单</h3><table class="tbl"><tr><th>文件</th><th>大小</th></tr>
      ${docs.map(x => `<tr><td>📄 ${x.name}</td><td>${(x.bytes / 1024).toFixed(1)} KB</td></tr>`).join("")}</table></div>
    ${canWrite ? `<div class="card"><h3>新增文档（.md）</h3>
      <div class="row"><input id="kb-name" style="flex:1" placeholder="文件名，如 06-新知识.md"></div>
      <div style="margin-top:8px"><textarea id="kb-content" placeholder="正文内容（Markdown）"></textarea></div>
      <div style="margin-top:10px"><button class="primary" onclick="doAddDoc()">保存并重建索引</button></div></div>` : ""}`;
}
async function doAddDoc() {
  try {
    const r = await api("/api/kb/docs", "POST", { name: $("kb-name").value.trim(), content: $("kb-content").value });
    toast(`已保存 ${r.name}，索引共 ${r.chunks} 个片段`); viewKb();
  } catch (e) { toast(e.message); }
}

/* ---------- 知识图谱 Wiki ---------- */
const TYPE_COLOR = { person: "#1565C0", system: "#00897B", process: "#8A3AB5", req: "#A4650A", rule: "#C62828", data: "#455A64" };
let GRAPH = null;
async function viewGraph() {
  if (!GRAPH) GRAPH = await api("/api/graph");
  const N = GRAPH.nodes, E = GRAPH.edges;
  const cx = 330, cy = 300, R = 210;
  const pos = {};
  N.forEach((n, i) => { const a = (i / N.length) * Math.PI * 2 - Math.PI / 2; pos[n.id] = [cx + R * Math.cos(a), cy + R * Math.sin(a)]; });
  const lines = E.map(e => {
    const [x1, y1] = pos[e.from] || [cx, cy], [x2, y2] = pos[e.to] || [cx, cy];
    return `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="#B4B2A9" stroke-width="0.8" opacity="0.6"/>
      <text x="${(x1 + x2) / 2}" y="${(y1 + y2) / 2 - 3}" font-size="9" fill="#888780" text-anchor="middle">${e.label}</text>`;
  }).join("");
  const dots = N.map(n => {
    const [x, y] = pos[n.id]; const c = TYPE_COLOR[n.type] || "#888780";
    return `<g onclick="nodeDetail('${n.id}')" style="cursor:pointer">
      <circle cx="${x}" cy="${y}" r="30" fill="#fff" stroke="${c}" stroke-width="1.5"/>
      <circle cx="${x}" cy="${y}" r="5" fill="${c}"/>
      <text x="${x}" y="${y + 2}" font-size="10" text-anchor="middle" dominant-baseline="middle" fill="#212121">${n.label.length > 6 ? n.label.slice(0, 6) : n.label}</text>
      <text x="${x}" y="${y + 44}" font-size="9.5" text-anchor="middle" fill="#616161">${n.label.length > 6 ? n.label.slice(0, 6) + "…" : n.label}</text></g>`;
  }).join("");
  const legend = Object.entries(TYPE_COLOR).map(([t, c]) => {
    const name = { person: "人员", system: "系统", process: "流程", req: "需求", rule: "红线", data: "数据" }[t] || t;
    return `<span style="margin-right:14px"><i style="display:inline-block;width:10px;height:10px;border-radius:3px;background:${c};margin-right:5px"></i>${name}</span>`;
  }).join("");
  $("main").innerHTML = `<h1 class="page">知识图谱 Wiki</h1><p class="sub">${N.length} 个实体 · ${E.length} 条关系 · 点击节点查看详情</p>
    <div class="card"><p style="margin-bottom:10px">${legend}</p>
    <svg viewBox="0 0 660 620" width="100%">${lines}${dots}</svg></div>
    <div id="node-detail"></div>`;
}
async function nodeDetail(id) {
  const d = await api("/api/graph/node/" + id);
  $("node-detail").innerHTML = `<div class="card"><h3>${d.node.label} <span class="muted">（${d.node.type}）</span></h3>
    <p class="muted">${d.node.desc || ""}</p>
    <table class="tbl" style="margin-top:8px"><tr><th>关系</th><th>对端</th></tr>
    ${d.edges.map(e => {
      const other = e.from === id ? e.to : e.from;
      const n = GRAPH.nodes.find(x => x.id === other) || { label: other };
      return `<tr><td>${e.from === id ? "→ " : "← "}${e.label}</td><td>${n.label}</td></tr>`;
    }).join("")}</table></div>`;
  $("node-detail").scrollIntoView({ behavior: "smooth" });
}

/* ---------- 管理后台 ---------- */
async function viewAdmin() {
  const users = await api("/api/admin/users");
  const audit = await api("/api/admin/audit");
  $("main").innerHTML = `<h1 class="page">管理后台</h1><p class="sub">SaaS 管理员：用户与审计 · 仅 admin 角色可见本页</p>
    <div class="card"><h3>用户管理（分层权限）</h3>
      <table class="tbl"><tr><th>用户名</th><th>姓名</th><th>角色</th><th>层级</th><th>状态</th><th>操作</th></tr>
      ${users.map(x => `<tr><td>${x.username}</td><td>${x.name}</td><td><span class="badge b-info">${x.role}</span></td><td>L${x.level}</td>
        <td><span class="badge ${x.enabled ? "b-ok" : "b-bad"}">${x.enabled ? "启用" : "停用"}</span></td>
        <td>${x.username === "admin" ? "—" : `<button class="primary" style="padding:4px 12px" onclick="toggleUser('${x.id}')">${x.enabled ? "停用" : "启用"}</button>`}</td></tr>`).join("")}
      </table>
      <h3 style="margin-top:16px">新增用户</h3>
      <div class="row"><input id="nu-name" placeholder="用户名"><input id="nu-real" placeholder="姓名">
      <select id="nu-role"><option>manager</option><option>operator</option><option>viewer</option><option>admin</option></select>
      <input id="nu-pass" type="password" placeholder="口令">
      <button class="primary" onclick="addUser()">创建</button></div></div>
    <div class="card"><h3>审计日志（最近 200 条，倒序）</h3>
      <table class="tbl"><tr><th>时间</th><th>事件</th><th>操作人</th><th>明细</th></tr>
      ${audit.slice(0, 30).map(x => `<tr><td>${(x.ts || "").replace("T", " ")}</td><td>${x.event}</td><td>${x.user || x.username || x.by || "-"}</td>
        <td class="muted">${[x.biz_id, x.doc, x.question, x.meter, x.new_user, x.reason].filter(Boolean).join(" · ") || "-"}</td></tr>`).join("")}
      </table></div>`;
}
async function toggleUser(id) {
  try { await api(`/api/admin/users/${id}/toggle`, "POST", {}); toast("已更新"); viewAdmin(); }
  catch (e) { toast(e.message); }
}
async function addUser() {
  try {
    await api("/api/admin/users", "POST", { username: $("nu-name").value.trim(), name: $("nu-real").value.trim(),
      role: $("nu-role").value, password: $("nu-pass").value });
    toast("用户已创建"); viewAdmin();
  } catch (e) { toast(e.message); }
}

/* ---------- 启动 ---------- */
function boot() {
  if (!SHARECODE) {
    // 缺少访问码时明确提示，避免用户面对无反应的登录按钮
    const el = $("login-err"); el.textContent = "链接缺少访问码（sharecode），请用完整链接打开";
    el.hidden = false;
  }
  const t = sessionStorage.getItem("hg_token");
  if (t) {
    // 恢复上次会话：先带令牌进主界面；若令牌已失效，首个接口 401 会经 api() 自动回登录页
    STATE.token = t;
    STATE.user = JSON.parse(sessionStorage.getItem("hg_user"));
    enterApp();
  }
}
// 动态插入的脚本可能晚于 DOMContentLoaded 执行：两种时机都要能启动
if (document.readyState === "loading") window.addEventListener("DOMContentLoaded", boot);
else boot();
