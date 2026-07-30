/* 모르미 — 아이패드 가로 화면
 * 왼쪽에 모르미, 오른쪽에 칠판. 칠판은 모르미가 지금 무엇에 대해 말하는지를 보여준다.
 * 아이 화면에는 점수·레벨·진행률·정오답 표시가 없다.
 */

const $ = (id) => document.getElementById(id);

let sessionId = null;
let busy = false;
let ended = false;
let lastSpoken = '';   // '다시 듣기' 용 — 과거 발화는 화면에서 사라지므로

/* ==================== 모르미의 성장 ====================
 * 숫자·목록·진행률로 보여주면 그건 아이의 성적표가 된다. (컨셉 문서 지뢰)
 * 그래서 '모습'으로만 보여준다. 아이가 세는 게 아니라 눈에 보이는 변화.
 * 그리고 안 하면 시들지 않는다 — 그냥 그대로 있는다.
 */

let growth = 0;

/** 배지·칩에 들어갈 짧은 말로 줄인다 */
function shorten(t) {
  return String(t)
    .replace(/\s*(이라는 것|는 것|다는 것|의 뜻)\s*$/, '')
    .replace(/^분수의?\s*/, '')
    .slice(0, 20);
}

/** 배운 만큼 잎이 늘고 커진다. 마지막엔 꽃이 핀다. */
function sproutSVG(n) {
  const leaves = Math.min(n, 4);
  const W = 120, H = 90, cx = W / 2, base = H;
  const parts = [`<path d="M${cx},${base} L${cx},${base - 26 - leaves * 7}"
                   stroke="#4E9B62" stroke-width="6" stroke-linecap="round" fill="none"/>`];

  // 좌우 번갈아 잎이 달린다
  for (let i = 0; i < leaves; i++) {
    const y = base - 12 - i * 13;
    const dir = i % 2 === 0 ? -1 : 1;
    const len = 20 + i * 3;
    parts.push(
      `<path d="M${cx},${y} q${dir * len * 0.6},-${len * 0.55} ${dir * len},-${len * 0.15}
                q-${dir * len * 0.45},${len * 0.6} -${dir * len},${len * 0.15} Z"
             fill="#5FB877" opacity="${0.75 + i * 0.06}"/>`
    );
  }

  if (n >= 5) {   // 다 배우면 꽃
    const ty = base - 30 - leaves * 7;
    parts.push(`<circle cx="${cx}" cy="${ty - 6}" r="9" fill="#FFD866"/>`);
    for (let k = 0; k < 6; k++) {
      const a = (k / 6) * Math.PI * 2;
      parts.push(`<ellipse cx="${(cx + 13 * Math.cos(a)).toFixed(1)}"
                           cy="${(ty - 6 + 13 * Math.sin(a)).toFixed(1)}"
                           rx="7" ry="5" fill="#FF9EC4"
                           transform="rotate(${(a * 180 / Math.PI).toFixed(0)}
                                      ${(cx + 13 * Math.cos(a)).toFixed(1)}
                                      ${(ty - 6 + 13 * Math.sin(a)).toFixed(1)})"/>`);
    }
    parts.push(`<circle cx="${cx}" cy="${ty - 6}" r="6" fill="#FFD866"/>`);
  }
  return `<svg viewBox="0 0 ${W} ${H}" width="${70 + leaves * 12}">${parts.join('')}</svg>`;
}

function setMormi(mood) {
  $('mormiArt').innerHTML = mormiSVG({ growth, mood });
}

/** 모르미가 배운 것을 화면에 쌓아 보여준다. 방금 배운 건 반짝인다. */
function renderLearned(list, freshCount) {
  const box = $('learnedChips');
  if (!list || !list.length) {
    box.innerHTML = '<span class="learned-empty">아직 아무것도 몰라요</span>';
    return;
  }
  const fresh = freshCount || 0;
  box.innerHTML = list.map((t, i) => {
    const isNew = i >= list.length - fresh;
    return `<span class="chip${isNew ? ' fresh' : ''}" style="animation-delay:${i * 0.06}s">`
         + t + '</span>';
  }).join('');
  box.scrollLeft = box.scrollWidth;
}

