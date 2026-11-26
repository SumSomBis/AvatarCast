// AvatarCast Studio – front end (vanilla JS)
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const state = { meta: null, prod: null, mode: "ai", avatar: "anchor_f", uploads: { logo: null, music: null, photo: null, images: [] }, poll: null, libFilter: "" };

async function api(path, opts = {}) {
  const o = { ...opts };
  if (o.body && !(o.body instanceof FormData)) { o.headers = { "Content-Type": "application/json" }; o.body = JSON.stringify(o.body); }
  const r = await fetch(path, o);
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || r.statusText);
  return data;
}
function toast(msg, err = false) {
  const t = $("#toast"); t.textContent = msg; t.className = "show" + (err ? " err" : "");
  clearTimeout(t._h); t._h = setTimeout(() => (t.className = ""), 3800);
}
async function busy(btn, fn) {
  const label = btn.textContent; btn.disabled = true; btn.textContent = "Working…";
  try { return await fn(); } catch (e) { toast(e.message, true); } finally { btn.disabled = false; btn.textContent = label; }
}

// ------------------------------------------------------------ navigation
function showView(v) {
  $$("nav button").forEach((b) => b.classList.toggle("active", b.dataset.view === v));
  $$(".view").forEach((s) => s.classList.toggle("active", s.id === "view-" + v));
  if (v === "library") loadLibrary();
  if (v === "schedules") loadSchedules();
  if (v === "settings") loadSettings();
  if (v === "agent") loadAgent();
}
$$("nav button").forEach((b) => (b.onclick = () => showView(b.dataset.view)));

function showStep(step) {
  const order = ["brief", "script", "video"];
  $$(".step").forEach((s) => s.classList.toggle("hidden", s.id !== "step-" + step));
  $$("#steps li").forEach((li) => {
    const i = order.indexOf(li.dataset.step), cur = order.indexOf(step);
    li.className = i === cur ? "on" : i < cur || canGo(li.dataset.step) ? "done" : "";
  });
  window.scrollTo({ top: 0, behavior: "smooth" });
}
function canGo(step) {
  const p = state.prod; if (!p) return step === "brief";
  if (step === "script") return !!p.script;
  if (step === "video") return !!p.video || ["queued", "rendering"].includes(p.status);
  return true;
}
$$("#steps li").forEach((li) => (li.onclick = () => canGo(li.dataset.step) && goStep(li.dataset.step)));
$$("[data-goto]").forEach((b) => (b.onclick = () => goStep(b.dataset.goto)));
function goStep(s) { if (s === "script") renderScript(); if (s === "video") watchRender(); showStep(s); }

