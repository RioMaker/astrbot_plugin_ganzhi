const $ = (id) => document.getElementById(id);

let bridge = null;
let appState = null;
let activeTab = "bindings";
let historyPage = 1;
const historyPageSize = 30;
let historyTotal = 0;

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

function notice(message = "", type = "") {
  const box = $("notice");
  box.textContent = message;
  box.className = `notice${type ? ` ${type}` : ""}`;
  box.hidden = !message;
}

function scoreTone(score) {
  if (score === null || score === undefined) return "neutral";
  if (score >= 76) return "good";
  if (score >= 60) return "mid";
  return "warn";
}

function genderText(gender) {
  return gender === "female" ? "坤造 · 女" : "乾造 · 男";
}

function formatDateTime(row) {
  if (row.source === "bazi" && !row.birth_date) {
    return "四柱直输";
  }
  const datePart = row.birth_date || "未知日期";
  const timePart = row.unknown_hour || !row.birth_time ? "时辰未知（三柱）" : row.birth_time;
  const locPart = row.location ? ` · ${row.location}` : row.true_solar ? " · 真太阳时" : "";
  return `${datePart} ${timePart}${locPart}`;
}

function formatPillars(pillars) {
  return Array.isArray(pillars) && pillars.length ? pillars.join(" ") : "—";
}

function setTab(tab) {
  activeTab = tab;
  const isBindings = tab === "bindings";
  $("tab-bindings").classList.toggle("active", isBindings);
  $("tab-bindings").setAttribute("aria-selected", String(isBindings));
  $("tab-history").classList.toggle("active", !isBindings);
  $("tab-history").setAttribute("aria-selected", String(!isBindings));
  $("panel-bindings").hidden = !isBindings;
  $("panel-history").hidden = isBindings;
  if (!isBindings) {
    loadHistory(historyPage);
  }
}

function renderStats(stats) {
  $("stat-bindings").textContent = stats?.binding_count ?? 0;
  $("stat-full").textContent = stats?.full_pillar_count ?? 0;
  $("stat-history").textContent = stats?.history_total ?? 0;
  $("stat-groups").textContent = stats?.group_count ?? 0;
}

function populateFilters() {
  const groupSel = $("history-group");
  const prevGroup = groupSel.value;
  groupSel.replaceChildren(
    new Option("全部会话", ""),
    new Option("仅私聊", "__private__"),
  );
  for (const g of appState?.groups || []) {
    const label = g.group_name && g.group_name !== g.group_id ? `${g.group_name}（${g.group_id}）` : g.group_id;
    groupSel.append(new Option(label, g.group_id));
  }
  if ([...groupSel.options].some((o) => o.value === prevGroup)) {
    groupSel.value = prevGroup;
  }

  const actionSel = $("history-action");
  const prevAction = actionSel.value;
  actionSel.replaceChildren(new Option("全部操作", ""));
  for (const act of appState?.actions || []) {
    actionSel.append(new Option(act.label, act.value));
  }
  if ([...actionSel.options].some((o) => o.value === prevAction)) {
    actionSel.value = prevAction;
  }
}