function renderGrowth(n, mood) {
  growth = n;
  setMormi(mood || 'idle');
}

/* 세션 길이 표시는 시간이 아니라 개념 사이클 점(●●○). 타이머 금지. */
function renderDots(done, total) {
  const el = $('cycleDots');
  if (!el || !total) return;
  let html = '';
  for (let i = 0; i < total; i++) html += `<span class="${i < done ? 'on' : ''}"></span>`;
  el.innerHTML = html;
}

/** 배운 그 순간에만 보인다. 누적해서 남기지 않는다. */
function celebrate(what) {
  setMormi('happy');
  setTimeout(() => setMormi('idle'), 900);

  const pop = $('growPop');
  pop.textContent = '나 ' + what + ' 할 수 있게 됐어!';
  pop.classList.remove('hidden');
  pop.style.animation = 'none'; void pop.offsetWidth; pop.style.animation = '';

  const burst = document.createElement('div');
  burst.className = 'spark-burst';
  burst.innerHTML = ['✨', '🌟', '✨', '💫', '✨'].map((e, i) => {
    const a = (i / 5) * Math.PI * 2 - Math.PI / 2;
    return `<span style="--dx:${(Math.cos(a) * 70).toFixed(0)}px;` +
           `--dy:${(Math.sin(a) * 70).toFixed(0)}px">${e}</span>`;
  }).join('');
  $('mormiStageHost').appendChild(burst);
  setTimeout(() => burst.remove(), 1000);
  setTimeout(() => pop.classList.add('hidden'), 2600);
}

/* ============================ 말풍선 ============================ */

function showChildEcho(text) {
  const el = $('childEcho');
  el.textContent = text;
  el.classList.remove('hidden');
}

function bubbleThinking() {
  const b = $('bubble');
  b.innerHTML = '<span class="dots"><span></span><span></span><span></span></span>';
  b.classList.remove('enter'); void b.offsetWidth; b.classList.add('enter');
  setMormi('think');
}

/** 아이가 읽을 수 있는 속도로 한 글자씩 */
function typeInto(text) {
  const b = $('bubble');
  return new Promise((resolve) => {
    b.textContent = '';
    const caret = document.createElement('span');
    caret.className = 'caret';
    b.appendChild(caret);
    let i = 0;
    const tick = () => {
      if (i >= text.length) { caret.remove(); return resolve(); }
      caret.insertAdjacentText('beforebegin', text[i++]);
      b.scrollTop = b.scrollHeight;
      setTimeout(tick, 22);
    };
    setTimeout(tick, 60);
  });
}

/* ============================ 음성 ============================ */

const synth = window.speechSynthesis;
let koVoice = null;
let ttsUnlocked = false;

function pickVoice() {
  const v = synth ? synth.getVoices() : [];
  koVoice = v.find((x) => x.lang === 'ko-KR') || v.find((x) => x.lang && x.lang.startsWith('ko')) || null;
}
if (synth) { pickVoice(); synth.onvoiceschanged = pickVoice; }

/* iOS/사파리는 사용자 제스처 안에서 한 번 말해야 이후 재생이 허용된다 */
function unlockTTS() {
  if (!synth || ttsUnlocked) return;
  try {
    const u = new SpeechSynthesisUtterance(' ');
    u.volume = 0; synth.speak(u); ttsUnlocked = true;
  } catch (e) {}
}

function speak(text) {
  return new Promise((resolve) => {
    if (!synth) return resolve();
    try {
      synth.cancel();
      const u = new SpeechSynthesisUtterance(text);
      if (koVoice) u.voice = koVoice;
      u.lang = 'ko-KR'; u.rate = 0.96; u.pitch = 1.35;  // 어린 동생 목소리
      u.onend = resolve; u.onerror = resolve;
      synth.speak(u);
      setTimeout(resolve, 14000);   // 안전장치
    } catch (e) { resolve(); }
  });
}

const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
let recog = null, listening = false, silenceTimer = null, nudged = false;

