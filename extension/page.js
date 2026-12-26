// Strawberry Minion Helper — page (MAIN world) script.
// TikTok's own fetch wrapper signs requests made from the page, so the
// pin call has to run here, not in the isolated content script.
// Endpoint found in Streamerz's open-source code (2026-12-26): they warn
// it is unofficial/unverified and TikTok may reject it. Pinning in the
// web UI does not exist; this is the experiment.
(() => {
  "use strict";
  if (window.__strawberryPin) return;
  window.__strawberryPin = true;
  try { performance.setResourceTimingBufferSize(2000); } catch {}

  // The page's own requests carry device_id/aid/etc. Reuse the newest
  // webcast request's params, like Streamerz does.
  function commonParams() {
    const urls = performance.getEntriesByType("resource")
      .map((e) => e.name)
      .filter((u) => /^https:\/\/([a-z0-9-]+\.)*tiktok\.com\//.test(u) &&
                     u.includes("device_id=") && u.includes("aid="));
    const best = urls.filter((u) =>
      /^https:\/\/webcast[a-z0-9.-]*\.tiktok\.com\//.test(u)).pop() ||
      urls.pop();
    if (!best) return null;
    const params = Object.fromEntries(new URL(best).searchParams);
    if (!params.verifyFp) {
      const fp = document.cookie.match(/(?:^|; )s_v_web_id=([^;]+)/);
      if (fp) params.verifyFp = fp[1];
    }
    return params;
  }

  async function pin(commentId, roomId) {
    const params = commonParams();
    if (!params) throw new Error("no page params yet");
    delete params.room_id;
    params.room_id = roomId;
    const query = Object.keys(params).sort()
      .map((k) => k + "=" + encodeURIComponent(params[k])).join("&");
    const url = "https://webcast.tiktok.com/webcast/room/pin_comment/?" +
                query;
    const res = await fetch(url, {
      method: "POST",
      credentials: "include",
      headers: { "content-type": "application/json; charset=UTF-8" },
      body: JSON.stringify({
        comment_id: commentId, action_type: 1, room_id: roomId,
      }),
    });
    const body = await res.text();
    let code = null;
    try { code = JSON.parse(body).status_code; } catch {}
    return { status: res.status, code, body: body.slice(0, 200) };
  }

  window.addEventListener("message", async (e) => {
    if (e.source !== window || !e.data || e.data.strawberryPin !== true)
      return;
    let result;
    try {
      result = await pin(String(e.data.commentId || ""),
                         String(e.data.roomId || ""));
    } catch (err) {
      result = { error: String(err && err.message || err) };
    }
    window.postMessage(
      { strawberryPinResult: true, id: e.data.id, result }, "*");
  });
})();
