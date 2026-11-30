/* 页面逻辑 —— 只负责排版与交互；仿真、旁白、甘特区间全部来自浏览器里的真实引擎。 */

const PYODIDE_URL = "https://cdn.jsdelivr.net/pyodide/v0.28.3/full/";
const PKG_URL = "pkg.zip";

/* 与 animator.C / gantt.COL 同一套色板 */
const COLORS = {
  process: "#BA7517",
  idle: "#E9E7DF",
  robot_move: "#85B7EB",
  pick: "#5DCAA5",
  place: "#5DCAA5",
  swap: "#0F6E56",
  wait: "#FAC775",
  idle_robot: "#F09595",
};

const LEGEND = [
  ["process", "镀膜（腔体忙碌）"],
  ["idle", "腔体空闲（浪费）"],
  ["robot_move", "机械手移动"],
  ["pick", "取 / 放"],
  ["swap", "swap（一手取一手放）"],
  ["wait", "等待（持片前瞻 / 空手干等）"],
  ["idle_robot", "空等（浪费）"],
];

const PARAMS = [
  "num_chambers",
  "num_wafers",
  "process_time",
  "move_time",
  "pick_time",
  "place_time",
  "swap_time",
];
const state = { api: null, busy: false, queued: false, payload: null };

const $ = (sel, root = document) => root.querySelector(sel);

function esc(value) {
  return String(value).replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));
}

function config() {
  const out = {};
  for (const key of PARAMS) out[key] = Number($(`#${key}`).value);
  out.arms = 2;
  return out;
}

function setStatus(kind, text) {
  const box = $("#status");
  box.className = kind;
  $("#status-text").textContent = text;
}

function syncOutputs() {
  for (const key of PARAMS) {
    const input = $(`#${key}`);
    const out = input.parentElement.querySelector("output");
    out.value = input.value;
    out.textContent = input.value;
  }
}

function applyPreset(config) {
  for (const key of PARAMS) $(`#${key}`).value = config[key];
  syncOutputs();
  schedule();
}

// 预设与文案都来自 Python（wafer_flow/ui/presets.py），两处界面不各写一份。
function renderPresets(payload) {
  const box = $("#presets");
  box.innerHTML =
    "<span>预设：</span>" +
    payload.presets
      .map((p) => `<button type="button" data-id="${esc(p.id)}" title="${esc(p.note)}">${esc(p.label)}</button>`)
      .join("");
  for (const button of box.querySelectorAll("button")) {
    const preset = payload.presets.find((p) => p.id === button.dataset.id);
    button.onclick = () => applyPreset(preset.config);
  }
}

let timer = null;
function schedule() {
  clearTimeout(timer);
  timer = setTimeout(run, 220);
}

async function boot() {
  try {
    const py = await loadPyodide({ indexURL: PYODIDE_URL });
    await py.loadPackage("pyyaml");
    const zip = await fetch(PKG_URL);
    if (!zip.ok) throw new Error(`pkg.zip: HTTP ${zip.status}`);
    await py.unpackArchive(await zip.arrayBuffer(), "zip", { extractDir: "/home/pyodide" });
    state.api = py.pyimport("wafer_flow.ui.site_api");
    $("#controls").hidden = false;
    syncOutputs();
    setStatus("ready", "内核已就绪 —— 下面的每一帧动画都由它算出来");
    await run();
  } catch (err) {
    setStatus("bad", `仿真内核加载失败：${err.message}`);
    console.error(err);
  }
}

async function run() {
  if (!state.api) return;
  if (state.busy) {
    state.queued = true;
    return;
  }
  state.busy = true;
  setStatus("busy", "推演中…（同一份事件序列，两种调度算法）");
  try {
    const raw = state.api.run(JSON.stringify(config()));
    render(JSON.parse(raw));
    setStatus("ready", "内核已就绪 —— 下面的每一帧动画都由它算出来");
  } catch (err) {
    setStatus("bad", `推演失败：${err.message}`);
    console.error(err);
  } finally {
    state.busy = false;
    if (state.queued) {
      state.queued = false;
      schedule();
    }
  }
}