// ------------------------------------------------------------ meta / init
async function init() {
  state.meta = await api("/api/meta");
  const m = state.meta;
  const fill = (sel, obj, labels = true) => ($(sel).innerHTML = Object.entries(Array.isArray(obj) ? Object.fromEntries(obj.map((x) => [x, x])) : obj)
    .map(([k, v]) => `<option value="${k}">${esc(labels ? v : k)}</option>`).join(""));
  fill("#b_format", m.formats); fill("#b_language", m.languages); fill("#b_skin", m.skins); fill("#b_outfit", m.outfits);
  $("#b_outfit").value = "navy";
  const icons = { realistic: "📸", anchor_f: "👩‍💼", anchor_m: "👨‍💼" };
  $("#avatarPick").innerHTML = Object.entries(m.avatars).map(([k, v]) => `<button type="button" data-a="${k}"><span class="ico">${icons[k] || "🙂"}</span>${esc(v)}</button>`).join("");
  $$("#avatarPick button").forEach((b) => (b.onclick = () => setAvatar(b.dataset.a)));
  setAvatar("realistic");
  sysStatus();
  langHint();
  const st = await api("/api/settings");
  $("#b_channel_color").value = st.channel_color || "#c8102e";
  $("#b_channel_name").placeholder = st.channel_name || "Channel name";
  $("#b_ai_disclosure").checked = st.ai_disclosure !== "0";
  const pid = new URLSearchParams(location.search).get("p");
  if (pid) openProduction(pid);
}
function sysStatus() {
  const m = state.meta;
  const line = (on, label, off) => `<div><span class="pill ${on ? "on" : "off"}"></span>${on ? label : off}</div>`;
  const W = { claude: "Claude", gemini: "Gemini", groq: "Groq" }[m.writer];
  $("#sysStatus").innerHTML = line(!!W, `<b>${W}</b> script writer`, "No AI key – verbatim mode") +
    line(true, "<b>Voice</b> engine ready", "") + line(!!m.presenter_engine, `<b>${{ heygen: "HeyGen", did: "D-ID", remote: "Free GPU", local: "Local model" }[m.presenter_engine] || ""}</b> lip-sync`, "No lip-sync (still photo)") +
    line(m.has_pexels, "<b>Pexels</b> stock photos", "Pexels not set (optional)");
  const eng = { heygen: "HeyGen", did: "D-ID", remote: "the free GPU notebook", local: "local model" }[m.presenter_engine];
  $("#engineNote").textContent = eng ? `✓ Lip-sync by ${eng}: the photo will speak the script.`
    : "⚠ No lip-sync engine set: the photo will appear still. Add a HeyGen or D-ID key (or a local model) in Settings.";
  $("#engineNote").className = "pe" + (eng ? "" : " warn");
  $("#aiHint").textContent = W ? `${W} writes a broadcast script in your language from the facts above, and flags claims to verify.`
    : "No AI key in Settings: your text will be used as-is (one story per paragraph). Add a free Gemini key for AI-written scripts.";
}
function setAvatar(a) {
  state.avatar = a;
  $$("#avatarPick button").forEach((b) => b.classList.toggle("on", b.dataset.a === a));
  $("#realRow").classList.toggle("hidden", a !== "realistic");
  $("#illRow").classList.toggle("hidden", a === "realistic");
  updatePresenterImg();
}
$$("#modeToggle button").forEach((b) => (b.onclick = () => { state.mode = b.dataset.mode; $$("#modeToggle button").forEach((x) => x.classList.toggle("on", x === b)); }));
function langHint() {
  const or = $("#b_language").value === "or" && !state.meta?.odia_voice;
  $("#langHint").classList.toggle("hidden", !or);
  $("#langHint").textContent = "⚠ Odia needs an Azure Speech (free tier) or Sarvam key in Settings – otherwise the robotic backup voice is used.";
}
$("#b_language").addEventListener("change", langHint);
$("#b_duration").oninput = (e) => ($("#durVal").textContent = fmtDur(+e.target.value));
$("#b_speech_rate").oninput = (e) => ($("#rateVal").textContent = (+e.target.value).toFixed(2) + "×");
const fmtDur = (s) => (s >= 60 ? `${Math.floor(s / 60)} min ${Math.round(s % 60) ? Math.round(s % 60) + " s" : ""}` : `${Math.round(s)} s`);

// ------------------------------------------------------------ uploads
async function uploadFile(file) {
  const fd = new FormData(); fd.append("file", file);
  return api("/api/uploads", { method: "POST", body: fd });
}
function chip(u, onRemove) {
  const isImg = /\.(png|jpe?g|webp)$/i.test(u.name);
  const el = document.createElement("span"); el.className = "chip";
  el.innerHTML = `${isImg ? `<img src="${u.url}">` : "♪"} ${esc((u.original || u.name).slice(0, 24))} <button title="Remove">✕</button>`;
  $("button", el).onclick = onRemove; return el;
}
function updatePresenterImg() {
  const u = state.uploads.photo;
  $("#presenterImg").src = u ? u.url : "/api/presenter/default.jpg?t=" + (state.meta?.studio_photo || "");
}
function renderChips() {
  const U = state.uploads;
  for (const k of ["logo", "music", "photo"]) {
    const box = $("#" + k + "Chip"); box.innerHTML = "";
    if (U[k]) box.appendChild(chip(U[k], () => { U[k] = null; renderChips(); }));
  }
  const box = $("#imagesChip"); box.innerHTML = "";
  U.images.forEach((u, i) => box.appendChild(chip(u, () => { U.images.splice(i, 1); renderChips(); })));
  updatePresenterImg();
}
for (const k of ["logo", "music", "photo"]) {
  $("#f_" + k).onchange = async (e) => {
    const f = e.target.files[0]; if (!f) return;
    try { state.uploads[k] = await uploadFile(f); renderChips(); } catch (err) { toast(err.message, true); }
    e.target.value = "";
  };
}
$("#f_images").onchange = async (e) => {
  for (const f of e.target.files) { try { state.uploads.images.push(await uploadFile(f)); } catch (err) { toast(err.message, true); } }
  renderChips(); e.target.value = "";
};

