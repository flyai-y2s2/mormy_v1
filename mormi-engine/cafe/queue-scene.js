(function (global) {
  "use strict";

  const QUEUE_SLOTS = {
    left: [
      {x:42,y:44,width:15}, {x:39,y:54,width:18}, {x:36,y:64,width:22},
      {x:33,y:76,width:26}, {x:29,y:91,width:31}
    ],
    right: [
      {x:58,y:44,width:15}, {x:61,y:54,width:18}, {x:64,y:64,width:22},
      {x:67,y:76,width:26}, {x:71,y:91,width:31}
    ]
  };

  const CUSTOMERS = Array.from(
    {length: 10},
    (_, i) => `/cafe/assets/queue-customers/customer-${i + 1}.png`
  );

  function hashSeed(value) {
    let hash = 2166136261;
    for (const ch of String(value || "queue")) {
      hash ^= ch.charCodeAt(0);
      hash = Math.imul(hash, 16777619);
    }
    return hash >>> 0;
  }

  function seededRandom(seed) {
    let state = hashSeed(seed) || 1;
    return function () {
      state += 0x6D2B79F5;
      let t = state;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  function clampCount(count) {
    return Math.max(0, Math.min(5, Number(count) || 0));
  }

  function shuffledCustomers(seed) {
    const random = seededRandom(seed);
    const result = CUSTOMERS.map((asset, index) => ({asset, index}));
    for (let i = result.length - 1; i > 0; i -= 1) {
      const j = Math.floor(random() * (i + 1));
      [result[i], result[j]] = [result[j], result[i]];
    }
    return result.map((item, i) => ({
      asset: item.asset,
      flip: random() > 0.58,
      palette: (item.index + i + Math.floor(random() * 3)) % 3
    }));
  }

  function getQueueLayout(side, count, seed) {
    const safeSide = side === "right" ? "right" : "left";
    const total = clampCount(count);
    const pool = shuffledCustomers(`${seed}:${safeSide}`);
    return {
      side: safeSide,
      people: QUEUE_SLOTS[safeSide].slice(0, total).map((slot, index) => ({
        ...slot,
        ...pool[index],
        number: index + 1
      }))
    };
  }

  function personMarkup(person, side, hintAnimation) {
    const showNumber = hintAnimation === "badges";
    const classes = ["queue-person", person.flip ? "is-flipped" : "", `palette-${person.palette}`]
      .filter(Boolean).join(" ");
    return `<div class="${classes}" data-side="${side}" data-number="${person.number}"
      style="--person-x:${person.x}%;--person-y:${person.y}%;--person-width:${person.width}%;--count-order:${person.number - 1}">
      <img src="${person.asset}" alt="" draggable="false"
        onerror="this.hidden=true;this.parentElement.classList.add('use-person-fallback')">
      <span class="person-fallback" aria-hidden="true"><i></i></span>
      ${showNumber ? `<span class="queue-number" aria-hidden="true">${person.number}</span>` : ""}
    </div>`;
  }

  function renderQueueScene(view, state) {
    const ui = state || {};
    const hintAnimation = ui.hintAnimation || (view.badges === "all" ? "badges" : "idle");
    const seed = ui.seed || `${view.left}:${view.right}`;
    const left = getQueueLayout("left", view.left, seed);
    let right = getQueueLayout("right", view.right, seed);

    if (left.people[0] && right.people[0] && left.people[0].asset === right.people[0].asset) {
      right = getQueueLayout("right", view.right, `${seed}:alternate`);
    }

    const sceneClasses = [
      "queue-scene",
      `hint-${hintAnimation}`,
      ui.activeQueue ? `active-${ui.activeQueue}` : "",
      ui.selectedQueue ? `selected-${ui.selectedQueue}` : "",
      ui.selectable ? "is-selectable" : ""
    ].filter(Boolean).join(" ");

    return `<div class="${sceneClasses}" data-scene-seed="${String(seed).replace(/"/g, "&quot;")}">
      <img class="queue-background" src="/cafe/assets/bg-queue.png" alt="카페 주문대 앞에 두 줄이 있는 장면"
        onerror="this.hidden=true;this.parentElement.classList.add('use-scene-fallback')">
      <div class="scene-fallback" aria-hidden="true"><div class="fallback-counter">CAFE</div></div>
      <div class="queue-path queue-path-left" aria-hidden="true"></div>
      <div class="queue-path queue-path-right" aria-hidden="true"></div>
      ${left.people.map(p => personMarkup(p, "left", hintAnimation)).join("")}
      ${right.people.map(p => personMarkup(p, "right", hintAnimation)).join("")}
      <button class="queue-hitbox queue-hitbox-left" data-queue="left"
        aria-label="왼쪽 줄, 사람 수 ${hintAnimation === "badges" ? view.left + "명" : "미공개"}"></button>
      <button class="queue-hitbox queue-hitbox-right" data-queue="right"
        aria-label="오른쪽 줄, 사람 수 ${hintAnimation === "badges" ? view.right + "명" : "미공개"}"></button>
      <span class="queue-label queue-label-left">왼쪽 줄</span>
      <span class="queue-label queue-label-right">오른쪽 줄</span>
    </div>`;
  }

  window.MormiQueueScene = {
    QUEUE_SLOTS,
    CUSTOMERS,
    hashSeed,
    getQueueLayout,
    renderQueueScene
  };
})(window);
