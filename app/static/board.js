/* 칠판 = 모르미의 작업대.
 *
 * 아이가 가르친 걸 모르미가 여기서 **실제로 해본다.** 자르고, 칠하고, 쓰고,
 * 틀리면 지우고 다시 쓴다. 이게 "내 말이 통했다"를 만드는 유일한 장치다.
 *
 * 단원은 slots(무엇이 놓여 있나) + acts(모르미가 무엇을 하나) 로 칠판을 기술한다.
 * 이 파일은 그걸 그리고 재생만 한다. 과목 지식은 없다.
 */

const BOARD_ACT_MS = 900; // 조작 하나당 걸리는 시간

/* ---------------------------------------------------------------- 케이크 */

/** 위에서 본 케이크. den 등분, num 조각 색칠. uneven 이면 제각각. */
function cakeSVG(den, num, uneven) {
  const R = 96, C = 112, S = 224, parts = [];
  const many = den > 40;

  // 접시 + 크림 테두리
  parts.push(`<ellipse cx="${C}" cy="${C + 9}" rx="${R + 6}" ry="${R + 5}" fill="#C9926B" opacity=".5"/>`);
  parts.push(`<circle cx="${C}" cy="${C}" r="${R + 5}" fill="#F6E2C8"/>`);

  const segs = uneven ? unevenSegs(den) : Array.from({ length: den }, () => 1 / den);
  const total = segs.reduce((a, b) => a + b, 0);
  const cherries = [];
  let acc = 0;

  if (den <= 1) {
    parts.push(`<circle cx="${C}" cy="${C}" r="${R}" fill="${num >= 1 ? '#8FE3B4' : '#FFF7EA'}"/>`);
    if (num >= 1) cherries.push([C, C - R * 0.4]);
  } else {
    segs.forEach((w, i) => {
      const a0 = (acc / total) * 2 * Math.PI - Math.PI / 2;
      acc += w;
      const a1 = (acc / total) * 2 * Math.PI - Math.PI / 2;
      const x0 = C + R * Math.cos(a0), y0 = C + R * Math.sin(a0);
      const x1 = C + R * Math.cos(a1), y1 = C + R * Math.sin(a1);
      const large = (a1 - a0) > Math.PI ? 1 : 0;
      const on = i < num;
      parts.push(
        `<path class="slice s${i}${on ? ' on' : ''}" ` +
        `d="M${C},${C} L${x0.toFixed(1)},${y0.toFixed(1)} ` +
        `A${R},${R} 0 ${large} 1 ${x1.toFixed(1)},${y1.toFixed(1)} Z" ` +
        `fill="${on ? '#8FE3B4' : '#FFF7EA'}" ` +
        `stroke="#D8B48C" stroke-width="${many ? 0.7 : 2.2}" stroke-linejoin="round"/>`
      );
      if (on && !many) {
        const am = (a0 + a1) / 2, r = R * 0.55;
        cherries.push([C + r * Math.cos(am), C + r * Math.sin(am)]);
      }
    });
  }

  parts.push(`<circle cx="${C}" cy="${C}" r="${R}" fill="none" stroke="#D8B48C" stroke-width="3"/>`);
  cherries.forEach(([x, y]) => {
    parts.push(`<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="7.5" fill="#E4574C"/>`);
    parts.push(`<path d="M${(x + 1).toFixed(1)},${(y - 7).toFixed(1)} q4,-6 9,-4" ` +
               `stroke="#4E9B62" stroke-width="2.4" fill="none" stroke-linecap="round"/>`);
  });
  return `<svg viewBox="0 0 ${S} ${S}" xmlns="http://www.w3.org/2000/svg">${parts.join('')}</svg>`;
}

/** 제각각 나누기 — 크기가 눈에 띄게 다르게 */
function unevenSegs(n) {
  const base = [0.42, 0.26, 0.18, 0.14, 0.1, 0.08, 0.07, 0.06];
  const segs = [];
  for (let i = 0; i < n; i++) segs.push(base[i % base.length] * (1 - i * 0.02));
  return segs;
}

/* ------------------------------------------------------------ 슬롯 그리기 */