function render(payload) {
  state.payload = payload;
  $("#main").hidden = false;
  $("#tour-player").srcdoc = payload.tour.html;

  for (const panel of document.querySelectorAll(".panel")) {
    const data = payload.panels[panel.dataset.name];
    $(".head b", panel).textContent = data.label;
    $(".badge", panel).textContent = data.badge;
    $(".summary", panel).textContent = data.summary;
    $("iframe.player", panel).srcdoc = data.html;
    $(".metrics", panel).innerHTML = data.metrics
      .map(([label, value]) => `<div class="metric"><span>${esc(label)}</span><b>${esc(value)}</b></div>`)
      .join("");
    $(".points", panel).innerHTML = data.invariants.map((line) => `<li>${esc(line)}</li>`).join("");
  }

  const verdict = $("#verdict");
  verdict.textContent = payload.verdict;
  verdict.hidden = false;

  $("#cards").innerHTML = payload.compare.cards
    .map(([label, value, hint]) => `<div class="card"><span>${esc(label)}</span><b>${esc(value)}</b><i>${esc(hint)}</i></div>`)
    .join("");
  const caveat = $("#caveat");
  caveat.textContent = payload.compare.caveat;
  caveat.hidden = !payload.compare.caveat;

  $("#table").innerHTML = tableHtml(payload.table);
  $("#legend").innerHTML = LEGEND.map(
    ([kind, label]) => `<span><i style="background:${COLORS[kind]}"></i>${esc(label)}</span>`,
  ).join("");

  $("#charts").innerHTML = Object.entries(payload.gantt)
    .map(([name, gantt]) => {
      const title = payload.panels[name] ? payload.panels[name].label : name;
      return `<figure><figcaption>${esc(title)}</figcaption>${ganttSvg(gantt)}</figure>`;
    })
    .join("");

  renderPresets(payload);
  renderDecisions(payload);
  renderEvents(payload);
}

function tableHtml(table) {
  const head = table.columns.map((c) => `<th>${esc(c)}</th>`).join("");
  const body = table.rows
    .map((row) => `<tr>${row.map((cell) => `<td>${esc(cell)}</td>`).join("")}</tr>`)
    .join("");
  return `<table class="data"><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`;
}

function renderDecisions(payload) {
  const names = Object.keys(payload.decisions);
  const tabs = $("#decision-tabs");
  tabs.innerHTML = names
    .map((name, i) => {
      const label = payload.panels[name] ? payload.panels[name].label : name;
      return `<button type="button" data-name="${esc(name)}" class="${i === 0 ? "on" : ""}">${esc(label)} · 决策</button>`;
    })
    .join("");
  for (const button of tabs.querySelectorAll("button")) {
    button.onclick = () => {
      for (const other of tabs.querySelectorAll("button")) other.classList.toggle("on", other === button);
      drawDecisions(payload, button.dataset.name);
    };
  }
  drawDecisions(payload, names[0]);
}

function drawDecisions(payload, name) {
  const rows = payload.decisions[name] || [];
  const head = ["#", "t", "机械手在", "双臂持有", "腔内", "待料", "动作", "理由"]
    .map((c) => `<th>${esc(c)}</th>`)
    .join("");
  const body = rows
    .map(
      (d) =>
        `<tr><td>${d.n}</td><td>${d.t}</td><td>${esc(d.robot)}</td><td>${esc(d.arms)}</td>` +
        `<td>${esc(d.chambers)}</td><td>${d.pending}</td><td>${esc(d.actions)}</td><td>${esc(d.note)}</td></tr>`,
    )
    .join("");
  $("#decisions").innerHTML = `<table class="data"><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`;
}

/* ---------- 事件序列：页面唯一的数据源，也供下载 ---------- */

const EVENT_LIMIT = 200;

function renderEvents(payload) {
  const names = Object.keys(payload.events || {});
  const tabs = $("#event-tabs");
  tabs.innerHTML = names
    .map((name, i) => {
      const label = payload.panels[name] ? payload.panels[name].label : name;
      return `<button type="button" data-name="${esc(name)}" class="${i === 0 ? "on" : ""}">${esc(label)} · 事件</button>`;
    })
    .join("");
  for (const button of tabs.querySelectorAll("button")) {
    button.onclick = () => {
      for (const other of tabs.querySelectorAll("button")) other.classList.toggle("on", other === button);
      drawEvents(payload, button.dataset.name);
    };
  }
  if (names.length) drawEvents(payload, names[0]);
}

function drawEvents(payload, name) {
  const rows = payload.events[name] || [];
  const head = ["t", "事件", "执行者", "臂", "晶圆", "从", "到", "耗时", "旁白（外行）", "决策（面试官）"]
    .map((c) => `<th>${esc(c)}</th>`)
    .join("");
  const body = rows
    .slice(0, EVENT_LIMIT)
    .map((e) => {
      const detail = e.detail || {};
      // 机械手的臂是 0/1，其余事件的臂没有意义，留空比填 0 诚实。
      const arm = e.actor === "robot" && e.arm !== null ? String(e.arm) : "";
      return (
        `<tr><td>${e.t}</td><td>${esc(e.kind)}</td><td>${esc(e.actor)}</td><td>${arm}</td>` +
        `<td>${esc(e.wafer || "")}</td><td>${esc(e.src || "")}</td><td>${esc(e.dst || "")}</td>` +
        `<td>${detail.duration ?? ""}</td><td>${esc(e.caption || "")}</td>` +
        `<td>${esc(detail.decision || "")}</td></tr>`
      );
    })
    .join("");
  $("#events").innerHTML =
    `<table class="data"><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`;
  $("#event-note").textContent =
    rows.length > EVENT_LIMIT
      ? `共 ${rows.length} 条事件，下表显示前 ${EVENT_LIMIT} 条；下载 JSON 可查看全量。`
      : `共 ${rows.length} 条事件。动画、甘特图、指标都由这一份序列推导。`;
  $("#event-download").onclick = () => downloadJson(name, rows);
}