function renderBindings() {
  const query = $("binding-search").value.trim().toLowerCase();
  const genderFilter = $("binding-gender").value;
  const rows = (appState?.bindings || []).filter((row) => {
    if (genderFilter && (row.gender || "male") !== genderFilter) return false;
    if (!query) return true;
    const hay = [
      row.user_name,
      row.user_id,
      row.group_name,
      row.group_id,
      row.birth_date,
      row.birth_time,
      row.location,
      row.pattern,
      formatPillars(row.pillars),
    ]
      .filter(Boolean)
      .join(" ")
      .toLowerCase();
    return hay.includes(query);
  });

  $("binding-count").textContent = `${rows.length} 条`;
  const tbody = $("bindings-tbody");
  tbody.replaceChildren();
  $("bindings-empty").hidden = rows.length > 0;

  for (const row of rows) {
    const tr = document.createElement("tr");

    const userTd = document.createElement("td");
    userTd.append(el("div", "cell-main", row.user_name || row.user_id || "未知用户"));
    userTd.append(el("div", "cell-sub", `QQ: ${row.user_id || "—"}`));
    tr.append(userTd);

    const gTd = document.createElement("td");
    const isFemale = row.gender === "female";
    gTd.append(el("span", `pill ${isFemale ? "female" : "male"}`, genderText(row.gender)));
    tr.append(gTd);

    const dtTd = document.createElement("td");
    dtTd.append(el("div", "", formatDateTime(row)));
    if (row.source === "bazi") {
      dtTd.append(el("div", "cell-sub", "由四柱反推"));
    }
    tr.append(dtTd);

    const pTd = document.createElement("td");
    pTd.append(el("div", "pillars-inline", formatPillars(row.pillars)));
    if (row.pattern) {
      pTd.append(el("div", "cell-sub", row.pattern));
    }
    tr.append(pTd);

    const boundTd = document.createElement("td");
    boundTd.append(el("div", "", row.bound_at || "—"));
    if (row.backfilled) {
      boundTd.append(el("div", "cell-sub", "历史迁移回填"));
    }
    tr.append(boundTd);

    const scoreTd = document.createElement("td");
    const tone = scoreTone(row.overall_score);
    const chip = el("span", "score-chip");
    chip.append(el("span", `score-num score-${tone}`, row.overall_score ?? "—"));
    if (row.overall_level) {
      chip.append(el("span", `pill ${tone}`, row.overall_level));
    }
    scoreTd.append(chip);
    tr.append(scoreTd);

    const actTd = el("td", "col-action");
    const btn = el("button", "btn secondary small", "详情");
    btn.type = "button";
    btn.addEventListener("click", () => openDetail({ profile_key: row.profile_key }));
    actTd.append(btn);
    tr.append(actTd);

    tbody.append(tr);
  }
}

function renderHistoryRows(items, total, page, pageSize) {
  historyTotal = total;
  historyPage = page;
  const tbody = $("history-tbody");
  tbody.replaceChildren();
  $("history-empty").hidden = items.length > 0;

  for (const row of items) {
    const tr = document.createElement("tr");

    const timeTd = document.createElement("td");
    timeTd.append(el("div", "", row.created_at || "—"));
    if (row.via === "tool") {
      timeTd.append(el("div", "cell-sub", "AI 工具调用"));
    }
    tr.append(timeTd);

    const userTd = document.createElement("td");
    userTd.append(el("div", "cell-main", row.user_name || row.user_id || "未知"));
    userTd.append(el("div", "cell-sub", `QQ: ${row.user_id || "—"}`));
    tr.append(userTd);

    const grpTd = document.createElement("td");
    if (row.group_id) {
      grpTd.append(el("div", "cell-main", row.group_name || `群 ${row.group_id}`));
      grpTd.append(el("div", "cell-sub", `群号: ${row.group_id}`));
    } else {
      grpTd.append(el("span", "pill neutral", "私聊"));
    }
    tr.append(grpTd);

    const actTd = document.createElement("td");
    actTd.append(el("span", "pill good", row.action_label || row.action || "—"));
    if (row.target_year) {
      actTd.append(el("div", "cell-sub", `${row.target_year}年`));
    }
    tr.append(actTd);

    const pTd = document.createElement("td");
    pTd.append(el("div", "pillars-inline", formatPillars(row.pillars)));
    if (row.pattern) {
      pTd.append(el("div", "cell-sub", `${row.pattern} · ${genderText(row.gender)}`));
    }
    tr.append(pTd);

    const sumTd = document.createElement("td");
    if (row.overall_score !== null && row.overall_score !== undefined) {
      const tone = scoreTone(row.overall_score);
      sumTd.append(el("span", `score-num score-${tone}`, row.overall_score));
      sumTd.append(el("span", "cell-sub", ` 分${row.used_binding ? " · 绑定档案" : " · 临时输入"}`));
    } else {
      sumTd.append(el("span", "cell-sub", row.used_binding ? "绑定档案" : "临时输入"));
    }
    if (row.query_text) {
      sumTd.append(el("div", "cell-sub", row.query_text));
    }
    tr.append(sumTd);

    const opTd = el("td", "col-action");
    const btn = el("button", "btn secondary small", "详情");
    btn.type = "button";
    btn.addEventListener("click", () => openDetail({ history_id: row.id }));
    opTd.append(btn);
    tr.append(opTd);

    tbody.append(tr);
  }

  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  $("history-page-info").textContent = `共 ${total} 条 · 第 ${page} / ${totalPages} 页`;
  $("history-prev").disabled = page <= 1;
  $("history-next").disabled = page >= totalPages;
}