// ------------------------------------------------------------ output: TV video or radio audio
function setOutput(o) {
  state.output = o === "radio" ? "radio" : "tv";
  const radio = state.output === "radio";
  $$("#outToggle button").forEach((b) => b.classList.toggle("on", b.dataset.out === state.output));
  document.body.classList.toggle("radio", radio);
  $("#pvTitle").textContent = radio ? "Voice" : "Presenter & voice";
  $("#aiLabelText").textContent = radio ? "End with a spoken note: “read by an AI-generated voice”" : 'Show "AI-generated presenter" label';
  $("#outHint").textContent = radio ? "Audio only: no presenter or video. You get an MP3, a broadcast WAV (48 kHz, EBU R128 loudness) and a transcript." : "";
  $("#btnRender").textContent = radio ? "Generate audio →" : "Generate video →";
  $("#steps li[data-step=video]").textContent = radio ? "3 Audio" : "3 Video";
  $("#b_voice_gender option[value='']").textContent = radio ? "Default (female)" : "Match presenter";
}
$$("#outToggle button").forEach((b) => (b.onclick = () => setOutput(b.dataset.out)));

// ------------------------------------------------------------ brief
const BRIEF_FIELDS = ["title", "format", "language", "duration", "context", "tone", "audience", "instructions", "sources", "rss_url",
  "skin", "outfit", "voice_gender", "speech_rate", "presenter_name", "channel_name", "channel_color"];
function collectBrief() {
  const b = {};
  BRIEF_FIELDS.forEach((f) => { const el = $("#b_" + f); b[f] = el.type === "range" ? +el.value : el.value.trim(); });
  b.ai_disclosure = $("#b_ai_disclosure").checked ? "1" : "0";
  b.mode = state.mode; b.avatar = state.avatar; b.output = state.output || "tv";
  const U = state.uploads;
  b.logo = U.logo?.name || ""; b.music = U.music?.name || ""; b.photo = U.photo?.name || "";
  b.images = U.images.map((u) => u.name);
  b._uploads = U; // for re-opening in the UI
  return b;
}
function fillBrief(b) {
  BRIEF_FIELDS.forEach((f) => { if (b[f] !== undefined) $("#b_" + f).value = b[f]; });
  $("#b_ai_disclosure").checked = b.ai_disclosure !== "0";
  state.mode = b.mode || "ai"; $$("#modeToggle button").forEach((x) => x.classList.toggle("on", x.dataset.mode === state.mode));
  setAvatar(!b.avatar || b.avatar === "photo" ? "realistic" : b.avatar);
  setOutput(b.output);
  langHint();
  state.uploads = b._uploads || { logo: null, music: null, photo: null, images: [] };
  renderChips();
  $("#b_duration").dispatchEvent(new Event("input")); $("#b_speech_rate").dispatchEvent(new Event("input"));
}

$("#btnWrite").onclick = (e) => busy(e.target, async () => {
  const brief = collectBrief();
  if (!brief.context && !brief.rss_url) throw new Error("Add some context, facts or an RSS feed first.");
  if (state.prod && !["queued", "rendering"].includes(state.prod.status)) {
    await api(`/api/productions/${state.prod.id}/brief`, { method: "PUT", body: brief });
  } else {
    state.prod = await api("/api/productions", { method: "POST", body: brief });
    history.replaceState(null, "", "?p=" + state.prod.id);
  }
  e.target.textContent = brief.mode === "ai" && state.meta.has_claude ? "Claude is writing…" : "Building script…";
  state.prod = await api(`/api/productions/${state.prod.id}/script`, { method: "POST" });
  setHeader(); goStep("script");
});

