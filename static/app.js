let bpmChart = null;
let currentPlayingUrl = null;

const addTrackForm = document.getElementById("add-track-form");
const pasteInput = document.getElementById("paste-input");
const importBtn = document.getElementById("import-btn");
const librarySelect = document.getElementById("library-select");
const libraryAddBtn = document.getElementById("library-add-btn");
const clearBtn = document.getElementById("clear-btn");
const saveBtn = document.getElementById("save-btn");
const exportBtn = document.getElementById("export-btn");
const savedSetsSelect = document.getElementById("saved-sets");
const setNameInput = document.getElementById("set-name");
const messageEl = document.getElementById("message");
const emptyState = document.getElementById("empty-state");
const tableWrap = document.getElementById("table-wrap");
const trackRows = document.getElementById("track-rows");
const statTotal = document.getElementById("stat-total");
const statCount = document.getElementById("stat-count");
const statAvgBpm = document.getElementById("stat-avg-bpm");
const statBpmRange = document.getElementById("stat-bpm-range");
const chartEmpty = document.getElementById("chart-empty");
const bpmChartCanvas = document.getElementById("bpm-chart");
const nowPlaying = document.getElementById("now-playing");
const nowPlayingLabel = document.getElementById("now-playing-label");
const audioPlayer = document.getElementById("audio-player");

function showMessage(text, type = "success") {
  messageEl.textContent = text;
  messageEl.className = `message ${type}`;
  messageEl.classList.remove("hidden");

  if (type !== "error") {
    window.setTimeout(() => {
      messageEl.classList.add("hidden");
    }, 5000);
  }
}

function hideMessage() {
  messageEl.classList.add("hidden");
}

async function api(url, options = {}) {
  const response = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });

  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data.error || "Something went wrong");
  }
  return data;
}

function renderTracks(tracks) {
  if (!tracks.length) {
    emptyState.classList.remove("hidden");
    tableWrap.classList.add("hidden");
    trackRows.innerHTML = "";
    return;
  }

  emptyState.classList.add("hidden");
  tableWrap.classList.remove("hidden");

  trackRows.innerHTML = tracks
    .map(
      (track, index) => `
        <tr>
          <td>${index + 1}</td>
          <td>${escapeHtml(track.name)}</td>
          <td>${track.duration_formatted}</td>
          <td>${track.bpm ?? "—"}</td>
          <td>${
            track.audio_url
              ? `<button type="button" class="btn btn-play" data-play="${escapeHtml(track.audio_url)}" data-name="${escapeHtml(track.name)}" aria-label="Play ${escapeHtml(track.name)}">▶</button>`
              : "—"
          }</td>
          <td><button type="button" class="btn btn-danger" data-delete="${index}">Remove</button></td>
        </tr>
      `
    )
    .join("");
}

function playTrack(url, name) {
  currentPlayingUrl = url;
  nowPlaying.classList.remove("hidden");
  nowPlayingLabel.textContent = `Now playing: ${name}`;
  audioPlayer.src = url;
  audioPlayer.play().catch(() => {
    showMessage("Could not play this track.", "error");
  });
}

function renderStats(stats) {
  statTotal.textContent = stats.total_formatted;
  statCount.textContent = stats.track_count;
  statAvgBpm.textContent = stats.avg_bpm ?? "—";

  if (stats.min_bpm != null && stats.max_bpm != null) {
    statBpmRange.textContent =
      stats.min_bpm === stats.max_bpm
        ? `${stats.min_bpm}`
        : `${stats.min_bpm} – ${stats.max_bpm}`;
  } else {
    statBpmRange.textContent = "—";
  }
}

