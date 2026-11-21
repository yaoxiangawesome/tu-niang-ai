// 兔娘 AI · 前端
const $ = (s) => document.querySelector(s);
const chat = $('#chat'), input = $('#input'), sendBtn = $('#sendBtn');
const player = $('#player');

let mode = 'chat';
let voiceOn = true;
let busy = false;
let speakQueue = [];
let speaking = false;
let lastSentences = [];

// ---------------- 初始化 ----------------
async function boot() {
  const r = await fetch('/api/bootstrap').then((x) => x.json());
  $('#engineTag').textContent = r.mock
    ? '本地演示引擎（未填 API Key，回复为预置剧本）'
    : `${r.provider} · ${r.model} · 语音 ${r.voice}`;

  renderTimeDivider();
  if (r.history && r.history.length) {
    r.history.slice(-12).forEach((h) => addMsg(h.role === 'user' ? 'me' : 'them', h.content, false));
  } else {
    addMsg('them', r.greeting, false);
    addSuggest();
  }
  requestAnimationFrame(scrollDown);
  if (voiceOn) enqueue(r.greeting);
}

function renderTimeDivider() {
  const d = new Date();
  const hh = d.getHours(), mm = String(d.getMinutes()).padStart(2, '0');
  const el = document.createElement('div');
  el.className = 'time-divider';
  el.textContent = `${hh}:${mm}`;
  chat.appendChild(el);
}

// ---------------- 渲染 ----------------
function addMsg(who, text, animated = true) {
  const row = document.createElement('div');
  row.className = 'msg ' + (who === 'me' ? 'me' : 'them');
  if (who === 'them') {
    const img = document.createElement('img');
    img.className = 'mini';
    img.src = '/static/avatar.png';
    img.alt = '';
    row.appendChild(img);
  }
  const b = document.createElement('div');
  b.className = 'bubble';
  b.textContent = text;
  row.appendChild(b);
  chat.appendChild(row);
  scrollDown();
  return row;
}

function addMeta(row, sentences) {
  const meta = document.createElement('div');
  meta.className = 'meta-row';
  const btn = document.createElement('button');
  btn.className = 'replay';
  btn.innerHTML = '<svg viewBox="0 0 24 24" width="12" height="12"><path d="M4 9v6h4l5 4V5L8 9H4z" fill="currentColor"/></svg> 重听';
  btn.onclick = () => { enqueue(sentences.join('')); };
  meta.appendChild(btn);
  row.parentNode.insertBefore(meta, row.nextSibling);
}

function addSuggest() {
  const items = ['今天好累啊', '我有点难受', '陪我聊会儿天嘛', '数学题不会写'];
  const wrap = document.createElement('div');
  wrap.className = 'suggest';
  wrap.id = 'suggest';
  items.forEach((t) => {
    const b = document.createElement('button');
    b.textContent = t;
    b.onclick = () => { input.value = t; send(); wrap.remove(); };
    wrap.appendChild(b);
  });
  chat.appendChild(wrap);
}

function typing(on) {
  let el = document.getElementById('typing');
  if (on) {
    if (el) return;
    el = document.createElement('div');
    el.id = 'typing';
    el.className = 'msg them';
    el.innerHTML = '<img class="mini" src="/static/avatar.png" alt=""><div class="bubble"><div class="typing"><i></i><i></i><i></i></div></div>';
    chat.appendChild(el);
    scrollDown();
  } else if (el) el.remove();
}

function scrollDown() { requestAnimationFrame(() => { chat.scrollTop = chat.scrollHeight; }); }

// ---------------- 发送 ----------------
async function send() {
  const text = input.value.trim();
  if (!text || busy) return;
  busy = true;
  sendBtn.disabled = true;
  input.value = '';
  autoGrow();

  const sg = document.getElementById('suggest');
  if (sg) sg.remove();

  addMsg('me', text, true);
  typing(true);

  let acc = '';
  let bubble = null;

  try {
    const res = await fetch('/api/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, mode }),
    });
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buf = '';

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += decoder.decode(value, { stream: true });
      const chunks = buf.split('\n\n');
      buf = chunks.pop();
      for (const c of chunks) {
        const line = c.trim();
        if (!line.startsWith('data:')) continue;
        let ev;
        try { ev = JSON.parse(line.slice(5).trim()); } catch { continue; }

        if (ev.type === 'delta') {
          if (!bubble) { typing(false); const row = addMsg('them', '', true); bubble = { row, el: row.querySelector('.bubble') }; }
          acc += ev.text;
          bubble.el.textContent = acc;
          scrollDown();
        } else if (ev.type === 'end') {
          const row = bubble ? bubble.row : addMsg('them', ev.text, true).row;
          if (!bubble) row.querySelector('.bubble').textContent = ev.text;
          addMeta(row, ev.sentences || []);
          lastSentences = ev.sentences || [];
          if (voiceOn) enqueue(ev.sentences || []);
        } else if (ev.type === 'error') {
          typing(false);
          const row = addMsg('them', '哦豁……我这会儿有点卡住了。你再说一遍嘛，我重新听。', true);
          console.warn(ev.error);
          addMeta(row, []);
        }
      }
    }
  } catch (e) {
    typing(false);
    addMsg('them', '哦豁，断线了。等下再跟姐姐说哈。', true);
  } finally {
    typing(false);
    busy = false;
    sendBtn.disabled = false;
    scrollDown();
  }
}