// ------------------------------------------------------------ script editor
const WPS = { en: 2.5, hi: 2.3, or: 2.0, bn: 2.1, ta: 1.9, te: 2.0, mr: 2.1 };
function renderScript() {
  const s = state.prod.script; if (!s) return;
  $("#s_title").value = s.title || "";
  $("#s_ticker").value = (s.ticker || []).join("\n");
  const fc = (s.fact_check || []).filter(Boolean);
  $("#factCheck").innerHTML = fc.length ? `<div class="fact"><b>⚠ Verify before broadcast</b><ul>${fc.map((f) => `<li>${esc(f)}</li>`).join("")}</ul></div>` : "";
  $("#segList").innerHTML = s.segments.map((g, i) => `
    <div class="seg" data-i="${i}">
      <div class="seg-h"><span class="num">${i + 1}</span>
        <input class="h" value="${esc(g.heading)}" placeholder="On-screen headline">
        <button class="ghost up" title="Move up">↑</button><button class="ghost down" title="Move down">↓</button><button class="ghost danger del" title="Delete">✕</button></div>
      <div class="two">
        <label>Narration (spoken)<textarea class="n" rows="4">${esc(g.narration)}</textarea></label>
        <label>On-screen points (one per line)<textarea class="k" rows="4">${esc((g.keypoints || []).join("\n"))}</textarea></label>
      </div>
      <label>Panel image for this segment ${g.image ? `<span class="chip" style="display:inline-flex"><img src="/api/uploads/${esc(g.image)}"></span>` : ""}
        <input type="file" class="img" accept="image/*"></label>
    </div>`).join("");
  $$("#segList .seg").forEach((el) => {
    const i = +el.dataset.i;
    $(".up", el).onclick = () => moveSeg(i, -1); $(".down", el).onclick = () => moveSeg(i, 1);
    $(".del", el).onclick = () => { readScript(); state.prod.script.segments.splice(i, 1); renderScript(); };
    $(".img", el).onchange = async (e) => {
      const f = e.target.files[0]; if (!f) return;
      readScript(); state.prod.script.segments[i].image = (await uploadFile(f)).name; renderScript();
    };
    $$("textarea, input", el).forEach((x) => (x.oninput = estimate));
  });
  estimate();
}
function readScript() {
  const s = state.prod.script;
  s.title = $("#s_title").value.trim();
  s.ticker = $("#s_ticker").value.split("\n").map((x) => x.trim()).filter(Boolean);
  $$("#segList .seg").forEach((el) => {
    const g = s.segments[+el.dataset.i];
    g.heading = $(".h", el).value.trim(); g.narration = $(".n", el).value.trim();
    g.keypoints = $(".k", el).value.split("\n").map((x) => x.trim()).filter(Boolean);
  });
  s.segments = s.segments.filter((g) => g.narration);
  return s;
}
function moveSeg(i, d) {
  readScript(); const a = state.prod.script.segments, j = i + d;
  if (j < 0 || j >= a.length) return; [a[i], a[j]] = [a[j], a[i]]; renderScript();
}
function estimate() {
  const lang = state.prod?.brief?.language || "en";
  const words = $$("#segList .n").reduce((n, t) => n + t.value.split(/\s+/).filter(Boolean).length, 0);
  const rate = +(state.prod?.brief?.speech_rate || 1);
  const secs = words / (WPS[lang] || 2.3) / rate + 6;
  $("#estDur").textContent = `≈ ${fmtDur(secs)} · ${words} words`;
}
$("#btnAddSeg").onclick = () => { readScript(); state.prod.script.segments.push({ heading: "", narration: "", keypoints: [] }); renderScript(); };
async function saveScript() {
  const s = readScript();
  if (!s.segments.length) throw new Error("Add at least one segment with narration.");
  state.prod = await api(`/api/productions/${state.prod.id}/script`, { method: "PUT", body: s });
}
$("#btnSaveScript").onclick = (e) => busy(e.target, async () => { await saveScript(); renderScript(); toast("Script saved"); });
$("#btnRewrite").onclick = (e) => busy(e.target, async () => {
  if (!confirm("Replace the current script with a fresh one from the brief?")) return;
  state.prod = await api(`/api/productions/${state.prod.id}/script`, { method: "POST" }); renderScript(); toast("New script written");
});
$("#btnRender").onclick = (e) => busy(e.target, async () => {
  await saveScript();
  state.prod = await api(`/api/productions/${state.prod.id}/render`, { method: "POST" });
  goStep("video");
});

