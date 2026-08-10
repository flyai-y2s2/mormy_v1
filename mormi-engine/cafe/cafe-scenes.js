(function () {
  "use strict";

  const ASSET = (name) => `/cafe/assets/${name}.png`;
  const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (char) =>
    ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[char]);
  const won = (value) => Number(value || 0).toLocaleString("ko-KR") + "원";

  function hash(text) {
    let value = 2166136261;
    for (let index = 0; index < text.length; index += 1) {
      value ^= text.charCodeAt(index);
      value = Math.imul(value, 16777619);
    }
    return value >>> 0;
  }

  function sceneSeed(seed, kind) {
    return hash(`${seed || "cafe"}:${kind || "scene"}`);
  }

  function deterministicOrder(items, seed) {
    const copy = [...(items || [])];
    let state = seed || 1;
    for (let index = copy.length - 1; index > 0; index -= 1) {
      state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
      const swap = state % (index + 1);
      [copy[index], copy[swap]] = [copy[swap], copy[index]];
    }
    return copy;
  }

  function icon(item, className = "") {
    const value = item || {};
    const fallback = esc((value.name || "메뉴").slice(0, 1));
    return `<span class="cafe-item-icon ${className}">
      <img src="${ASSET(value.icon || "americano")}" alt=""
           onerror="this.hidden=true;this.nextElementSibling.hidden=false">
      <span class="cafe-item-fallback" hidden>${fallback}</span>
    </span>`;
  }

  function shell(scene, background, body, label) {
    return `<div class="cafe-world cafe-world--${scene}" data-cafe-scene="${scene}">
      <img class="cafe-world__bg" src="${ASSET(background)}" alt="${esc(label)}"
           onerror="this.hidden=true;this.parentElement.classList.add('cafe-world--fallback')">
      <div class="cafe-world__fallback" aria-hidden="true"></div>${body}
    </div>`;
  }

  function renderTallyScene(view, uiState = {}) {
    const badges = view.badges === "all" || Number(uiState.ladder || 0) >= 2;
    const seed = sceneSeed(uiState.seed, "tally");
    const group = (items, type, offset) => deterministicOrder(items, seed + offset).map((item, index) =>
      `<div class="cafe-count-item cafe-count-item--${type}">${icon(item)}
        ${badges ? `<b class="cafe-count-badge">${index + 1}</b>` : ""}
        <span>${esc(item.name)}</span></div>`).join("");
    return {
      html: shell("tally", "bg-menu-wall",
        `<div class="cafe-menu-slots">${group(view.items_a, "drink", 11)}</div>
         <div class="cafe-display-shelf">${group(view.items_b, "dessert", 29)}</div>`,
        "카페 메뉴판과 디저트 진열장"),
      bind() {}
    };
  }

  function renderMenuScene(view, uiState = {}) {
    const canPick = uiState.input === "menu_multi";
    const selectedIds = new Set(uiState.picks || view.selected || []);
    const mormiId = (view.mormi_pick || {}).id;
    const ordered = deterministicOrder(view.board, sceneSeed(uiState.seed, "menu"));
    const rows = ordered.map((item) => {
      const selected = selectedIds.has(item.id);
      const mormiSelected = item.id === mormiId;
      return `<button class="cafe-menu-item ${selected ? "is-picked" : ""} ${mormiSelected ? "is-mormi" : ""}"
          data-pick="${esc(item.id)}" aria-label="${esc(item.name)} ${won(item.price)}"
          aria-pressed="${selected}" ${(canPick && !mormiSelected) ? "" : "disabled"}>
        ${icon(item, "cafe-menu-icon")}
        <span class="cafe-menu-name">${esc(item.name)}</span>
        <b class="cafe-menu-price">${won(item.price)}</b>
        ${selected ? '<i class="cafe-menu-check" aria-hidden="true">✓</i>' : ""}
        ${mormiSelected ? '<i class="cafe-menu-owner">모르미</i>' : ""}
      </button>`;
    }).join("");
    const mormi = view.mormi_pick || {};
    const tray = mormi.id ? `<div class="cafe-mormi-pick">
      ${icon(mormi, "cafe-tray-icon")}<span>모르미 선택</span></div>` : "";
    return {
      html: shell("menu", "bg-menu-board-close",
        `<div class="cafe-fixed-menu-board">${rows}</div>
         <div class="cafe-order-tray">${tray}</div>`,
        "큰 메뉴판이 있는 카페 주문대"),
      bind(root, handlers) {
        if (!canPick) return;
        root.querySelectorAll("[data-pick]").forEach((element) =>
          element.addEventListener("click", () => handlers.pick(element.dataset.pick)));
      }
    };
  }

  function renderReceiptScene(view) {
    const items = view.items || [];
    const columns = view.columns ? `<pre>${items.map(item => Number(item.price || 0).toLocaleString()).join("\n+ ")}\n────────\n    ?</pre>` : "";
    const body = `<div class="cafe-tray-items">
        ${items.map(item => `<div>${icon(item, "cafe-tray-icon")}<span>${esc(item.name)}</span></div>`).join("")}
      </div>
      <div class="cafe-counter-receipt">
        ${items.map(item => `<div><span>${esc(item.name || "메뉴")}</span><b>${won(item.price)}</b></div>`).join("")}
        <strong><span>모두 얼마?</span><b>?</b></strong>${columns}
      </div>`;
    return {html: shell("receipt", "bg-order-counter-v2", body,
      "주문대 트레이 위 고른 메뉴와 영수증"), bind() {}};
  }

  function renderMoneyScene(view, uiState = {}) {
    const items = view.items || [];
    const coinHint = Number(uiState.ladder || 0) >= 2
      ? `<div class="cafe-coin-hint"><img src="${ASSET("coins")}" alt="거스름돈 동전"></div>` : "";
    const body = `<div class="cafe-checkout-tray">
        ${items.map(item => `<span class="cafe-checkout-product">${icon(item, "cafe-checkout-icon")}<small>${esc(item.name)}</small></span>`).join("")}
      </div>
      <div class="cafe-pos-price" aria-label="가격 ${won(view.price)}">${won(view.price)}</div>
      <div class="cafe-payment-hand">
        <img src="${ASSET("hand-bill-10000")}" alt="직원에게 지폐를 내미는 손">
      </div>${coinHint}`;
    return {html: shell("money", "bg-checkout-close", body,
      "카페 계산대에서 직원에게 돈을 내는 장면"), bind() {}};
  }

  function renderCompletionScene() {
    return {html: shell("completion", "bg-cafe-ending",
      `<div class="cafe-ending-mormi"><img src="${ASSET("mormi-aha")}" alt="기뻐하는 모르미"></div>`,
      "카페 미션을 마치고 직원이 손을 흔드는 장면"), bind() {}};
  }

  function renderCafeScene(view, uiState = {}) {
    const renderers = {tally:renderTallyScene, menu:renderMenuScene,
      receipt:renderReceiptScene, money:renderMoneyScene, completion:renderCompletionScene};
    const renderer = renderers[view && view.kind];
    if (!renderer) return {html:"", bind() {}, scene:null};
    return {...renderer(view, uiState), scene:view.kind,
      seed:sceneSeed(uiState.seed, view.kind)};
  }

  window.MormiCafeScenes = {sceneSeed, deterministicOrder, renderCafeScene,
    renderTallyScene, renderMenuScene, renderReceiptScene,
    renderMoneyScene, renderCompletionScene};
})();
