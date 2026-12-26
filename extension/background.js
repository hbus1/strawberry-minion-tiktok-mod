// Strawberry Minion Helper — background worker.
// Keeps the PC awake while Chrome is open so she can work unattended
// (user does not have to be awake; the PC just stays on).
try {
  chrome.power.requestKeepAwake("system");
} catch (e) {
  // Older Chrome without the power API: helper still works while awake.
}