// ------------------------------------------------------------ render progress / video
function watchRender() {
  clearInterval(state.poll);
  const tick = async () => {
    const p = (state.prod = await api(`/api/productions/${state.prod.id}`));
    const running = ["queued", "rendering"].includes(p.status);
    $("#renderProgress").classList.toggle("hidden", !running && p.status !== "failed");
    $("#barFill").style.width = (p.progress || 0) + "%";
    $("#renderMsg").textContent = p.status === "failed" ? "❌ " + p.message : `${p.progress || 0}% · ${p.message || ""}`;
    if (!running) {
      clearInterval(state.poll);
      if (p.video) showVideo(p);
    }
    setHeader();
  };
  tick(); state.poll = setInterval(tick, 1500);
}
function showVideo(p) {
  $("#videoOut").classList.remove("hidden");
  const radio = /\.mp3$/.test(p.video), name = (p.title || "bulletin").replace(/[^\w\-]+/g, "_");
  const v = p.video + "?t=" + Math.round(p.updated), player = radio ? $("#aplayer") : $("#player");
  $("#player").classList.toggle("hidden", radio); $("#radioOut").classList.toggle("hidden", !radio);
  (radio ? $("#player") : $("#aplayer")).pause();
  if (player.dataset.src !== v) { player.src = v; player.dataset.src = v; }
  $("#dlVideo").href = p.video; $("#dlVideo").setAttribute("download", name + (radio ? ".mp3" : ".mp4"));
  $("#dlVideo").textContent = radio ? "⬇ MP3" : "⬇ MP4";
  $("#dlWav").classList.toggle("hidden", !radio);
  if (radio) { $("#dlWav").href = p.video.replace(/\.mp3$/, ".wav"); $("#dlWav").setAttribute("download", name + ".wav"); }
  $("#dlSrt").href = p.srt; $("#dlSrt").textContent = radio ? "⬇ Transcript (SRT)" : "⬇ Subtitles (SRT)";
  const ok = p.status === "approved";
  $("#btnApprove").textContent = ok ? "Approved ✓ (click to unapprove)" : "✓ Approve for playout";
  $("#btnApprove").className = ok ? "ghost" : "primary";
  $("#videoMsg").textContent = `${fmtDur(p.duration || 0)} · ${p.message || ""}`;
}
$("#btnApprove").onclick = (e) => busy(e.target, async () => {
  const approved = state.prod.status !== "approved";
  state.prod = await api(`/api/productions/${state.prod.id}/approve`, { method: "POST", body: { approved } });
  showVideo(state.prod); toast(approved ? "Approved – it will run on the Playout screen" : "Moved back to review");
});
$("#btnNew").onclick = () => newProduction();

function setHeader() {
  const p = state.prod;
  $("#prodTitle").textContent = p ? p.title : "New production";
  $("#prodSub").innerHTML = p ? `<span class="badge ${p.status}">${p.status}</span> &nbsp;${esc(p.message || "")}` :
    "Describe what you need. The studio writes the script, voices it, animates the presenter and assembles the broadcast video.";
}
function newProduction() {
  clearInterval(state.poll); state.prod = null; history.replaceState(null, "", "/");
  fillBrief({ duration: 90, speech_rate: 1, format: "news_bulletin", language: "en", outfit: "navy", skin: "wheat", channel_color: $("#b_channel_color").value });
  ["title", "context", "tone", "audience", "instructions", "sources", "rss_url", "presenter_name", "channel_name"].forEach((f) => ($("#b_" + f).value = ""));
  $("#videoOut").classList.add("hidden"); $("#player").removeAttribute("src"); $("#player").dataset.src = "";
  setHeader(); showStep("brief"); showView("create");
}
async function openProduction(id) {
  try {
    state.prod = await api(`/api/productions/${id}`);
    history.replaceState(null, "", "?p=" + id);
    fillBrief(state.prod.brief || {}); setHeader(); showView("create");
    $("#videoOut").classList.add("hidden");
    const p = state.prod;
    if (p.video || ["queued", "rendering"].includes(p.status) || (p.status === "failed" && p.script)) goStep("video");
    else if (p.script) goStep("script");
    else showStep("brief");
  } catch (e) { toast(e.message, true); }
}

// ------------------------------------------------------------ library
$$("#libFilter button").forEach((b) => (b.onclick = () => { state.libFilter = b.dataset.f; $$("#libFilter button").forEach((x) => x.classList.toggle("on", x === b)); loadLibrary(); }));
async function loadLibrary() {
  const items = await api("/api/productions" + (state.libFilter ? "?status=" + state.libFilter : ""));
  $("#libList").innerHTML = items.length ? items.map((p) => `
    <div class="item" data-id="${p.id}">
      <div class="thumb" style="${p.thumb ? `background-image:url('${p.thumb}?t=${Math.round(p.updated)}')` : ""}">${p.thumb ? "" : p.brief?.output === "radio" ? "📻 RADIO" : esc(p.status)}</div>
      <div class="meta"><h3>${esc(p.title)}</h3>
        <span class="badge ${p.status}">${p.status}</span>
        <small class="muted"> ${new Date(p.created * 1000).toLocaleString()}${p.duration ? " · " + fmtDur(p.duration) : ""}</small>
        <div style="margin-top:8px"><button class="ghost small danger del">Delete</button></div></div>
    </div>`).join("") : `<div class="empty">Nothing here yet.</div>`;
  $$("#libList .item").forEach((el) => {
    el.onclick = () => openProduction(el.dataset.id);
    $(".del", el).onclick = async (e) => {
      e.stopPropagation(); if (!confirm("Delete this production and its video?")) return;
      try { await api(`/api/productions/${el.dataset.id}`, { method: "DELETE" }); loadLibrary(); } catch (err) { toast(err.message, true); }
    };
  });
}

