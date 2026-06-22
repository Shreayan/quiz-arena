// ====== QUIZ ARENA — client ======

const screens = ["home", "lobby", "game", "results", "leaderboard", "analytics"];
let ws = null;
let myName = null;
let myCode = null;
let amHost = false;
let timerInterval = null;
let analyticsChart = null;

// ----- screen mgmt -----
function showScreen(name) {
  screens.forEach(s => {
    const el = document.getElementById(`screen-${s}`);
    if (el) el.classList.toggle("active", s === name);
  });
  document.querySelectorAll(".nav-btn").forEach(b =>
    b.classList.toggle("active", b.dataset.screen === name)
  );
}

document.querySelectorAll(".nav-btn").forEach(b => {
  b.addEventListener("click", async () => {
    const s = b.dataset.screen;
    showScreen(s);
    if (s === "leaderboard") loadLeaderboard();
    if (s === "analytics") loadAnalytics();
  });
});

// ----- load topics -----
async function loadTopics() {
  const r = await fetch("/api/topics");
  const data = await r.json();
  const sel = document.getElementById("create-topic");
  sel.innerHTML = data.topics.map(t => `<option>${t}</option>`).join("");
}
loadTopics();

// ----- create / join -----
document.getElementById("btn-create").addEventListener("click", async () => {
  const name = document.getElementById("create-name").value.trim();
  const topic = document.getElementById("create-topic").value;
  if (!name) return alert("Enter a name");
  const r = await fetch("/api/create-room", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, topic }),
  });
  if (!r.ok) return alert("Failed to create room");
  const data = await r.json();
  amHost = true;
  connectWS(data.code, name);
});

document.getElementById("btn-join").addEventListener("click", () => {
  const name = document.getElementById("join-name").value.trim();
  const code = document.getElementById("join-code").value.trim().toUpperCase();
  if (!name || !code) return alert("Enter name + code");
  amHost = false;
  connectWS(code, name);
});

// ----- websocket -----
function connectWS(code, name) {
  myName = name; myCode = code;
  const proto = location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(`${proto}://${location.host}/ws/${code}/${encodeURIComponent(name)}`);

  ws.onmessage = (ev) => {
    const msg = JSON.parse(ev.data);
    handleMessage(msg);
  };
  ws.onclose = () => { /* silent */ };
  ws.onerror = () => alert("Connection error");
}

function send(obj) {
  if (ws && ws.readyState === 1) ws.send(JSON.stringify(obj));
}

// ----- message router -----
function handleMessage(msg) {
  switch (msg.type) {
    case "lobby_update": return renderLobby(msg);
    case "game_started": return startGameUI(msg);
    case "question": return showQuestion(msg);
    case "answer_ack": return ackAnswer(msg);
    case "answer_result": return revealAnswer(msg);
    case "game_over": return showResults(msg);
    case "error": alert(msg.message); break;
  }
}

// ----- lobby -----
function renderLobby(msg) {
  showScreen("lobby");
  document.getElementById("lobby-code").textContent = msg.code;
  document.getElementById("lobby-topic").textContent = msg.topic;
  const ul = document.getElementById("lobby-players");
  ul.innerHTML = msg.players.map(p =>
    `<li class="${p === msg.host ? 'host' : ''}">${escapeHTML(p)}</li>`
  ).join("");

  const startBtn = document.getElementById("btn-start");
  const wait = document.getElementById("lobby-wait");
  if (myName === msg.host) {
    startBtn.style.display = "block"; wait.style.display = "none";
  } else {
    startBtn.style.display = "none"; wait.style.display = "block";
  }
}
document.getElementById("btn-start").addEventListener("click", () => {
  send({ type: "start_game" });
});

// ----- game -----
function startGameUI(msg) { showScreen("game"); }

let currentQ = null;
function showQuestion(msg) {
  currentQ = msg;
  showScreen("game");
  document.getElementById("q-counter").textContent = `Q ${msg.index} / ${msg.total}`;
  document.getElementById("q-text").textContent = msg.question;
  const opts = document.getElementById("q-options");
  opts.innerHTML = msg.options.map((o, i) =>
    `<button class="option" data-i="${i}">
       <span class="opt-letter">${String.fromCharCode(65 + i)}</span>${escapeHTML(o)}
     </button>`
  ).join("");
  opts.querySelectorAll(".option").forEach(b => {
    b.addEventListener("click", () => selectOption(parseInt(b.dataset.i)));
  });
  startTimer(msg.duration);
}

function selectOption(i) {
  const opts = document.querySelectorAll(".option");
  if (opts[0].classList.contains("locked")) return;
  opts.forEach((b, idx) => {
    b.classList.add("locked");
    if (idx === i) b.classList.add("selected");
  });
  send({ type: "submit_answer", choice: i });
}

