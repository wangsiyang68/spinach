/* ── State ────────────────────────────────────────────────────────────────── */
const state = {
  step: 'upload',   // upload | chat | rubric | evaluating | results
  sessionId: null,
  entriesCount: 0,
  file: null,
  rubric: null,
  rubricId: null,
  results: null,
  chart: null,
};

const STEPS = [
  { id: 'upload',     label: '1 Upload' },
  { id: 'chat',       label: '2 Describe' },
  { id: 'rubric',     label: '3 Rubric' },
  { id: 'evaluating', label: '4 Evaluate' },
  { id: 'results',    label: '5 Results' },
];

/* ── Navigation ───────────────────────────────────────────────────────────── */
function goTo(step) {
  state.step = step;

  STEPS.forEach(s => {
    const panel = document.getElementById(`panel-${s.id}`);
    if (panel) panel.classList.toggle('hidden', s.id !== step);
  });

  // Update step nav
  const nav = document.getElementById('step-nav');
  const currentIdx = STEPS.findIndex(s => s.id === step);
  nav.innerHTML = STEPS.map((s, i) => {
    const cls = i < currentIdx ? 'done' : i === currentIdx ? 'active' : '';
    const sep = i < STEPS.length - 1 ? '<span class="step-sep">›</span>' : '';
    return `<span class="step-item ${cls}">${s.label}</span>${sep}`;
  }).join('');
}

/* ── Step 1: Upload ───────────────────────────────────────────────────────── */
const fileInput   = document.getElementById('file-input');
const dropZone    = document.getElementById('drop-zone');
const uploadBtn   = document.getElementById('upload-btn');
const colHint     = document.getElementById('col-hint');
const uploadError = document.getElementById('upload-error');

dropZone.addEventListener('click', () => fileInput.click());

dropZone.addEventListener('dragover', e => {
  e.preventDefault();
  dropZone.classList.add('border-green-500');
});
dropZone.addEventListener('dragleave', () => dropZone.classList.remove('border-green-500'));
dropZone.addEventListener('drop', e => {
  e.preventDefault();
  dropZone.classList.remove('border-green-500');
  if (e.dataTransfer.files[0]) onFileChosen(e.dataTransfer.files[0]);
});

fileInput.addEventListener('change', () => {
  if (fileInput.files[0]) onFileChosen(fileInput.files[0]);
});

function onFileChosen(file) {
  state.file = file;
  dropZone.querySelector('span.font-medium').textContent = file.name;
  colHint.classList.remove('hidden');
  uploadBtn.classList.remove('hidden');
  uploadError.classList.add('hidden');
}

uploadBtn.addEventListener('click', async () => {
  if (!state.file) return;
  uploadBtn.disabled = true;
  uploadBtn.textContent = 'Uploading…';
  uploadError.classList.add('hidden');

  const fd = new FormData();
  fd.append('file', state.file);
  const col = document.getElementById('prompt-col-input').value.trim();
  if (col) fd.append('prompt_column', col);

  try {
    const data = await api('POST', '/api/sessions', fd, true);
    state.sessionId   = data.session_id;
    state.entriesCount = data.entries_count;

    document.getElementById('chat-meta').textContent =
      `${data.entries_count} entries · auto-detected column: "${data.detected_column}"`;

    // Seed first agent message
    appendBubble(
      'agent',
      `Hi! I've loaded your dataset (${data.entries_count} entries). ` +
      `Here are a few sample prompts:\n\n` +
      data.preview.map((p, i) => `${i+1}. ${p}`).join('\n\n') +
      `\n\nWhat is this dataset testing or measuring?`
    );

    goTo('chat');
  } catch (err) {
    uploadError.textContent = err.message;
    uploadError.classList.remove('hidden');
  } finally {
    uploadBtn.disabled = false;
    uploadBtn.textContent = 'Upload & continue →';
  }
});

/* ── Step 2: Chat ─────────────────────────────────────────────────────────── */
const chatForm    = document.getElementById('chat-form');
const chatInput   = document.getElementById('chat-input');
const chatMessages = document.getElementById('chat-messages');