// ------------------------------------------------------------ schedules
const DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];
$("#sc_days").innerHTML = DAYS.map((d) => `<label><input type="checkbox" value="${d}" checked>${d}</label>`).join("");
$("#btnSchedule").onclick = () => {
  const b = collectBrief();
  if (!b.context && !b.rss_url) return toast("Fill in the brief (context or RSS feed) first.", true);
  state.schedAgent = false; $("#sc_agentRow").classList.add("hidden"); $("#sc_agent").checked = false;
  $("#sc_name").value = b.title || ""; $("#schedDlg").showModal();
};
$("#sc_ok").onclick = async (e) => {
  e.preventDefault();
  const days = $$("#sc_days input:checked").map((x) => x.value);
  if (!$("#sc_name").value.trim() || !days.length) return toast("Name and at least one day are required", true);
  const brief = state.schedAgent && $("#sc_agent").checked ? { ...agentBrief(), agentic: true, agent_goal: agentGoal(), title: $("#sc_name").value.trim() } : collectBrief();
  try {
    await api("/api/schedules", { method: "POST", body: { name: $("#sc_name").value.trim(), hour: +$("#sc_hour").value, minute: +$("#sc_minute").value,
      days: days.join(","), rss_url: brief.rss_url, auto_approve: $("#sc_auto").checked, brief } });
    $("#schedDlg").close(); toast("Schedule created"); showView("schedules");
  } catch (err) { toast(err.message, true); }
};
async function loadSchedules() {
  const list = await api("/api/schedules");
  $("#schedList").innerHTML = list.length ? list.map((s) => `
    <div class="sched" data-id="${s.id}">
      <div class="time">${String(s.hour).padStart(2, "0")}:${String(s.minute).padStart(2, "0")}</div>
      <div class="info"><b>${esc(s.name)}</b> ${s.enabled ? "" : '<span class="badge">paused</span>'} ${s.auto_approve ? '<span class="badge approved">auto-approve</span>' : '<span class="badge review">editor review</span>'}
        <small>${esc(s.days)} · ${esc(state.meta.languages[s.brief.language] || "")} · ${s.brief.agentic ? "🤖 Agent desk" : s.rss_url ? "RSS: " + esc(s.rss_url) : "fixed brief"}
        ${s.next_run ? " · next: " + new Date(s.next_run).toLocaleString() : ""}${s.last_run ? " · last: " + new Date(s.last_run * 1000).toLocaleString() : ""}</small></div>
      <button class="ghost small run">Run now</button><button class="ghost small tog">${s.enabled ? "Pause" : "Resume"}</button><button class="ghost small danger del">Delete</button>
    </div>`).join("") : `<div class="empty">No schedules yet. Fill in a brief and choose “Save as daily schedule”.</div>`;
  $$("#schedList .sched").forEach((el) => {
    const id = el.dataset.id;
    $(".run", el).onclick = (e) => busy(e.target, async () => { const p = await api(`/api/schedules/${id}/run`, { method: "POST" }); toast("Production started"); openProduction(p.id); });
    $(".tog", el).onclick = async () => { await api(`/api/schedules/${id}/toggle`, { method: "POST" }); loadSchedules(); };
    $(".del", el).onclick = async () => { if (confirm("Delete schedule?")) { await api(`/api/schedules/${id}`, { method: "DELETE" }); loadSchedules(); } };
  });
}

// ------------------------------------------------------------ agent desk
const AG_TOOLS = { read_feed: "📰 Read feed", read_page: "🌐 Read page", save_facts: "🗒 Save fact sheet", write_script: "✍ Write script",
  review_script: "🔎 Editor review", render_video: "🎬 Render video", finish: "✓ Finish" };
