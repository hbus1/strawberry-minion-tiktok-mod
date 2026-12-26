// Strawberry Minion Helper — content script.
// Runs only on TikTok LIVE pages. Polls your Render bot for queued
// announcements and types them into the chat box, one at a time.
// It NEVER types anything except announcements from your bot's queue.
(() => {
  "use strict";
  if (window.__strawberryHelper) return;
  window.__strawberryHelper = true;

  const POLL_MS = 2000;        // ask the bot for announcements every 2s
  const SEND_GAP_MS = 4000;    // wait between typed announcements
  const typedIds = new Set();  // ids already typed this session (no dupes)
  let busy = false;
  let settings = { renderUrl: "", token: "", paused: false };

  // ---------------------------------------------------------- status badge
  const badge = document.createElement("div");
  badge.id = "strawberry-helper-badge";
  badge.style.cssText = [
    "position:fixed", "bottom:14px", "left:14px", "z-index:2147483647",
    "padding:6px 10px", "border-radius:999px", "font:600 12px system-ui",
    "color:#fff", "background:#666", "box-shadow:0 2px 8px rgba(0,0,0,.35)",
    "pointer-events:none",
  ].join(";");
  const setBadge = (text, color) => {
    badge.textContent = "🍓 " + text;
    badge.style.background = color;
    if (!badge.isConnected) document.body.appendChild(badge);
  };
  setBadge("Helper starting…", "#666");

  // -------------------------------------------------------------- settings
  async function loadSettings() {
    const got = await chrome.storage.local.get(
      ["renderUrl", "token", "paused"]);
    settings = {
      renderUrl: (got.renderUrl || "").replace(/\/+$/, ""),
      token: got.token || "",
      paused: !!got.paused,
    };
  }
  chrome.storage.onChanged.addListener(loadSettings);
  loadSettings();

  const isLivePage = () => /\/@[^/]+\/live/.test(location.pathname);

  // ----------------------------------------------------------- chat typing
  // TikTok's web chat box is a contenteditable div (selectors change over
  // time, so try several, most specific first, then any visible editable
  // near the bottom of the page with a chat-ish placeholder).
  function findChatBox() {
    const selectors = [
      '[data-e2e="chat-input"] [contenteditable="true"]',
      '[data-e2e="chat-input"]',
      '[class*="ChatInput"] [contenteditable="true"]',
      '[class*="chat-input"] [contenteditable="true"]',
      'div[contenteditable="true"][data-placeholder*="comment" i]',
      'div[contenteditable="true"][data-placeholder*="Say" i]',
      'div[contenteditable="true"][aria-label*="comment" i]',
      'div[contenteditable="true"][aria-label*="chat" i]',
    ];
    for (const sel of selectors) {
      const el = document.querySelector(sel);
      if (el && el.offsetParent !== null) return el;
    }
    // Fallback: visible contenteditable/input whose placeholder hints chat.
    const candidates = document.querySelectorAll(
      'div[contenteditable="true"], textarea, input[type="text"]');
    for (const el of candidates) {
      const hint = (el.getAttribute("data-placeholder") ||
                    el.getAttribute("placeholder") ||
                    el.getAttribute("aria-label") || "").toLowerCase();
      if (el.offsetParent !== null &&
          /(comment|say|chat|message)/.test(hint)) return el;
    }
    return null;
  }

  function findSendButton(box) {
    const scope = box.closest("form") || box.parentElement?.parentElement ||
                  document;
    const btn = scope.querySelector(
      '[data-e2e="chat-send"], button[aria-label*="Send" i], ' +
      '[class*="SendButton"], [class*="send-button"]');
    return btn && btn.offsetParent !== null ? btn : null;
  }

  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  async function typeAndSend(text) {
    const box = findChatBox();
    if (!box) throw new Error("chat box not found (chat open? signed in?)");
    box.focus();
    await sleep(150);
    if (box.isContentEditable) {
      // Select-all + insertText makes TikTok's editor register the text
      // the same way real typing does.
      document.execCommand("selectAll", false, null);
      document.execCommand("insertText", false, text);
    } else {
      const setter = Object.getOwnPropertyDescriptor(
        Object.getPrototypeOf(box), "value")?.set;
      if (setter) setter.call(box, text); else box.value = text;
    }
    box.dispatchEvent(new InputEvent("input",
      { bubbles: true, inputType: "insertText", data: text }));
    await sleep(300);
    const btn = findSendButton(box);
    if (btn) {
      btn.click();
    } else {
      for (const type of ["keydown", "keypress", "keyup"]) {
        box.dispatchEvent(new KeyboardEvent(type, {
          key: "Enter", code: "Enter", keyCode: 13, which: 13,
          bubbles: true, cancelable: true,
        }));
      }
    }
    await sleep(400);
  }

  // ----------------------------------------------------------------- queue
  async function api(path, options = {}) {
    const res = await fetch(settings.renderUrl + path, {
      ...options,
      headers: { "Content-Type": "application/json",
                 "X-Helper-Token": settings.token,
                 ...(options.headers || {}) },
    });
    if (!res.ok) throw new Error("bot said " + res.status);
    return res.json();
  }

  async function poll() {
    if (busy || settings.paused || !isLivePage()) {
      if (settings.paused) setBadge("Helper paused", "#b58900");
      return;
    }
    if (!settings.renderUrl || !settings.token) {
      setBadge("Helper: click my icon, add URL + token", "#b58900");
      return;
    }
    busy = true;
    try {
      const data = await api("/helper/pending");
      const items = (data.announcements || [])
        .filter((it) => !typedIds.has(it.id));
      if (!items.length) {
        setBadge("Helper watching — waiting", "#2e7d32");
        return;
      }
      for (const item of items) {
        setBadge("Helper typing announcement…", "#1565c0");
        await typeAndSend(item.text);   // throws if chat box missing
        typedIds.add(item.id);          // never type the same one twice
        await api("/helper/ack", {
          method: "POST", body: JSON.stringify({ id: item.id }),
        }).catch(() => {});             // typedIds still guards duplicates
        setBadge("Helper watching — waiting", "#2e7d32");
        await sleep(SEND_GAP_MS);
      }
    } catch (e) {
      // Not acked: the bot re-offers it after its lease lapses, and it
      // expires there after 2 minutes so nothing posts stale.
      setBadge("Helper problem: " + e.message, "#c62828");
    } finally {
      busy = false;
    }
  }

  setInterval(poll, POLL_MS);
  poll();
})();