chatForm.addEventListener('submit', async e => {
  e.preventDefault();
  const msg = chatInput.value.trim();
  if (!msg) return;
  chatInput.value = '';

  appendBubble('user', msg);
  const typing = appendBubble('agent', '…', true);

  try {
    const data = await api('POST', `/api/sessions/${state.sessionId}/chat`, { message: msg });
    typing.remove();
    appendBubble('agent', data.reply);
  } catch (err) {
    typing.remove();
    appendBubble('agent', `⚠️ Error: ${err.message}`);
  }
});

document.getElementById('gen-rubric-btn').addEventListener('click', async () => {
  const btn = document.getElementById('gen-rubric-btn');
  btn.disabled = true;
  btn.textContent = 'Generating…';

  try {
    const data = await api('POST', `/api/sessions/${state.sessionId}/rubric/generate`);
    state.rubric   = data.rubric;
    state.rubricId = data.rubric_id;
    renderRubric(data.rubric);
    goTo('rubric');
  } catch (err) {
    alert(`Could not generate rubric: ${err.message}`);
  } finally {
    btn.disabled = false;
    btn.textContent = 'Generate rubric →';
  }
});

function appendBubble(role, text, isTyping = false) {
  // Remove placeholder if present
  const placeholder = chatMessages.querySelector('.text-center');
  if (placeholder) placeholder.remove();

  const wrap = document.createElement('div');
  wrap.className = `flex ${role === 'user' ? 'justify-end' : 'justify-start'}`;

  const bubble = document.createElement('div');
  bubble.className = role === 'user' ? 'bubble-user' : 'bubble-agent';
  bubble.style.whiteSpace = 'pre-wrap';
  bubble.textContent = text;
  if (isTyping) bubble.classList.add('opacity-50', 'italic');

  wrap.appendChild(bubble);
  chatMessages.appendChild(wrap);
  chatMessages.scrollTop = chatMessages.scrollHeight;
  return wrap;
}

/* ── Step 3: Rubric ───────────────────────────────────────────────────────── */
function renderRubric(rubric) {
  document.getElementById('rubric-task-text').textContent   = rubric.task_description;
  document.getElementById('rubric-guide-text').textContent  = rubric.scoring_guide;

  const container = document.getElementById('rubric-criteria');
  container.innerHTML = '';

  rubric.criteria.forEach((c, i) => {
    const card = document.createElement('div');
    card.className = 'criterion-card';
    card.innerHTML = `
      <div class="flex items-start justify-between gap-3">
        <div class="flex-1">
          <p class="font-semibold text-sm">${c.name}</p>
          <p class="text-sm text-slate-500 mt-0.5">${c.description}</p>
        </div>
        <span class="text-sm font-mono bg-slate-100 px-2 py-0.5 rounded text-slate-600 whitespace-nowrap">
          ${Math.round(c.weight * 100)}%
        </span>
      </div>`;
    container.appendChild(card);
  });
}

document.getElementById('back-to-chat-btn').addEventListener('click', () => goTo('chat'));

document.getElementById('start-eval-btn').addEventListener('click', async () => {
  goTo('evaluating');
  try {
    const data = await api('POST', `/api/sessions/${state.sessionId}/evaluate`);
    const results = await api('GET', `/api/sessions/${state.sessionId}/results`);
    state.results = results;
    renderResults(results);
    goTo('results');
  } catch (err) {
    alert(`Evaluation failed: ${err.message}`);
    goTo('rubric');
  }
});

/* ── Step 5: Results ──────────────────────────────────────────────────────── */
function renderResults(data) {
  const s = data.stats;
  document.getElementById('stat-total').textContent  = s.total;
  document.getElementById('stat-mean').textContent   = s.mean_score;
  document.getElementById('stat-median').textContent = s.median_score;
  document.getElementById('stat-std').textContent    = s.std_score;
  document.getElementById('stat-minmax').textContent = `${s.min_score} / ${s.max_score}`;

  renderChart(s.score_distribution);
  renderResultCards('top-10', data.top_10, true);
  renderResultCards('bottom-10', data.bottom_10, false);
}

function renderChart(distribution) {
  if (state.chart) state.chart.destroy();
  const ctx = document.getElementById('dist-chart').getContext('2d');
  const labels = Object.keys(distribution);
  const values = Object.values(distribution);

  state.chart = new Chart(ctx, {
    type: 'bar',
    data: {
      labels,
      datasets: [{
        label: 'Prompts',
        data: values,
        backgroundColor: labels.map((_, i) => {
          const hue = 100 + (i / labels.length) * 60;  // green → yellow tones
          return `hsl(${hue}, 60%, 55%)`;
        }),
        borderRadius: 4,
      }],
    },
    options: {
      plugins: { legend: { display: false } },
      scales: {
        y: { beginAtZero: true, ticks: { stepSize: 1 } },
        x: { grid: { display: false } },
      },
    },
  });
}

