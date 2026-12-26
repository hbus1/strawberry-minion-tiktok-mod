// Popup: save the bot URL + helper token, and the pause toggle.
// Stored only in this browser (chrome.storage.local), never sent anywhere
// except as the token header to your own bot.
const $ = (id) => document.getElementById(id);

chrome.storage.local.get(["renderUrl", "token", "paused"]).then((got) => {
  $("url").value = got.renderUrl || "";
  $("token").value = got.token || "";
  $("paused").checked = !!got.paused;
});

$("save").addEventListener("click", async () => {
  const renderUrl = $("url").value.trim().replace(/\/+$/, "");
  const token = $("token").value.trim();
  await chrome.storage.local.set({ renderUrl, token });
  $("status").textContent = renderUrl && token
    ? "Saved. Open Hades' live and look for the green 🍓 badge."
    : "Saved, but both boxes need filling in.";
});

$("paused").addEventListener("change", async () => {
  await chrome.storage.local.set({ paused: $("paused").checked });
  $("status").textContent = $("paused").checked
    ? "Paused — she will not type."
    : "Unpaused — she will type announcements again.";
});