async function loadState() {
  $("refresh-btn").disabled = true;
  $("status-text").textContent = "正在同步…";
  try {
    const next = await bridge.apiGet("state");
    appState = next;
    renderStats(next.stats);
    populateFilters();
    renderBindings();
    if (activeTab === "history") {
      await loadHistory(historyPage);
    }
    $("loading").hidden = true;
    $("workspace").hidden = false;
    $("status-text").textContent = "已连接";
    notice();
  } catch (err) {
    $("loading").hidden = true;
    $("status-text").textContent = "连接失败";
    notice(`载入失败：${err?.message || err}`, "error");
  } finally {
    $("refresh-btn").disabled = false;
  }
}

async function loadHistory(page = 1) {
  if (!bridge) return;
  $("history-search-btn").disabled = true;
  try {
    const result = await bridge.apiPost("history", {
      query: $("history-search").value.trim(),
      group_id: $("history-group").value,
      action: $("history-action").value,
      page,
      page_size: historyPageSize,
    });
    renderHistoryRows(result.items || [], result.total || 0, result.page || page, result.page_size || historyPageSize);
    notice();
  } catch (err) {
    notice(`查询排盘历史失败：${err?.message || err}`, "error");
  } finally {
    $("history-search-btn").disabled = false;
  }
}

function buildRuleChip(rule, prefix = "") {
  const levelClass = rule.level === "吉" ? "good" : rule.level === "凶" || rule.level === "警示" ? "warn" : "mid";
  const chip = el("span", `rule-chip ${levelClass}`);
  const head = prefix ? `[${prefix}] ` : "";
  const imp = rule.impact || {};
  const parts = Object.entries(imp)
    .filter(([, v]) => v !== 0)
    .map(([k, v]) => `${v > 0 ? "+" : ""}${v}`);
  const suffix = parts.length ? ` (${parts.join("/")})` : "";
  chip.textContent = `${head}${rule.shortName || rule.name}${suffix}`;
  if (rule.verdict) chip.title = rule.verdict;
  return chip;
}

function buildDimBars(dimensions, scores, baseScores = null) {
  const grid = el("div", "dim-bars");
  for (const dim of dimensions) {
    const val = scores?.[dim.key] ?? 0;
    const tone = scoreTone(val);
    const row = el("div", "dim-bar-row");
    const head = el("div", "dim-bar-head");
    head.append(el("span", "", dim.label));
    const right = el("strong", `score-${tone}`);
    if (baseScores && baseScores[dim.key] !== undefined) {
      const diff = val - baseScores[dim.key];
      right.textContent = `${val} (${diff > 0 ? "+" : ""}${diff})`;
    } else {
      right.textContent = `${val}`;
    }
    head.append(right);
    const track = el("div", "dim-track");
    const fill = el("div", `dim-fill ${tone === "good" ? "" : tone}`);
    fill.style.width = `${Math.max(0, Math.min(100, val))}%`;
    track.append(fill);
    row.append(head, track);
    grid.append(row);
  }
  return grid;
}

