/* 모르미 캐릭터 — SVG. 사진이 아니라 살아 움직이는 그림.
 *
 * 성장(새싹)이 캐릭터 안에 들어 있다. 배울수록 잎이 늘고, 다 배우면 꽃이 핀다.
 * 숫자나 목록이 아니라 '모습'으로만 보여준다 — 세는 순간 성적표가 되기 때문.
 */

function sproutPath(n) {
  const leaves = Math.min(n, 4);
  const stemTop = 40 - leaves * 7;
  const p = [
    `<path class="stem" d="M100,52 C98,${44 - leaves * 2} 102,${46 - leaves * 4} 100,${stemTop}"
           stroke="#4E9B62" stroke-width="7" stroke-linecap="round" fill="none"/>`,
  ];
  // 좌우 번갈아 잎이 달린다
  for (let i = 0; i < Math.max(leaves, 2); i++) {
    const y = 46 - i * 9 - (leaves ? leaves * 3 : 0);
    const dir = i % 2 === 0 ? -1 : 1;
    const L = 22 + i * 2.5;
    p.push(
      `<path class="leaf leaf-${i}"
             d="M100,${y} q${dir * L * 0.55},-${L * 0.62} ${dir * L},-${L * 0.14}
                q-${dir * L * 0.42},${L * 0.66} -${dir * L},${L * 0.14} Z"
             fill="${i % 2 ? '#66C482' : '#5FB877'}"/>`
    );
  }
  if (n >= 5) {
    const ty = stemTop - 4;
    for (let k = 0; k < 6; k++) {
      const a = (k / 6) * Math.PI * 2;
      const x = 100 + 12 * Math.cos(a), y = ty + 12 * Math.sin(a);
      p.push(`<ellipse cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" rx="8" ry="6" fill="#FF9EC4"
               transform="rotate(${((a * 180) / Math.PI).toFixed(0)} ${x.toFixed(1)} ${y.toFixed(1)})"/>`);
    }
    p.push(`<circle class="bloom" cx="100" cy="${ty}" r="7.5" fill="#FFD866"/>`);
  }
  return p.join('');
}

/** mood: 'idle' | 'talk' | 'think' | 'happy' */
function mormiSVG({ growth = 0, mood = 'idle', glasses = false } = {}) {
  return `
<svg class="mormi-svg mood-${mood}" viewBox="0 0 200 220" xmlns="http://www.w3.org/2000/svg">
  <ellipse class="shadow" cx="100" cy="203" rx="46" ry="8" fill="#2C3A33" opacity=".1"/>

  <g class="sprout-g">${sproutPath(growth)}</g>

  <g class="body-g">
    <!-- 다리 -->
    <rect x="72" y="176" width="20" height="20" rx="9" fill="#F2EADA"/>
    <rect x="108" y="176" width="20" height="20" rx="9" fill="#F2EADA"/>

    <!-- 팔 -->
    <ellipse class="arm arm-l" cx="43" cy="140" rx="14" ry="17" fill="#F7F0E2"/>
    <ellipse class="arm arm-r" cx="157" cy="140" rx="14" ry="17" fill="#F7F0E2"/>

    <!-- 몸통 -->
    <path d="M100,50 C142,50 160,88 160,126 C160,168 133,188 100,188
             C67,188 40,168 40,126 C40,88 58,50 100,50 Z"
          fill="#FCF7EC" stroke="#EADFC9" stroke-width="2"/>

    <!-- 볼 -->
    <ellipse cx="62" cy="142" rx="12" ry="8" fill="#FBC6C0" opacity=".85"/>
    <ellipse cx="138" cy="142" rx="12" ry="8" fill="#FBC6C0" opacity=".85"/>

    <!-- 눈 -->
    <g class="eyes">
      <ellipse class="eye" cx="79" cy="124" rx="11.5" ry="14" fill="#2B2B2B"/>
      <ellipse class="eye" cx="121" cy="124" rx="11.5" ry="14" fill="#2B2B2B"/>
      <circle cx="83" cy="118" r="4" fill="#fff"/>
      <circle cx="125" cy="118" r="4" fill="#fff"/>
    </g>

    <!-- 입 -->
    <g class="mouth-g">
      <path class="mouth" d="M88,148 q12,15 24,0 q-12,7 -24,0 Z" fill="#C0453E"/>
      <path class="tongue" d="M94,155 q6,7 12,0 q-6,4 -12,0 Z" fill="#FF8E8E"/>
    </g>

    ${glasses ? `
    <g class="glasses">
      <circle cx="79" cy="124" r="19" fill="none" stroke="#3A5A48" stroke-width="4.5"/>
      <circle cx="121" cy="124" r="19" fill="none" stroke="#3A5A48" stroke-width="4.5"/>
      <path d="M98,124 H102" stroke="#3A5A48" stroke-width="4.5"/>
    </g>` : ''}
  </g>
</svg>`;
}

window.mormiSVG = mormiSVG;
