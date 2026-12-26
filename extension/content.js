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
  // NOTE: do not use offsetParent for visibility here — TikTok positions
  // the live chat panel with position:fixed, and fixed elements report
  // offsetParent === null in Chrome even while plainly visible. That bug
  // made every selector "not found" on a real live (2026-12-26).
  const isVisible = (el) => {
    if (!el) return false;
    const r = el.getBoundingClientRect();
    if (r.width < 20 || r.height < 10) return false;
    const style = getComputedStyle(el);
    return style.display !== "none" && style.visibility !== "hidden" &&
           Number(style.opacity) > 0;
  };

  function findChatBox() {
    const selectors = [
      '[data-e2e="comment-input"] [contenteditable]:not([contenteditable="false"])',
      '[data-e2e="comment-text"] [role="textbox"][contenteditable]:not([contenteditable="false"])',
      '[data-e2e="chat-input"] [contenteditable]:not([contenteditable="false"])',
      '[class*="DivInputEditorContainer"] div[contenteditable]:not([contenteditable="false"])',
      '[class*="ChatInput"] [contenteditable]:not([contenteditable="false"])',
      '[class*="chat-input"] [contenteditable]:not([contenteditable="false"])',
      'div[contenteditable]:not([contenteditable="false"])[data-placeholder*="comment" i]',
      'div[contenteditable]:not([contenteditable="false"])[data-placeholder*="Say" i]',
      'div[contenteditable]:not([contenteditable="false"])[aria-label*="comment" i]',
      'div[contenteditable]:not([contenteditable="false"])[aria-label*="chat" i]',
    ];
    for (const sel of selectors) {
      for (const el of document.querySelectorAll(sel)) {
        if (isVisible(el)) return el;
      }
    }
    // Fallback: any visible editable whose placeholder hints chat, then
    // any wide visible contenteditable in the lower half of the page
    // (on a live page that is the chat box; the search box is an input
    // up top and is excluded by position + type).
    const candidates = document.querySelectorAll(
      'div[contenteditable]:not([contenteditable="false"]), [role="textbox"], textarea, input[type="text"]');
    let lowerHalf = null;
    for (const el of candidates) {
      if (!isVisible(el)) continue;
      const hint = (el.getAttribute("data-placeholder") ||
                    el.getAttribute("placeholder") ||
                    el.getAttribute("aria-label") || "").toLowerCase();
      if (/(comment|say|chat|message)/.test(hint)) return el;
      const r = el.getBoundingClientRect();
      if (!lowerHalf && r.width > 100 &&
          r.top > window.innerHeight * 0.4) lowerHalf = el;
    }
    return lowerHalf;
  }

  function findSendButton(box) {
    const scopes = [box.closest("form"),
                    box.parentElement?.parentElement?.parentElement,
                    box.parentElement?.parentElement,
                    document];
    for (const scope of scopes) {
      if (!scope) continue;
      const btn = scope.querySelector(
        '[data-e2e="comment-post"], [data-e2e="chat-send"], ' +
        'button[aria-label*="Send" i], [aria-label*="Post" i], ' +
        '[class*="DivPostButton"], [class*="SendButton"], ' +
        '[class*="send-button"]');
      if (btn && isVisible(btn)) return btn;
    }
    return null;
  }

  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  async function typeAndSend(text) {
    const box = findChatBox();
    if (!box) throw new Error("chat box not found v10 (chat open? signed in?)");
    box.click();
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

  // ------------------------------------------------------------ pin attempt
  // Ask the page script (MAIN world, TikTok-signed fetch) to pin the gift
  // notice itself via the unofficial pin_comment endpoint. Best effort:
  // failure just shows in the badge, the announcement still posted.
  function pinParams(roomId) {
    const urls = performance.getEntriesByType("resource")
      .map((e) => e.name)
      .filter((u) => u.includes("device_id=") && u.includes("aid="));
    const best = urls.filter((u) => u.includes("webcast")).pop() ||
                 urls.pop();
    if (!best) return null;
    const params = Object.fromEntries(new URL(best).searchParams);
    params.room_id = roomId;
    return Object.keys(params).sort()
      .map((k) => k + "=" + encodeURIComponent(params[k])).join("&");
  }

  async function tryPin(item) {
    if (!item.pin_comment_id || !item.pin_room_id) return null;
    const page = await tryPinInPage(item);
    const out = { page: page || null };
    if (page && page.signedUrl) {
      try {
        out.background = await chrome.runtime.sendMessage({
          strawberryPinBg: true, url: page.signedUrl,
          commentId: item.pin_comment_id, roomId: item.pin_room_id,
        });
      } catch (e) {
        out.background = { error: String(e && e.message || e) };
      }
    }
    // Badge success only on a real code 0; no-cors sent = "check pin"
    const bg = out.background;
    if (bg && bg.status === 200 && bg.code === 0)
      return { status: 200, code: 0, detail: out };
    const sent = page && page.attempts &&
      page.attempts.some((a) => a.via === "page-nocors" && !a.error);
    if (sent) return { status: 0, code: "sent-unverified", detail: out };
    return { error: JSON.stringify(out).slice(0, 300), detail: out };
  }

  function tryPinInPage(item) {
    return new Promise((resolve) => {
      if (!item.pin_comment_id || !item.pin_room_id) return resolve(null);
      const id = item.id + "-pin";
      const timer = setTimeout(() => {
        window.removeEventListener("message", onMsg);
        resolve({ error: "pin timed out" });
      }, 8000);
      function onMsg(e) {
        if (e.source !== window || !e.data ||
            e.data.strawberryPinResult !== true || e.data.id !== id) return;
        clearTimeout(timer);
        window.removeEventListener("message", onMsg);
        resolve(e.data.result);
      }
      window.addEventListener("message", onMsg);
      window.postMessage({ strawberryPin: true, id,
                           commentId: item.pin_comment_id,
                           roomId: item.pin_room_id }, "*");
    });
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
        setBadge("Helper watching — waiting (v10)", "#2e7d32");
        return;
      }
      for (const item of items) {
        setBadge("Helper typing announcement…", "#1565c0");
        await typeAndSend(item.text);   // throws if chat box missing
        typedIds.add(item.id);          // never type the same one twice
        const pinResult = await tryPin(item);
        await api("/helper/ack", {
          method: "POST",
          body: JSON.stringify({ id: item.id, pin_result: pinResult }),
        }).catch(() => {});             // typedIds still guards duplicates
        if (pinResult) {
          const ok = pinResult.status === 200 && pinResult.code === 0;
          const maybe = pinResult.code === "sent-unverified";
          setBadge(ok ? "Helper pinned the gift (v10)"
                      : maybe ? "Helper pin sent — check the pin (v10)"
                      : "Helper pin refused: " +
                        (pinResult.error || pinResult.code ||
                         pinResult.status) + " (v10)",
                   ok ? "#2e7d32" : "#b58900");
          await sleep(15000);           // leave it up long enough to read
        }
        setBadge("Helper watching — waiting (v10)", "#2e7d32");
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

  // ------------------------------------------------------------- auto-join
  // She runs unattended: park this tab on Hades' profile, and when the
  // bot says he is live, jump into the live by herself. When it ends,
  // go back to waiting. PC stays on, user does not have to be awake.
  const LIVE_URL = "https://www.tiktok.com/@hadesgamingx/live";
  const WAIT_URL = "https://www.tiktok.com/@hadesgamingx";
  let lastNav = 0;
  async function autoJoin() {
    if (settings.paused || !settings.renderUrl || !settings.token) return;
    if (Date.now() - lastNav < 20000) return;  // let pages settle
    let status;
    try {
      status = await api("/helper/status");
    } catch (e) {
      return;  // bot unreachable (deploying?): try again next tick
    }
    if (status.live && !isLivePage()) {
      lastNav = Date.now();
      setBadge("Helper joining Hades' live… (v10)", "#1565c0");
      location.href = LIVE_URL;
    } else if (!status.live && isLivePage()) {
      lastNav = Date.now();
      setBadge("Helper waiting for Hades… (v10)", "#666");
      location.href = WAIT_URL;
    } else if (!status.live) {
      setBadge("Helper waiting for Hades… (v10)", "#666");
    }
  }
  setInterval(autoJoin, 15000);
  setTimeout(autoJoin, 3000);

  setInterval(poll, POLL_MS);
  poll();
})();
