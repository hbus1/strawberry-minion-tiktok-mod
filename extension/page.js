// Strawberry Minion Helper — page (MAIN world) script.
// Pin attempts, bundled so one install tries every route (user is
// tired of reinstalls, 2026-12-26):
//  1. fetch to webcast host, no-cors + text/plain: TikTok's signer
//     hooks fetch and stamps it; response is opaque, so success is
//     judged by the room pin event / eyes, not the reply.
//  2. Ask TikTok's own signer (byted_acrawler) to stamp the URL,
//     hand the signed URL back for the background worker to send.
// Earlier failures: plain fetch returned undefined, XHR CORS error,
// background unsigned = 10013 "Url does not match", www host = HTML.
(() => {
  "use strict";
  if (window.__strawberryPin) return;
  window.__strawberryPin = true;
  try { performance.setResourceTimingBufferSize(2000); } catch {}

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
    const payload = JSON.stringify({
      comment_id: commentId, action_type: 1, room_id: roomId,
    });
    const attempts = [];

    // Route 1: no-cors fetch (signer stamps it, reply unreadable)
    try {
      const res = await fetch(url, {
        method: "POST", mode: "no-cors", credentials: "include",
        headers: { "content-type": "text/plain" }, body: payload,
      });
      attempts.push({ via: "page-nocors",
                      status: res ? res.status : null,
                      type: res ? res.type : null });
    } catch (e) {
      attempts.push({ via: "page-nocors",
                      error: String(e && e.message || e) });
    }

    // Route 2: get a signed URL for the background worker
    let signedUrl = null, signer = null;
    try {
      const ac = window.byted_acrawler;
      if (ac && ac.frontierSign) {
        const out = ac.frontierSign(url);
        signer = "frontierSign";
        if (typeof out === "string") signedUrl = out;
        else if (out && out["X-Bogus"])
          signedUrl = url + "&X-Bogus=" + out["X-Bogus"];
        else if (out && out.url) signedUrl = out.url;
      }
    } catch (e) {
      attempts.push({ via: "signer",
                      error: String(e && e.message || e) });
    }
    return { attempts, signedUrl, signer,
             hasSigner: !!(window.byted_acrawler &&
                           window.byted_acrawler.frontierSign) };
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
