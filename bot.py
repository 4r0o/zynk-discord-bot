"""ZYNK Discord bot — quota lookups against the same Neon database as the site.

Setup:
  1. Create a Discord application (discord.com/developers/applications),
     enable the Bot, copy its token.
  2. Invite it to your server (OAuth2 URL generator: scopes=bot, permissions=0).
  3. Set env vars: DISCORD_TOKEN, DATABASE_URL (same Neon DB as the site).
  4. pip install -r requirements.txt && python bot.py

Commands:
  !code     — your one ZYNK Colab access code (members only)
  !usage    — your remaining free exports today (must have signed in on the site)
  !models   — list ZYNK models
  !help     — show help
"""

import os
import secrets
import string

import discord
import psycopg2
from aiohttp import web
from discord.ext import commands

QUOTA_WINDOW_DAYS = 3

TOKEN = os.environ.get("DISCORD_TOKEN", "")
DATABASE_URL = os.environ.get("DATABASE_URL", "")
GUILD_ID = int(os.environ.get("ZYNK_GUILD_ID", "1550044448229167136"))
UNLIMITED_DISCORD_IDS = {
    item.strip()
    for item in os.environ.get("ZYNK_UNLIMITED_USER_IDS", "").split(",")
    if item.strip()
}

intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents)

MODELS = [
    ("Proteus", "MAX — balanced adaptive detail (default)"),
    ("Iris", "DETAIL — strongest detail recovery"),
    ("Artemis", "CLEAN — heavy denoise/deblock for re-compressed clips"),
    ("Gaia", "FAST — light and battery-friendly"),
    ("Apollo", "SMOOTH — strongest temporal stabiliser (anti-flicker)"),
    ("Chronos", "SAFE — cautious, leaves fast motion alone"),
    ("RIFE", "LITE — cheapest temporal cleanup"),
]


async def in_required_guild(ctx) -> bool:
    """The person invoking must currently be a member of the required server."""
    guild = bot.get_guild(GUILD_ID)
    if guild is None:
        try:
            guild = await bot.fetch_guild(GUILD_ID)
        except discord.HTTPException:
            return False
    try:
        await guild.fetch_member(ctx.author.id)
        return True
    except discord.NotFound:
        return False
    except discord.HTTPException:
        return False


@bot.check
async def only_members_of_required_guild(ctx):
    if await in_required_guild(ctx):
        return True
    await ctx.send(
        "هذا الأمر لأعضاء سيرفر ZYNK فقط. "
        "لازم تكون عضواً بالسيرفر المحدد لتستخدم البوت."
    )
    return False


def current_period_start():
    """UTC start of the shared 3-day quota window."""
    from datetime import date, datetime, timedelta, timezone

    epoch_day = (datetime.now(timezone.utc).date() - date(1970, 1, 1)).days
    start_day = epoch_day - (epoch_day % QUOTA_WINDOW_DAYS)
    return date(1970, 1, 1) + timedelta(days=start_day)


def remaining_today(discord_user_id: str):
    """Returns (limit, used) for the current period, or None if unlinked."""
    if not DATABASE_URL:
        return None
    conn = psycopg2.connect(DATABASE_URL)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id FROM users WHERE discord_id = %s",
                (str(discord_user_id),),
            )
            row = cur.fetchone()
            if not row:
                return None
            if str(discord_user_id) in UNLIMITED_DISCORD_IDS:
                return ("unlimited", 0)
            user_id = row[0]
            cur.execute(
                "SELECT count FROM quota_usage "
                "WHERE subject_key = %s AND day = %s",
                ("u:" + user_id, current_period_start()),
            )
            used_row = cur.fetchone()
            used = int(used_row[0]) if used_row else 0
            return (2, used)
    finally:
        conn.close()


