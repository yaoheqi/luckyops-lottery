const slug = decodeURIComponent(location.pathname.split("/").filter(Boolean).pop());
const $ = (selector) => document.querySelector(selector);
const modeNames = { instant: "即抽即发", participant_count: "达到人数后统一开奖", end_time: "指定时间统一开奖" };
const statusNames = { draft: "尚未开放", open: "进行中", completed: "已结束" };
let campaign = null;

function formatDate(value) {
  return value ? new Intl.DateTimeFormat("zh-CN", { dateStyle: "long", timeStyle: "short" }).format(new Date(value)) : "";
}

async function request(path, options = {}) {
  const response = await fetch(path, { headers: options.body ? { "Content-Type": "application/json" } : {}, ...options });
  if (!response.ok) { const data = await response.json().catch(() => ({})); throw new Error(data.detail || "请求失败"); }
  return response.json();
}

function renderResult(result) {
  $("#joinSection").classList.add("hidden");
  const section = $("#resultSection"); section.classList.remove("hidden");
  if (result.is_winner) {
    section.innerHTML = `<div class="result-symbol win">✓</div><h2>恭喜，您已中奖</h2><p class="muted">奖品信息如下，请妥善保存。</p><div class="prize-data"></div><button id="downloadPrizeBtn" class="secondary prize-download" type="button">下载奖品 JSON</button>`;
    section.querySelector(".prize-data").textContent = JSON.stringify(result.prize, null, 2);
    $("#downloadPrizeBtn").addEventListener("click", () => downloadPrize(result.prize));
  } else if (campaign.status === "completed" || campaign.mode === "instant") {
    section.innerHTML = '<div class="result-symbol lose">—</div><h2>本次未中奖</h2><p class="muted">感谢您的参与。</p>';
  } else {
    section.innerHTML = '<div class="result-symbol wait">…</div><h2>参与成功，等待开奖</h2><p class="muted">开奖后刷新页面即可查看结果。</p><button id="checkBtn" class="secondary">刷新结果</button>';
    $("#checkBtn").addEventListener("click", loadCampaign);
  }
}

function downloadPrize(prize) {
  const blob = new Blob([JSON.stringify(prize, null, 2)], { type: "application/json;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `${slug}-prize.json`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

function renderCampaign(data) {
  campaign = data;
  document.title = `${data.title} · 抽奖`;
  $("#campaignTitle").textContent = data.title;
  $("#campaignDescription").textContent = data.description || "欢迎参与本次抽奖活动。";
  $("#modeLabel").textContent = modeNames[data.mode];
  const badge = $("#statusBadge"); badge.textContent = statusNames[data.status]; badge.className = `status-badge status-${data.status}`;
  const meta = [];
  if (data.mode === "participant_count") meta.push(`达到 ${data.participant_target} 人后开奖`);
  if (data.mode === "instant" && data.participant_target) meta.push(`预计共 ${data.participant_target} 人参与`);
  if (data.end_time) meta.push(`${data.mode === "instant" ? "奖品释放至" : "结束时间"}：${formatDate(data.end_time)}`);
  if (data.prize_count) meta.push(`计划中奖 ${data.prize_count} 人`);
  $("#campaignMeta").innerHTML = meta.map((item) => `<span>${item}</span>`).join("");
  $("#drawButton").textContent = data.mode === "instant" ? "立即抽奖" : "参与抽奖";
  $("#joinTitle").textContent = data.mode === "instant" ? "点击按钮立即开奖" : "点击按钮参与抽奖";
  $("#joinHint").textContent = data.mode === "instant"
    ? "无需填写任何信息，点击后立即显示中奖或未中奖结果。"
    : `无需填写任何信息，${data.mode === "participant_count" ? "达到目标人数后" : "到达结束时间后"}统一开奖。`;
  if (data.result) renderResult(data.result);
  else if (data.status !== "open") {
    $("#joinSection").classList.add("hidden"); $("#resultSection").classList.remove("hidden");
    $("#resultSection").innerHTML = `<div class="result-symbol wait">i</div><h2>${data.status === "draft" ? "活动尚未开放" : "活动已结束"}</h2><p class="muted">${data.status === "draft" ? "请稍后再来查看。" : "未查询到您的参与记录。"}</p>`;
  }
}

async function loadCampaign() {
  try {
    renderCampaign(await request(`/api/public/campaigns/${encodeURIComponent(slug)}`));
  } catch (err) {
    $("#campaignTitle").textContent = "无法加载活动"; $("#campaignDescription").textContent = err.message;
    $("#joinSection").classList.add("hidden"); $("#statusBadge").textContent = "不可用";
  }
}

$("#joinForm").addEventListener("submit", async (event) => {
  event.preventDefault(); $("#joinError").textContent = "";
  const button = $("#drawButton"); button.disabled = true; button.textContent = campaign.mode === "instant" ? "正在抽奖…" : "正在参与…";
  try {
    const response = await request(`/api/public/campaigns/${encodeURIComponent(slug)}/participate`, { method: "POST" });
    campaign.status = response.campaign_status;
    const badge = $("#statusBadge"); badge.textContent = statusNames[campaign.status]; badge.className = `status-badge status-${campaign.status}`;
    renderResult(response.result);
  } catch (err) {
    $("#joinError").textContent = err.message; button.disabled = false; button.textContent = campaign.mode === "instant" ? "立即抽奖" : "参与抽奖";
  }
});

loadCampaign();