function renderResultCards(containerId, results, isTop) {
  const container = document.getElementById(containerId);
  container.innerHTML = '';
  results.forEach((r, i) => {
    const card = document.createElement('div');
    card.className = 'score-card';
    const scoreCls = r.score >= 70 ? 'text-green-600' : r.score >= 40 ? 'text-amber-600' : 'text-red-500';
    card.innerHTML = `
      <div class="flex items-center gap-2 mb-1">
        <span class="font-bold text-base ${scoreCls}">${r.score}</span>
        <span class="text-slate-400 text-xs">#${i + 1}</span>
      </div>
      <p class="text-slate-700 line-clamp-2 mb-1">${escHtml(r.prompt)}</p>
      <p class="text-slate-400 text-xs line-clamp-2">${escHtml(r.explanation)}</p>
      <details class="mt-1">
        <summary class="text-xs text-slate-400 cursor-pointer hover:text-slate-600">Per-criterion scores</summary>
        <div class="mt-1 space-y-0.5">
          ${Object.entries(r.criterion_scores).map(([k, v]) =>
            `<div class="flex justify-between text-xs text-slate-500"><span>${escHtml(k)}</span><span class="font-mono">${v}</span></div>`
          ).join('')}
        </div>
      </details>`;
    container.appendChild(card);
  });
}

/* ── Feedback ─────────────────────────────────────────────────────────────── */
document.getElementById('feedback-btn').addEventListener('click', async () => {
  const feedback = document.getElementById('feedback-input').value.trim();
  if (!feedback) return;

  const btn = document.getElementById('feedback-btn');
  btn.disabled = true;
  btn.textContent = 'Refining…';

  try {
    const data = await api('POST', `/api/sessions/${state.sessionId}/feedback`, { feedback });

    // Show agent reply
    const replyEl = document.getElementById('feedback-reply');
    replyEl.textContent = data.reply;
    replyEl.classList.remove('hidden');

    // Update rubric state & re-render rubric
    state.rubric   = data.rubric;
    state.rubricId = data.rubric_id;
    renderRubric(data.rubric);

    // Re-run evaluation with updated rubric
    goTo('evaluating');
    await api('POST', `/api/sessions/${state.sessionId}/evaluate`);
    const results = await api('GET', `/api/sessions/${state.sessionId}/results`);
    state.results = results;
    renderResults(results);
    goTo('results');

    document.getElementById('feedback-input').value = '';
  } catch (err) {
    alert(`Feedback failed: ${err.message}`);
  } finally {
    btn.disabled = false;
    btn.textContent = 'Send feedback & re-evaluate →';
  }
});

/* ── Export CSV ───────────────────────────────────────────────────────────── */
document.getElementById('export-btn').addEventListener('click', () => {
  if (!state.results) return;
  const rows = state.results.all_results;
  const headers = ['score', 'prompt', 'explanation', ...Object.keys(rows[0]?.criterion_scores || {})];
  const csv = [
    headers.join(','),
    ...rows.map(r => [
      r.score,
      `"${(r.prompt || '').replace(/"/g, '""')}"`,
      `"${(r.explanation || '').replace(/"/g, '""')}"`,
      ...Object.values(r.criterion_scores),
    ].join(',')),
  ].join('\n');

  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv' }));
  a.download = 'spinach_results.csv';
  a.click();
});

/* ── Helpers ──────────────────────────────────────────────────────────────── */
async function api(method, path, body = null, isFormData = false) {
  const opts = { method, headers: {} };
  if (body && !isFormData) {
    opts.headers['Content-Type'] = 'application/json';
    opts.body = JSON.stringify(body);
  } else if (body && isFormData) {
    opts.body = body;  // FormData – let browser set Content-Type
  }
  const res = await fetch(path, opts);
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || res.statusText);
  }
  return res.json();
}

function escHtml(str) {
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

/* ── Boot ─────────────────────────────────────────────────────────────────── */
goTo('upload');