@bot.command(name="usage", aliases=["استخدامي", "كوتا"])
async def usage(ctx):
    try:
        res = remaining_today(ctx.author.id)
    except Exception:
        await ctx.send("قاعدة البيانات غير متاحة حالياً — جرّب بعد قليل.")
        return
    if res == ("unlimited", 0):
        await ctx.send("متبقّي لك: **غير محدود**. التصديرات ما تحسب عليك.")
        return
    if res is None:
        await ctx.send(
            "ما عندك حساب مرتبط بعد. سجّل دخولك بالموقع بحساب ديسكورد "
            "ثم جرّب `!usage` مرة ثانية."
        )
        return
    limit, used = res
    await ctx.send(f"متبقّي لك: **{max(0, limit - used)}/{limit}** تصديرات مجانية في كل 3 أيام.")


@bot.command(name="models", aliases=["النماذج"])
async def models(ctx):
    lines = "\n".join(f"**{name}** — {desc}" for name, desc in MODELS)
    await ctx.send("نماذج ZYNK:\n" + lines)


_CODE_ALPHABET = string.ascii_uppercase + string.digits
_CODE_ALPHABET = _CODE_ALPHABET.translate(str.maketrans("", "", "O0I1L"))  # no ambiguous chars


def mint_code(discord_id: str):
    """Issue (or recall) the member's ONE code. Guild membership is already checked by bot.check."""
    if not DATABASE_URL:
        return None, "no_db"
    conn = psycopg2.connect(DATABASE_URL)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT code, revoked FROM access_codes WHERE discord_id = %s", (str(discord_id),))
            row = cur.fetchone()
            if row:
                return (None if row[1] else row[0]), ("revoked" if row[1] else None)
            code = "ZYNK-" + "".join(secrets.choice(_CODE_ALPHABET) for _ in range(10))
            cur.execute(
                "INSERT INTO access_codes (code, discord_id) VALUES (%s, %s) "
                "ON CONFLICT (discord_id) DO NOTHING",
                (code, str(discord_id)),
            )
            conn.commit()
            cur.execute("SELECT code, revoked FROM access_codes WHERE discord_id = %s", (str(discord_id),))
            row = cur.fetchone()
            return (None if row and row[1] else (row[0] if row else code)), None
    finally:
        conn.close()


@bot.command(name="code", aliases=["كود", "الوصول"])
async def code(ctx):
    try:
        value, err = mint_code(ctx.author.id)
    except Exception:
        await ctx.send("قاعدة البيانات غير متاحة حالياً — جرّب بعد قليل.")
        return
    if err == "no_db":
        await ctx.send("الكود غير مفعّل بعد — تواصل مع الإدارة.")
        return
    if err == "revoked":
        await ctx.send("كودك موقوف — تواصل مع الإدارة.")
        return
    message = f"كود ZYNK الخاص بك:\n```{value}```\nالصقه في كولاب ZYNK (حقل Access Code)."
    try:
        await ctx.author.send(message)
        await ctx.send("أرسلت لك كودك في رسالة خاصة.")
    except discord.Forbidden:
        await ctx.send(f"كودك: `{value}` (فعّل الرسائل الخاصة من إعدادات السيرفر).")


@bot.command(name="helpme", aliases=["مساعدة"])
async def helpme(ctx):
    await ctx.send(
        "ZYNK Bot — أوامر: `!code` (كود الكولاب) • `!usage` (متبقّي كل 3 أيام) • `!models` (النماذج) • `!helpme`"
    )


@bot.event
async def on_ready():
    print(f"Logged in as {bot.user} — serving {len(bot.guilds)} guild(s)", flush=True)
    # Render web services need an HTTP listener on $PORT; workers ignore this.
    if os.environ.get("PORT") and not getattr(bot, "_health_started", False):
        bot._health_started = True

        async def _health(_request):
            return web.Response(text="ok")

        app = web.Application()
        app.router.add_get("/healthz", _health)
        app.router.add_get("/", _health)
        runner = web.AppRunner(app)
        await runner.setup()
        await web.TCPSite(runner, "0.0.0.0", int(os.environ["PORT"])).start()
        print(f"health server on port {os.environ['PORT']}", flush=True)


if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit("Set DISCORD_TOKEN env var first (see README.md).")
    try:
        bot.run(TOKEN)
    except discord.errors.PrivilegedIntentsRequired:
        print("Privileged intent مفقود: فعّل Message Content Intent من")
        print("discord.com/developers/applications ← Bot ← Privileged Gateway Intents")
        raise
