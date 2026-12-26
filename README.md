# 🍓 Strawberry Minion — TikTok Mod Bot (prototype)

A bot moderator for **@hadesgamingx's** TikTok LIVE, running as the spare
account **@strawberry.minion4** (which already has mod in his live).

She announces:
- ❤️ **Heart Me / Fan Club level-ups** — "🍓❤️ @fan just hit Heart Me level 25!"
- 💎 **Big gifts** — combos totaling **1,000 coins or more**, announced once
  when the combo ends with the final total: "🍓💎 @fan just sent Rose x30 — 3,000 coins!"

She types the announcement in chat herself, then tries to pin it.
Announcements queue up and each holds the pin slot for 20 seconds
(`PIN_SECONDS`) so they don't overwrite each other instantly.

## ⚠️ Honest status — read this first

This is a **local test prototype**. Nothing is deployed, and it starts in
**dry-run mode**: it watches and logs what it *would* post, but posts nothing.

| Piece | Status |
|---|---|
| Listening for gifts / combos | ✅ Documented in TikTokLive; combo logic unit-tested |
| Heart Me level-up event | ⚠️ Documented (`FANS_LEVEL_UPGRADE` barrage with exact level), but one tool reports it never arrives — badge-tracking fallback included; needs a real-live check |
| Posting chat as @strawberry.minion4 | ⚠️ Documented (`send_room_chat` via EulerStream + session cookies), **not yet tested by us**; HTTP 200 ≠ message visible until we see it echo back in chat |
| **Pinning the announcement** | ❌ **No documented method exists** in TikTokLive or EulerStream (only a notification that someone else pinned). The pin step is a stub that logs. Announcements will post in chat but will **not** pin until a pin method is found and tested |
| Joining the live room | ⚠️ On 2026-12-09 joining @hadesgamingx's room from our host failed: EulerStream signing returned 401 without an API key. A free EulerStream key (`SIGN_API_KEY`) is probably required |

This uses an **unofficial, reverse-engineered** library. There is no official
TikTok bot API. TikTok could flag the spare account — that's exactly why it
runs on @strawberry.minion4 and not anyone's main account. Keep announcements
rare (the 1K threshold helps); spamming chat can get an account suspended.

## 🆓 Free PC helper (added 2026-12-26)

Live test result: EulerStream `send_room_chat` returns **401 on the free
key** — sending chat is their paid add-on (~$100/mo). The user will not pay,
so announcements now go through a free Chrome extension on the user's PC
(`extension/`, setup in `README-HELPER.md`): when `HELPER_TOKEN` is set and
dry-run is off, the bot queues announcements (`helper_queue.py`, 2-minute
expiry, lease + ack so nothing double-posts) and serves them token-protected
at `/helper/pending` + `/helper/ack`; the extension, signed in as
@strawberry.minion4 in the live, types them into TikTok's web chat box.
Pinning remains manual in the app. Chat-box selectors are unverified until
the first live test with the helper.

## How it works

- `core.py` — pure logic, no TikTok imports: combo tracking (wait for
  `repeat_end`, announce final total once; idle-flush if the final frame
  never arrives), level tracking (barrage event + badge fallback),
  announcement queue with pin-slot hold.
- `sender.py` — **experimental** send/pin. Dry-run sender by default;
  real sender uses TikTokLive's documented `send_room_chat`; pin is a
  clearly-marked stub (see status table).
- `bot.py` — polls every 30s for @hadesgamingx going live, connects,
  wires gift/barrage/comment/pin events into the core, keep-alive HTTP
  server (HEAD + GET) for Render/UptimeRobot, same pattern as the
  Discord bots.
- `tests/test_core.py` — 13 unit tests with mocked events.

## Settings (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `TARGET_HANDLE` | `hadesgamingx` | whose live to watch |
| `BOT_HANDLE` | `strawberry.minion4` | the mod bot account |
| `GIFT_THRESHOLD` | `1000` | minimum combo total in coins to announce |
| `DRY_RUN` | `true` | `true` = log only, never post. Only set `false` at test stage 2+ |
| `PIN_SECONDS` | `20` | seconds each announcement holds the pin slot |
| `TIKTOK_SESSION_ID` | — (secret) | `sessionid` cookie for @strawberry.minion4 |
| `TIKTOK_TARGET_IDC` | — (secret-ish) | `tt-target-idc` cookie for @strawberry.minion4 |
| `SIGN_API_KEY` | — (secret) | free EulerStream API key (`EULER_API_KEY` also accepted) |
| `PORT` | — | set by Render; starts the keep-alive server |

**Secrets rule (same as the Discord bots):** values are pasted by you into
Render's dashboard yourself. Never put them in code, in this repo, or in chat.
A TikTok session ID is full access to that account — treat it like a password.
Note: when sending, the session ID is passed to EulerStream (the signing/chat
provider); their docs say they don't store it, but you should know it goes there.