function renderChart(tracks) {
  const points = tracks
    .map((track, index) => ({ label: `${index + 1}`, bpm: track.bpm }))
    .filter((point) => point.bpm != null);

  if (!points.length) {
    chartEmpty.classList.remove("hidden");
    bpmChartCanvas.classList.add("hidden");
    if (bpmChart) {
      bpmChart.destroy();
      bpmChart = null;
    }
    return;
  }

  chartEmpty.classList.add("hidden");
  bpmChartCanvas.classList.remove("hidden");

  const labels = points.map((point) => point.label);
  const values = points.map((point) => point.bpm);

  if (bpmChart) {
    bpmChart.data.labels = labels;
    bpmChart.data.datasets[0].data = values;
    bpmChart.update();
    return;
  }

  bpmChart = new Chart(bpmChartCanvas, {
    type: "line",
    data: {
      labels,
      datasets: [
        {
          label: "BPM",
          data: values,
          borderColor: "#111",
          backgroundColor: "rgba(17, 17, 17, 0.08)",
          fill: true,
          tension: 0.25,
          pointRadius: 4,
          pointBackgroundColor: "#111",
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: true,
      plugins: {
        legend: { display: false },
      },
      scales: {
        y: {
          beginAtZero: false,
          title: { display: true, text: "BPM" },
        },
        x: {
          title: { display: true, text: "Track order" },
        },
      },
    },
  });
}

function renderSet(data) {
  renderTracks(data.tracks);
  renderStats(data.stats);
  renderChart(data.tracks);

  if (data.name) {
    setNameInput.value = data.name;
  }
}

async function refreshSavedSets(selectedSlug = "") {
  const saved = await api("/api/setlists");
  savedSetsSelect.innerHTML =
    '<option value="">Load a saved set…</option>' +
    saved
      .map(
        (item) =>
          `<option value="${escapeHtml(item.slug)}" ${
            item.slug === selectedSlug ? "selected" : ""
          }>${escapeHtml(item.name)} (${item.track_count})</option>`
      )
      .join("");
}

async function refreshLibrary() {
  const library = await api("/api/library");
  librarySelect.innerHTML =
    '<option value="">Choose a track…</option>' +
    library
      .map(
        (item) => {
          const bpmText = item.bpm ? ` · ${item.bpm} BPM` : "";
          return `<option value="${escapeHtml(item.filename)}">${escapeHtml(item.name)} (${item.duration_formatted}${bpmText})</option>`;
        }
      )
      .join("");
}

async function loadCurrentSet() {
  const data = await api("/api/set");
  renderSet(data);
}

addTrackForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  hideMessage();

  const formData = new FormData(addTrackForm);
  const payload = {
    name: formData.get("name"),
    duration: formData.get("duration"),
    bpm: formData.get("bpm"),
  };

  try {
    const data = await api("/api/tracks", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    renderSet(data);
    addTrackForm.reset();
    document.getElementById("track-name").focus();
    showMessage("Track added.");
  } catch (error) {
    showMessage(error.message, "error");
  }
});

importBtn.addEventListener("click", async () => {
  hideMessage();

  try {
    const data = await api("/api/import", {
      method: "POST",
      body: JSON.stringify({ text: pasteInput.value }),
    });
    renderSet(data);

    if (data.warnings && data.warnings.length) {
      showMessage(
        `Imported ${data.imported_count} track(s). ${data.warnings.join(" ")}`,
        "warning"
      );
    } else {
      showMessage(`Imported ${data.imported_count} track(s).`);
    }

    pasteInput.value = "";
  } catch (error) {
    showMessage(error.message, "error");
  }
});

libraryAddBtn.addEventListener("click", async () => {
  hideMessage();

  const filename = librarySelect.value;
  if (!filename) {
    showMessage("Choose a track from the library first.", "error");
    return;
  }

  try {
    const data = await api("/api/library/add", {
      method: "POST",
      body: JSON.stringify({ filename }),
    });
    renderSet(data);
    librarySelect.value = "";
    showMessage("Track added from library.");
  } catch (error) {
    showMessage(error.message, "error");
  }
});

trackRows.addEventListener("click", async (event) => {
  const playButton = event.target.closest("[data-play]");
  if (playButton) {
    playTrack(playButton.dataset.play, playButton.dataset.name);
    return;
  }

  const button = event.target.closest("[data-delete]");
  if (!button) return;

  hideMessage();
  const index = button.dataset.delete;

  try {
    const data = await api(`/api/tracks/${index}`, { method: "DELETE" });
    renderSet(data);
    showMessage("Track removed.");
  } catch (error) {
    showMessage(error.message, "error");
  }
});

clearBtn.addEventListener("click", async () => {
  if (!confirm("Clear all tracks from this set?")) return;

  hideMessage();
  try {
    const data = await api("/api/clear", { method: "POST" });
    setNameInput.value = "";
    renderSet(data);
    showMessage("Set cleared.");
  } catch (error) {
    showMessage(error.message, "error");
  }
});

saveBtn.addEventListener("click", async () => {
  hideMessage();

  try {
    const result = await api("/api/save", {
      method: "POST",
      body: JSON.stringify({ name: setNameInput.value }),
    });
    renderSet(result.setlist);
    await refreshSavedSets(result.slug);
    showMessage(`Saved "${result.setlist.name}".`);
  } catch (error) {
    showMessage(error.message, "error");
  }
});

exportBtn.addEventListener("click", () => {
  hideMessage();
  window.location.href = "/api/export";
});

savedSetsSelect.addEventListener("change", async (event) => {
  const slug = event.target.value;
  if (!slug) return;

  hideMessage();
  try {
    const data = await api(`/api/setlists/${slug}`);
    renderSet(data);
    showMessage(`Loaded "${data.name}".`);
  } catch (error) {
    showMessage(error.message, "error");
  }
});

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

document.addEventListener("DOMContentLoaded", async () => {
  try {
    await loadCurrentSet();
    await refreshSavedSets();
    await refreshLibrary();
  } catch (error) {
    showMessage(error.message, "error");
  }
});
