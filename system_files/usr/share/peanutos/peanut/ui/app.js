"use strict";

// Peanut's window. Talks to the engine through window.webkit.messageHandlers.peanut, and the engine
// answers through window.peanutReceive(event).
(() => {
  const $ = (id) => document.getElementById(id);
  const el = (tag, cls, text) => {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
  };

  const bridge = {
    send(message) {
      const payload = JSON.stringify(message);
      const handler = window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.peanut;
      if (handler) handler.postMessage(payload);
      else if (typeof window.peanutDevSend === "function") window.peanutDevSend(payload);
    },
  };

  const MODE_HINTS = {
    look: "Look mode: Peanut can look around and explain, but won't change anything.",
    ask: "Ask mode: Peanut asks before running commands or changing files.",
    auto: "Auto mode: Peanut works on its own. Claude's safety checks block risky actions.",
  };

  const S = {
    mode: "ask",
    running: false,
    current: null,
    conversations: [],
    setup: null,
    turn: null,
    pollTimer: null,
  };

  const ui = {
    messages: $("messages"),
    welcome: $("welcome"),
    input: $("input"),
    send: $("send"),
    stop: $("stop"),
    box: $("composer-box"),
    setup: $("setup"),
    title: $("chat-title"),
    list: $("chat-list"),
    plan: $("plan"),
    model: $("model"),
    modes: $("modes"),
    hint: $("mode-hint"),
    appButton: $("claude-app"),
  };

  // --- Markdown ---------------------------------------------------------------------------
  function renderMarkdown(text) {
    let html;
    try {
      html = window.marked.parse(text || "", { gfm: true, breaks: true, headerIds: false, mangle: false });
    } catch (err) {
      const div = el("div", null, text || "");
      html = div.innerHTML.replace(/\n/g, "<br>");
    }
    return window.DOMPurify.sanitize(html, {
      USE_PROFILES: { html: true },
      FORBID_TAGS: ["style", "form", "input", "button", "textarea", "select", "iframe", "img", "video", "audio", "svg", "math"],
      FORBID_ATTR: ["style", "class", "id"],
    });
  }

  // --- Scrolling ------------------------------------------------------------------------------
  function nearBottom() {
    const m = ui.messages;
    return m.scrollHeight - m.scrollTop - m.clientHeight < 140;
  }
  function scrollDown(force) {
    if (force || S.stick) ui.messages.scrollTop = ui.messages.scrollHeight;
  }
  ui.messages.addEventListener("scroll", () => { S.stick = nearBottom(); });
  S.stick = true;

  // --- Message area -------------------------------------------------------------------------------
  function clearMessages() {
    for (const child of Array.from(ui.messages.children)) {
      if (child !== ui.welcome) child.remove();
    }
    S.turn = null;
  }
  function showWelcome(show) { ui.welcome.hidden = !show; }

  function addUser(text) {
    const row = el("div", "msg user");
    row.appendChild(el("div", "bubble", text));
    ui.messages.appendChild(row);
    S.stick = true;
    scrollDown(true);
  }

  function addAssistantText(text) {
    const row = el("div", "msg assistant");
    const prose = el("div", "prose");
    prose.innerHTML = renderMarkdown(text);
    row.appendChild(prose);
    ui.messages.appendChild(row);
  }

  function newTurn() {
    const row = el("div", "msg assistant");
    const status = el("div", "status-line");
    const dots = el("span", "dots");
    dots.append(el("i"), el("i"), el("i"));
    status.append(dots, el("span", "status-text", "Thinking"));
    row.appendChild(status);
    ui.messages.appendChild(row);
    S.turn = { row, status, segments: new Map(), tools: new Map(), approvals: new Map(), pending: new Set() };
    scrollDown(true);
    return S.turn;
  }
  function turn() { return S.turn || newTurn(); }
  function append(node) {
    const t = turn();
    t.row.insertBefore(node, t.status);
    scrollDown();
  }
  function setStatus(text) {
    if (!S.turn) return;
    S.turn.status.querySelector(".status-text").textContent = text;
  }

  function segment(seg) {
    const t = turn();
    let s = t.segments.get(seg);
    if (!s) {
      const prose = el("div", "prose");
      append(prose);
      s = { el: prose, text: "", queued: false };
      t.segments.set(seg, s);
    }
    return s;
  }
  function paint(s, final) {
    s.el.innerHTML = renderMarkdown(s.text);
    s.el.classList.toggle("cursor", !final && S.running);
    scrollDown();
  }
  function textDelta(seg, text) {
    const s = segment(seg);
    s.text += text;
    if (!s.queued) {
      s.queued = true;
      requestAnimationFrame(() => { s.queued = false; paint(s, false); });
    }
  }
  function textFinal(seg, text) {
    const s = segment(seg);
    s.text = text;
    paint(s, true);
  }

  function toolCard(id, title, detail, ok, output, sub, running) {
    const card = el("div", "tool" + (sub ? " sub" : ""));
    const head = el("button", "tool-head");
    head.type = "button";
    const status = el("span", "tool-status " + (running ? "running" : ok ? "ok" : "bad"));
    head.append(status, el("span", "tool-title", title || "Working…"));
    const body = el("div", "tool-body");
    body.hidden = true;
    const detailPre = el("pre", "tool-detail", detail || "");
    detailPre.hidden = !detail;
    const outputPre = el("pre", "tool-output", output || "");
    outputPre.hidden = !output;
    body.append(detailPre, outputPre);
    head.addEventListener("click", () => {
      if (detailPre.hidden && outputPre.hidden) return;
      body.hidden = !body.hidden;
    });
    card.append(head, body);
    card._parts = { status, title: head.querySelector(".tool-title"), detailPre, outputPre };
    if (id) card.dataset.id = id;
    return card;
  }
  function toolStart(ev) {
    const t = turn();
    let card = t.tools.get(ev.id);
    if (!card) {
      card = toolCard(ev.id, ev.title, ev.detail, true, "", ev.sub, true);
      t.tools.set(ev.id, card);
      append(card);
    } else if (!ev.pending) {
      card._parts.title.textContent = ev.title;
      card._parts.detailPre.textContent = ev.detail || "";
      card._parts.detailPre.hidden = !ev.detail;
    }
    setStatus("Working");
  }
  function toolEnd(ev) {
    const t = S.turn;
    const card = t && t.tools.get(ev.id);
    if (!card) return;
    card._parts.status.className = "tool-status " + (ev.ok ? "ok" : "bad");
    if (ev.output) {
      card._parts.outputPre.textContent = ev.output;
      card._parts.outputPre.hidden = false;
    }
  }

  function approvalCard(ev) {
    const card = el("div", "approval" + (ev.risky ? " risky" : ""));
    card.appendChild(el("div", "ask", ev.plan ? "Peanut's plan" : "Peanut wants to"));
    card.appendChild(el("div", "what", ev.title));
    if (ev.detail) {
      if (ev.plan) {
        const plan = el("div", "plan-text prose");
        plan.innerHTML = renderMarkdown(ev.detail);
        card.appendChild(plan);
      } else {
        card.appendChild(el("pre", null, ev.detail));
      }
    }
    const actions = el("div", "actions");
    const answer = (allow, always) => {
      for (const b of actions.querySelectorAll("button")) b.disabled = true;
      bridge.send({ type: "approval_reply", id: ev.id, allow, always });
    };
    const yes = el("button", "primary", ev.plan ? "Go ahead" : "Allow");
    yes.type = "button";
    yes.addEventListener("click", () => answer(true, false));
    actions.appendChild(yes);
    if (ev.always) {
      const always = el("button", null, "Always allow in this chat");
      always.type = "button";
      always.addEventListener("click", () => answer(true, true));
      actions.appendChild(always);
    }
    const no = el("button", "ghost", ev.plan ? "Not now" : "Don't allow");
    no.type = "button";
    no.addEventListener("click", () => answer(false, false));
    actions.appendChild(no);
    card.appendChild(actions);
    card._title = ev.title;
    return card;
  }
  function approval(ev) {
    const t = turn();
    const card = approvalCard(ev);
    t.approvals.set(ev.id, card);
    t.pending.add(ev.id);
    append(card);
    setStatus("Waiting for you");
    S.stick = true;
    scrollDown(true);
    const first = card.querySelector("button.primary");
    if (first) first.focus();
  }
  function approvalDone(ev) {
    const t = S.turn;
    const card = t && t.approvals.get(ev.id);
    if (!card) return;
    t.pending.delete(ev.id);
    card.className = "approval answered";
    card.textContent = (ev.allowed ? "Allowed: " : "Not allowed: ") + card._title;
    if (!t.pending.size) setStatus("Working");
    ui.input.focus();
  }

  function notice(level, text) {
    const node = el("div", "notice " + (level || "info"), text);
    if (S.turn) append(node);
    else { ui.messages.appendChild(node); scrollDown(); }
  }

  function endTurn(ev) {
    const t = S.turn;
    S.running = false;
    updateComposer();
    if (!t) return;
    for (const s of t.segments.values()) s.el.classList.remove("cursor");
    for (const card of t.tools.values()) {
      if (card._parts.status.classList.contains("running")) card._parts.status.className = "tool-status " + (ev.ok ? "ok" : "bad");
    }
    t.status.remove();
    if (!ev.ok && ev.error) {
      const node = el("div", "notice " + (ev.error === "Stopped." ? "info" : "error"), ev.error);
      t.row.appendChild(node);
    }
    S.turn = null;
    scrollDown();
    ui.input.focus();
  }

  // --- History and chat list -----------------------------------------------------------------------
  function showHistory(ev) {
    clearMessages();
    S.current = ev.id || null;
    ui.title.textContent = ev.title || "New chat";
    const items = ev.items || [];
    showWelcome(items.length === 0);
    for (const item of items) {
      if (item.kind === "user") addUser(item.text);
      else if (item.kind === "assistant") addAssistantText(item.text);
      else if (item.kind === "tool") {
        const row = el("div", "msg assistant");
        row.appendChild(toolCard(item.id, item.title, item.detail, item.ok !== false, item.output, false, false));
        ui.messages.appendChild(row);
      }
    }
    renderList();
    S.stick = true;
    scrollDown(true);
    ui.input.focus();
  }

  function when(seconds) {
    if (!seconds) return "";
    const diff = Date.now() / 1000 - seconds;
    if (diff < 60) return "now";
    if (diff < 3600) return Math.floor(diff / 60) + " min";
    if (diff < 86400) return Math.floor(diff / 3600) + " h";
    const date = new Date(seconds * 1000);
    if (diff < 2 * 86400) return "Yesterday";
    if (diff < 7 * 86400) return date.toLocaleDateString(undefined, { weekday: "short" });
    return date.toLocaleDateString(undefined, { month: "short", day: "numeric" });
  }

  function renderList() {
    ui.list.textContent = "";
    if (!S.conversations.length) {
      ui.list.appendChild(el("div", "chat-empty", "Your chats show up here."));
      return;
    }
    for (const chat of S.conversations) {
      const item = el("div", "chat-item" + (chat.id === S.current ? " active" : ""));
      item.setAttribute("role", "button");
      item.tabIndex = 0;
      item.title = chat.title || "Chat";
      item.append(el("span", "title", chat.title || "Chat"), el("span", "when", when(chat.updated)));
      const del = el("button", "delete", "×");
      del.type = "button";
      del.title = "Delete this chat";
      del.addEventListener("click", (e) => {
        e.stopPropagation();
        if (S.running) return;
        if (window.confirm("Delete this chat? This can't be undone.")) bridge.send({ type: "delete_chat", id: chat.id });
      });
      item.appendChild(del);
      const open = () => {
        if (S.running || chat.id === S.current) return;
        bridge.send({ type: "open_chat", id: chat.id });
      };
      item.addEventListener("click", open);
      item.addEventListener("keydown", (e) => { if (e.key === "Enter") open(); });
      ui.list.appendChild(item);
    }
  }

  // --- Setup, settings and composer -------------------------------------------------------------
  function ready() {
    return !!(S.setup && S.setup.installed && S.setup.signed_in);
  }

  function applySetup(setup) {
    S.setup = setup || {};
    const ok = ready();
    ui.setup.hidden = ok;
    ui.messages.hidden = !ok;
    document.querySelector(".composer").hidden = !ok;
    $("step-install").classList.toggle("complete", !!S.setup.installed);
    $("step-signin").classList.toggle("complete", !!S.setup.signed_in);
    $("step-signin").classList.toggle("locked", !S.setup.installed);
    const appStep = $("step-app");
    appStep.hidden = !S.setup.claude_app_available;
    appStep.classList.toggle("complete", !!S.setup.claude_app);
    ui.plan.textContent = S.setup.plan || "";
    ui.appButton.hidden = !S.setup.claude_app_available;
    ui.appButton.textContent = S.setup.claude_app ? "Open the Claude app" : "Get the Claude app";
    clearInterval(S.pollTimer);
    if (!ok) S.pollTimer = setInterval(() => bridge.send({ type: "hello" }), 4000);
    updateComposer();
  }

  function setMode(mode, tell) {
    if (!MODE_HINTS[mode]) return;
    S.mode = mode;
    for (const b of ui.modes.querySelectorAll("button")) b.setAttribute("aria-checked", String(b.dataset.mode === mode));
    ui.hint.textContent = MODE_HINTS[mode];
    if (tell) bridge.send({ type: "set_mode", mode });
  }

  function updateComposer() {
    const ok = ready();
    ui.input.disabled = !ok;
    ui.box.classList.toggle("disabled", !ok);
    ui.send.hidden = S.running;
    ui.stop.hidden = !S.running;
    ui.send.disabled = !ok || !ui.input.value.trim();
  }

  function autosize() {
    ui.input.style.height = "auto";
    ui.input.style.height = Math.min(ui.input.scrollHeight, 220) + "px";
    updateComposer();
  }

  function sendText(text) {
    text = (text || "").trim();
    if (!text || S.running || !ready()) return;
    showWelcome(false);
    if (!S.current) ui.title.textContent = text.length > 60 ? text.slice(0, 59) + "…" : text;
    addUser(text);
    S.running = true;
    newTurn();
    updateComposer();
    bridge.send({ type: "send", text, mode: S.mode });
    ui.input.value = "";
    autosize();
  }

  // --- Events from the engine ------------------------------------------------------------------------
  function receive(ev) {
    switch (ev.type) {
      case "state":
        applySetup(ev.setup);
        setMode(ev.settings && ev.settings.mode, false);
        ui.model.value = (ev.settings && ev.settings.model) || "";
        S.conversations = ev.conversations || [];
        if (!S.running) S.current = ev.current || null;
        renderList();
        break;
      case "history": showHistory(ev); break;
      case "conversations":
        S.conversations = ev.conversations || [];
        if ("current" in ev) S.current = ev.current || null;
        renderList();
        break;
      case "turn_start": break;
      case "thinking": setStatus("Thinking"); break;
      case "text_start": segment(ev.seg); break;
      case "text_delta": textDelta(ev.seg, ev.text); break;
      case "text_final": textFinal(ev.seg, ev.text); break;
      case "tool_start": toolStart(ev); break;
      case "tool_end": toolEnd(ev); break;
      case "approval": approval(ev); break;
      case "approval_done": approvalDone(ev); break;
      case "notice": notice(ev.level, ev.text); break;
      case "turn_end": endTurn(ev); break;
      case "mode": setMode(ev.mode, false); break;
      case "model": break;
      default: break;
    }
  }
  window.peanutReceive = (ev) => {
    try { if (ev && typeof ev === "object") receive(ev); } catch (err) { console.error("Peanut:", err); }
  };

  // --- Wiring ----------------------------------------------------------------------------------------
  ui.input.addEventListener("input", autosize);
  ui.input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      sendText(ui.input.value);
    }
  });
  ui.send.addEventListener("click", () => sendText(ui.input.value));
  ui.stop.addEventListener("click", () => bridge.send({ type: "stop" }));
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && S.running) bridge.send({ type: "stop" });
    if (e.key.toLowerCase() === "n" && e.ctrlKey && !S.running) { e.preventDefault(); bridge.send({ type: "new_chat" }); }
  });
  $("new-chat").addEventListener("click", () => { if (!S.running) bridge.send({ type: "new_chat" }); });
  for (const b of ui.modes.querySelectorAll("button")) b.addEventListener("click", () => setMode(b.dataset.mode, true));
  ui.model.addEventListener("change", () => bridge.send({ type: "set_model", model: ui.model.value }));
  for (const b of $("suggestions").querySelectorAll("button")) b.addEventListener("click", () => sendText(b.textContent));
  for (const b of document.querySelectorAll("[data-setup]")) {
    b.addEventListener("click", () => bridge.send({ type: "setup", action: b.dataset.setup }));
  }
  ui.appButton.addEventListener("click", () => {
    bridge.send({ type: "setup", action: S.setup && S.setup.claude_app ? "open_claude_app" : "install_claude_app" });
  });
  ui.messages.addEventListener("click", (e) => {
    const link = e.target.closest("a");
    if (!link) return;
    e.preventDefault();
    const href = link.getAttribute("href") || "";
    if (/^https?:\/\//i.test(href)) bridge.send({ type: "open_link", url: href });
  });

  setMode("ask", false);
  updateComposer();
  bridge.send({ type: "hello" });
})();
