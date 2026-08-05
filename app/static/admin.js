const state = { token: localStorage.getItem("admin_token") || "", campaigns: [], importCampaignId: null, importReady: false };
const $ = (selector) => document.querySelector(selector);
const modeNames = { instant: "即抽即发", participant_count: "人数开奖", end_time: "定时开奖" };
const statusNames = { draft: "草稿", open: "进行中", completed: "已结束" };
const modeHints = {
  instant: "每次参与立即显示中奖或未中奖。按总人数时动态调整概率并保证库存发完；按总时间时奖品在时间范围内随机释放，库存发完后结束。",
  participant_count: "先收集参与者，达到目标人数后自动随机选出指定数量的中奖者，也可以提前手动开奖。",
  end_time: "先收集参与者，到达结束时间后自动随机开奖，也可以提前手动开奖。"
};
const fieldNames = {
  slug: "参与链接标识", title: "活动名称", participant_target: "目标参与人数",
  prize_count: "中奖份数", end_time: "结束时间"
};

function esc(value) {
  return String(value ?? "").replace(/[&<>'"]/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;" })[char]);
}

async function api(path, options = {}) {
  const headers = new Headers(options.headers || {});
  headers.set("Authorization", `Bearer ${state.token}`);
  if (options.body && !(options.body instanceof FormData)) headers.set("Content-Type", "application/json");
  const response = await fetch(path, { ...options, headers });
  if (response.status === 401) {
    showLogin("登录已失效，请重新输入令牌");
    throw new Error("管理员令牌无效");
  }
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(readableError(data.detail, response.status));
  }
  return response;
}

function readableError(detail, status) {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail.map((item) => {
      const field = item.loc?.[item.loc.length - 1];
      let message = String(item.msg || "输入不正确").replace(/^Value error,\s*/i, "");
      if (field === "slug" && message.includes("pattern")) message = "只能使用小写英文、数字和连字符，且至少 3 位";
      return `${fieldNames[field] || field || "表单"}：${message}`;
    }).join("；");
  }
  return `请求失败（${status}）`;
}

function generatedSlug() {
  return `lottery-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`;
}

function showLogin(message = "") {
  $("#appView").classList.add("hidden");
  $("#loginView").classList.remove("hidden");
  $("#loginError").textContent = message;
}

function showApp() {
  $("#loginView").classList.add("hidden");
  $("#appView").classList.remove("hidden");
}

function toast(message) {
  const node = $("#toast");
  node.textContent = message;
  node.classList.remove("hidden");
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => node.classList.add("hidden"), 2600);
}

function confirmAction(message, title = "请确认操作") {
  const dialog = $("#confirmDialog");
  const okButton = $("#confirmOkBtn");
  const cancelButton = $("#confirmCancelBtn");
  const closeButton = $("#confirmCloseBtn");
  $("#confirmTitle").textContent = title;
  $("#confirmMessage").textContent = message;
  return new Promise((resolve) => {
    let settled = false;
    const finish = (value) => {
      if (settled) return;
      settled = true;
      if (dialog.open) dialog.close();
      resolve(value);
    };
    okButton.onclick = () => finish(true);
    cancelButton.onclick = () => finish(false);
    closeButton.onclick = () => finish(false);
    dialog.oncancel = () => finish(false);
    dialog.onclose = () => finish(false);
    dialog.showModal();
  });
}

function formatDate(value) {
  return value ? new Intl.DateTimeFormat("zh-CN", { dateStyle: "medium", timeStyle: "short" }).format(new Date(value)) : "—";
}

function campaignUrl(slug) {
  return `${location.origin}/c/${encodeURIComponent(slug)}`;
}

async function copyText(value) {
  if (navigator.clipboard?.writeText) return navigator.clipboard.writeText(value);
  const input = document.createElement("textarea");
  input.value = value; input.style.position = "fixed"; input.style.opacity = "0";
  document.body.appendChild(input); input.select(); document.execCommand("copy"); input.remove();
}

function downloadText(filename, value) {
  const url = URL.createObjectURL(new Blob([value], { type: "text/plain;charset=utf-8" }));
  const link = document.createElement("a"); link.href = url; link.download = filename;
  document.body.appendChild(link); link.click(); link.remove(); URL.revokeObjectURL(url);
}

