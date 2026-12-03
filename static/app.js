const $ = (id) => document.getElementById(id);
const STAGES = ["resolve", "login", "subtitle", "asr", "save"];
let timer = null;
let pollFails = 0;
let lastResult = null;

const urlCode = new URLSearchParams(location.search).get("code");
if (urlCode) localStorage.setItem("bili_code", urlCode);

function api(url, options) {
  const opts = Object.assign({}, options);
  const code = localStorage.getItem("bili_code") || "";
  opts.headers = Object.assign({}, opts.headers, { "X-Access-Code": code });
  return fetch(url, opts);
}

function setDot(kind) {
  $("dot").className = "dot" + (kind ? " " + kind : "");
}

function setStatus(text) {
  $("status-text").textContent = text;
}

function markSteps(stage) {
  if (stage === "audio") stage = "asr";
  const items = document.querySelectorAll("#steps li");
  items.forEach((li) => li.classList.remove("active", "done"));
  if (stage === "done") {
    items.forEach((li) => li.classList.add("done"));
    return;
  }
  const idx = STAGES.indexOf(stage);
  items.forEach((li, i) => {
    if (idx < 0) return;
    if (i < idx) li.classList.add("done");
    else if (i === idx) li.classList.add("active");
  });
}

function setRunning(flag) {
  $("go").disabled = flag;
  $("go").textContent = flag ? "解析中…" : "开始解析";
}

async function startParse() {
  const url = $("url").value.trim();
  if (!url) {
    setStatus("请先粘贴 B 站视频链接");
    $("url").focus();
    return;
  }
  clearTimeout(timer);
  $("result").classList.add("hidden");
  $("transcript").textContent = "";
  lastResult = null;
  markSteps("");
  setDot("running");
  setStatus("任务启动中…");
  setRunning(true);

  try {
    const resp = await api("/api/parse", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url })
    });
    const data = await resp.json();
    if (resp.status === 401) {
      setDot("error");
      setStatus("需要访问码，请使用分享者提供的完整链接（含 ?code=）");
      setRunning(false);
      return;
    }
    if (!data.ok) {
      setDot("error");
      setStatus(data.error || "启动失败");
      setRunning(false);
      return;
    }
    poll();
  } catch (err) {
    setDot("error");
    setStatus("无法连接解析服务（网络中断或分享已停止），请稍后重试：" + err.message);
    setRunning(false);
  }
}

async function poll() {
  try {
    const resp = await api("/api/status", { cache: "no-store" });
    const s = await resp.json();
    if (s.stage === "done") {
      markSteps("done");
      setDot("ok");
      setStatus("解析完成");
      setRunning(false);
      await showResult();
      return;
    }
    if (s.stage === "error") {
      setDot("error");
      setStatus("解析失败：" + (s.error || "未知错误"));
      setRunning(false);
      return;
    }
    markSteps(s.stage);
    setDot("running");
    setStatus(s.message || "处理中…");
    pollFails = 0;
    timer = setTimeout(poll, 1200);
  } catch (err) {
    pollFails += 1;
    if (pollFails >= 4) {
      setDot("error");
      setStatus("连接中断，请刷新页面后重试");
      setRunning(false);
      return;
    }
    timer = setTimeout(poll, 2000);
  }
}

async function showResult() {
    const resp = await api("/api/result", { cache: "no-store" });
  const data = await resp.json();
  if (!data || !data.video) return;
  lastResult = data;

  const v = data.video;
  $("title").textContent = v.title;
  const minutes = Math.floor((v.duration || 0) / 60);
  const seconds = (v.duration || 0) % 60;
  $("meta-line").textContent =
    "UP 主：" + (v.owner || "-") +
    "　时长：" + minutes + ":" + String(seconds).padStart(2, "0") +
    "　播放：" + (v.view || 0);
  $("source-line").textContent =
    "字幕来源：" + data.source + "　共 " + data.segments + " 段 / " + data.chars + " 字";
  const code = localStorage.getItem("bili_code") || "";
  $("download").href = "/api/download" + (code ? "?code=" + encodeURIComponent(code) : "");
  $("result").classList.remove("hidden");

  const box = $("transcript");
  box.textContent = "";
  const frag = document.createDocumentFragment();
  (data.lines || []).forEach((line) => {
    const row = document.createElement("div");
    row.className = "line";
    const ts = document.createElement("span");
    ts.className = "ts";
    ts.textContent = line.t;
    const text = document.createElement("span");
    text.className = "text";
    text.textContent = line.text;
    row.appendChild(ts);
    row.appendChild(text);
    frag.appendChild(row);
  });
  box.appendChild(frag);
}

