"use strict";

// Application state: the loaded contest is immutable until the next import.
const state = { files: [], contest: null, source: null, bestWindow: null, page: 0, busy: false };
const PAGE_SIZE = 50;
const BLOCK_SECONDS = 600;
const MAX_CLIP_SECONDS = 3600;
const CHART = { left: 48, right: 986, top: 10, bottom: 154 };
const $ = (id) => document.getElementById(id);

function formatUtc(timestamp) {
  return new Date(timestamp * 1000).toISOString().replace("T", " ").slice(5, 19) + " UTC";
}

function valid(qso) {
  return !(qso.excluded || qso.dupe || qso.invalid);
}

function escapeHtml(value) {
  const entities = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  return String(value).replace(/[&<>"']/g, (char) => entities[char]);
}

async function api(path, payload) {
  const options = payload
    ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) }
    : {};
  const response = await fetch(path, options);
  const result = await response.json();
  if (!response.ok || result.error) throw new Error(result.error || "HTTP error " + response.status);
  return result;
}

function enableActions(enabled) {
  for (const id of ["best", "check", "sample", "preview", "export"]) {
    $(id).disabled = !enabled;
  }
}

function setBusy(busy) {
  state.busy = busy;
  for (const id of ["scan", "load", "log"]) $(id).disabled = busy;
  for (const input of $("audio").querySelectorAll("input")) input.disabled = busy;
}

function folder(path) {
  return path.includes("/") ? path.slice(0, path.lastIndexOf("/")) : "";
}

function sourceSelection() {
  return {
    log: $("log").value,
    audio: [...$("audio").querySelectorAll("input:checked")].map((input) => input.value),
  };
}

function clearContest(message) {
  state.contest = null;
  state.source = null;
  state.bestWindow = null;
  $("bestwindow").hidden = true;
  enableActions(false);
  $("rows").replaceChildren();
  $("recordings").textContent = "Load a contest.";
  $("summary").innerHTML =
    '<div class="metric"><small>Total QSOs</small><b>—</b></div>' +
    '<div class="metric"><small>R1</small><b class="r1">—</b></div>' +
    '<div class="metric"><small>R2</small><b class="r2">—</b></div>';
  $("clip").textContent = "Load the contest to update the selection.";
  $("coverage").textContent = "";
  $("loadmsg").className = "muted";
  $("loadmsg").textContent = message;
  drawTimeline();
}

function chooseRecordingFiles() {
  const log = $("log").value;
  const stem = log.split("/").pop().replace(/\.dxn$/i, "").toLowerCase();
  const sameFolder = state.files.filter((file) => folder(file) === folder(log));
  const samePrefix = sameFolder.filter(
    (file) => file.split("/").pop().toLowerCase().startsWith(stem + "_")
  );
  const selected = new Set(samePrefix.length ? samePrefix : sameFolder);
  $("audio").replaceChildren();
  for (const file of state.files) {
    const label = document.createElement("label");
    const box = document.createElement("input");
    box.type = "checkbox";
    box.value = file;
    box.checked = selected.has(file);
    label.append(box, document.createTextNode(file));
    $("audio").append(label);
  }
}

async function scanFiles() {
  if (state.busy) return;
  try {
    const files = await api("/api/files");
    $("version").textContent = "LOCAL · " + files.version;
    state.files = files.audio;
    $("log").replaceChildren();
    for (const file of files.logs) $("log").add(new Option(file, file));
    chooseRecordingFiles();
    clearContest(files.logs.length ? "Click Load contest." : "Copy the files to contests/.");
  } catch (error) {
    $("loadmsg").textContent = error.message;
    $("loadmsg").className = "err";
  }
}

function displayRecordings(recordings) {
  $("recordings").replaceChildren();
  recordings.forEach((recording, index) => {
    const previous = recordings[index - 1];
    const delta = previous ? recording.start - previous.start - previous.duration : null;
    const item = document.createElement("div");
    item.className = "recitem";
    item.innerHTML = "<strong>" + escapeHtml(recording.name) + "</strong><br>" +
      formatUtc(recording.start) + "<br>→ " + formatUtc(recording.start + recording.duration) +
      (delta === null ? "" : "<br>Delta anterior: " + delta.toFixed(3) + " s");
    $("recordings").append(item);
  });
}