function downloadJson(name, rows) {
  // 同一份数据，不是同一份文本：Python 会把 42.0 写成 "42.0"，
  // JSON.stringify 写成 42，数值等价，字节不等价。
  const blob = new Blob([JSON.stringify(rows)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `events-${name}.json`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

/* ---------- 甘特图：手写 SVG，刻意不引 plotly ---------- */

function ganttSvg(gantt) {
  const W = 660;
  const left = 56;
  const right = 12;
  const top = 26;
  const rowH = 26;
  const barH = 15;
  const rows = gantt.rows;
  const H = top + rows.length * rowH + 34;
  const span = Math.max(gantt.horizon, 1e-9);
  const x = (t) => left + (t / span) * (W - left - right);

  const parts = [];
  parts.push(`<rect x="0" y="0" width="${W}" height="${H}" fill="#fff"/>`);

  // 时间轴刻度：5 等分的"整"数
  const step = niceStep(span / 5);
  for (let t = 0; t <= span + 1e-9; t += step) {
    const px = x(t);
    parts.push(`<line x1="${px.toFixed(1)}" y1="${top - 6}" x2="${px.toFixed(1)}" y2="${H - 26}" stroke="#E9E7DF" stroke-width="1"/>`);
    parts.push(`<text x="${px.toFixed(1)}" y="${H - 12}" fill="#9A978E" font-size="10" text-anchor="middle">${round(t)}</text>`);
  }

  // 行标签
  rows.forEach((row, i) => {
    const cy = top + i * rowH + barH / 2;
    parts.push(`<text x="${left - 8}" y="${cy + 3.5}" fill="#6B6963" font-size="11" text-anchor="end">${esc(row.label)}</text>`);
    parts.push(`<line x1="${left}" y1="${top + i * rowH + rowH - 2}" x2="${W - right}" y2="${top + i * rowH + rowH - 2}" stroke="#F1EFE8" stroke-width="1"/>`);
  });

  // 色块
  const ypos = new Map(rows.map((row, i) => [row.id, top + i * rowH]));
  for (const s of gantt.spans) {
    const y = ypos.get(s.row);
    if (y === undefined || s.end <= s.start) continue;
    const w = Math.max(x(s.end) - x(s.start), 1);
    const fill = COLORS[s.kind] || COLORS.idle;
    parts.push(`<rect x="${x(s.start).toFixed(1)}" y="${y}" width="${w.toFixed(1)}" height="${barH}" rx="2" fill="${fill}"><title>${esc(s.kind)} ${round(s.start)}–${round(s.end)}</title></rect>`);
    if (s.label) {
      const dark = s.kind === "robot_move" || s.kind === "idle";
      parts.push(`<text x="${(x(s.start) + w / 2).toFixed(1)}" y="${y + barH - 4}" fill="${dark ? "#2C2C2A" : "#fff"}" font-size="9" text-anchor="middle">${esc(s.label)}</text>`);
    }
  }

  // 完成时刻
  for (const d of gantt.done) {
    const px = x(d.t);
    parts.push(`<line x1="${px.toFixed(1)}" y1="${top - 8}" x2="${px.toFixed(1)}" y2="${H - 26}" stroke="#3B6D11" stroke-width="1" stroke-dasharray="2 3" opacity="0.7"/>`);
    parts.push(`<text x="${px.toFixed(1)}" y="${top - 12}" fill="#3B6D11" font-size="9" text-anchor="middle">${esc(d.wafer)}</text>`);
  }

  parts.push(`<text x="${W - right}" y="${H - 12}" fill="#9A978E" font-size="10" text-anchor="end">仿真时间 · 共 ${gantt.events} 条事件</text>`);
  return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="甘特图">${parts.join("")}</svg>`;
}

function niceStep(raw) {
  const pow = Math.pow(10, Math.floor(Math.log10(Math.max(raw, 1e-9))));
  for (const factor of [1, 2, 2.5, 5, 10]) {
    if (factor * pow >= raw) return factor * pow;
  }
  return 10 * pow;
}

function round(value) {
  return Math.round(value * 10) / 10;
}

/* ---------- 事件绑定 ---------- */

// 两个播放器从同一时刻起跑：srcdoc 原样重设一次，浏览器就会重载两个 iframe。
// 只碰 .panels 里的两台机器——导览播放器讲的是流程，跟这场比赛无关。
$("#replay").onclick = () => {
  for (const frame of document.querySelectorAll(".panels iframe.player")) {
    frame.srcdoc = frame.srcdoc;
  }
};

for (const key of PARAMS) {
  $(`#${key}`).addEventListener("input", () => {
    syncOutputs();
    schedule();
  });
}

boot();