function setupRecognition() {
  if (!SR) {
    $('micBtn').classList.add('off');
    $('micBtn').title = '이 브라우저는 음성 인식을 지원하지 않습니다 (아이패드 사파리 미지원 · 데스크톱 Chrome 권장)';
    return;
  }
  recog = new SR();
  recog.lang = 'ko-KR'; recog.continuous = true; recog.interimResults = true;
  let finalText = '';

  recog.onstart = () => { listening = true; finalText = ''; nudged = false; $('micBtn').classList.add('on'); };
  recog.onresult = (e) => {
    let interim = '';
    for (let i = e.resultIndex; i < e.results.length; i++) {
      const r = e.results[i];
      if (r.isFinal) finalText += r[0].transcript; else interim += r[0].transcript;
    }
    $('input').value = (finalText + interim).trim();
    armSilenceTimer();
  };
  recog.onerror = () => stopListening();
  recog.onend = () => { listening = false; $('micBtn').classList.remove('on'); clearTimeout(silenceTimer); };
}

/* 느린학습자는 반응 시간이 길다. 결손이 아니라 처리 속도다. 그래서 재촉하지 않는다. */
function armSilenceTimer() {
  clearTimeout(silenceTimer);
  if (!$('input').value.trim()) return;
  silenceTimer = setTimeout(() => {
    if (!listening || busy || nudged) return;
    nudged = true;
    typeInto('다 말했어?');          // 재촉이 아니라 확인. API 호출 아님.
    speak('다 말했어?');
    silenceTimer = setTimeout(() => { if (listening && !busy) send(); }, 6000);
  }, 15000);
}

function startListening() { if (recog && !listening && !busy && !ended) { try { recog.start(); } catch (e) {} } }
function stopListening() { clearTimeout(silenceTimer); if (recog && listening) { try { recog.stop(); } catch (e) {} } }

/* ============================ 통신 ============================ */

async function post(url, body) {
  const res = await fetch(url, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body || {}),
  });
  if (!res.ok) throw new Error((await res.text()) || res.statusText);
  return res.json();
}

function showArmi(data) {
  const a = data.armi || {};
  const isRecap = a.kind === 'recap';
  $('armiLayer').classList.toggle('recap', isRecap);
  document.querySelector('.armi-name').textContent =
    isRecap ? '오늘 배운 것' : '아르미 선생님';
  $('armiOk').textContent = isRecap ? '다음으로!' : '알겠어요!';
  $('armiTitle').textContent = a.title || '';
  // 아이 표현 원문 + 출처 스탬프 — 시스템 정리문만이 아니라 아이의 말이 남는다
  const quote = a.quote
    ? '<p class="armi-quote">🌱 네가 알려준 말 — “' + a.quote + '”</p>' : '';
  $('armiBody').innerHTML = (a.lines || [])
    .map((l) => '<p>' + l.replace(/\*\*(.+?)\*\*/g, '<b>$1</b>') + '</p>')
    .join('') + quote;
  renderDots(data.growth, data.total_steps);
  if (data.board && (data.board.slots || []).length) renderBoard(data.board);
  setMormi('idle');
  $('armiLayer').classList.remove('hidden');
  speak('선생님이 알려줄게요. ' + (a.lines || []).join(' ').replace(/\*\*/g, ''));
}

/* 모르미가 칠판에서 해본 뒤에는 아이가 대답할 필요가 없다 — 화면이 알아서
 * 다음으로 넘어간다. 안 그러면 아이는 뭐라고 해야 할지 몰라 멍하니 있게 된다. */
const AUTO_CONTINUE = new Set(['try_ok', 'fix', 'accept', 'finale_clear']);
let lastBoardDone = Promise.resolve();

async function mormiSays(data) {
  pushDebug(data);
  const learnedNow = data.just_learned || [];
  if (typeof data.growth === 'number' && data.growth !== growth) {
    renderGrowth(data.growth);
  }
  if (data.learned) renderLearned(data.learned, learnedNow.length);
  renderDots(data.growth, data.total_steps);

  // 칠판과 말을 **동시에** 진행한다 — 애니메이션이 끝나기를 기다리게 하지 않는다
  const hasActs = boardActCount(data.board) > 0;
  setMormi(hasActs ? 'work' : 'talk');
  lastBoardDone = renderBoard(data.board);
  if (learnedNow.length) celebrate(learnedNow[learnedNow.length - 1]);

  lastSpoken = data.text;
  $('replayBtn').classList.remove('hidden');
  const tts = speak(data.text);
  await typeInto(data.text);          // 글자가 다 나오면 바로 입력을 돌려준다
  if (hasActs) lastBoardDone.then(() => setMormi('idle'));
  else setMormi('idle');
  // 마이크는 모르미 목소리가 끝난 뒤에 연다 — 안 그러면 자기 목소리를 듣는다
  tts.then(() => { if (!busy && !ended) startListening(); });
}