## Setup steps (when you're ready — nothing here is done yet)

1. **Get a free EulerStream API key** (probably needed just to join the room):
   sign up at eulerstream.com → Dashboard → API Keys → Create. Keep the key
   for step 4; don't send it in chat.
2. **Get @strawberry.minion4's session cookies** (only needed from test
   stage 2, when she actually posts):
   - On a computer, open tiktok.com in Chrome and log in **as
     @strawberry.minion4** (not your main account).
   - Press `F12` → **Application** tab → **Cookies** → `https://www.tiktok.com`.
   - Copy the value of **`sessionid`** and the value of **`tt-target-idc`**.
   - Don't send these to anyone or paste them in chat — they go straight
     into Render in step 4. (Logging out of that browser session can kill
     the cookie; if posting stops working later, repeat this step.)
3. **Create the GitHub repo + Render service** (same as the other bots):
   public repo, Render free web service from `render.yaml`, manual deploy.
   `DRY_RUN` stays `true`.
4. **Paste secrets into Render** → your service → Environment:
   `SIGN_API_KEY`, and later `TIKTOK_SESSION_ID` + `TIKTOK_TARGET_IDC`.
   Save, then Manual Deploy → Deploy latest commit.
5. **UptimeRobot monitor** (5-minute ping, like the other bots) pointing at
   the Render URL so the free service doesn't sleep. The keep-alive answers
   both HEAD and GET.

## Test plan — one stage at a time, don't skip

**Stage 1 — Dry-run listen (safe, do this first).**
Deploy with `DRY_RUN=true` while @hadesgamingx is live. Watch Render logs:
- Does it connect at all? (If signing/401 errors: the EulerStream key is
  missing or wrong.)
- Do gift combos log `[dry-run] would post...` with correct final totals?
- When someone levels up their Heart Me, does a
  `fan level upgrade barrage` line appear with the exact level? If not,
  does the badge fallback catch it on their next chat/gift?
- Nothing posts in chat during this stage. That's correct.

**Stage 2 — One test chat message.**
With Hades' okay, during a live: set `DRY_RUN=false` (cookies must be in
Render first), deploy, and watch for the first real announcement. Success =
the message is **visible in chat** and the log shows
`own message seen in chat`. If the log shows a response but no visible
message, TikTok silently dropped it — stop and debug before continuing.

**Stage 3 — Pin test.**
Pinning is the unknown. First confirm manually: as mod, pin one of
Strawberry Minion's messages by hand in the app — that proves the account
*can* pin. Automating that pin needs a method that isn't documented
anywhere we found; that's a separate research/experiment step, and until
it works, announcements post in chat unpinned. The bot already logs
`room pin event` lines so we'll see exactly what a successful pin emits.

**Stage 4 — Live announcements.**
Only after stages 1–2 pass (and 3 if pinning gets solved): leave
`DRY_RUN=false`, keep the 1K threshold, and watch the first few lives for
spam, wrong totals, or missed level-ups.

## Run the tests

```
python -m unittest discover tests -v
```

## Sources (researched 2026-12-26)

- Gift streaks/combos (`repeat_count`, `repeat_end`, `streaking`,
  `diamond_count`): https://ttl.docs.isaackogan.com/guides/gifts/ and
  https://ttl.docs.isaackogan.com/events/gifts-and-goals/
- Fan level barrage (`FANS_LEVEL_UPGRADE`, `fans_level_param.current_grade`):
  https://ttl.docs.isaackogan.com/events/subscriptions-and-fans/
- Room pin notification only (`RoomPinEvent`, no pin method):
  https://ttl.docs.isaackogan.com/events/room-and-display/
- Sending chat (`send_room_chat`, session cookies, allowlist):
  https://ttl.docs.isaackogan.com/guides/send-chat/
- Authentication / where the session goes / risks:
  https://ttl.docs.isaackogan.com/configuration/authentication/
- Signing + `SIGN_API_KEY` (EulerStream):
  https://ttl.docs.isaackogan.com/configuration/signing/ and
  https://ttl.docs.isaackogan.com/configuration/environment/
- EulerStream chat endpoint (200 = ack, delivery unconfirmed; moderation
  group = kicks/bans/mutes, no pin):
  https://www.eulerstream.com/docs/api/tiktok-live-rooms
- Fan Club levels 1–50, badge on messages/gifts, no separate level-up
  event received by that tool: https://tikyline.com/en/guides/fan-club-tiktok
- Library version coded against: TikTokLive 7.0.1 (PyPI latest at research
  time), API surface verified locally (send_room_chat, set_session,
  fans_club_info.fans_level, member_level badge).
