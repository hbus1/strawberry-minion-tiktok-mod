# 🍓 Strawberry Minion Helper — free way for her to talk

EulerStream wants money before she can post. This helper is free instead:
your PC does the talking. The bot on Render still spots the level-ups and
big gifts. It hands each announcement to a little Chrome helper on your PC,
and the helper types it into the chat box like a person would.

**Two things to know first:**

- Your PC must be on, with the live open in Chrome, while Hades is live.
  If the PC or tab is closed, she just stays quiet. Nothing breaks.
- Pinning is still done by hand in the app. She posts, a human pins.

## One-time setup

### 1. Make up a token

Invent a password-like token. Long and random is best, like
`strawberry-7f3k9-lemon-42`. You will paste the **same** token in two
places: Render, and the helper. Never send it in chat to anyone.

### 2. Put the token in Render

1. Open your Render dashboard and click **strawberry-minion-tiktok-mod**.
2. Click **Environment** on the left.
3. Click **+ Add variable**.
4. Name box: type `HELPER_TOKEN`
5. Value box: paste your token.
6. Click **Save, rebuild, and deploy**.
7. Wait until it says **Live**.

### 3. Put the helper in Chrome

1. Unzip `strawberry-helper-extension.zip` somewhere you will keep it,
   like your Desktop. Do not delete the folder after — Chrome needs it.
2. Open Chrome. In the address bar type `chrome://extensions` and press
   Enter.
3. Top right: turn **Developer mode** on.
4. Click **Load unpacked**.
5. Pick the unzipped **extension** folder. Click **Select folder**.
6. You should see **Strawberry Minion Helper** in the list.
7. Click the puzzle-piece icon in Chrome's toolbar, then the pin next to
   **Strawberry Minion Helper** so its icon stays visible.

### 4. Tell the helper where the bot is

1. Click the 🍓 helper icon in Chrome's toolbar.
2. Top box: paste the bot address:
   `https://strawberry-minion-tiktok-mod.onrender.com`
3. Second box: paste the same token from step 1.
4. Click **Save**.

## Every live

1. In Chrome, sign in to TikTok as **@strawberry.minion4**.
   (Use a separate Chrome profile if your own account is signed in.)
2. Open Hades' live and leave that tab open. Keep the chat visible.
3. Look at the bottom-left corner. A green badge should say
   **🍓 Helper watching — waiting**. That means she is ready.
4. When a level-up or a 1,000+ coin gift happens, she types the
   announcement herself. Pin it by hand in the app if you want it pinned.

Badge colors:

- **Green** — watching, ready.
- **Blue** — typing an announcement right now.
- **Yellow** — paused, or the URL/token is not filled in yet.
- **Red** — a problem. The badge says what. Most common: chat box not
  found (chat closed, or not signed in as her), or "bot said 401"
  (the token in the helper does not match the token in Render).

To stop her typing for a while: click the 🍓 icon and tick
**Pause helper**. Untick it to start again.

## Safety notes

- The helper only ever types announcements from your bot's queue.
  Nothing else, ever.
- Announcements older than 2 minutes are thrown away by the bot, so she
  never posts something stale late.
- The token is the lock on the queue. Anyone with it could queue fake
  announcements, so keep it to yourself, like a password.