async function loadContest() {
  if (state.busy) return;
  setBusy(true);
  enableActions(false);
  $("loadmsg").textContent = "Reading DXN and MP3 metadata…";
  try {
    state.source = sourceSelection();
    const result = await api("/api/inspect", state.source);
    state.contest = result.log;
    const qsos = state.contest.qsos;
    const r1 = qsos.filter((qso) => qso.radio === "R1").length;
    $("summary").innerHTML =
      '<div class="metric"><small>Total QSOs</small><b>' + qsos.length + '</b></div>' +
      '<div class="metric"><small>R1</small><b class="r1">' + r1 + '</b></div>' +
      '<div class="metric"><small>R2</small><b class="r2">' + (qsos.length - r1) + '</b></div>';
    $("title").value = (state.contest.call + " / " + state.contest.name.toUpperCase()).slice(0, 65);
    // Every new contest starts with the automatic timestamp-only calibration.
    $("offset").value = 0;
    $("drift").value = 0;
    $("swap").checked = false;
    $("gaps").checked = false;
    displayRecordings(result.recordings);
    $("loadmsg").textContent = result.errors.length
      ? result.errors.join("\n")
      : (result.recordings.length ? "Contest loaded." : "No valid MP3 recordings.");
    $("loadmsg").className = result.errors.length || !result.recordings.length ? "err" : "good";
    $("first").value = qsos[0].id;
    $("last").value = qsos[Math.min(49, qsos.length - 1)].id;
    state.page = 0;
    refreshSelection();
    enableActions(true);
  } catch (error) {
    clearContest(error.message);
    $("loadmsg").className = "err";
  } finally {
    setBusy(false);
  }
}

function settings() {
  return {
    ...state.source,
    first: Number($("first").value),
    last: Number($("last").value),
    before: Number($("before").value),
    after: Number($("after").value),
    offset: Number($("offset").value),
    drift: Number($("drift").value),
    gaps: $("gaps").checked,
    valid: $("valid").checked,
    swap: $("swap").checked,
    title: $("title").value,
    style: $("style").value,
    assume_rx: $("rx-fallback").value === "both",
  };
}

function selectedContacts() {
  if (!state.contest) return [null, null];
  const config = settings();
  return [
    state.contest.qsos.find((qso) => qso.id === config.first),
    state.contest.qsos.find((qso) => qso.id === config.last),
  ];
}

function chooseClip(first, last) {
  if (!first || !last) return;
  $("first").value = first.id;
  $("last").value = last.id;
  $("search").value = "";
  state.page = Math.floor(state.contest.qsos.indexOf(first) / PAGE_SIZE);
  refreshSelection();
}

function filteredContacts() {
  const query = $("search").value.trim().toUpperCase();
  return state.contest.qsos.filter((qso) =>
    [qso.id, formatUtc(qso.t), qso.call, qso.band + "m", qso.radio]
      .join(" ").toUpperCase().includes(query)
  );
}

function drawTable() {
  const contacts = filteredContacts();
  const config = settings();
  const maxPage = Math.max(0, Math.ceil(contacts.length / PAGE_SIZE) - 1);
  state.page = Math.max(0, Math.min(state.page, maxPage));
  const start = state.page * PAGE_SIZE;
  const end = Math.min(contacts.length, start + PAGE_SIZE);
  $("pageinfo").textContent = contacts.length ? (start + 1) + "–" + end + " of " + contacts.length : "No results";
  $("prev").disabled = state.page === 0;
  $("next").disabled = state.page === maxPage;
  $("rows").innerHTML = contacts.slice(start, end).map((qso) => {
    const selected = [config.first, config.last].includes(qso.id) ? "selected" : "";
    const mark = !valid(qso) ? " ×" : (qso.mult ? " +" : "");
    return '<tr class="' + selected + '"><td>' + qso.id + '</td><td>' +
      formatUtc(qso.t) + '</td><td>' + escapeHtml(qso.call) + mark +
      '</td><td>' + escapeHtml(qso.band) + 'm</td><td class="' + qso.radio.toLowerCase() +
      '">' + qso.radio + '</td><td><button data-first="' + qso.id +
      '">Start</button> <button data-last="' + qso.id + '">End</button></td></tr>';
  }).join("");
}

function drawClipSummary() {
  const [first, last] = selectedContacts();
  const config = settings();
  if (!first || !last || first.t > last.t || config.before < 0 || config.after < 0) {
    $("clip").textContent = "Invalid selection.";
    return;
  }
  const start = first.t - config.before;
  const end = last.t + config.after;
  const duration = end - start;
  if (duration < .1 || duration > MAX_CLIP_SECONDS) {
    $("clip").textContent = "Clip duration must be between 0.1 seconds and 60 minutes.";
    return;
  }
  const count = state.contest.qsos.filter((qso) =>
    qso.t >= start && qso.t < end && (!config.valid || valid(qso))
  ).length;
  $("clip").textContent = "Selected clip: " + first.call + " → " + last.call + " · " +
    formatUtc(start) + " – " + formatUtc(end) + " · " +
    Math.floor(duration / 60) + "m " + (duration % 60).toFixed(1) + "s · " +
    count + " QSO · " + Math.round(count * 3600 / duration) + " QSO/h average";
}