/** 응답 하나를 처리하고 다음에 할 일을 알려준다: 'armi' | 'ended' | 'auto' | 'ok' */
async function handleData(data) {
  if (data.speaker === 'armi') {
    pushDebug(data);
    showArmi(data);
    return 'armi';
  }
  await mormiSays(data);
  if (data.ended) {
    ended = true;
    $('composer').classList.add('hidden');
    $('endBar').classList.remove('hidden');
    return 'ended';
  }
  return AUTO_CONTINUE.has(data.card) ? 'auto' : 'ok';
}

/** 아이 입력 없이 다음 턴으로 — 칠판 애니메이션이 끝나면 이어서 간다 */
async function autoContinue() {
  if (busy || ended) return;
  busy = true;
  $('sendBtn').disabled = true;
  let status = 'ok';
  try {
    await lastBoardDone;
    await new Promise((r) => setTimeout(r, 500));
    bubbleThinking();
    const data = await post('/api/say',
      { session_id: sessionId, text: '', manipulation: 'auto' });
    status = await handleData(data);
  } catch (e) {
    status = 'ok';
  } finally {
    busy = false;
    $('sendBtn').disabled = false;
    if (!ended) $('input').focus();
  }
  if (status === 'auto') autoContinue();
}



/* 수업 전에 교안을 펼쳐본다. 개념은 알려주지 않고 차례만 보여준다. */
async function openBook() {
  $('startBtn').disabled = true;
  unlockTTS();
  try {
    const res = await fetch('/api/lesson');
    const l = await res.json();
    $('bookTitle').textContent = l.title;
    $('bookNote').textContent = (l.note || []).join('\n');
    $('bookSteps').innerHTML = (l.steps || [])
      .map((t) => '<li><b>' + (t.title || t) + '</b>'
                + (t.preview ? '<span>' + t.preview + '</span>' : '') + '</li>').join('');
    $('bookMormi').innerHTML = mormiSVG({ growth: 0, mood: 'idle' });
    $('startView').classList.add('hidden');
    $('bookView').classList.remove('hidden');
  } catch (e) {
    alert('교안을 불러오지 못했습니다.\n\n' + e.message);
    $('startBtn').disabled = false;
  }
}

async function start() {
  $('bookOk').disabled = true;
  try {
    const data = await post('/api/session');
    sessionId = data.session_id;
    $('bookView').classList.add('hidden');
    $('stage').classList.remove('hidden');
    bubbleThinking();
    await mormiSays(data);
    $('input').focus();
  } catch (e) {
    alert('시작하지 못했습니다.\n\n' + e.message);
    $('startBtn').disabled = false;
  }
}

async function send() {
  if (busy || ended) return;
  const text = $('input').value.trim();
  if (!text) return;

  busy = true;
  $('sendBtn').disabled = true;
  stopListening();
  if (synth) try { synth.cancel(); } catch (e) {}   // 모르미가 말하는 중이면 끊고 듣는다
  $('input').value = '';
  showChildEcho(text);
  bubbleThinking();

  let status = 'ok';
  try {
    const data = await post('/api/say', { session_id: sessionId, text });
    status = await handleData(data);
  } catch (e) {
    setMormi('talk');
    await typeInto('어? 나 잠깐 딴생각했나 봐. 다시 말해줄래?');
    startListening();
  } finally {
    busy = false;
    $('sendBtn').disabled = false;
    if (!ended) $('input').focus();
  }
  if (status === 'auto') autoContinue();
}

/* ============================ 컨트롤러 로그 ============================ */