function renderDetailDialog(data) {
  const { meta, detail } = data;
  $("detail-eyebrow").textContent = meta.recordType === "history" ? `排盘历史 · ${meta.actionLabel || "查询"}` : "绑定用户档案";
  $("detail-title").textContent = `${meta.userName || meta.userId}（${meta.userId || "—"}）· ${detail.pattern.name}`;

  const body = $("detail-body");
  body.replaceChildren();

  // 1. Meta info
  const metaSec = el("section", "detail-section");
  metaSec.append(el("h3", "", "档案信息"));
  const metaGrid = el("div", "meta-grid");
  const addMeta = (label, value) => {
    const item = el("div", "meta-item");
    item.append(el("span", "meta-label", label), el("span", "meta-value", value || "—"));
    metaGrid.append(item);
  };
  addMeta("用户名（QQ号）", `${meta.userName || "—"}（${meta.userId || "—"}）`);
  addMeta("性别 / 造化", genderText(meta.gender));
  addMeta("阳历日期与时辰", formatDateTime(meta));
  addMeta("农历日期", `农历${detail.lunarText}`);
  addMeta(
    "真太阳时校正",
    detail.solarTimeInfo?.applied
      ? `${detail.solarTimeInfo.location || ""} ${detail.solarTimeInfo.longitude}° (${detail.solarTimeInfo.correctionMinutes > 0 ? "+" : ""}${detail.solarTimeInfo.correctionMinutes}分)`
      : "未偏移（默认太阳时）",
  );
  addMeta(
    "起运信息",
    `${detail.startAgeInfo.years}岁${detail.startAgeInfo.months}月起运（${detail.startAgeInfo.isForward ? "顺行" : "逆行"}）`,
  );
  if (meta.recordType === "binding") {
    addMeta("绑定日期", meta.boundAt || "—");
  } else {
    addMeta("调用时间", meta.createdAt || "—");
    addMeta("调用群聊", meta.groupId ? `${meta.groupName || meta.groupId}（${meta.groupId}）` : "私聊");
  }
  metaSec.append(metaGrid);
  body.append(metaSec);

  // 2. Natal Four Pillars
  const pSec = el("section", "detail-section");
  pSec.append(el("h3", "", "原局四柱与五行流通"));
  const table = el("table", "pillar-table");
  const cols = ["year", "month", "day", "hour"];
  const labels = { year: "年柱", month: "月柱", day: "日柱", hour: "时柱" };
  const thead = document.createElement("thead");
  const hr = document.createElement("tr");
  hr.append(el("th", "row-label", "项"));
  for (const k of cols) hr.append(el("th", "", labels[k]));
  thead.append(hr);
  table.append(thead);

  const tb = document.createElement("tbody");
  const addRow = (rowLabel, renderCell) => {
    const tr = document.createElement("tr");
    tr.append(el("td", "row-label", rowLabel));
    for (const k of cols) {
      const td = document.createElement("td");
      const p = detail.pillars[k];
      if (!p) {
        td.textContent = "*";
      } else {
        renderCell(td, p, k === "day");
      }
      tr.append(td);
    }
    tb.append(tr);
  };
  addRow("主星", (td, p, isDay) => {
    td.textContent = isDay ? (detail.gender === "female" ? "元女" : "元男") : p.tenGod || "—";
  });
  addRow("天干", (td, p) => {
    td.append(el("div", `pillar-glyph wx-${p.stemWuxing}`, p.stem));
  });
  addRow("地支", (td, p) => {
    td.append(el("div", `pillar-glyph wx-${p.branchWuxing}`, p.branch));
  });
  addRow("藏干", (td, p) => {
    const parts = (p.hiddenStems || []).map((s, i) => `${s}(${(p.hiddenTenGods || [])[i] || ""})`);
    td.textContent = parts.join(" · ") || "—";
  });
  addRow("星运", (td, p) => (td.textContent = p.diShi || "—"));
  addRow("自坐", (td, p) => (td.textContent = p.ziZuo || "—"));
  addRow("空亡", (td, p) => (td.textContent = p.xunKong || "—"));
  addRow("纳音", (td, p) => (td.textContent = p.nayin || "—"));
  table.append(tb);
  pSec.append(table);
  pSec.append(
    el(
      "p",
      "summary-line",
      `五行流通：${detail.natalFlow} ｜ 喜用：${(detail.yongShen?.xiWuxing || []).join("/")} ｜ 忌神：${(detail.yongShen?.jiWuxing || []).join("/")} ｜ 调候：${detail.yongShen?.tiaoHou?.note || "—"}`,
    ),
  );
  body.append(pSec);

  // 3. Natal score & pattern rules
  const sSec = el("section", "detail-section");
  sSec.append(el("h3", "", `原局综合评分与格局（身${detail.dayMasterStrength.level} · 同党 ${detail.dayMasterStrength.score}%）`));
  const overview = el("div", "score-overview");
  const big = el("div", "score-badge-big");
  const ovTone = scoreTone(detail.overall.avgScore);
  big.append(el("strong", `score-${ovTone}`, detail.overall.avgScore));
  big.append(el("span", `score-${ovTone}`, `${detail.overall.level} · ${detail.pattern.name}`));
  overview.append(big, buildDimBars(detail.dimensions, detail.overall.scores));
  sSec.append(overview);

  const ruleWrap = el("div", "rule-list");
  for (const r of detail.overall.rules || []) {
    ruleWrap.append(buildRuleChip(r, "原局"));
  }
  if (!detail.overall.rules?.length) {
    ruleWrap.append(el("span", "muted", "原局未触发额外专项技法。"));
  }
  sSec.append(ruleWrap);
  body.append(sSec);

  // 4. Interactive Dayun & Liunian explorer
  const lSec = el("section", "detail-section");
  lSec.append(el("h3", "", "大运与流年评分明细（点击切换）"));
  const dyStrip = el("div", "luck-strip");
  const dyDetailBox = el("div", "selected-panel");
  const lnStrip = el("div", "luck-strip");
  lnStrip.style.marginTop = "12px";
  const lnDetailBox = el("div", "selected-panel");

  let selDyIdx = detail.activeDayunIndex || 0;
  let selYear = null;

  const renderSelectedYear = (dy, ln) => {
    lnDetailBox.replaceChildren();
    if (!ln) {
      lnDetailBox.append(el("p", "muted", "点击上方流年卡片查看当年评分与技法。"));
      return;
    }
    const head = el("div", "selected-head");
    const tone = scoreTone(ln.avgScore);
    head.append(el("span", "selected-title", `${ln.year} ${ln.ganZhi}流年（${ln.age}岁 · ${ln.tenGod} / ${ln.diShi}）`));
    const diffDy = `${ln.deltaVsDayun > 0 ? "+" : ""}${ln.deltaVsDayun}`;
    const diffNa = `${ln.deltaVsNatal > 0 ? "+" : ""}${ln.deltaVsNatal}`;
    head.append(
      el(
        "span",
        `score-${tone}`,
        `${ln.avgScore}分（${ln.level}） · 较大运 ${diffDy} · 较原局 ${diffNa}`,
      ),
    );
    lnDetailBox.append(head);
    lnDetailBox.append(buildDimBars(detail.dimensions, ln.scores, dy.scores));
    const chips = el("div", "rule-list");
    for (const r of ln.rules || []) {
      chips.append(buildRuleChip(r, r.layer));
    }
    lnDetailBox.append(chips);
    const keyRules = (ln.rules || []).filter((r) => r.layer === "当年" || r.layer === "大运").slice(0, 6);
    if (keyRules.length) {
      const verdicts = el("div", "rule-verdicts");
      for (const r of keyRules) {
        if (!r.verdict) continue;
        const vCls = r.level === "凶" || r.level === "警示" ? "verdict-item warn" : "verdict-item";
        verdicts.append(el("div", vCls, `[${r.layer}·${r.shortName}] ${r.verdict}`));
      }
      if (verdicts.children.length) lnDetailBox.append(verdicts);
    }
  };

  const renderSelectedDayun = (idx) => {
    selDyIdx = idx;
    const dy = detail.dayunList[idx];
    if (!dy) return;
    [...dyStrip.children].forEach((c, i) => c.classList.toggle("selected", i === idx));

    dyDetailBox.replaceChildren();
    const head = el("div", "selected-head");
    const tone = scoreTone(dy.avgScore);
    const title = dy.isChildLimit
      ? `童限（${dy.startYear}–${dy.endYear} · ${dy.startAge}–${dy.endAge}岁）`
      : `${dy.ganZhi}大运（${dy.startYear}–${dy.endYear} · ${dy.startAge}–${dy.endAge}岁 · ${dy.tenGod} / ${dy.diShi}）`;
    head.append(el("span", "selected-title", title));
    const diffStr = `${dy.deltaVsNatal > 0 ? "+" : ""}${dy.deltaVsNatal}`;
    head.append(el("span", `score-${tone}`, `${dy.avgScore}分（${dy.level}） · 较原局 ${diffStr}`));
    dyDetailBox.append(head);
    dyDetailBox.append(buildDimBars(detail.dimensions, dy.scores, detail.overall.scores));
    const chips = el("div", "rule-list");
    for (const r of dy.rules || []) chips.append(buildRuleChip(r, r.layer));
    dyDetailBox.append(chips);

    // Render nested Liunian cards
    lnStrip.replaceChildren();
    const defaultLn = dy.liuNian.find((x) => x.isCurrent) || dy.liuNian[0] || null;
    selYear = defaultLn ? defaultLn.year : null;
    for (const ln of dy.liuNian || []) {
      const btn = el(
        "button",
        `luck-card${ln.isCurrent ? " current" : ""}${ln.year === selYear ? " selected" : ""}`,
      );
      btn.type = "button";
      btn.append(el("div", "luck-meta", `${ln.year} · ${ln.age}岁`));
      const gz = el("div", `luck-gz wx-${ln.stemWuxing}`, ln.ganZhi);
      btn.append(gz);
      const t = scoreTone(ln.avgScore);
      btn.append(el("div", `luck-score score-${t}`, `${ln.avgScore}分`));
      btn.addEventListener("click", () => {
        selYear = ln.year;
        [...lnStrip.children].forEach((node) => node.classList.remove("selected"));
        btn.classList.add("selected");
        renderSelectedYear(dy, ln);
      });
      lnStrip.append(btn);
    }
    renderSelectedYear(dy, defaultLn);
  };

  detail.dayunList.forEach((dy, idx) => {
    const btn = el(
      "button",
      `luck-card${dy.isCurrent ? " current" : ""}${idx === selDyIdx ? " selected" : ""}`,
    );
    btn.type = "button";
    btn.append(el("div", "luck-meta", `${dy.startYear} · ${dy.startAge}岁`));
    btn.append(
      el(
        "div",
        `luck-gz${dy.stemWuxing ? ` wx-${dy.stemWuxing}` : ""}`,
        dy.isChildLimit ? "童限" : dy.ganZhi,
      ),
    );
    const t = scoreTone(dy.avgScore);
    btn.append(el("div", `luck-score score-${t}`, `${dy.avgScore}分`));
    btn.addEventListener("click", () => renderSelectedDayun(idx));
    dyStrip.append(btn);
  });

  lSec.append(dyStrip, dyDetailBox, lnStrip, lnDetailBox);
  body.append(lSec);

  renderSelectedDayun(selDyIdx);
  $("detail-dialog").showModal();
}