$("#ag_duration").oninput = () => ($("#agDurVal").textContent = $("#ag_duration").value + " s");
state.agImages = [];
function renderAgImages() {
  const box = $("#agImagesChip"); box.innerHTML = "";
  state.agImages.forEach((u, i) => box.appendChild(chip(u, () => { state.agImages.splice(i, 1); renderAgImages(); })));
}
$("#ag_images").onchange = async (e) => {
  for (const f of e.target.files) { try { state.agImages.push(await uploadFile(f)); } catch (err) { toast(err.message, true); } }
  renderAgImages(); e.target.value = "";
};
function agentBrief() {
  return { format: $("#ag_format").value, language: $("#ag_language").value, duration: +$("#ag_duration").value,
    context: $("#ag_context").value.trim(), avatar: "realistic", speech_rate: 1, output: $("#ag_output").value,
    images: $("#ag_output").value === "radio" ? [] : state.agImages.map((u) => u.name) };
}
$("#ag_output").onchange = () => {
  const radio = $("#ag_output").value === "radio";
  $("#agImagesRow").classList.toggle("hidden", radio);
  $("#agRenderText").textContent = radio ? "Make the radio audio when the editor agent passes the script"
    : "Render the video when the editor agent passes the script";
};
function agentGoal() {
  const src = $("#ag_sources").value.split("\n").map((x) => x.trim()).filter(Boolean);
  return $("#ag_goal").value.trim() + (src.length ? "\nSources to research:\n" + src.map((x) => "- " + x).join("\n") : "");
}
async function loadAgent() {
  if (!$("#ag_format").options.length) {
    const opts = (o) => Object.entries(o).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join("");
    $("#ag_format").innerHTML = opts(state.meta.formats); $("#ag_language").innerHTML = opts(state.meta.languages);
  }
  const runs = await api("/api/agent/runs");
  $("#agRuns").innerHTML = runs.length ? runs.map((r) => `
    <div class="agrun" data-id="${r.id}"><span class="badge ${r.status}">${r.status}</span>
      <span class="g">${esc(r.goal.split("\n")[0])}</span><small class="muted">${new Date(r.created * 1000).toLocaleString()}</small></div>`).join("")
    : `<div class="empty">No agent runs yet.</div>`;
  $$("#agRuns .agrun").forEach((el) => (el.onclick = () => watchAgent(el.dataset.id)));
  if (!state.agentRun && runs.length) watchAgent(runs[0].id);
}
$("#btnAgentRun").onclick = (e) => busy(e.target, async () => {
  if (!$("#ag_goal").value.trim()) return toast("Describe what the agent should produce.", true);
  const r = await api("/api/agent/runs", { method: "POST", body: { goal: agentGoal(), brief: agentBrief(), auto_render: $("#ag_render").checked } });
  toast("Agent started"); await loadAgent(); watchAgent(r.id);
});
$("#btnAgentSched").onclick = () => {
  if (!$("#ag_goal").value.trim()) return toast("Describe what the agent should produce.", true);
  state.schedAgent = true; $("#sc_agentRow").classList.remove("hidden"); $("#sc_agent").checked = true;
  $("#sc_name").value = ""; $("#schedDlg").showModal();
};
function watchAgent(id) {
  state.agentRun = id; clearInterval(state.agentPoll);
  const tick = async () => {
    let r; try { r = await api(`/api/agent/runs/${id}`); } catch (e) { clearInterval(state.agentPoll); return toast(e.message, true); }
    if (state.agentRun !== id) return;
    drawAgentRun(r);
    const p = r.production, live = ["queued", "running"].includes(r.status) || (p && ["queued", "rendering"].includes(p.status));
    if (!live) { clearInterval(state.agentPoll); if ($("#view-agent").classList.contains("active")) loadAgent(); }
  };
  tick(); state.agentPoll = setInterval(tick, 2000);
}
function drawAgentRun(r) {
  const p = r.production, running = ["queued", "running"].includes(r.status);
  $("#agRunTitle").innerHTML = `Agent activity <span class="badge ${r.status}">${r.status}</span>`;
  $("#agRunHead").innerHTML = `<p class="muted" style="white-space:pre-wrap;margin-bottom:10px">${esc(r.goal)}</p>`
    + (r.summary ? `<div class="agsum">${esc(r.summary)}</div>` : "")
    + (p ? `<p class="hint" style="margin-bottom:10px">Production: <b>${esc(p.title)}</b> · <span class="badge ${p.status}">${p.status}</span>${p.status === "rendering" ? " " + p.progress + "%" : ""} ${esc(p.message || "")}</p>` : "")
    + `<div class="actions left">${p ? `<button class="ghost small" id="agOpen">Open production</button>` : ""}${running ? `<button class="ghost small danger" id="agStop">Stop agent</button>` : ""}</div>`;
  if ($("#agOpen")) $("#agOpen").onclick = () => openProduction(p.id);
  if ($("#agStop")) $("#agStop").onclick = async () => { await api(`/api/agent/runs/${r.id}/stop`, { method: "POST" }); toast("Stopping after the current step"); };
  const steps = r.steps || [];
  $("#agSteps").innerHTML = steps.map((s) => {
    const res = String(s.result ?? ""), err = res.startsWith("ERROR") || res.startsWith("REVISE"), ok = res.startsWith("PASS") || s.tool === "finish";
    const args = Object.keys(s.args || {}).length ? JSON.stringify(s.args, null, 2) : "";
    return `<div class="agstep ${err ? "err" : ok ? "ok" : ""}"><div class="tool">${s.n}. ${esc(AG_TOOLS[s.tool] || s.tool)}</div>
      <div class="thought">${esc(s.thought)}</div>
      <details><summary>Details</summary>${args ? `<pre>${esc(args)}</pre>` : ""}<pre>${esc(res)}</pre></details></div>`;
  }).join("") + (running ? `<div class="agstep"><div class="thought">Thinking…</div></div>` : "") || `<div class="empty">Waiting to start…</div>`;
}

