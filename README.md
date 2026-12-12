# ZYNK Discord bot

Small bot that reads the same Neon database as the site: users can check
their remaining free-export quota (2 per 3-day window) inside Discord.

## Commands

- `!usage` (aliases: `!استخدامي`, `!كوتا`) — remaining free exports today.
  The user must first sign in on the site with Discord (that links their
  Discord account in the database).
- `!models` (alias: `!النماذج`) — list the ZYNK model lineup.
- `!helpme` (alias: `!مساعدة`) — show commands.

## Setup (5 minutes)

1. <https://discord.com/developers/applications> → New Application →
   Bot tab → copy the **token**.
2. In the same application: **Bot → Privileged Gateway Intents →
   enable `Message Content Intent`** (required for prefix commands like
   `!usage`; without it the bot crashes on login).
3. Invite it: OAuth2 URL Generator with scopes = `bot`,
   permissions = `68608` (View Channel + Send Messages + Read History).
4. Create the Neon project + run `../server/schema.sql` (see `../server/README.md`).
5. Set env vars and run locally:

```bash
pip install -r requirements.txt
DISCORD_TOKEN=... DATABASE_URL=postgresql://... python bot.py
```

## Deploy on Render (recommended)

The bot needs to stay online 24/7, so deploy it there:

1. Push **this folder's contents** as the root of a new GitHub repo
   (the folder already contains `render.yaml`, `Dockerfile`, `bot.py`).
2. Render Dashboard → **New → Blueprint** → connect that repo.
   Render reads `render.yaml` and creates the service.
   - Default in the blueprint: **Background Worker** (always on, ~$7/mo).
   - Free option: change `type: worker` → `type: web` and
     `plan: starter` → `plan: free` in `render.yaml` before applying.
     Free web services sleep when idle — ping
     `https://<your-service>.onrender.com/healthz` every ~14 minutes
     (e.g. UptimeRobot) to keep the bot awake.
3. When prompted (or later in Environment settings), set:
   - `DISCORD_TOKEN` — from step 1 above
   - `DATABASE_URL` — the Neon pooled connection string (same as the site's)
4. Deploy. The bot comes online in your server within a minute.
   Test with `!usage`.

> Run it anywhere long-lived made sense before; Render is just the
> always-on home. The bot only reads the database — it never writes.