function timelineBounds() {
  const qsos = state.contest.qsos;
  const start = Math.floor(qsos[0].t / BLOCK_SECONDS) * BLOCK_SECONDS;
  const end = Math.ceil((qsos[qsos.length - 1].t + .001) / BLOCK_SECONDS) * BLOCK_SECONDS;
  return [start, Math.max(start + BLOCK_SECONDS, end)];
}

function drawTimeline() {
  const canvas = $("timeline");
  const context = canvas.getContext("2d");
  context.clearRect(0, 0, canvas.width, canvas.height);
  if (!state.contest) return;
  const [start, end] = timelineBounds();
  const bins = Math.round((end - start) / BLOCK_SECONDS);
  const rates = { R1: Array(bins).fill(0), R2: Array(bins).fill(0) };
  for (const qso of state.contest.qsos) {
    if ($("valid").checked && !valid(qso)) continue;
    rates[qso.radio][Math.floor((qso.t - start) / BLOCK_SECONDS)] += 6;
  }
  const total = rates.R1.map((rate, index) => rate + rates.R2[index]);
  const maxRate = Math.max(60, Math.ceil(Math.max(...total) / 60) * 60);
  const x = (time) => CHART.left + (time - start) / (end - start) * (CHART.right - CHART.left);
  const y = (rate) => CHART.bottom - rate / maxRate * (CHART.bottom - CHART.top);
  const [first, last] = selectedContacts();
  if (first && last && first.t <= last.t) {
    const config = settings();
    const x1 = Math.max(CHART.left, x(first.t - config.before));
    const x2 = Math.min(CHART.right, x(last.t + config.after));
    context.fillStyle = "#294a62";
    context.fillRect(x1, CHART.top, Math.max(2, x2 - x1), CHART.bottom - CHART.top);
  }
  context.font = "12px system-ui";
  context.fillStyle = "#95a7bc";
  context.strokeStyle = "#27384c";
  context.lineWidth = 1;
  for (let i = 0; i <= 4; i++) {
    const rate = maxRate * i / 4;
    context.beginPath();
    context.moveTo(CHART.left, y(rate));
    context.lineTo(CHART.right, y(rate));
    context.stroke();
    context.fillText(String(Math.round(rate)), 8, y(rate) + 4);
    const time = start + (end - start) * i / 4;
    context.textAlign = i === 4 ? "right" : "left";
    context.fillText(formatUtc(time).slice(0, 8), x(time), CHART.bottom + 18);
    context.textAlign = "left";
  }
  for (const [values, color, width] of [
    [rates.R1, "#49c7ff", 1.6], [rates.R2, "#ffbd65", 1.6], [total, "#e8f2fc", 2.2],
  ]) {
    context.strokeStyle = color;
    context.lineWidth = width;
    context.beginPath();
    values.forEach((rate, index) => {
      const position = x(start + (index + .5) * BLOCK_SECONDS);
      if (index === 0) context.moveTo(position, y(rate));
      else context.lineTo(position, y(rate));
    });
    context.stroke();
  }
}

function selectionWindowSeconds() {
  const { before, after } = settings();
  return Math.min(Number($("duration").value) * 60, MAX_CLIP_SECONDS - before - after);
}

async function selectBest() {
  if (!state.contest || state.busy) return;
  const contest = state.contest;
  const seconds = selectionWindowSeconds();
  const validOnly = $("valid").checked;
  try {
    const best = await api("/api/best", {
      log: state.source.log,
      seconds,
      valid: validOnly,
    });
    if (state.contest !== contest || seconds !== selectionWindowSeconds() ||
        validOnly !== $("valid").checked) return;
    if (!best.count) return;
    state.bestWindow = { ...best, seconds, validOnly };
    const mins = seconds / 60;
    const duration = Number.isInteger(mins) ? mins + "-minute" : Number(seconds.toFixed(3)) + "-second";
    $("bestwindow").textContent = "Best " + duration + " window: " +
      best.count + (best.count === 1 ? " QSO · " : " QSOs · ") +
      Math.round(best.count * 3600 / seconds) + " QSO/h";
    const qsos = contest.qsos;
    chooseClip(qsos.find((q) => q.id === best.first), qsos.find((q) => q.id === best.last));
  } catch (error) {
    $("coverage").className = "err";
    $("coverage").textContent = error.message;
  }
}

