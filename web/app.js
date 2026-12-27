/* 岭南行记 · 独立前端（无框架、无外部依赖） */
(() => {
  "use strict";

  const STORAGE_KEY = "lingnan_trip_agent_v1";
  const MAX_SESSIONS = 18;
  const welcomeCache = { data: null };
  const TYPING_LABELS = ["正在翻阅八城候选库…", "正在匹配你的同行人与偏好…", "正在校验每天的动线与节奏…"];

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));
  const els = {};
  const store = { sessions: [], activeId: null };
  let sending = false;
  let typingTimer = null;
  let toastTimer = null;
  let scrollSpyFrame = null;
  let engineInfo = { mode: "local", label: "本地智能引擎", model: null };

  // 本地 Python 服务使用同源 /api；GitHub Pages 静态版由 static-bootstrap.js 提供同一接口形状。
  function platformFetch(path, options) {
    const bridge = window.__LingnanStatic;
    if (bridge && typeof bridge.request === "function") return bridge.request(path, options);
    return fetch(path, options);
  }

  /* ------------------------------------------------------------------ icons */
  const ICON_PATHS = {
    clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    ticket: '<path d="M4 8.5A1.5 1.5 0 0 1 5.5 7h13A1.5 1.5 0 0 1 20 8.5v2a1.5 1.5 0 0 0 0 3v2a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 15.5v-2a1.5 1.5 0 0 0 0-3Z"/><path d="M9 10.5v3M14 10.5v3"/>',
    pin: '<path d="M12 21s6.5-5.2 6.5-10.5a6.5 6.5 0 1 0-13 0C5.5 15.8 12 21 12 21Z"/><circle cx="12" cy="10.5" r="2.3"/>',
    chevron: '<path d="m6 9 6 6 6-6"/>',
    sparkle: '<path d="m12 3 1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8Z"/><path d="m18.5 15 .8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8Z"/>',
    food: '<path d="M5 4v6a2.5 2.5 0 0 0 2.5 2.5H8v7.5M8 4v6M11 4v6M16.5 4c-1.7 1.5-2.5 3.2-2.5 5.2 0 1.7 1 2.8 2.5 3.1V20"/>',
    warn: '<path d="M12 4 3.5 19h17Z"/><path d="M12 9.5v4.2M12 16.6v.2"/>',
    route: '<circle cx="6" cy="18" r="2"/><circle cx="18" cy="6" r="2"/><path d="M8 18h5a3 3 0 0 0 0-6h-2a3 3 0 0 1 0-6h5"/>',
    info: '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5M12 7.8v.3"/>',
    copy: '<rect x="8" y="8" width="11" height="11" rx="2"/><path d="M16 8V6.5A1.5 1.5 0 0 0 14.5 5h-8A1.5 1.5 0 0 0 5 6.5v8A1.5 1.5 0 0 0 6.5 16H8"/>',
    download: '<path d="M12 4v11M7.5 11.5 12 16l4.5-4.5M5 19.5h14"/>',
    print: '<path d="M7 8V4h10v4M7 17H5a1 1 0 0 1-1-1v-6a1 1 0 0 1 1-1h14a1 1 0 0 1 1 1v6a1 1 0 0 1-1 1h-2"/><rect x="7" y="14" width="10" height="6" rx="1"/>',
    book: '<path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H19v15H6.5A2.5 2.5 0 0 0 4 20.5Z"/><path d="M4 20.5A2.5 2.5 0 0 1 6.5 18H19v3H6.5A2.5 2.5 0 0 1 4 20.5Z"/>',
    arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
    close: '<path d="m6 6 12 12M18 6 6 18"/>',
    leaf: '<path d="M19.5 4.5C11 4 5.5 8 5.5 14c0 2 .6 3.6 1.5 5 4-6 7-8.5 10.5-11-3 3-6.2 6-9.5 12.5"/><path d="M4 20c2.8-1.5 5.7-1.3 8 .5"/>',
  };

  function icon(name, className = "") {
    const body = ICON_PATHS[name] || "";
    const cls = className ? ` class="${className}"` : "";
    return `<svg${cls} viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${body}</svg>`;
  }

  function escapeHtml(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function renderRich(text) {
    return escapeHtml(text)
      .replace(/\*\*([^*]+?)\*\*/g, "<strong>$1</strong>")
      .replace(/\n/g, "<br>");
  }

  const delay = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const uid = () => `s-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 7)}`;

  /* --------------------------------------------------------------- session */
  function currentSession() {
    return store.sessions.find((session) => session.id === store.activeId) || null;
  }

  function makeSessionRecord() {
    const now = Date.now();
    return {
      id: uid(),
      title: "新行程",
      createdAt: now,
      updatedAt: now,
      messages: [],
      state: null,
      board: null,
    };
  }

  function fallbackWelcome() {
    return {
      reply: "你好，我是**岭南行记**，你的湾区行程搭子。\n\n我把粤港澳八城——深圳、广州、香港、佛山、珠海、惠州、潮州、肇庆的 **80 个候选景点**整理成了可查询、可排期的旅行资料库。告诉我城市、天数、同行的人和喜欢的事，我会把动线、美食与提醒一起排好。\n\n试试说：**“潮州2天，逛古城、吃小吃、拍照片。”** 或 **“珠海3天，带孩子看海。”**",
      chips: ["深圳3天，带父母轻松游", "广州2天，想吃喝和拍照", "潮州2天，逛古城寻味", "珠海3天，带孩子看海"],
      state: null,
    };
  }

  async function fetchWelcome() {
    if (welcomeCache.data) return welcomeCache.data;
    try {
      const response = await platformFetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: "", state: null }),
      });
      const data = await response.json();
      if (!response.ok || !data.ok) throw new Error("welcome failed");
      welcomeCache.data = data;
      return data;
    } catch (error) {
      return fallbackWelcome();
    }
  }

  async function seedWelcome(session) {
    if (!session || session.messages.length) return;
    const data = await fetchWelcome();
    if (session.messages.length) return;
    session.messages.push({ role: "assistant", content: data.reply, chips: data.chips || [], ts: Date.now() });
    if (data.state) session.state = data.state;
    session.updatedAt = Date.now();
    saveStore();
    if (currentSession()?.id === session.id) renderAll();
  }

  function newSessionRecord() {
    const session = makeSessionRecord();
    store.sessions.unshift(session);
    store.activeId = session.id;
    if (store.sessions.length > MAX_SESSIONS) {
      // 保留当前会话，移除最久未用的记录。
      store.sessions = store.sessions
        .sort((a, b) => (a.id === store.activeId ? -1 : b.updatedAt - a.updatedAt))
        .slice(0, MAX_SESSIONS);
      store.sessions.sort((a, b) => (a.id === store.activeId ? -1 : b.updatedAt - a.updatedAt));
    }
    return session;
  }

  function sortSessions() {
    store.sessions.sort((a, b) => Number(b.id === store.activeId) - Number(a.id === store.activeId) || b.updatedAt - a.updatedAt);
  }

  function saveStore() {
    sortSessions();
    const payload = JSON.stringify({ sessions: store.sessions, activeId: store.activeId });
    try {
      localStorage.setItem(STORAGE_KEY, payload);
    } catch (error) {
      // 存储空间不足时，先舍去较早的历史，再试一次。
      try {
        const active = currentSession();
        store.sessions = [active, ...store.sessions.filter((s) => s && s.id !== active?.id)].filter(Boolean).slice(0, 6);
        localStorage.setItem(STORAGE_KEY, JSON.stringify({ sessions: store.sessions, activeId: store.activeId }));
      } catch (ignored) {
        /* 本地存储不可用时仍可正常使用，只是不保留历史。 */
      }
    }
  }

  function loadStore() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return;
      const parsed = JSON.parse(raw);
      if (!parsed || !Array.isArray(parsed.sessions)) return;
      store.sessions = parsed.sessions.filter(
        (s) => s && typeof s.id === "string" && Array.isArray(s.messages) && s.messages.every((m) => m && (m.role === "assistant" || m.role === "user"))
      );
      store.activeId = parsed.activeId;
      if (!store.sessions.some((s) => s.id === store.activeId)) store.activeId = store.sessions[0]?.id || null;
    } catch (error) {
      store.sessions = [];
      store.activeId = null;
    }
  }

  function formatSessionTime(timestamp) {
    const date = new Date(timestamp || Date.now());
    const now = new Date();
    const sameDay = date.toDateString() === now.toDateString();
    if (sameDay) return date.toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit", hour12: false });
    const yesterday = new Date(now);
    yesterday.setDate(now.getDate() - 1);
    if (date.toDateString() === yesterday.toDateString()) return "昨天";
    return `${date.getMonth() + 1}月${date.getDate()}日`;
  }

  function makeTitle(text) {
    const clean = text.replace(/\s+/g, " ").trim();
    return clean.length > 17 ? clean.slice(0, 17) + "…" : clean;
  }

  function closeSidebar() {
    els.appShell.classList.remove("sidebar-open");
    els.menuToggle.setAttribute("aria-expanded", "false");
  }

  function closeMobileBoard() {
    els.appShell.classList.remove("mobile-board-open");
  }

  /* -------------------------------------------------------------- rendering */
  function renderRecent() {
    els.sessionCount.textContent = store.sessions.length ? `${store.sessions.length} 段` : "";
    if (!store.sessions.length) {
      els.recentList.innerHTML = '<div class="recent-empty">还没有行程记录。<br>从上方挑一个灵感，或直接告诉我你想去哪。</div>';
      return;
    }
    els.recentList.innerHTML = store.sessions
      .map((session) => {
        const active = session.id === store.activeId ? " active" : "";
        const hasPlan = session.board?.type === "plan";
        const kind = hasPlan ? "行程已生成" : session.board?.type === "recommendations" ? "灵感清单" : "新对话";
        return `<div class="recent-item${active}" data-id="${session.id}">
          <button class="recent-main" type="button" data-session="${session.id}">
            <span class="recent-title">${escapeHtml(session.title || "新行程")}</span>
            <span class="recent-meta">${escapeHtml(kind)} · ${formatSessionTime(session.updatedAt)}</span>
          </button>
          <button class="recent-del" type="button" data-delete="${session.id}" aria-label="删除这段行程" title="删除">×</button>
        </div>`;
      })
      .join("");
  }

  function typingIndicatorHtml() {
    return `<div class="message assistant typing" id="typingMessage">
      <div class="avatar" aria-hidden="true">岭</div>
      <div class="message-body"><div class="bubble typing-bubble">
        <span class="typing-dots" aria-hidden="true"><i></i><i></i><i></i></span>
        <span id="typingText">${TYPING_LABELS[0]}</span>
      </div></div>
    </div>`;
  }

  function renderMessages() {
    const session = currentSession();
    if (!session) return;
    const html = session.messages
      .map((message) => {
        const isUser = message.role === "user";
        const avatar = isUser ? "你" : "岭";
        const chips = !isUser && Array.isArray(message.chips) && message.chips.length
          ? `<div class="suggestion-chips">${message.chips.map((chip) => `<button class="chip" type="button" data-chip="${escapeHtml(chip)}"><span class="chip-plus" aria-hidden="true">＋</span>${escapeHtml(chip)}</button>`).join("")}</div>`
          : "";
        return `<div class="message ${isUser ? "user" : "assistant"}${message.error ? " error" : ""}">
          <div class="avatar" aria-hidden="true">${avatar}</div>
          <div class="message-body">
            <div class="bubble">${renderRich(message.content)}</div>
            ${chips}
          </div>
        </div>`;
      })
      .join("");
    els.chatMessages.innerHTML = html + (sending ? typingIndicatorHtml() : "");
    if (sending) {
      let index = 0;
      clearInterval(typingTimer);
      typingTimer = setInterval(() => {
        index = (index + 1) % TYPING_LABELS.length;
        const label = $("#typingText");
        if (label) label.textContent = TYPING_LABELS[index];
      }, 1100);
    } else {
      clearInterval(typingTimer);
      typingTimer = null;
    }
    requestAnimationFrame(() => {
      els.chatMessages.scrollTop = els.chatMessages.scrollHeight;
    });
  }

  /* ------------------------------------------------------------- artwork SVG */
  const ART = {
    shenzhen: `<svg viewBox="0 0 320 104" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
      <circle cx="249" cy="32" r="23" fill="#ffd48f" opacity=".92"/>
      <circle cx="249" cy="32" r="34" fill="none" stroke="#ffe3bd" stroke-width="1" opacity=".22"/>
      <path d="M0 80C40 62 74 68 108 78S178 64 219 74S283 80 320 68V104H0Z" fill="#0a504c" opacity=".7"/>
      <g fill="#d8efe3" opacity=".9">
        <rect x="24" y="67" width="13" height="27" rx="1"/><rect x="41" y="55" width="17" height="39" rx="1" opacity=".82"/>
        <path d="M86 96V71l5-4 5 4v25Z" opacity=".88"/><rect x="142" y="50" width="15" height="44" rx="1" opacity=".86"/>
        <path d="M158 48h6l-3-15Z" opacity=".86"/><path d="M192 96V62l10-10 10 10v34h-8V72h-4v24Z" opacity=".8"/>
        <rect x="272" y="62" width="14" height="32" rx="1" opacity=".8"/><rect x="290" y="70" width="10" height="24" rx="1" opacity=".65"/>
      </g>
      <g fill="#ffd48f" opacity=".78"><rect x="46" y="62" width="3" height="2"/><rect x="51" y="68" width="3" height="2"/><rect x="147" y="58" width="3" height="2"/><rect x="147" y="66" width="3" height="2"/><rect x="276" y="69" width="3" height="2"/></g>
      <path d="M0 94c22-8 42-8 64 0s42 8 64 0 42-8 64 0 42 8 64 0 42-8 64 0" fill="none" stroke="#a6e0d2" stroke-width="1.4" opacity=".5"/>
      <path d="M-8 101c24-7 46-7 70 0s46 7 70 0 46-7 70 0 46 7 70 0 46-7 70 0" fill="none" stroke="#d5f2e8" stroke-width="1.1" opacity=".3"/>
      <path d="M98 22q28-14 56 0" fill="none" stroke="#fff3de" stroke-width="1.1" opacity=".5" stroke-linecap="round"/><path d="M154 22l7-3-2 7Z" fill="#fff3de" opacity=".66"/>
      <circle cx="58" cy="27" r="1.4" fill="#fff7e8" opacity=".65"/><circle cx="74" cy="35" r="1" fill="#fff7e8" opacity=".48"/><circle cx="215" cy="22" r="1.2" fill="#fff7e8" opacity=".55"/>
    </svg>`,
    guangzhou: `<svg viewBox="0 0 320 104" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
      <circle cx="73" cy="34" r="26" fill="#ffe2ae" opacity=".9"/>
      <circle cx="73" cy="34" r="39" fill="none" stroke="#ffe9c8" stroke-width="1" opacity=".25"/>
      <path d="M0 77C39 62 70 65 108 77S183 66 224 75S286 75 320 68V104H0Z" fill="#9e4429" opacity=".42"/>
      <path d="M226 104c2.6-25 4.5-51 6.2-88 2.2 37 5.8 63 11.4 88Z" fill="#ffebc9" opacity=".93"/>
      <path d="M229 96c3-21 4-44 3.2-67M239 92c-3-18-5-43-6.8-65M230 78h6.7M231.5 61h4M232.3 45h2.6M232 17V6" fill="none" stroke="#ad4b2e" stroke-width=".9" opacity=".6"/>
      <g fill="#8e3c25" opacity=".52">
        <rect x="16" y="75" width="19" height="29" rx="1"/><rect x="39" y="67" width="24" height="37" rx="1"/><rect x="67" y="78" width="17" height="26" rx="1"/>
        <rect x="159" y="76" width="18" height="28" rx="1"/><rect x="181" y="68" width="22" height="36" rx="1"/><rect x="263" y="77" width="20" height="27" rx="1"/><rect x="287" y="83" width="15" height="21" rx="1"/>
      </g>
      <g fill="#ffe8c6" opacity=".78">
        <path d="M41 85h5v8h-5zM47 85h5v8h-5zM50 76h3v4h-3zM43 76h3v4h-3z"/><path d="M184 76h4v6h-4zM190 76h4v6h-4zM185 86h4v6h-4z"/>
        <path d="M70 82h4v6h-4zM22 81h4v6h-4zM268 83h4v7h-4zM276 83h4v7h-4z"/>
      </g>
      <g fill="#ffe9c9" opacity=".82">
        <path d="M97 22q7-6 14 0q7-5 14 0" fill="none" stroke="#ffe9c9" stroke-width="1.2" stroke-linecap="round" opacity=".55"/>
        <path d="M118 34q5-4 10 0q5-4 10 0" fill="none" stroke="#ffe9c9" stroke-width="1" stroke-linecap="round" opacity=".42"/>
        <path d="M132 17l6-2-2 6Z"/><path d="M274 30l5-2-2 5Z" opacity=".6"/>
      </g>
      <path d="M0 98c24-6 48-6 72 0s48 6 72 0 48-6 72 0 48 6 72 0 24-4 32-2" fill="none" stroke="#ffe1b6" stroke-width="1.2" opacity=".28"/>
    </svg>`,
    hongkong: `<svg viewBox="0 0 320 104" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
      <circle cx="259" cy="27" r="19" fill="#ffe4b5" opacity=".94"/>
      <circle cx="267" cy="21" r="17" fill="#315d88" opacity=".88"/>
      <g fill="#fff4d6"><circle cx="43" cy="19" r="1.3" opacity=".8"/><circle cx="87" cy="29" r="1" opacity=".55"/><circle cx="126" cy="17" r="1.2" opacity=".7"/><circle cx="189" cy="25" r="1.3" opacity=".62"/><circle cx="223" cy="14" r=".9" opacity=".52"/><circle cx="300" cy="36" r="1" opacity=".57"/><circle cx="151" cy="34" r=".8" opacity=".45"/></g>
      <path d="M0 84 48 59l49 19 54-30 54 28 44-21 71 23v26H0Z" fill="#17325b" opacity=".78"/>
      <g fill="#d8e6ef" opacity=".88">
        <rect x="22" y="72" width="13" height="24" rx="1"/><rect x="39" y="64" width="10" height="32" rx="1" opacity=".8"/><rect x="54" y="76" width="16" height="20" rx="1"/>
        <path d="M83 96V68l7-6 7 6v28Z" opacity=".82"/><rect x="105" y="61" width="15" height="35" rx="1" opacity=".9"/><path d="M123 96V72h12v24Z" opacity=".75"/>
        <rect x="153" y="66" width="13" height="30" rx="1" opacity=".9"/><path d="M169 96V46l4-7h4l5 9v48h-5V51h-3v45Z" opacity=".95"/>
        <path d="M193 96V63h12l3 9v24h-4V70h-4v26Z" opacity=".8"/><rect x="214" y="74" width="13" height="22" rx="1" opacity=".75"/>
        <path d="M272 96V65l8-5 8 5v31Z" opacity=".84"/><rect x="296" y="72" width="15" height="24" rx="1" opacity=".68"/>
      </g>
      <g fill="#ffd68b" opacity=".88"><rect x="108" y="68" width="2.5" height="2"/><rect x="113" y="68" width="2.5" height="2"/><rect x="108" y="74" width="2.5" height="2"/><rect x="113" y="74" width="2.5" height="2"/><rect x="157" y="72" width="2" height="2"/><rect x="157" y="78" width="2" height="2"/><rect x="217" y="80" width="2" height="2"/><rect x="222" y="80" width="2" height="2"/><rect x="276" y="72" width="2" height="2"/><rect x="282" y="72" width="2" height="2"/><rect x="301" y="79" width="2" height="2"/><rect x="306" y="84" width="2" height="2"/></g>
      <g opacity=".9"><path d="M42 94h44l-7 6H50Z" fill="#f0b96c"/><path d="M62 94V74l14 20Z" fill="#ffe7bd"/><path d="M65 94V69l12 25Z" fill="#f9d59b" opacity=".9"/><path d="M59 94V78l-12 16Z" fill="#ffe7bd" opacity=".9"/></g>
      <path d="M0 98c24-5 46-5 70 0s46 5 70 0 46-5 70 0 46 5 70 0 28-4 40-1" fill="none" stroke="#c3d9ee" stroke-width="1.35" opacity=".46"/>
      <path d="M-8 103c24-5 46-5 70 0s46 5 70 0 46-5 70 0 46 5 70 0 28-4 40-1" fill="none" stroke="#f5d99f" stroke-width="1" opacity=".26"/>
    </svg>`,
    foshan: `<svg viewBox="0 0 320 104" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
      <circle cx="62" cy="31" r="24" fill="#ffe1a0" opacity=".92"/>
      <circle cx="62" cy="31" r="36" fill="none" stroke="#ffe9c4" stroke-width="1" opacity=".23"/>
      <path d="M0 78C41 62 70 64 113 77S188 66 232 76S288 74 320 66V104H0Z" fill="#6f2e20" opacity=".5"/>
      <g fill="#ffe4b5" opacity=".93">
        <path d="M94 90V72h108v18Z" opacity=".32"/>
        <path d="M72 74q31-5 48-23h8q27 17 68 22l-11 9H84Z"/>
        <path d="M90 84h28v8H90zM131 84h28v8h-28zM172 84h23v8h-23z" fill="#a04b2e" opacity=".9"/>
        <path d="M100 62h96v3H100z" opacity=".7"/>
      </g>
      <g fill="#ffd68b" opacity=".8"><circle cx="34" cy="58" r="1.6"/><circle cx="48" cy="48" r="1.1"/><circle cx="76" cy="55" r="1.3"/><circle cx="246" cy="57" r="1.4"/><circle cx="265" cy="43" r="1"/><circle cx="276" cy="62" r="1.6"/></g>
      <g fill="none" stroke="#ffe7bd" stroke-width="1.2" opacity=".42"><path d="M228 90c9-7 18-12 27-13M236 96c9-5 18-8 27-8"/></g>
      <path d="M0 97c26-6 50-6 76 0s50 6 76 0 50-6 76 0 50 6 76 0 18-3 26-2" fill="none" stroke="#ffdca8" stroke-width="1.25" opacity=".32"/>
    </svg>`,
    zhuhai: `<svg viewBox="0 0 320 104" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
      <circle cx="67" cy="31" r="22" fill="#ffe3ad" opacity=".93"/>
      <circle cx="67" cy="31" r="34" fill="none" stroke="#ffeccd" stroke-width="1" opacity=".24"/>
      <path d="M0 79c38-13 69-12 104 0s67 8 100-2 71-9 116 1v26H0Z" fill="#07526a" opacity=".52"/>
      <g fill="#f9e7c5" opacity=".94">
        <path d="M179 90c-3-17 4-34 17-46-1 17 3 32 8 46Z" opacity=".7"/>
        <path d="M196 90c-7-24 5-51 28-67-2 25 8 46 19 67Z"/>
        <path d="M225 90c7-21 24-38 48-42-13 15-4 30 12 42Z" opacity=".82"/>
      </g>
      <path d="M204 82c8-16 15-30 17-45M234 82c11-9 22-19 29-27" fill="none" stroke="#0d6f86" stroke-width=".9" opacity=".32"/>
      <path d="M0 89c23-7 44-7 67 0s44 7 67 0 44-7 67 0 44 7 67 0 39-6 52-4" fill="none" stroke="#b8ecf2" stroke-width="1.5" opacity=".52"/>
      <path d="M-8 98c25-6 48-6 73 0s48 6 73 0 48-6 73 0 48 6 73 0 30-4 44-1" fill="none" stroke="#fff0d2" stroke-width="1.15" opacity=".35"/>
      <path d="M112 24q14-8 28 0M130 17q10-6 20 0" fill="none" stroke="#fff4dc" stroke-width="1.1" opacity=".45" stroke-linecap="round"/>
      <g fill="#fff4dc" opacity=".58"><circle cx="270" cy="24" r="1.2"/><circle cx="290" cy="35" r="1"/><circle cx="43" cy="57" r="1.1"/></g>
    </svg>`,
    huizhou: `<svg viewBox="0 0 320 104" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
      <circle cx="252" cy="29" r="21" fill="#ffe0a3" opacity=".92"/>
      <circle cx="252" cy="29" r="32" fill="none" stroke="#ffe9c4" stroke-width="1" opacity=".21"/>
      <path d="M0 76 46 52l39 15 49-28 58 29 56-21 72 25v32H0Z" fill="#0b4e47" opacity=".55"/>
      <g fill="#f5e3bd" opacity=".9">
        <rect x="92" y="64" width="12" height="22"/>
        <path d="M86 66h24l-5-5h-14Z"/><path d="M94 53h8v10h-8z"/><path d="M89 55h18l-4-4h-10Z"/>
        <path d="M95 44h6v8h-6z"/><path d="M91 46h14l-3-3h-8Z"/><path d="M98 35l-1 8h1Z"/>
        <rect x="214" y="73" width="34" height="4" rx="1"/><path d="M218 73q13-11 26 0Z"/>
      </g>
      <path d="M0 86c25-5 48-5 72 0s48 5 72 0 48-5 72 0 48 5 72 0 20-3 32-1v19H0Z" fill="#0d665b" opacity=".68"/>
      <g fill="none" stroke="#bce8d5" stroke-linecap="round"><path d="M36 91h42M145 92h55M236 90h38" stroke-width="1.5" opacity=".48"/><path d="M88 98h44M202 98h58" stroke-width="1.1" opacity=".28"/></g>
      <g fill="#ffe2aa" opacity=".8"><circle cx="60" cy="28" r="1.4"/><circle cx="77" cy="36" r="1"/><circle cx="119" cy="25" r="1.2"/><circle cx="283" cy="48" r="1.1"/><ellipse cx="152" cy="87" rx="5" ry="2" opacity=".7"/></g>
    </svg>`,
    chaozhou: `<svg viewBox="0 0 320 104" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
      <circle cx="255" cy="27" r="19" fill="#ffe2aa" opacity=".93"/>
      <circle cx="255" cy="27" r="29" fill="none" stroke="#ffe9c4" stroke-width="1" opacity=".2"/>
      <path d="M0 77 47 56l42 15 50-26 59 26 49-18 73 22v29H0Z" fill="#6d1b2a" opacity=".56"/>
      <g fill="#ffe5b7" opacity=".93">
        <rect x="0" y="80" width="320" height="2.4"/>
        <rect x="28" y="67" width="18" height="13"/><path d="M21 68q16-1 16-10 4 9 16 10Z"/>
        <rect x="92" y="68" width="20" height="12"/><path d="M85 69q17-1 17-10 4 9 17 10Z" opacity=".9"/>
        <rect x="157" y="67" width="20" height="13"/><path d="M150 68q17-1 17-11 4 10 17 11Z"/>
        <rect x="226" y="68" width="20" height="12"/><path d="M219 69q17-1 17-10 4 9 17 10Z" opacity=".9"/>
        <rect x="280" y="67" width="18" height="13"/><path d="M273 68q16-1 16-10 4 9 16 10Z"/>
      </g>
      <g fill="#ffd58e" opacity=".78"><rect x="12" y="83" width="3" height="9"/><rect x="50" y="83" width="3" height="9"/><rect x="82" y="83" width="3" height="9"/><rect x="120" y="83" width="3" height="9"/><rect x="150" y="83" width="3" height="9"/><rect x="190" y="83" width="3" height="9"/><rect x="216" y="83" width="3" height="9"/><rect x="257" y="83" width="3" height="9"/><rect x="285" y="83" width="3" height="9"/><rect x="310" y="83" width="3" height="9"/></g>
      <path d="M0 96c23-5 45-5 68 0s45 5 68 0 45-5 68 0 45 5 68 0 33-5 48-2" fill="none" stroke="#ffd9a1" stroke-width="1.35" opacity=".43"/>
      <path d="M-8 102c25-4 47-4 71 0s47 4 71 0 47-4 71 0 47 4 71 0 30-4 44-2" fill="none" stroke="#ffe8c0" stroke-width="1" opacity=".24"/>
      <g fill="#ffe5b7" opacity=".55"><circle cx="110" cy="22" r="1.2"/><circle cx="172" cy="30" r="1"/><circle cx="211" cy="17" r="1.3"/></g>
    </svg>`,
    zhaoqing: `<svg viewBox="0 0 320 104" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
      <circle cx="255" cy="29" r="20" fill="#ffe1a3" opacity=".91"/>
      <circle cx="255" cy="29" r="32" fill="none" stroke="#ffe9c4" stroke-width="1" opacity=".2"/>
      <path d="M0 88C21 75 32 58 51 55 67 53 72 72 88 79 103 68 111 42 133 39 151 37 153 67 171 77 187 65 196 46 213 48 230 50 232 68 250 78 264 64 281 45 296 47 309 49 314 66 320 73V104H0Z" fill="#8abbab" opacity=".43"/>
      <path d="M0 91C27 83 45 68 66 72 83 75 93 86 111 90 128 84 144 73 164 79 184 85 199 91 220 86 242 78 261 63 282 67 298 70 310 83 320 86V104H0Z" fill="#174d44" opacity=".77"/>
      <g fill="#f6e4bf" opacity=".88"><path d="M214 72h16l-8-10Z"/><rect x="218" y="72" width="8" height="8"/><rect x="220" y="64" width="4" height="5" opacity=".7"/></g>
      <g fill="none" stroke-linecap="round"><path d="M32 95h58M137 97h50M244 96h45" stroke="#bfe3d1" stroke-width="1.45" opacity=".5"/><path d="M79 101h52M208 102h42" stroke="#ffe0a5" stroke-width="1.05" opacity=".3"/></g>
      <path d="M75 28q21-10 42 0M85 20q23-9 45 0" fill="none" stroke="#fff1d3" stroke-width="1.1" opacity=".35" stroke-linecap="round"/>
      <g fill="#fff2d6" opacity=".55"><circle cx="45" cy="31" r="1.2"/><circle cx="176" cy="24" r="1"/><circle cx="297" cy="27" r="1.2"/></g>
    </svg>`,
  };

  const DESTINATIONS = [
    { city: "深圳", en: "SHENZHEN", key: "shenzhen", title: "一半山海，一半未来", meta: "10 处精选 · 建议 5 天", prompt: "深圳有什么好玩的？" },
    { city: "广州", en: "GUANGZHOU", key: "guangzhou", title: "一盅两件，千年烟火", meta: "10 处精选 · 建议 4 天", prompt: "广州有什么好玩的？" },
    { city: "香港", en: "HONG KONG", key: "hongkong", title: "维港的风，山海的灯", meta: "10 处精选 · 建议 5 天", prompt: "香港有什么好玩的？" },
    { city: "佛山", en: "FOSHAN", key: "foshan", title: "陶都功夫，粤味顺德", meta: "10 处精选 · 建议 4 天", prompt: "佛山有什么好玩的？" },
    { city: "珠海", en: "ZHUHAI", key: "zhuhai", title: "浪漫海湾，百岛之城", meta: "10 处精选 · 建议 5 天", prompt: "珠海有什么好玩的？" },
    { city: "惠州", en: "HUIZHOU", key: "huizhou", title: "半城山色，半城湖海", meta: "10 处精选 · 建议 4 天", prompt: "惠州有什么好玩的？" },
    { city: "潮州", en: "CHAOZHOU", key: "chaozhou", title: "一桥一街，千年潮味", meta: "10 处精选 · 建议 2 天", prompt: "潮州有什么好玩的？" },
    { city: "肇庆", en: "ZHAOQING", key: "zhaoqing", title: "七星山水，端州古韵", meta: "10 处精选 · 建议 3 天", prompt: "肇庆有什么好玩的？" },
  ];

  function landingTemplate() {
    return `<div class="landing">
      <div class="landing-copy">
        <div class="landing-kicker"><i></i>THE LINGNAN EDIT · 八城精选</div>
        <h2>把周末，<br>过成一段<em>岭南</em>故事。</h2>
        <p class="landing-lede">从粤港澳八城 80 个精选目的地出发，告诉我同行的人、天数和心情。岭南行记号好每一天的动线、美食与提醒，也记得你想避开什么。</p>
      </div>
      <div class="destination-grid">
        ${DESTINATIONS.map((dest) => `<button class="dest-card dest-${dest.key}" type="button" data-prompt="${escapeHtml(dest.prompt)}">
          <div class="dest-art">${ART[dest.key]}</div>
          <div class="dest-body">
            <span class="dest-en">${dest.en} · ${dest.city}</span>
            <h3>${dest.title}</h3>
            <span class="dest-meta">${dest.meta}</span>
            <span class="dest-go">探索${dest.city}<span>→</span></span>
          </div>
        </button>`).join("")}
      </div>
      <div class="landing-features">
        <span class="landing-feature"><b>01</b>说出偏好，它懂得取舍</span>
        <span class="landing-feature"><b>02</b>按体力和路程排好每一天</span>
        <span class="landing-feature"><b>03</b>每一站都有资料来源，不凭空编造</span>
      </div>
    </div>`;
  }

  function formatHours(value) {
    const num = Number(value) || 0;
    return Number.isInteger(num) ? String(num) : String(Number(num.toFixed(1)));
  }

  function profileTagsHtml(state, plan) {
    const tags = [];
    if (plan) tags.push(`<span class="profile-tag accent"><i></i>节奏 · ${escapeHtml(plan.pace_label)}</span>`);
    const travelerLabels = plan ? plan.traveler_labels : (state.travelers || []).map((t) => ({ parents: "带父母", kids: "亲子同行", couple: "情侣出游", friends: "朋友结伴", solo: "自在独行" }[t])).filter(Boolean);
    (travelerLabels || []).forEach((label) => tags.push(`<span class="profile-tag">${escapeHtml(label)}</span>`));
    const interestLabels = plan ? plan.interest_labels : (state.interests || []).map((i) => ({ sea: "看海", photo: "拍照", history: "历史人文", museum: "看展", theme: "主题乐园", thrill: "刺激游乐", nature: "自然风光", animals: "动物", night: "夜景", food: "寻味", temple: "祈福", shopping: "逛街", walk: "城市漫步", landmark: "地标", indoor: "室内" }[i])).filter(Boolean);
    (interestLabels || []).forEach((label) => tags.push(`<span class="profile-tag">${escapeHtml(label)}</span>`));
    if (state.budget === "free_only") tags.push('<span class="profile-tag gold">仅看免费</span>');
    else if (state.budget === "value") tags.push('<span class="profile-tag gold">高性价比</span>');
    if (plan && plan.must_go && plan.must_go.length) tags.push(`<span class="profile-tag gold"><i></i>点名想去 · ${plan.must_go.map(escapeHtml).join("、")}</span>`);
    if (!tags.length) tags.push('<span class="profile-tag accent"><i></i>全部候选</span>');
    return tags.join("");
  }

  function renderPlanView(plan) {
    const profileTags = profileTagsHtml({ travelers: plan.travelers, interests: plan.interests, budget: plan.budget }, plan);
    const tabs = plan.days.map((day, index) => {
      const shortName = day.blank ? "留白" : day.theme.split("·")[0].trim();
      const cityPrefix = plan.allocations.length > 1 ? `${day.city} · ` : "";
      return `<button class="day-tab${index === 0 ? " active" : ""}${day.blank ? " blank-tab" : ""}" type="button" data-day="${day.day}"><b>D${day.day}</b><i></i><span>${escapeHtml(cityPrefix + shortName)}</span></button>`;
    }).join("");

    const dayCards = plan.days.map((day) => {
      if (day.blank) {
        return `<section class="day-card blank-card" id="day-${day.day}" data-day-no="${day.day}">
          <div class="day-head">
            <div class="day-badge"><span>DAY</span><strong>${String(day.day).padStart(2, "0")}</strong></div>
            <div class="day-heading"><h3>自由留白日</h3><p><span class="day-city">${escapeHtml(day.city)}</span><i></i><span>第 ${day.city_day} 天 · 不赶路，也很好</span></p></div>
            <span class="day-original-tag custom">留白</span>
          </div>
          <div class="blank-day"><h4>把这一天，留给偶遇。</h4><p>当前硬性条件下，没有更多合适的候选景点。可以放慢脚步休息、二刷喜欢的街区，或在对话里放宽预算 / 减少排除项，让智能体重新补全。</p></div>
        </section>`;
      }
      const stops = day.stops.map((stop) => {
        const matched = (stop.matched || []).map((label) => `<span class="metric-pill matched-badge">${icon("sparkle")}${escapeHtml(label)}</span>`).join("");
        const routePrefix = day.is_original_day ? "" : "这一天为自选串联，点间转场请用实时地图；候选库原路线备忘：";
        return `<article class="stop-card">
          <div class="timeline-rail"><span class="stop-num">${stop.order}</span></div>
          <div class="stop-body">
            <div class="stop-top">
              <span class="slot-tag">${escapeHtml(stop.slot)}</span>
              <h4 class="stop-heading">${escapeHtml(stop.name)}</h4>
              <span class="stop-area">${icon("pin")}${escapeHtml(stop.area)}</span>
            </div>
            <p class="stop-reason">${escapeHtml(stop.reason)}</p>
            <div class="stop-metrics">
              <span class="metric-pill">${icon("clock")}建议停留 ${escapeHtml(stop.duration)}</span>
              <span class="metric-pill ticket">${icon("ticket")}${escapeHtml(stop.ticket)}</span>
              ${matched}
            </div>
            <div class="stop-food">${icon("food")}<div><b>这样吃</b>${escapeHtml(stop.food)}</div></div>
            <details class="stop-details">
              <summary>行前提醒 · 路线备忘 · 数据来源 ${icon("chevron")}</summary>
              <div class="detail-grid">
                <div class="detail-row tip"><span class="detail-icon">${icon("warn")}</span><div class="detail-content"><strong>行前提醒</strong>${escapeHtml(stop.notes)}</div></div>
                <div class="detail-row route"><span class="detail-icon">${icon("route")}</span><div class="detail-content"><strong>${day.is_original_day ? "路线衔接" : "原路线备忘"}</strong>${escapeHtml(routePrefix + stop.transport)}</div></div>
                <div class="detail-row source"><span class="detail-icon">${icon("book")}</span><div class="detail-content"><strong>数据来源（备注）</strong>${escapeHtml(stop.source)}</div></div>
              </div>
            </details>
          </div>
        </article>`;
      }).join("");
      return `<section class="day-card" id="day-${day.day}" data-day-no="${day.day}">
        <div class="day-head">
          <div class="day-badge"><span>DAY</span><strong>${String(day.day).padStart(2, "0")}</strong></div>
          <div class="day-heading">
            <h3>${escapeHtml(day.theme)}</h3>
            <p><span class="day-city">${escapeHtml(day.city)}</span><i></i><span>第 ${day.city_day} 天</span><i></i><span>${escapeHtml(day.summary)}</span></p>
          </div>
          <span class="day-original-tag${day.is_original_day ? "" : " custom"}">${day.is_original_day ? "原路线同日组合" : "按偏好重排"}</span>
        </div>
        <div class="timeline">${stops}</div>
        <div class="day-footer">${icon("route")}<span>${day.is_original_day ? "沿用种子库同日动线" : "依据你的偏好、体力与路程重排"}</span><span class="dot-sep"></span><span>${day.stops.length} 站 · 停留约 ${formatHours(day.hours)} 小时</span></div>
      </section>`;
    }).join("");

    const notices = (plan.warnings || []).map((warning) => `<div class="plan-notice">${icon("info")}<span>${escapeHtml(warning)}</span></div>`).join("");
    const notIncluded = plan.not_included && plan.not_included.length
      ? `<details class="not-included">
          <summary>${icon("leaf")}<span>这次先没有安排的候选</span><span class="not-included-count">${plan.not_included.length} 处</span>${icon("chevron")}</summary>
          <div class="not-list">${plan.not_included.map((item) => `<span class="not-item">${escapeHtml(item.name)}<em>${escapeHtml(item.reason)}</em></span>`).join("")}</div>
        </details>`
      : "";

    const sublineBits = [];
    if (plan.traveler_labels.length) sublineBits.push(plan.traveler_labels.join("、"));
    if (plan.interest_labels.length) sublineBits.push("想看" + plan.interest_labels.join("、"));
    sublineBits.push(plan.budget !== "any" ? plan.budget_label : "预算灵活");
    const subline = sublineBits.join(" · ");

    return `<div class="plan-view">
      <header class="plan-hero">
        <div class="plan-hero-top">
          <div class="plan-title-wrap">
            <p class="eyebrow">YOUR ITINERARY · 为你定制</p>
            <h2>${escapeHtml(plan.title)}</h2>
            <p class="plan-subline">${escapeHtml(subline)}</p>
          </div>
          <div class="plan-actions">
            <button class="action-btn" type="button" data-action="copy-plan" title="复制 Markdown 行程单">${icon("copy")}<span>复制</span></button>
            <button class="action-btn" type="button" data-action="export-plan" title="下载 Markdown 行程单">${icon("download")}<span>导出</span></button>
            <button class="action-btn icon-only" type="button" data-action="print-plan" title="打印行程单" aria-label="打印行程单">${icon("print")}</button>
          </div>
        </div>
        <div class="profile-tags">${profileTags}</div>
        <div class="plan-summary-line"><span>从 <b>${plan.candidate_count}</b> 个候选中选入 <b>${plan.selected_count}</b> 处</span><i></i><span>${plan.total_days} 天 · 停留约 ${formatHours(plan.total_hours)} 小时</span><i></i><span>${escapeHtml(plan.pace_label)}</span></div>
      </header>
      <nav class="day-tabs" aria-label="按天快速跳转">${tabs}</nav>
      <div class="plan-days">${dayCards}</div>
      ${notices ? `<div class="plan-notices">${notices}</div>` : ""}
      ${notIncluded}
      <p class="plan-source">${icon("book")}<span>${escapeHtml(plan.basis_note)} 资料整理日期为 ${escapeHtml(plan.snapshot_date || "2026-12-26")}；天气、临时闭馆、节假日票价和预约名额请以官方实时信息为准。</span></p>
      <div class="plan-signature"><span></span>岭南行记 · 为你留白，也为你赶路<span></span></div>
    </div>`;
  }

  function renderRecView(rec) {
    const session = currentSession();
    const state = session?.state || {};
    const items = rec.items || [];
    const city = rec.city || "";
    const tags = profileTagsHtml({ travelers: state.travelers || [], interests: state.interests || [], budget: state.budget || "any" }, null);
    const cards = items.map((item, index) => {
      const matched = (item.matched || []).map((label) => `<span class="rec-tag match">${escapeHtml(label)}</span>`).join("");
      const generic = (item.tags || []).filter((label) => !(item.matched || []).includes(label)).slice(0, 3).map((label) => `<span class="rec-tag">${escapeHtml(label)}</span>`).join("");
      return `<article class="rec-card">
        <div class="rec-card-head"><span class="rec-no">${String(index + 1).padStart(2, "0")}</span><span class="rec-area">${icon("pin")} ${escapeHtml(item.area || "")}</span></div>
        <h3>${escapeHtml(item.name)}</h3>
        <p class="rec-reason">${escapeHtml(item.reason)}</p>
        <div class="rec-tags">${matched}${generic}</div>
        <div class="rec-meta"><span>${icon("clock")}${escapeHtml(item.duration)}</span><span>${icon("ticket")}${escapeHtml(item.ticket)}</span></div>
      </article>`;
    }).join("");
    const lede = items.length
      ? `从${city}的候选库里，为你挑出了这些气质各异的目的地。先看看哪一处让你心动，再告诉我天数和同行的人，我会把它们排进每一天的动线。`
      : `目前的筛选条件比较严格，暂时没有剩下合适的候选。可以放宽预算或换一种偏好，我们再看看。`;
    return `<div class="rec-view">
      <header class="rec-hero">
        <p class="eyebrow">INSPIRATION · 灵感清单</p>
        <h2>在${escapeHtml(city)}，遇见 <em>${items.length}</em> 处心动</h2>
        <p class="rec-lede">${lede}</p>
        <div class="rec-profile">${tags}</div>
      </header>
      ${items.length ? `<div class="rec-grid">${cards}</div>` : `<div class="rec-empty">暂时没有可推荐的候选景点。<br>回到对话里放宽一个条件试试，例如“放宽预算”。</div>`}
      ${rec.removed && rec.removed.length ? `<div class="rec-foot">${icon("info")}<span>另有 ${rec.removed.length} 处因当前硬性条件未列入：${rec.removed.slice(0, 6).map((item) => escapeHtml(item.name) + "（" + escapeHtml(item.reason) + "）").join("、")}${rec.removed.length > 6 ? " 等" : ""}。这些都是取舍，不是它们不好。</span></div>` : `<div class="rec-foot">${icon("info")}<span>推荐理由、时长和门票信息均来自候选景点资料库；门票为参考信息，请以官方当日公告为准。</span></div>`}
    </div>`;
  }

  function renderBoard() {
    const session = currentSession();
    const board = session?.board;
    closeMobileBoard();
    if (board?.type === "plan" && board.data) {
      els.boardContent.innerHTML = renderPlanView(board.data);
    } else if (board?.type === "recommendations" && board.data) {
      els.boardContent.innerHTML = renderRecView(board.data);
    } else {
      els.boardContent.innerHTML = landingTemplate();
    }
    els.boardContent.scrollTop = 0;
  }

  function updateHeader() {
    const session = currentSession();
    const board = session?.board;
    if (board?.type === "plan" && board.data) {
      els.headerTitle.textContent = board.data.title;
      els.topbarHint.textContent = "行程已排好 · 随时可以继续调整";
      els.topbarPillText.textContent = "行程方案已生成";
    } else if (board?.type === "recommendations" && board.data) {
      els.headerTitle.textContent = `${board.data.city} · 灵感清单`;
      els.topbarHint.textContent = "先挑心动的地方，再排成行程";
      els.topbarPillText.textContent = "灵感清单已更新";
    } else {
      const hour = new Date().getHours();
      const greeting = hour < 5 ? "夜深了" : hour < 11 ? "上午好" : hour < 14 ? "中午好" : hour < 18 ? "下午好" : "晚上好";
      els.headerTitle.textContent = `${greeting}，想去哪里走走？`;
      els.topbarHint.textContent = "懂偏好，也会算路程";
      els.topbarPillText.textContent = engineInfo.mode === "hybrid" ? "大模型增强已开启" : "本地引擎在线";
    }
  }

  function updateMobileBoardToggle() {
    const board = currentSession()?.board;
    els.mobileBoardToggleText.textContent = board?.type === "plan" ? "行程单" : board?.type === "recommendations" ? "灵感清单" : "灵感板";
  }

  function renderAll() {
    renderRecent();
    renderMessages();
    renderBoard();
    updateHeader();
    updateMobileBoardToggle();
    updateSendButton();
  }

  /* --------------------------------------------------------- plan text export */
  function planToMarkdown(plan) {
    const lines = [`# ${plan.title}`, ""];
    const meta = [];
    if (plan.traveler_labels.length) meta.push(plan.traveler_labels.join("、"));
    if (plan.interest_labels.length) meta.push("偏好：" + plan.interest_labels.join("、"));
    meta.push(plan.budget_label, plan.pace_label);
    lines.push(`> ${meta.join(" · ")}`, "");
    for (const day of plan.days) {
      lines.push(`## D${day.day}｜${day.theme}（${day.city} · 第 ${day.city_day} 天）`, "");
      if (day.blank) {
        lines.push("这一天为自由留白日：当前硬性条件下没有更多合适的候选景点。", "");
        continue;
      }
      lines.push(`*${day.summary} · ${day.is_original_day ? "沿用原路线同日组合" : "按偏好重排"}*`, "");
      for (const stop of day.stops) {
        lines.push(`### ${stop.slot}｜${stop.name}`, "");
        lines.push(`- 推荐理由：${stop.reason}`);
        lines.push(`- 建议停留：${stop.duration} ｜ 片区：${stop.area}`);
        lines.push(`- 门票参考：${stop.ticket}`);
        lines.push(`- 美食推荐：${stop.food}`);
        lines.push(`- 行前提醒：${stop.notes}`);
        if (day.is_original_day) lines.push(`- 路线衔接：${stop.transport}`);
        else lines.push(`- 原路线备忘（本日为自选串联，转场请用实时地图）：${stop.transport}`);
        lines.push("");
      }
    }
    if (plan.warnings.length) {
      lines.push("## 规划备注", "");
      plan.warnings.forEach((warning) => lines.push(`- ${warning}`));
      lines.push("");
    }
    if (plan.not_included.length) {
      lines.push("## 这次暂未安排", "");
      plan.not_included.forEach((item) => lines.push(`- ${item.name}：${item.reason}`));
      lines.push("");
    }
    lines.push("---", "", plan.basis_note + ` 资料整理日期为 ${plan.snapshot_date || "2026-12-26"}；出行前请核对官方当日公告。`, "", "由「岭南行记 · 湾区行程智能体」生成。");
    return lines.join("\n");
  }

  function showToast(message) {
    clearTimeout(toastTimer);
    els.toast.textContent = message;
    els.toast.classList.add("show");
    toastTimer = setTimeout(() => els.toast.classList.remove("show"), 2400);
  }

  async function copyText(text) {
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
        return true;
      }
    } catch (error) {
      /* fall through */
    }
    try {
      const area = document.createElement("textarea");
      area.value = text;
      area.setAttribute("readonly", "");
      area.style.position = "fixed";
      area.style.opacity = "0";
      document.body.appendChild(area);
      area.select();
      const ok = document.execCommand("copy");
      area.remove();
      return ok;
    } catch (error) {
      return false;
    }
  }

  function exportPlan(plan) {
    const markdown = planToMarkdown(plan);
    const blob = new Blob(["\ufeff" + markdown], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    const safeName = plan.title.replace(/[\\/:*?"<>|·\s]+/g, "-").replace(/-+/g, "-");
    anchor.href = url;
    anchor.download = `岭南行记-${safeName}.md`;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1500);
    showToast("行程单已导出为 Markdown 文件");
  }

  /* ------------------------------------------------------------------ sending */
  function updateSendButton() {
    els.sendBtn.disabled = sending || !els.input.value.trim();
  }

  function autoResizeInput() {
    els.input.style.height = "auto";
    els.input.style.height = Math.min(126, Math.max(38, els.input.scrollHeight)) + "px";
  }

  async function sendMessage(rawText) {
    if (sending) return;
    let session = currentSession();
    if (!session) {
      session = newSessionRecord();
      renderRecent();
    }
    let text = (rawText ?? els.input.value).trim();
    if (!text) return;
    if (text.length > 1200) {
      showToast("消息请控制在 1200 字以内");
      return;
    }
    if (rawText === undefined || rawText === null) {
      els.input.value = "";
      autoResizeInput();
    }
    if (!session.messages.some((m) => m.role === "user")) session.title = makeTitle(text);
    session.messages.push({ role: "user", content: text, ts: Date.now() });
    session.updatedAt = Date.now();
    sending = true;
    renderMessages();
    renderRecent();
    updateSendButton();
    const started = performance.now();
    try {
      const response = await platformFetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: text, state: session.state || null }),
      });
      let data;
      try {
        data = await response.json();
      } catch (parseError) {
        throw new Error("服务返回了无法识别的内容");
      }
      if (!response.ok || !data.ok) {
        throw new Error(data?.error?.message || `请求失败（${response.status}）`);
      }
      const elapsed = performance.now() - started;
      if (elapsed < 620) await delay(620 - elapsed);
      session.state = data.state || session.state;
      session.messages.push({ role: "assistant", content: data.reply, chips: data.chips || [], ts: Date.now() });
      const gotBoard = Boolean(data.plan || data.recommendations);
      if (data.plan) session.board = { type: "plan", data: data.plan };
      else if (data.recommendations) session.board = { type: "recommendations", data: data.recommendations };
      session.updatedAt = Date.now();
      sending = false;
      saveStore();
      renderAll();
      if (gotBoard && window.matchMedia("(max-width: 840px)").matches) {
        // 手机端在生成新方案后自动打开行程板，让结果一眼可见。
        setTimeout(() => {
          if (currentSession() === session && session.board) els.appShell.classList.add("mobile-board-open");
        }, 420);
      }
    } catch (error) {
      sending = false;
      session.messages.push({
        role: "assistant",
        content: `抱歉，刚刚没能连接到行程引擎（${error.message || "网络异常"}）。请确认本地服务仍在运行，然后再试一次。`,
        chips: ["重试上一条"],
        error: true,
        ts: Date.now(),
      });
      session.updatedAt = Date.now();
      saveStore();
      renderAll();
    }
  }

  async function retryLastTurn() {
    if (sending) return;
    const session = currentSession();
    if (!session) return;
    const index = session.messages.findLastIndex((m) => m.role === "user");
    if (index < 0) return;
    const text = session.messages[index].content;
    session.messages = session.messages.slice(0, index);
    renderMessages();
    await sendMessage(text);
  }

  async function handleNewChat() {
    closeSidebar();
    closeMobileBoard();
    const existing = currentSession();
    if (existing && existing.messages.length === 0) {
      els.input.focus();
      return;
    }
    if (existing && !existing.messages.some((m) => m.role === "user") && !existing.board) {
      // 当前已经是空白欢迎页，直接聚焦输入框。
      els.input.focus();
      return;
    }
    sending = false;
    clearInterval(typingTimer);
    const session = newSessionRecord();
    renderAll();
    saveStore();
    await seedWelcome(session);
    els.input.focus();
  }

  async function startQuickPrompt(prompt) {
    if (sending) return;
    closeSidebar();
    closeMobileBoard();
    const existing = currentSession();
    // 当前还是空白欢迎页时直接复用，否则开启一段新对话。
    if (!existing || existing.messages.some((m) => m.role === "user") || existing.board) {
      newSessionRecord();
      sending = false;
      clearInterval(typingTimer);
      renderAll();
    }
    await sendMessage(prompt);
  }

  function switchSession(id) {
    if (sending) {
      showToast("正在生成行程，请稍候片刻");
      return;
    }
    if (!store.sessions.some((session) => session.id === id)) return;
    store.activeId = id;
    closeSidebar();
    closeMobileBoard();
    saveStore();
    renderAll();
  }

  function deleteSession(id) {
    if (sending) {
      showToast("正在生成行程，请稍候片刻");
      return;
    }
    const target = store.sessions.find((session) => session.id === id);
    if (!target) return;
    store.sessions = store.sessions.filter((session) => session.id !== id);
    if (!store.sessions.length) {
      const fresh = newSessionRecord();
      saveStore();
      renderAll();
      seedWelcome(fresh);
    } else {
      if (store.activeId === id) store.activeId = store.sessions[0].id;
      saveStore();
      renderAll();
    }
    showToast("已删除这段行程记录");
  }

  /* --------------------------------------------------------------- interactions */
  function updateActiveTab() {
    if (currentSession()?.board?.type !== "plan") return;
    const cards = $$(".day-card", els.boardContent);
    if (!cards.length) return;
    const marker = els.boardContent.scrollTop + 115;
    let activeId = cards[0].dataset.dayNo;
    for (const card of cards) {
      if (card.offsetTop <= marker) activeId = card.dataset.dayNo;
      else break;
    }
    $$(".day-tab", els.boardContent).forEach((tab) => tab.classList.toggle("active", tab.dataset.day === activeId));
  }

  function backToChatMobile() {
    closeMobileBoard();
    if (window.matchMedia("(max-width: 840px)").matches) {
      els.chatMessages.scrollTop = els.chatMessages.scrollHeight;
    }
  }

  function bindEvents() {
    els.composer.addEventListener("submit", (event) => {
      event.preventDefault();
      sendMessage();
    });
    els.input.addEventListener("input", () => {
      autoResizeInput();
      updateSendButton();
    });
    els.input.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && !event.shiftKey && !event.isComposing && event.keyCode !== 229) {
        event.preventDefault();
        if (!sending && els.input.value.trim()) els.composer.requestSubmit();
      }
    });
    els.newChatBtn.addEventListener("click", handleNewChat);
    els.quickPrompts.addEventListener("click", (event) => {
      const button = event.target.closest(".quick-prompt");
      if (button) startQuickPrompt(button.dataset.prompt);
    });
    els.recentList.addEventListener("click", (event) => {
      const deleteButton = event.target.closest("[data-delete]");
      if (deleteButton) {
        event.stopPropagation();
        deleteSession(deleteButton.dataset.delete);
        return;
      }
      const main = event.target.closest("[data-session]");
      if (main) switchSession(main.dataset.session);
    });
    els.chatMessages.addEventListener("click", (event) => {
      const chip = event.target.closest(".chip");
      if (!chip || sending) return;
      const text = chip.dataset.chip;
      if (text === "重试上一条") retryLastTurn();
      else sendMessage(text);
    });
    els.boardContent.addEventListener("click", async (event) => {
      const destination = event.target.closest(".dest-card");
      if (destination) {
        sendMessage(destination.dataset.prompt);
        return;
      }
      const tab = event.target.closest(".day-tab");
      if (tab) {
        const number = tab.dataset.day;
        const target = $(`#day-${number}`, els.boardContent);
        if (target) {
          els.boardContent.scrollTo({ top: Math.max(0, target.offsetTop - 66), behavior: "smooth" });
          $$(".day-tab", els.boardContent).forEach((el) => el.classList.toggle("active", el === tab));
        }
        return;
      }
      const action = event.target.closest("[data-action]");
      if (!action) return;
      const plan = currentSession()?.board?.type === "plan" ? currentSession().board.data : null;
      if (!plan) return;
      if (action.dataset.action === "copy-plan") {
        const ok = await copyText(planToMarkdown(plan));
        showToast(ok ? "行程单已复制为 Markdown，可直接粘贴分享" : "复制失败，请尝试导出行程单");
      } else if (action.dataset.action === "export-plan") {
        exportPlan(plan);
      } else if (action.dataset.action === "print-plan") {
        window.print();
      }
    });
    els.boardContent.addEventListener("scroll", () => {
      if (scrollSpyFrame) return;
      scrollSpyFrame = requestAnimationFrame(() => {
        scrollSpyFrame = null;
        updateActiveTab();
      });
    });
    els.menuToggle.addEventListener("click", () => {
      const open = els.appShell.classList.toggle("sidebar-open");
      els.menuToggle.setAttribute("aria-expanded", String(open));
    });
    els.sidebarScrim.addEventListener("click", closeSidebar);
    els.mobileBoardToggle.addEventListener("click", () => {
      els.appShell.classList.toggle("mobile-board-open");
    });
    els.mobileBoardClose.addEventListener("click", backToChatMobile);
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") {
        closeSidebar();
        closeMobileBoard();
      }
    });
  }

  /* --------------------------------------------------------------------- status */
  async function loadStatus() {
    try {
      const response = await platformFetch("/api/status", { headers: { Accept: "application/json" } });
      if (!response.ok) throw new Error("status");
      const data = await response.json();
      if (data.ok && data.engine) {
        engineInfo = data.engine;
        els.engineTitle.textContent = engineInfo.label || "本地智能引擎";
        els.engineSub.textContent = engineInfo.mode === "hybrid"
          ? `${engineInfo.model} 润色 · 本地规划排期`
          : "离线可用 · 八城 80 景点已就绪";
        els.engineCard.classList.toggle("hybrid", engineInfo.mode === "hybrid");
        updateHeader();
      }
    } catch (error) {
      els.engineTitle.textContent = "本地界面已就绪";
      els.engineSub.textContent = "连接服务后即可开始规划";
    }
  }

  /* ----------------------------------------------------------------------- init */
  async function init() {
    [
      "appShell", "sidebarScrim", "newChatBtn", "quickPrompts", "recentList", "sessionCount",
      "engineCard", "engineTitle", "engineSub", "menuToggle", "headerTitle", "topbarHint",
      "topbarPillText", "mobileBoardToggle", "mobileBoardToggleText", "mobileBoardClose",
      "chatMessages", "composer", "messageInput", "sendBtn", "boardContent", "toast",
    ].forEach((id) => { els[id] = document.getElementById(id); });
    els.input = els.messageInput;
    bindEvents();
    loadStore();
    if (!store.sessions.length) {
      newSessionRecord();
    }
    renderAll();
    autoResizeInput();
    loadStatus();
    const session = currentSession();
    if (session && session.messages.length === 0) await seedWelcome(session);
    updateHeader();
    updateMobileBoardToggle();
    if (window.matchMedia("(min-width: 841px)").matches) els.input.focus({ preventScroll: true });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