async function copyAll() {
  if (!lastResult) return;
  const text = (lastResult.lines || []).map((l) => "[" + l.t + "] " + l.text).join("\n");
  try {
    await navigator.clipboard.writeText(text);
    $("copy").textContent = "已复制";
    setTimeout(() => { $("copy").textContent = "复制全文"; }, 1500);
  } catch (err) {
    setStatus("复制失败，请手动选择文本");
  }
}

$("go").addEventListener("click", startParse);
$("url").addEventListener("keydown", (e) => {
  if (e.key === "Enter") startParse();
});
$("copy").addEventListener("click", copyAll);
$("summarize").addEventListener("click", startSummary);

async function startSummary() {
  const panel = $("summary-panel");
  const box = $("summary");
  panel.classList.remove("hidden");
  box.textContent = "";
  $("s-download").classList.add("hidden");
  $("s-dot").className = "dot running";
  $("s-status").textContent = "正在生成总结…";
  $("summarize").disabled = true;
  try {
    const resp = await api("/api/summarize", { method: "POST" });
    const data = await resp.json();
    if (!data.ok) throw new Error(data.error || "启动失败");
    pollSummary();
  } catch (err) {
    $("s-dot").className = "dot error";
    $("s-status").textContent = "总结失败：" + err.message;
    $("summarize").disabled = false;
  }
}

async function pollSummary() {
  try {
    const s = await (await api("/api/summary-status", { cache: "no-store" })).json();
    if (s.stage === "done") {
      $("s-dot").className = "dot ok";
      $("s-status").textContent = "总结完成";
      $("summarize").disabled = false;
      $("s-download").classList.remove("hidden");
      renderMarkdown(s.markdown || "", $("summary"));
      return;
    }
    if (s.stage === "error") {
      $("s-dot").className = "dot error";
      $("s-status").textContent = "总结失败：" + (s.error || "未知错误");
      $("summarize").disabled = false;
      return;
    }
    $("s-status").textContent = s.message || "正在生成总结…";
    setTimeout(pollSummary, 1500);
  } catch (err) {
    setTimeout(pollSummary, 2500);
  }
}

function renderInline(text, parent) {
  const parts = text.split(/(\*\*[^*]+\*\*)/g);
  parts.forEach((part) => {
    if (part.startsWith("**") && part.endsWith("**")) {
      const b = document.createElement("strong");
      b.textContent = part.slice(2, -2);
      parent.appendChild(b);
    } else if (part) {
      parent.appendChild(document.createTextNode(part));
    }
  });
}

function renderMarkdown(md, container) {
  container.textContent = "";
  md.split(/\r?\n/).forEach((raw) => {
    const line = raw.trim();
    if (!line) return;
    let el;
    if (/^#{1,4}\s/.test(line)) {
      el = document.createElement("h3");
      renderInline(line.replace(/^#{1,4}\s*/, ""), el);
      el.className = "md-h";
    } else if (/^[-*]\s+/.test(line) || /^\d+[.、]\s*/.test(line)) {
      el = document.createElement("div");
      el.className = "md-li";
      renderInline(line.replace(/^([-*]|\d+[.、])\s*/, "· "), el);
    } else {
      el = document.createElement("p");
      el.className = "md-p";
      renderInline(line, el);
    }
    container.appendChild(el);
  });
}
