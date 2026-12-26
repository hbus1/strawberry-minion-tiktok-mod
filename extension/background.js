// Strawberry Minion Helper — background worker.
// Keeps the PC awake while Chrome is open so she can work unattended
// (user does not have to be awake; the PC just stays on).
try {
  chrome.power.requestKeepAwake("system");
} catch (e) {
  // Older Chrome without the power API: helper still works while awake.
}

// Pin attempt from the extension itself. In-page fetch/XHR to
// webcast.tiktok.com got swallowed / CORS-blocked (2026-12-26);
// the background worker has host permission, so no CORS, and sends
// her TikTok cookies. Signing params ride in the query string.
chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (!msg || msg.strawberryPinBg !== true) return;
  (async () => {
    try {
      const res = await fetch(msg.url, {
        method: "POST",
        credentials: "include",
        headers: { "content-type": "application/json; charset=UTF-8" },
        body: JSON.stringify({
          comment_id: msg.commentId, action_type: 1, room_id: msg.roomId,
        }),
      });
      const body = await res.text();
      let code = null;
      try { code = JSON.parse(body).status_code; } catch (e) {}
      sendResponse({ status: res.status, code, via: "background",
                     body: body.slice(0, 200) });
    } catch (err) {
      sendResponse({ error: "background: " +
                     String(err && err.message || err) });
    }
  })();
  return true;  // async response
});