function renderCampaigns() {
  const totals = state.campaigns.reduce((acc, item) => {
    acc.participants += item.stats.participants;
    acc.winners += item.stats.winners;
    acc.inventory += item.stats.remaining;
    return acc;
  }, { participants: 0, winners: 0, inventory: 0 });
  $("#summary").innerHTML = [
    ["活动总数", state.campaigns.length], ["累计参与", totals.participants], ["已发奖品", totals.winners], ["可用库存", totals.inventory]
  ].map(([label, value]) => `<div class="summary-item"><span>${label}</span><strong>${value}</strong></div>`).join("");
  $("#listMeta").textContent = `共 ${state.campaigns.length} 个活动`;
  const list = $("#campaignList");
  if (!state.campaigns.length) {
    list.innerHTML = '<div class="empty-state">暂无活动，点击右上角“新建活动”开始。</div>';
    return;
  }
  list.innerHTML = state.campaigns.map((item) => `
    <article class="campaign-row">
      <div class="campaign-title"><strong>${esc(item.title)}</strong><small>/c/${esc(item.slug)}</small></div>
      <div class="mode-cell"><span class="status-badge status-${item.status}">${statusNames[item.status]}</span><div class="muted" style="font-size:.75rem;margin-top:5px">${modeNames[item.mode]}</div></div>
      <div class="metric"><span>参与</span><strong>${item.stats.participants}</strong></div>
      <div class="metric"><span>中奖</span><strong>${item.stats.winners}</strong></div>
      <div class="metric"><span>剩余奖品</span><strong>${item.stats.remaining}</strong></div>
      <button class="secondary row-action" data-detail="${item.id}">${item.status === "draft" ? "继续配置" : item.status === "open" && item.mode !== "instant" ? "开奖管理" : item.status === "completed" ? "查看结果" : "查看发放"}</button>
    </article>`).join("");
}

async function loadCampaigns() {
  const response = await api("/api/admin/campaigns");
  state.campaigns = await response.json();
  renderCampaigns();
}

function modeFields() {
  const mode = $("#modeSelect").value;
  const basis = $("#instantBasis").value;
  const useTarget = mode === "participant_count" || (mode === "instant" && basis === "participant_target");
  const useEndTime = mode === "end_time" || (mode === "instant" && basis === "end_time");
  $("#instantBasisField").classList.toggle("hidden", mode !== "instant");
  $("#targetField").classList.toggle("hidden", !useTarget);
  $("#endTimeField").classList.toggle("hidden", !useEndTime);
  $("#prizeCountField").classList.toggle("hidden", mode === "instant");
  $("#targetLabel").textContent = mode === "instant" ? "预计总参与人数" : "目标参与人数";
  $("#createForm [name=participant_target]").required = useTarget;
  $("#createForm [name=end_time]").required = useEndTime;
  $("#createForm [name=prize_count]").required = mode !== "instant";
  $("#modeHint").textContent = modeHints[mode];
}

function openImport(id) {
  state.importCampaignId = String(id); state.importReady = false;
  $("#importForm").reset(); $("#commitImportBtn").disabled = true;
  $("#importPreview").textContent = "输入数据后点击“检查数据”";
  $("#importError").textContent = "";
  if ($("#detailDialog").open) $("#detailDialog").close();
  $("#importDialog").showModal();
}