async function openDetail(payload) {
  try {
    $("detail-eyebrow").textContent = "正在计算大运与流年…";
    $("detail-title").textContent = "载入中";
    $("detail-body").replaceChildren(el("p", "muted", "正在计算全部大运与流年评分，请稍候…"));
    if (!$("detail-dialog").open) {
      $("detail-dialog").showModal();
    }
    const result = await bridge.apiPost("detail", payload);
    renderDetailDialog(result);
  } catch (err) {
    $("detail-dialog").close();
    notice(`读取详情失败：${err?.message || err}`, "error");
  }
}

$("tab-bindings").addEventListener("click", () => setTab("bindings"));
$("tab-history").addEventListener("click", () => setTab("history"));
$("binding-search").addEventListener("input", renderBindings);
$("binding-gender").addEventListener("change", renderBindings);
$("history-search-btn").addEventListener("click", () => loadHistory(1));
$("history-search").addEventListener("keydown", (event) => {
  if (event.key === "Enter") loadHistory(1);
});
$("history-group").addEventListener("change", () => loadHistory(1));
$("history-action").addEventListener("change", () => loadHistory(1));
$("history-prev").addEventListener("click", () => {
  if (historyPage > 1) loadHistory(historyPage - 1);
});
$("history-next").addEventListener("click", () => {
  if (historyPage * historyPageSize < historyTotal) loadHistory(historyPage + 1);
});
$("refresh-btn").addEventListener("click", loadState);
$("close-detail").addEventListener("click", () => $("detail-dialog").close());

async function boot() {
  try {
    bridge = window.AstrBotPluginView || window.AstrBotPluginPage;
    if (!bridge) {
      throw new Error("请从 AstrBot WebUI 的插件侧边栏打开此管理页面。");
    }
    await bridge.ready();
    await loadState();
  } catch (err) {
    $("loading").hidden = true;
    $("status-text").textContent = "未连接";
    notice(err?.message || String(err), "error");
  }
}

boot();