function ackAnswer(msg) {
  // brief visual feedback could go here
}

function revealAnswer(msg) {
  stopTimer();
  const opts = document.querySelectorAll(".option");
  opts.forEach((b, i) => {
    if (i === msg.correct_index) b.classList.add("correct");
    else if (b.classList.contains("selected")) b.classList.add("wrong");
    b.classList.add("locked");
  });
  // update scoreboard
  const sb = document.getElementById("game-scoreboard");
  sb.innerHTML = msg.scoreboard.map(s =>
    `<li><span>${escapeHTML(s.name)}</span><span class="pts">${s.score}</span></li>`
  ).join("");
}

function startTimer(seconds) {
  stopTimer();
  const fill = document.getElementById("timer-fill");
  const start = Date.now();
  const total = seconds * 1000;
  fill.style.width = "100%";
  timerInterval = setInterval(() => {
    const elapsed = Date.now() - start;
    const pct = Math.max(0, 100 - (elapsed / total) * 100);
    fill.style.width = pct + "%";
    if (elapsed >= total) stopTimer();
  }, 50);
}
function stopTimer() {
  if (timerInterval) clearInterval(timerInterval);
  timerInterval = null;
}

// ----- results -----
function showResults(msg) {
  showScreen("results");
  const podium = document.getElementById("podium");
  const top3 = msg.final.slice(0, 3);
  podium.innerHTML = top3.map((p, i) => `
    <div class="pod r${i + 1}">
      <div class="rank">#${i + 1}</div>
      <div class="pname">${escapeHTML(p.name)}</div>
      <div class="pscore">${p.score} pts</div>
    </div>`).join("");
  const list = document.getElementById("full-results");
  list.innerHTML = msg.final.map(p => `
    <li>
      <span class="pos">#${p.rank}</span>
      <span class="nm">${escapeHTML(p.name)}</span>
      <span class="sc">${p.score} pts · ${p.correct} correct</span>
    </li>`).join("");
}

// ----- leaderboard -----
async function loadLeaderboard() {
  const r = await fetch("/api/leaderboard");
  const data = await r.json();
  const tb = document.getElementById("lb-body");
  if (!data.leaderboard.length) {
    tb.innerHTML = `<tr><td colspan="5" style="text-align:center; padding:32px; color:var(--ink-dim)">No games played yet — go play one!</td></tr>`;
    return;
  }
  tb.innerHTML = data.leaderboard.map((p, i) => `
    <tr>
      <td>#${i + 1}</td>
      <td>${escapeHTML(p.name)}</td>
      <td>${p.games_played}</td>
      <td>${p.total_score}</td>
      <td>${p.accuracy.toFixed(1)}%</td>
    </tr>`).join("");
}

// ----- analytics -----
async function loadAnalytics() {
  const r = await fetch("/api/analytics");
  const data = await r.json();
  const tb = document.getElementById("analytics-body");
  if (!data.topics.length) {
    tb.innerHTML = `<tr><td colspan="4" style="text-align:center; padding:32px; color:var(--ink-dim)">No data yet</td></tr>`;
    if (analyticsChart) { analyticsChart.destroy(); analyticsChart = null; }
    return;
  }
  tb.innerHTML = data.topics.map(t => `
    <tr>
      <td>${escapeHTML(t.topic)}</td>
      <td>${t.games}</td>
      <td>${t.avg_score.toFixed(0)}</td>
      <td>${t.avg_accuracy.toFixed(1)}%</td>
    </tr>`).join("");

  // chart
  const ctx = document.getElementById("analytics-chart").getContext("2d");
  if (analyticsChart) analyticsChart.destroy();
  analyticsChart = new Chart(ctx, {
    type: "bar",
    data: {
      labels: data.topics.map(t => t.topic),
      datasets: [
        {
          label: "Avg Score",
          data: data.topics.map(t => Math.round(t.avg_score)),
          backgroundColor: "#00f5d4",
          borderColor: "#00f5d4",
          borderWidth: 1,
        },
        {
          label: "Avg Accuracy %",
          data: data.topics.map(t => Math.round(t.avg_accuracy)),
          backgroundColor: "#f72585",
          borderColor: "#f72585",
          borderWidth: 1,
        },
      ],
    },
    options: {
      responsive: true, maintainAspectRatio: false,
      plugins: {
        legend: { labels: { color: "#e8ecff", font: { family: "JetBrains Mono" } } },
      },
      scales: {
        x: { ticks: { color: "#e8ecff" }, grid: { color: "rgba(255,255,255,0.05)" } },
        y: { ticks: { color: "#e8ecff" }, grid: { color: "rgba(255,255,255,0.05)" } },
      },
    },
  });
}

// ----- helpers -----
function escapeHTML(s) {
  return String(s).replace(/[&<>"']/g, m => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  }[m]));
}