async function openDetail(id) {
  const response = await api(`/api/admin/campaigns/${id}`);
  const item = await response.json();
  $("#detailTitle").textContent = item.title;
  const hasInventory = item.stats.inventory > 0;
  const actions = [
    item.status === "draft" ? `<button class="${hasInventory ? "secondary" : "primary"}" data-import="${item.id}">${hasInventory ? "继续导入奖品" : "导入奖品"}</button>${hasInventory ? `<button class="primary" data-publish="${item.id}">发布活动</button>` : ""}` : "",
    item.status === "open" && item.mode !== "instant" ? `<button class="primary" data-draw="${item.id}">立即开奖</button>` : "",
    `<a class="secondary" style="display:inline-grid;place-items:center;text-decoration:none" href="/c/${encodeURIComponent(item.slug)}" target="_blank">打开参与页</a>`,
    `<button class="secondary" data-copy-link="${esc(item.slug)}">复制参与链接</button>`,
    `<button class="secondary" data-export-link="${esc(item.slug)}">导出链接 TXT</button>`,
    `<button class="secondary" data-export="${item.id}">导出 CSV</button>`
  ].join("");
  const nextStep = item.status === "draft"
    ? (hasInventory ? `已导入 ${item.stats.inventory} 份奖品，可以继续导入或发布活动。` : "草稿已创建，下一步请先导入奖品。")
    : item.status === "open"
      ? (item.mode === "instant" ? "活动进行中：分享参与页后，系统会在每次参与时立即发奖。" : `活动进行中：${item.mode === "participant_count" ? "达到目标人数后" : "到达结束时间后"}系统自动开奖，也可以点击“立即开奖”。`)
      : `开奖已完成，共 ${item.stats.winners} 人中奖，可以查看记录或导出结果。`;
  const rows = item.participations.map((entry) => `<tr><td>${esc(entry.name)}</td><td>${entry.is_winner ? "中奖" : "—"}</td><td>${entry.prize ? esc(JSON.stringify(entry.prize)) : "—"}</td><td>${formatDate(entry.created_at)}</td></tr>`).join("");
  $("#detailContent").innerHTML = `
    <div class="next-step"><span>当前进度</span><strong>${esc(nextStep)}</strong></div>
    <div class="detail-toolbar">${actions}</div>
    <div class="detail-stats">
      <div class="detail-stat"><span>状态</span><strong>${statusNames[item.status]}</strong></div>
      <div class="detail-stat"><span>参与人数</span><strong>${item.stats.participants}</strong></div>
      <div class="detail-stat"><span>中奖人数</span><strong>${item.stats.winners}</strong></div>
      <div class="detail-stat"><span>剩余库存</span><strong>${item.stats.remaining}</strong></div>
    </div>
    <p class="helper">模式：${modeNames[item.mode]} · 创建于 ${formatDate(item.created_at)}${item.end_time ? ` · 结束时间 ${formatDate(item.end_time)}` : ""}</p>
    <h2 style="margin:22px 0 10px">参与记录</h2>
    <div class="table-wrap"><table><thead><tr><th>参与者</th><th>结果</th><th>奖品</th><th>参与时间</th></tr></thead><tbody>${rows || '<tr><td colspan="4" class="muted">暂无参与记录</td></tr>'}</tbody></table></div>`;
  if (!$("#detailDialog").open) $("#detailDialog").showModal();
}

async function importRequest(dryRun) {
  const form = new FormData();
  form.set("text_content", $("#prizeText").value);
  form.set("dry_run", String(dryRun));
  const file = $("#prizeFile").files[0];
  if (file) form.set("file", file);
  const response = await api(`/api/admin/campaigns/${state.importCampaignId}/prizes/import`, { method: "POST", body: form });
  return response.json();
}

function renderImportPreview(result) {
  const lines = [`识别格式：${result.detected_format}`, `有效奖品：${result.valid_count} 条`];
  if (result.errors.length) lines.push("", "错误：", ...result.errors);
  if (result.preview.length) lines.push("", "预览：", ...result.preview.map((row, i) => `${i + 1}. ${JSON.stringify(row)}`));
  $("#importPreview").textContent = lines.join("\n");
  state.importReady = result.valid_count > 0 && result.errors.length === 0;
  $("#commitImportBtn").disabled = !state.importReady;
}

document.addEventListener("click", async (event) => {
  const closeId = event.target.dataset.close;
  if (closeId) document.getElementById(closeId).close();
  const detailId = event.target.dataset.detail;
  if (detailId) openDetail(detailId).catch((err) => toast(err.message));
  const importId = event.target.dataset.import;
  if (importId) openImport(importId);
  const publishId = event.target.dataset.publish;
  if (publishId && await confirmAction("发布后将不能继续导入奖品，确认发布？", "发布活动")) {
    try { await api(`/api/admin/campaigns/${publishId}/publish`, { method: "POST" }); await loadCampaigns(); await openDetail(publishId); toast("活动已发布，可以分享参与链接"); } catch (err) { toast(err.message); }
  }
  const drawId = event.target.dataset.draw;
  if (drawId && await confirmAction("将立即结束活动并随机分配奖品，确认开奖？", "立即开奖")) {
    try { await api(`/api/admin/campaigns/${drawId}/draw`, { method: "POST" }); await loadCampaigns(); await openDetail(drawId); toast("开奖完成"); } catch (err) { toast(err.message); }
  }
  const copySlug = event.target.dataset.copyLink;
  if (copySlug) {
    try { await copyText(campaignUrl(copySlug)); toast("参与链接已复制"); } catch { toast("复制失败，请使用导出链接"); }
  }
  const exportSlug = event.target.dataset.exportLink;
  if (exportSlug) downloadText(`${exportSlug}-link.txt`, `${campaignUrl(exportSlug)}\n`);
  const exportId = event.target.dataset.export;
  if (exportId) {
    try {
      const response = await api(`/api/admin/campaigns/${exportId}/export`);
      const blob = await response.blob(); const url = URL.createObjectURL(blob);
      const link = document.createElement("a"); link.href = url; link.download = "lottery-results.csv"; link.click(); URL.revokeObjectURL(url);
    } catch (err) { toast(err.message); }
  }
});