function pushDebug(data) {
  const box = $('debugBody');
  const d = data.debug || {};
  const r = d.reading || {};
  const el = document.createElement('div');
  el.className = 'dbg';
  const cls = d.guard === 'pass' ? 'k' : String(d.guard || '').includes('실패') ? 'bad' : 'warn';
  const blocked = (d.attempts || []).filter((a) => !a.ok);

  el.innerHTML = `
    <div><span class="k">card</span> = ${data.card || '—'}${data.stage ? ` <span class="dim">/ ${data.stage}</span>` : ''}</div>
    <div><span class="${cls}">guard</span> = ${d.guard || '—'}${d.model ? ` <span class="dim">(${d.model})</span>` : ''}</div>
    ${blocked.length ? `<div class="warn">판정 차단 ${blocked.length}회</div>` +
      blocked.map((a) => `<pre class="bad">✗ ${a.why}\n  "${a.text}"</pre>`).join('') : ''}
    ${r.error_type ? `<div style="margin-top:6px"><span class="k">해석</span></div><pre>error_type : ${r.error_type}
claim      : ${r.claim || '—'}
answer     : ${r.answer || '—'}
표상 / 이유 / 언어 : ${r.representation} / ${r.reasoning} / ${r.language}${r.needs_clarification ? '\n⚠ 지시어 해석 실패: ' + (r.unclear_part || '') : ''}</pre>` : ''}
  `;
  box.appendChild(el);
  box.scrollTop = box.scrollHeight;
}

/* ============================ 바인딩 ============================ */

let debugOpen = false;

$('startBtn').addEventListener('click', openBook);
$('bookOk').addEventListener('click', start);
$('sendBtn').addEventListener('click', send);
$('input').addEventListener('keydown', (e) => { if (e.key === 'Enter') send(); });
$('micBtn').addEventListener('click', () => (listening ? stopListening() : startListening()));
$('againBtn').addEventListener('click', () => location.reload());
$('reportBtn').addEventListener('click', () => window.open('/report?s=' + sessionId, '_blank'));
$('armiOk').addEventListener('click', async () => {
  $('armiLayer').classList.add('hidden');
  setMormi('idle');
  busy = true; $('sendBtn').disabled = true;
  if (synth) try { synth.cancel(); } catch (e) {}
  bubbleThinking();
  let status = 'ok';
  try {
    const data = await post('/api/say', { session_id: sessionId, text: '알겠어요' });
    status = await handleData(data);
  } catch (e) {
    await typeInto('어? 다시 말해줄래?');
    startListening();
  } finally {
    busy = false; $('sendBtn').disabled = false;
    if (!ended) $('input').focus();
  }
  if (status === 'auto') autoContinue();
});

$('debugToggle').addEventListener('click', () => {
  debugOpen = !debugOpen;
  $('debug').classList.toggle('hidden', !debugOpen);
});

/* 다시 듣기 — 말풍선은 최신 1개만 남으므로 귀로 다시 들을 길을 준다 */
$('replayBtn').addEventListener('click', () => {
  if (!lastSpoken) return;
  if (synth) try { synth.cancel(); } catch (e) {}
  speak(lastSpoken);
});

/* 아이의 끝낼 권리 — 언제든 그만둘 수 있고, 모르미는 죄책감 없이 수용한다 */
$('byeBtn').addEventListener('click', async () => {
  if (!sessionId || ended || busy) return;
  busy = true; $('sendBtn').disabled = true;
  stopListening();
  if (synth) try { synth.cancel(); } catch (e) {}
  bubbleThinking();
  try {
    const data = await post('/api/close', { session_id: sessionId });
    ended = true;
    await mormiSays(data);
  } catch (e) {}
  busy = false;
  $('composer').classList.add('hidden');
  $('endBar').classList.remove('hidden');
});

setupRecognition();
renderBoard({ title: '', slots: [], note: '오늘은 뭘 해볼까?' });
$('startHero').innerHTML = mormiSVG({ growth: 0, mood: 'idle' });
$('brandFace').innerHTML = mormiSVG({ growth: 0, mood: 'idle' });
$('armiFace').innerHTML = mormiSVG({ growth: 5, mood: 'idle', glasses: true });
setMormi('idle');