// ---------------- 语音 ----------------
function enqueue(sentences) {
  if (!voiceOn) return;
  if (typeof sentences === 'string') sentences = [sentences];
  if (!sentences || !sentences.length) return;
  speakQueue.push(...sentences);
  if (!speaking) playNext();
}

async function playNext() {
  if (!speakQueue.length) { speaking = false; return; }
  speaking = true;
  const s = speakQueue.shift();
  try {
    const res = await fetch('/api/tts', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text: s }),
    });
    if (!res.ok) throw new Error('tts');
    const blob = await res.blob();
    player.src = URL.createObjectURL(blob);
    player.onended = () => { setTimeout(playNext, 220); };
    await player.play();
  } catch (e) {
    setTimeout(playNext, 120);
  }
}

// ---------------- 交互 ----------------
$('#voiceToggle').onclick = (e) => {
  voiceOn = !voiceOn;
  e.currentTarget.classList.toggle('on', voiceOn);
  if (!voiceOn) { speakQueue = []; player.pause(); }
};

$('#resetBtn').onclick = async () => {
  await fetch('/api/reset', { method: 'POST' });
  chat.innerHTML = '';
  renderTimeDivider();
  const r = await fetch('/api/bootstrap').then((x) => x.json());
  addMsg('them', r.greeting, true);
  addSuggest();
  if (voiceOn) enqueue(r.greeting);
};

document.querySelectorAll('.chip').forEach((c) => {
  c.onclick = () => {
    document.querySelectorAll('.chip').forEach((x) => x.classList.remove('active'));
    c.classList.add('active');
    mode = c.dataset.mode;
    $('#statusText').textContent = { chat: '在呢', comfort: '姐姐听着', math: '小课堂开讲', night: '小声说话' }[mode];
  };
});

sendBtn.onclick = send;
input.addEventListener('keydown', (e) => {
  if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); }
});
function autoGrow() {
  input.style.height = 'auto';
  input.style.height = Math.min(input.scrollHeight, 110) + 'px';
}
input.addEventListener('input', autoGrow);

// 语音输入
const mic = $('#micBtn');
const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
if (!SR) { mic.style.display = 'none'; } else {
  const rec = new SR();
  rec.lang = 'zh-CN';
  rec.interimResults = true;
  rec.continuous = false;
  rec.onresult = (e) => {
    let t = '';
    for (let i = 0; i < e.results.length; i++) t += e.results[i][0].transcript;
    input.value = t;
    autoGrow();
  };
  rec.onend = () => mic.classList.remove('recording');
  mic.onclick = () => {
    try { rec.start(); mic.classList.add('recording'); } catch { rec.stop(); }
  };
}

// ---------------- 设置 ----------------
const modal = $('#settingsModal');
const rateEl = $('#cfgRate'), pitchEl = $('#cfgPitch');

function pct(v) { return (v >= 0 ? '+' : '') + v + '%'; }
function hz(v) { return (v >= 0 ? '+' : '') + v + 'Hz'; }
function syncRange() {
  $('#rateVal').textContent = pct(+rateEl.value);
  $('#pitchVal').textContent = hz(+pitchEl.value);
}
rateEl.oninput = pitchEl.oninput = syncRange;

$('#cfgBtn').onclick = async () => {
  const s = await fetch('/api/settings').then((r) => r.json());
  $('#cfgProvider').value = s.provider || 'deepseek';
  $('#cfgBaseUrl').value = s.base_url || '';
  $('#cfgModel').value = s.model || '';
  $('#cfgKey').value = '';
  $('#cfgKey').placeholder = s.has_key ? `已保存 ${s.masked_key}（留空则不修改）` : 'sk-…（只存在本机 config.json）';
  $('#cfgVoice').value = s.voice || 'zh-CN-XiaoyiNeural';
  rateEl.value = parseInt(s.rate) || 0;
  pitchEl.value = parseInt(s.pitch) || 0;
  syncRange();
  modal.hidden = false;
};
$('#cfgCancel').onclick = () => { modal.hidden = true; };
modal.onclick = (e) => { if (e.target === modal) modal.hidden = true; };

$('#cfgProvider').onchange = (e) => {
  const map = {
    deepseek: ['https://api.deepseek.com/v1', 'deepseek-chat'],
    ark: ['https://ark.cn-beijing.volces.com/api/v3', 'doubao-pro-32k'],
    openai: ['https://api.openai.com/v1', 'gpt-4o-mini'],
  }[e.target.value];
  if (map) { $('#cfgBaseUrl').value = map[0]; $('#cfgModel').value = map[1]; }
};

$('#cfgSave').onclick = async () => {
  const body = {
    provider: $('#cfgProvider').value,
    base_url: $('#cfgBaseUrl').value.trim(),
    model: $('#cfgModel').value.trim(),
    voice: $('#cfgVoice').value,
    rate: pct(+rateEl.value),
    pitch: hz(+pitchEl.value),
  };
  const key = $('#cfgKey').value.trim();
  if (key) body.api_key = key;
  const r = await fetch('/api/settings', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  }).then((x) => x.json());
  modal.hidden = true;
  $('#engineTag').textContent = r.mock
    ? '本地演示引擎（未填 API Key，回复为预置剧本）'
    : `${body.provider} · ${body.model} · 语音 ${body.voice}`;
};

boot();