$("#loginForm").addEventListener("submit", async (event) => {
  event.preventDefault(); state.token = $("#tokenInput").value.trim();
  try { await loadCampaigns(); localStorage.setItem("admin_token", state.token); showApp(); } catch (err) { $("#loginError").textContent = err.message; }
});
$("#logoutBtn").addEventListener("click", () => { localStorage.removeItem("admin_token"); state.token = ""; showLogin(); });
$("#newCampaignBtn").addEventListener("click", () => { $("#createForm").reset(); modeFields(); $("#createError").textContent = ""; $("#createDialog").showModal(); });
$("#refreshBtn").addEventListener("click", () => loadCampaigns().catch((err) => toast(err.message)));
$("#clearDataBtn").addEventListener("click", async () => {
  if (!state.campaigns.length) return toast("当前没有可清空的数据");
  if (!await confirmAction(`将永久删除 ${state.campaigns.length} 个活动及其全部奖品和参与记录，此操作无法恢复，确认继续？`, "清空全部数据")) return;
  try {
    const response = await api("/api/admin/data", { method: "DELETE" });
    const result = await response.json();
    ["createDialog", "importDialog", "detailDialog"].forEach((id) => { const dialog = document.getElementById(id); if (dialog.open) dialog.close(); });
    await loadCampaigns(); toast(`已清空 ${result.deleted_campaigns} 个活动`);
  } catch (err) { toast(err.message); }
});
$("#modeSelect").addEventListener("change", modeFields);
$("#instantBasis").addEventListener("change", modeFields);
$("#createForm").addEventListener("submit", async (event) => {
  event.preventDefault(); const data = Object.fromEntries(new FormData(event.target));
  data.slug = data.slug.trim().toLowerCase() || generatedSlug();
  if (!/^[a-z0-9][a-z0-9-]{1,78}[a-z0-9]$/.test(data.slug)) {
    $("#createError").textContent = "参与链接标识只能使用小写英文、数字和连字符，且至少 3 位；也可以留空自动生成。";
    return;
  }
  ["participant_target", "prize_count"].forEach((key) => data[key] = data[key] ? Number(data[key]) : null);
  data.end_time = data.end_time ? new Date(data.end_time).toISOString() : null;
  if (data.mode === "instant") {
    data.prize_count = null;
    if ($("#instantBasis").value === "participant_target") data.end_time = null;
    else data.participant_target = null;
  } else if (data.mode === "participant_count") data.end_time = null;
  else data.participant_target = null;
  try {
    const response = await api("/api/admin/campaigns", { method: "POST", body: JSON.stringify(data) });
    const created = await response.json();
    $("#createDialog").close(); await loadCampaigns(); openImport(created.id); toast("草稿已创建，请导入奖品");
  } catch (err) { $("#createError").textContent = err.message; }
});
$("#previewImportBtn").addEventListener("click", async () => {
  $("#importError").textContent = "";
  try { renderImportPreview(await importRequest(true)); } catch (err) { $("#importError").textContent = err.message; }
});
$("#importForm").addEventListener("submit", async (event) => {
  event.preventDefault(); if (!state.importReady) return;
  try {
    const campaignId = state.importCampaignId;
    const result = await importRequest(false);
    $("#importDialog").close();
    let published = false;
    let publishError = "";
    if (await confirmAction(`已导入 ${result.imported_count} 份奖品，是否立即发布活动？`, "立即发布活动")) {
      try { await api(`/api/admin/campaigns/${campaignId}/publish`, { method: "POST" }); published = true; }
      catch (err) { publishError = err.message; }
    }
    await loadCampaigns(); await openDetail(campaignId);
    toast(publishError || (published ? "活动已发布，可以分享参与链接" : `已导入 ${result.imported_count} 份奖品`));
  } catch (err) { $("#importError").textContent = err.message; }
});

if (state.token) loadCampaigns().then(showApp).catch(() => showLogin()); else showLogin();