// ------------------------------------------------------------ settings
const ST = ["anthropic_api_key", "claude_model", "tts_engine", "did_api_key", "pexels_api_key", "channel_name", "channel_color",
  "presenter_engine", "heygen_api_key", "heygen_avatar_id", "local_presenter_cmd", "local_presenter_cwd",
  "script_writer", "gemini_api_key", "gemini_model", "groq_api_key", "groq_model",
  "remote_lipsync_url", "remote_lipsync_token", "remote_lipsync_quality",
  "azure_speech_key", "azure_speech_region", "sarvam_api_key"];
let defLogo = "", studioPhoto = "";
async function loadSettings() {
  const s = await api("/api/settings");
  ST.forEach((k) => ($("#st_" + k).value = s[k] || (k === "channel_color" ? "#c8102e" : "")));
  $("#st_ai_disclosure").checked = s.ai_disclosure !== "0";
  defLogo = s.channel_logo || ""; drawDefLogo();
  studioPhoto = s.presenter_photo || ""; drawStudioPhoto();
}
function drawStudioPhoto() {
  const box = $("#studioPhotoChip"); box.innerHTML = "";
  $("#stPresenterImg").src = studioPhoto ? "/api/uploads/" + studioPhoto : "/api/presenter/default.jpg?bundled=" + Date.now();
  if (studioPhoto) box.appendChild(chip({ name: studioPhoto, url: "/api/uploads/" + studioPhoto }, () => { studioPhoto = ""; drawStudioPhoto(); }));
}
$("#f_studio_photo").onchange = async (e) => { const f = e.target.files[0]; if (f) { studioPhoto = (await uploadFile(f)).name; drawStudioPhoto(); } e.target.value = ""; };
$("#btnRemoteTest").onclick = (e) => busy(e.target, async () => {
  const body = {}; ["remote_lipsync_url", "remote_lipsync_token", "remote_lipsync_quality"].forEach((k) => (body[k] = $("#st_" + k).value.trim()));
  await api("/api/settings", { method: "POST", body });
  const h = await api("/api/remote/health");
  toast(`Connected ✓ GPU: ${h.gpu || "?"} · jobs waiting: ${h.queue ?? 0}`);
});
$("#btnHgList").onclick = (e) => busy(e.target, async () => {
  const list = await api("/api/heygen/avatars");
  $("#hgList").innerHTML = list.slice(0, 300).map((a) => `<button type="button" data-id="${a.type === "talking_photo" ? "tp:" : ""}${esc(a.id)}" title="${esc(a.name)}">
    ${a.preview ? `<img src="${esc(a.preview)}" loading="lazy">` : ""}${esc((a.name || a.id).slice(0, 22))}</button>`).join("") || "No avatars returned.";
  $$("#hgList button").forEach((b) => (b.onclick = () => { $("#st_heygen_avatar_id").value = b.dataset.id; toast("Avatar selected – remember to save"); }));
});
function drawDefLogo() {
  const box = $("#defLogoChip"); box.innerHTML = "";
  if (defLogo) box.appendChild(chip({ name: defLogo, url: "/api/uploads/" + defLogo }, () => { defLogo = ""; drawDefLogo(); }));
}
$("#f_default_logo").onchange = async (e) => { const f = e.target.files[0]; if (f) { defLogo = (await uploadFile(f)).name; drawDefLogo(); } e.target.value = ""; };
$("#btnSaveSettings").onclick = (e) => busy(e.target, async () => {
  const body = {}; ST.forEach((k) => (body[k] = $("#st_" + k).value.trim()));
  body.ai_disclosure = $("#st_ai_disclosure").checked ? "1" : "0"; body.channel_logo = defLogo; body.presenter_photo = studioPhoto;
  await api("/api/settings", { method: "POST", body });
  state.meta = await api("/api/meta"); sysStatus(); langHint(); loadSettings(); toast("Settings saved");
});

init().catch((e) => toast(e.message, true));