function selectFromTimeline(event) {
  if (!state.contest || state.busy) return;
  const rectangle = $("timeline").getBoundingClientRect();
  const x = (event.clientX - rectangle.left) / rectangle.width * $("timeline").width;
  const fraction = Math.max(0, Math.min(1, (x - CHART.left) / (CHART.right - CHART.left)));
  const [start, end] = timelineBounds();
  const time = start + fraction * (end - start);
  const half = selectionWindowSeconds() / 2;
  const qsos = state.contest.qsos.filter((qso) => qso.t >= time - half && qso.t < time + half);
  if (qsos.length) chooseClip(qsos[0], qsos[qsos.length - 1]);
}

function refreshSelection() {
  if (!state.contest) return;
  const best = state.bestWindow;
  const config = settings();
  if (best && (best.first !== config.first || best.last !== config.last ||
      best.seconds !== selectionWindowSeconds() || best.validOnly !== config.valid)) {
    state.bestWindow = null;
  }
  $("bestwindow").hidden = !state.bestWindow;
  drawTable();
  drawClipSummary();
  drawTimeline();
  $("coverage").textContent = "";
}

async function checkCoverage() {
  try {
    $("coverage").textContent = "Checking coverage…";
    const plan = await api("/api/plan", settings());
    $("coverage").textContent = plan.segments.map((segment) =>
      (segment.file || "GAP") + " · " + formatUtc(segment.start) + " → " +
      formatUtc(segment.end) + (segment.file ? " · position " + segment.pos.toFixed(3) + " s" : "")
    ).join("\n");
    $("coverage").className = plan.segments.some((s) => !s.file && s.end - s.start > .25) ? "err" : "good";
  } catch (error) {
    $("coverage").className = "err";
    $("coverage").textContent = error.message;
  }
}

async function render(preview, sample) {
  if (state.busy || !state.contest) return;
  setBusy(true);
  enableActions(false);
  $("job").hidden = false;
  $("progress").value = 0;
  $("status").textContent = "Preparing…";
  try {
    const result = await api("/api/render", { ...settings(), preview, sample });
    while (true) {
      await new Promise((resolve) => setTimeout(resolve, 750));
      const job = await api("/api/job/" + result.job);
      $("progress").value = job.progress || 0;
      $("status").textContent = job.message;
      if (job.status === "error") throw new Error(job.message);
      if (job.status === "done") {
        const url = "/video/" + encodeURIComponent(job.file);
        $("video").src = url;
        $("video").hidden = false;
        $("placeholder").hidden = true;
        $("download").href = url;
        $("download").download = job.file;
        $("download").hidden = false;
        $("status").textContent = "Video ready: " + job.file;
        break;
      }
    }
  } catch (error) {
    $("status").textContent = error.message;
  } finally {
    setBusy(false);
    enableActions(Boolean(state.contest));
  }
}

$("scan").addEventListener("click", scanFiles);
$("load").addEventListener("click", loadContest);
$("log").addEventListener("change", () => {
  chooseRecordingFiles();
  clearContest("File selection changed. Click Load contest.");
});
$("audio").addEventListener("change", () => clearContest("File selection changed. Click Load contest."));
$("best").addEventListener("click", selectBest);
$("timeline").addEventListener("click", selectFromTimeline);
$("check").addEventListener("click", checkCoverage);
$("sample").addEventListener("click", () => render(true, true));
$("preview").addEventListener("click", () => render(true, false));
$("export").addEventListener("click", () => render(false, false));
$("search").addEventListener("input", () => { state.page = 0; refreshSelection(); });
$("prev").addEventListener("click", () => { state.page--; refreshSelection(); });
$("next").addEventListener("click", () => { state.page++; refreshSelection(); });
$("rows").addEventListener("click", (event) => {
  if (event.target.dataset.first) $("first").value = event.target.dataset.first;
  if (event.target.dataset.last) $("last").value = event.target.dataset.last;
  refreshSelection();
});
for (const id of ["first", "last", "before", "after", "duration", "offset", "drift", "valid", "gaps"]) {
  $(id).addEventListener("change", refreshSelection);
}
for (const button of document.querySelectorAll("[data-nudge]")) {
  button.addEventListener("click", () => {
    $("offset").value = (Number($("offset").value) + Number(button.dataset.nudge)).toFixed(1);
    refreshSelection();
  });
}
scanFiles();