function slotEl(slot, i) {
  const el = document.createElement('div');
  el.className = 'slot';
  el.dataset.i = i;

  const cake = document.createElement('div');
  cake.className = 'cake';
  cake.innerHTML = cakeSVG(slot.den ?? 1, slot.num ?? 0, !!slot.uneven);
  el.appendChild(cake);

  if (slot.notation) {
    const n = document.createElement('div');
    n.className = 'nota';
    const f = slot.notation.focus || '';
    n.innerHTML =
      `<div class="num ${f === 'num' ? 'focus' : ''}">${slot.notation.num || ''}</div>` +
      `<div class="bar"></div>` +
      `<div class="den ${f === 'den' ? 'focus' : ''}">${slot.notation.den || ''}</div>`;
    el.appendChild(n);
    el.classList.add('with-nota');
  }

  const lab = document.createElement('div');
  lab.className = 'slot-label';
  lab.textContent = slot.label || '';
  if (!slot.label) lab.classList.add('empty');
  el.appendChild(lab);

  return el;
}

/* ------------------------------------------------------------ 조작 재생 */

function $slot(i) {
  return document.querySelector(`#boardItems .slot[data-i="${i}"]`);
}

function wait(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

/** 모르미가 조작 하나를 실행한다. 아이가 보게 하는 게 목적이므로 천천히. */
async function playAct(act, state) {
  const el = $slot(act.slot ?? 0);
  if (!el) return;
  const s = state[act.slot ?? 0];

  switch (act.op) {
    case 'cut': {
      s.den = act.into;
      s.uneven = !!act.uneven;
      el.querySelector('.cake').classList.add('cutting');
      await wait(220);
      el.querySelector('.cake').innerHTML = cakeSVG(s.den, s.num, s.uneven);
      el.querySelector('.cake').classList.remove('cutting');
      el.querySelector('.cake').classList.add('cut-done');
      await wait(BOARD_ACT_MS - 220);
      el.querySelector('.cake').classList.remove('cut-done');
      break;
    }
    case 'fill': {
      s.num = act.count;
      el.querySelector('.cake').innerHTML = cakeSVG(s.den, s.num, s.uneven);
      el.querySelectorAll('.slice.on').forEach((p, k) => {
        p.style.animation = `sliceIn .45s ease-out ${k * 0.1}s backwards`;
      });
      await wait(BOARD_ACT_MS);
      break;
    }
    case 'write':
    case 'wrong': {
      const box = el.querySelector('.nota .' + act.part);
      if (box) {
        box.textContent = act.text;
        box.classList.remove('focus', 'bad');
        box.classList.add(act.op === 'wrong' ? 'bad' : 'written');
        void box.offsetWidth;
        box.style.animation = act.op === 'wrong'
          ? 'writeBad .7s ease-out' : 'writeIn .5s cubic-bezier(.2,.9,.3,1.5)';
      }
      await wait(BOARD_ACT_MS);
      break;
    }
    case 'erase': {
      const box = el.querySelector('.nota .' + act.part);
      if (box) {
        box.style.animation = 'eraseOut .45s ease-in forwards';
        await wait(450);
        box.textContent = '';
        box.classList.remove('bad', 'written', 'focus');
        box.style.animation = '';
      }
      await wait(BOARD_ACT_MS - 450);
      break;
    }
    case 'mark': {
      const box = el.querySelector('.nota .' + act.part);
      if (box) box.classList.add('focus');
      await wait(BOARD_ACT_MS);
      break;
    }
    case 'label': {
      const lab = el.querySelector('.slot-label');
      lab.textContent = act.text || '';
      lab.classList.toggle('empty', !act.text);
      if (act.text) {
        lab.style.animation = 'none'; void lab.offsetWidth;
        lab.style.animation = 'writeIn .5s cubic-bezier(.2,.9,.3,1.5)';
      }
      await wait(BOARD_ACT_MS);
      break;
    }
  }
}

/* ============================ 피날레 ============================
 * 아이가 다 가르치면 모르미가 배운 것(블록)을 몸으로 날아가 깨부순다.
 * 약했던 블록 앞에서는 멈추고 아이에게 물어본 뒤 깬다.
 * **모든 블록은 결국 다 깨진다** — 안 깨진 블록이 남으면 그게 채점표가 된다.
 */

const FINALE_IMG = { block: null };   // 생성된 그림이 있으면 쓴다. 없으면 SVG.
(function preloadFinaleImg() {
  const img = new Image();
  img.onload = () => { FINALE_IMG.block = img.src; };
  img.src = '/static/img/gen/finale-block.png';
})();

/** 웃는 나무상자 — 생성 이미지가 없을 때의 기본 블록 */
function crateSVG() {
  return `<svg viewBox="0 0 120 120" xmlns="http://www.w3.org/2000/svg">
    <rect x="10" y="16" width="100" height="94" rx="18" fill="#F6C963" stroke="#D9A14E" stroke-width="5"/>
    <rect x="10" y="47" width="100" height="7" fill="#D9A14E" opacity=".4"/>
    <ellipse cx="37" cy="80" rx="7.5" ry="5.5" fill="#F49D97" opacity=".9"/>
    <ellipse cx="83" cy="80" rx="7.5" ry="5.5" fill="#F49D97" opacity=".9"/>
    <circle cx="45" cy="70" r="5.5" fill="#5A4322"/>
    <circle cx="75" cy="70" r="5.5" fill="#5A4322"/>
    <path d="M52,82 q8,8 16,0" stroke="#5A4322" stroke-width="4" fill="none" stroke-linecap="round"/>
  </svg>`;
}

/** 날아가는 꼬마 모르미 */
function miniMormiSVG() {
  return `<svg viewBox="0 0 100 110" xmlns="http://www.w3.org/2000/svg">
    <path d="M54,14 q-2,-8 4,-12" stroke="#4E9B62" stroke-width="4" fill="none" stroke-linecap="round"/>
    <path d="M58,2 q9,-2 9,7 q-9,2 -9,-7 Z" fill="#5FB877"/>
    <path d="M50,16 C75,16 85,40 85,62 C85,87 70,100 50,100 C30,100 15,87 15,62 C15,40 25,16 50,16 Z"
          fill="#FCF7EC" stroke="#EADFC9" stroke-width="2.5"/>
    <ellipse cx="31" cy="72" rx="7" ry="5" fill="#FBC6C0" opacity=".9"/>
    <ellipse cx="69" cy="72" rx="7" ry="5" fill="#FBC6C0" opacity=".9"/>
    <ellipse cx="40" cy="59" rx="6" ry="7.5" fill="#2B2B2B"/>
    <ellipse cx="60" cy="59" rx="6" ry="7.5" fill="#2B2B2B"/>
    <circle cx="42" cy="56" r="2" fill="#fff"/><circle cx="62" cy="56" r="2" fill="#fff"/>
    <path d="M43,76 q7,8 14,0 q-7,4 -14,0 Z" fill="#C0453E"/>
  </svg>`;
}

/** 블록이 조각나며 깨진다 */
function smashBlock(el) {
  el.classList.add('smashing');
  const burst = document.createElement('div');
  burst.className = 'fshards';
  const COLORS = ['#F6C963', '#D9A14E', '#FFE08A', '#F49D97'];
  let html = '';
  for (let k = 0; k < 8; k++) {
    const a = (k / 8) * Math.PI * 2;
    const d = 46 + (k % 3) * 22;
    html += `<span style="--dx:${(Math.cos(a) * d).toFixed(0)}px;` +
            `--dy:${(Math.sin(a) * d - 34).toFixed(0)}px;` +
            `background:${COLORS[k % 4]}"></span>`;
  }
  burst.innerHTML = html;
  el.appendChild(burst);
  setTimeout(() => { el.classList.add('smashed'); el.classList.remove('smashing'); }, 400);
  setTimeout(() => burst.remove(), 900);
}

function finaleConfetti(scene) {
  const c = document.createElement('div');
  c.className = 'fconfetti';
  let html = '';
  for (let k = 0; k < 14; k++) {
    html += `<span style="left:${(6 + Math.random() * 88).toFixed(0)}%;` +
            `animation-delay:${(Math.random() * 0.5).toFixed(2)}s">` +
            `${['🎉', '✨', '⭐', '🎊'][k % 4]}</span>`;
  }
  c.innerHTML = html;
  scene.appendChild(c);
  setTimeout(() => c.remove(), 2400);
}

/** 포물선 비행 — 꼬마 모르미가 (tx, ty)로 날아간다 (기준점 대비 상대좌표) */
async function flyBall(ball, tx, ty, ms) {
  const fx = ball._x || 0, fy = ball._y || 0;
  const arc = Math.max(70, Math.abs(tx - fx) * 0.3);
  try {
    await ball.animate([
      { transform: `translate(${fx}px, ${fy}px) rotate(0deg)` },
      { transform: `translate(${((fx + tx) / 2).toFixed(0)}px, ${(Math.min(fy, ty) - arc).toFixed(0)}px) rotate(190deg)`, offset: 0.55 },
      { transform: `translate(${tx}px, ${ty}px) rotate(360deg)` },
    ], { duration: ms, easing: 'ease-in-out' }).finished;
  } catch (e) { /* 탭 전환 등으로 애니메이션이 끊겨도 진행 */ }
  ball.style.transform = `translate(${tx}px, ${ty}px)`;
  ball._x = tx; ball._y = ty;
}

async function renderFinale(b, animate, gen) {
  const wrap = document.getElementById('boardItems');
  wrap.classList.remove('many');
  wrap.innerHTML = '';

  const scene = document.createElement('div');
  scene.className = 'fscene';
  const row = document.createElement('div');
  row.className = 'frow';
  (b.blocks || []).forEach((blk, i) => {
    const el = document.createElement('div');
    el.className = 'fblock' + (blk.smashed ? ' smashed' : '');
    el.dataset.i = i;
    el.innerHTML =
      `<div class="fbox">${FINALE_IMG.block ? `<img src="${FINALE_IMG.block}" alt="">` : crateSVG()}</div>` +
      `<div class="fstar">⭐</div>` +
      `<div class="flabel">${blk.label || ''}</div>`;
    row.appendChild(el);
  });

  const ball = document.createElement('div');
  ball.className = 'fball';
  ball.innerHTML = miniMormiSVG();
  scene.appendChild(row);
  scene.appendChild(ball);
  wrap.appendChild(scene);

  const acts = b.acts || [];
  if (!acts.length || !animate) { ball.classList.add('shown'); return; }

  // 기준점: 비행 좌표는 전부 출발 위치 대비 상대값
  const br = ball.getBoundingClientRect();
  const base = { x: br.left + br.width / 2, y: br.top + br.height / 2 };
  const target = (el, dx, dy) => {
    const r = el.querySelector('.fbox').getBoundingClientRect();
    return { x: r.left + r.width / 2 - base.x + (dx || 0),
             y: r.top + r.height / 2 - base.y + (dy || 0) };
  };
  const boardEl = document.querySelector('.board');

  wrap.classList.add('working');
  for (const a of acts) {
    if (gen !== boardGen) return;   // 새 칠판이 오면 이전 재생을 중단
    switch (a.op) {
      case 'enter': {
        ball.classList.add('shown', 'entering');
        await wait(650);
        ball.classList.remove('entering');
        break;
      }
      case 'smash': {
        ball.classList.add('shown');
        ball.classList.remove('confused');
        const el = row.children[a.block];
        if (!el) break;
        const t = target(el, 0, -6);
        await flyBall(ball, t.x, t.y, 620);
        smashBlock(el);
        if (boardEl) {
          boardEl.classList.add('quake');
          setTimeout(() => boardEl.classList.remove('quake'), 380);
        }
        await wait(500);
        break;
      }
      case 'stopat': {
        ball.classList.add('shown');
        const el = row.children[a.block];
        if (!el) break;
        const t = target(el, -Math.max(70, el.offsetWidth * 0.9), 0);
        await flyBall(ball, t.x, 0, 560);
        el.classList.add('wobble');
        ball.classList.add('confused');
        await wait(650);
        break;
      }
      case 'clear': {
        ball.classList.remove('confused');
        ball.classList.add('cheer');
        finaleConfetti(scene);
        await wait(900);
        break;
      }
    }
  }
  wrap.classList.remove('working');
}

/* ------------------------------------------------------------ 진입점 */

let boardGen = 0;   // 새 칠판이 오면 이전 재생 루프를 중단시키는 세대 번호

/** 칠판을 그린다. acts 가 있으면 모르미가 순서대로 실행하는 걸 보여준다. */
async function renderBoard(b, { animate = true } = {}) {
  if (!b) return;
  const gen = ++boardGen;
  const wrap = document.getElementById('boardItems');
  wrap.classList.remove('working');
  document.getElementById('boardTitle').textContent = b.title || '';

  const note = document.getElementById('boardNote');
  if (b.note) { note.textContent = b.note; note.classList.remove('hidden'); }
  else note.classList.add('hidden');

  if (b.kind === 'finale') { await renderFinale(b, animate, gen); return; }

  const slots = b.slots || [];
  wrap.innerHTML = '';
  wrap.classList.toggle('many', slots.length > 2);
  if (!slots.length) {
    wrap.innerHTML = '<div class="blank-board">🌱</div>';
    return;
  }
  slots.forEach((s, i) => wrap.appendChild(slotEl(s, i)));

  const acts = b.acts || [];
  if (!acts.length || !animate) return;

  // 모르미가 칠판에서 작업하는 동안 표시
  wrap.classList.add('working');
  const state = slots.map((s) => ({ den: s.den ?? 1, num: s.num ?? 0, uneven: !!s.uneven }));
  for (const a of acts) {
    if (gen !== boardGen) return;   // 새 칠판이 오면 이전 재생을 중단
    await playAct(a, state);
  }
  wrap.classList.remove('working');
}

window.renderBoard = renderBoard;
window.boardActCount = (b) => ((b && b.acts) || []).length;
