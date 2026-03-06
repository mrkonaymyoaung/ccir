#!/usr/bin/env python3
"""
CEIR IMEI Checker Telegram Bot
Myanmar PTD - ceir.gov.mm
"""

import asyncio
import hashlib
import base64
import json
import re
import logging
import httpx
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes

# ── CONFIG ────────────────────────────────────────────
BOT_TOKEN = "8799353803:AAGwerLX7Q5vDMs1Rz6Zc-DBc9k9igOSwgo"   # ← BotFather ကနေ ရတဲ့ token ထည့်ပါ
CEIR_BASE = "https://www.ceir.gov.mm/openapi"
# ──────────────────────────────────────────────────────

logging.basicConfig(
    format="%(asctime)s [%(levelname)s] %(message)s",
    level=logging.INFO
)
log = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════
#  ALTCHA SOLVER  (SHA-256 Proof-of-Work)
# ═══════════════════════════════════════════════════════

def sha256hex(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def solve_altcha(challenge: dict) -> str:
    """Solve ALTCHA proof-of-work challenge and return base64 token."""
    max_n = challenge.get("maxnumber", 1_000_000)
    salt  = challenge["salt"]
    target = challenge["challenge"]

    for n in range(max_n + 1):
        if sha256hex(salt + str(n)) == target:
            payload = {
                "algorithm": challenge["algorithm"],
                "challenge": challenge["challenge"],
                "number":    n,
                "salt":      challenge["salt"],
                "signature": challenge["signature"],
                "took":      0,
            }
            return base64.b64encode(json.dumps(payload).encode()).decode()

    raise ValueError("Could not solve ALTCHA challenge")


async def get_altcha_token() -> str:
    """Fetch challenge from CEIR and solve it."""
    headers = {
        "Accept":     "application/json",
        "Referer":    "https://www.ceir.gov.mm/check-status",
        "User-Agent": "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36",
    }
    async with httpx.AsyncClient(timeout=30) as client:
        res = await client.get(f"{CEIR_BASE}/API/Auth/altcha/altcha", headers=headers)
        res.raise_for_status()
        challenge = res.json()

    # Solve in executor so it doesn't block event loop
    token = await asyncio.get_event_loop().run_in_executor(None, solve_altcha, challenge)
    return token


# ═══════════════════════════════════════════════════════
#  CEIR API
# ═══════════════════════════════════════════════════════

async def check_imei(imei: str, token: str) -> dict:
    url = f"{CEIR_BASE}/API/IMEI/Verify?altcha={token}"
    headers = {
        "Accept":       "application/json, text/plain, */*",
        "Content-Type": "application/json",
        "Referer":      "https://www.ceir.gov.mm/check-status",
        "User-Agent":   "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36",
    }
    async with httpx.AsyncClient(timeout=30) as client:
        res = await client.post(url, json=[imei], headers=headers)
        res.raise_for_status()
        data = res.json()

    d = data[0] if isinstance(data, list) and data else (
        data.get("data") or data.get("result") or data
    )
    if not d:
        return {"imei": imei, "paymentState": "NO DATA", "blockState": "NO DATA", "valid": None}

    return {
        "imei":         imei,
        "paymentState": d.get("paymentState") or d.get("payment_state") or d.get("payment") or "UNKNOWN",
        "blockState":   d.get("blockState")   or d.get("block_state")   or d.get("status")  or "UNKNOWN",
        "valid":        d.get("isValid")  if d.get("isValid")  is not None else
                        d.get("is_valid") if d.get("is_valid") is not None else
                        d.get("valid"),
    }


# ═══════════════════════════════════════════════════════
#  FORMAT HELPERS
# ═══════════════════════════════════════════════════════

def payment_label(s: str) -> str:
    u = (s or "").upper()
    if u == "PAID":      return "✅ PAID"
    if "ACCUM" in u:     return "⚠️ ACCUPULATION"
    if u == "UNPAID":    return "❌ UNPAID"
    return f"❓ {s}"

def block_label(s: str) -> str:
    u = (s or "").upper()
    if u == "UNBLOCKED": return "🟢 UNBLOCKED"
    if u == "BLOCKED":   return "🔴 BLOCKED"
    return f"⚪ {s}"

def valid_label(v) -> str:
    if v is True:  return "✅ TRUE"
    if v is False: return "❌ FALSE"
    return "❓ –"

def fmt_result(r: dict, idx: int = None) -> str:
    prefix = f"*#{idx}*  " if idx else ""
    return (
        f"{prefix}`{r['imei']}`\n"
        f"  💳 Payment : {payment_label(r['paymentState'])}\n"
        f"  📵 Block   : {block_label(r['blockState'])}\n"
        f"  ✔️  Valid   : {valid_label(r['valid'])}\n"
    )


# ═══════════════════════════════════════════════════════
#  HANDLERS
# ═══════════════════════════════════════════════════════

async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📡 *CEIR IMEI Checker Bot*\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "Myanmar PTD CEIR System\n\n"
        "*အသုံးပြုနည်း:*\n"
        "• IMEI တစ်ခု တိုက်ရိုက် ပို့ပါ\n"
        "  `860572077943444`\n\n"
        "• IMEI အများ တစ်ကြောင်းချင်း\n"
        "  `860572077943444`\n"
        "  `354123456789012`\n\n"
        "• `/check 860572077943444`\n\n"
        "/help — အသေးစိတ်ကြည့်ရန်",
        parse_mode="Markdown"
    )


async def cmd_help(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📖 *Help — Result ဖတ်နည်း*\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "*Payment State:*\n"
        "✅ PAID — ပေးချေပြီး\n"
        "❌ UNPAID — မပေးချေရသေး\n"
        "⚠️ ACCUPULATION — စုဆောင်းနေဆဲ\n\n"
        "*Block State:*\n"
        "🟢 UNBLOCKED — သုံးလို့ရ\n"
        "🔴 BLOCKED — ပိတ်ထားပြီ\n\n"
        "*Valid:*\n"
        "✅ TRUE — တရားဝင် IMEI\n"
        "❌ FALSE — မမှန်သော IMEI\n\n"
        "⚙️ Max 10 IMEIs per batch",
        parse_mode="Markdown"
    )


async def cmd_check(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not ctx.args:
        await update.message.reply_text(
            "Usage: `/check 860572077943444`", parse_mode="Markdown"
        )
        return
    await process_imeis(update, [ctx.args[0].strip()])


async def msg_handler(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    imeis = re.findall(r'\b\d{14,16}\b', text)
    if not imeis:
        await update.message.reply_text(
            "❓ IMEI မတွေ့ပါ။\n14–16 digit IMEI ပို့ပါ။\nExample: `860572077943444`",
            parse_mode="Markdown"
        )
        return
    await process_imeis(update, imeis[:10])


async def process_imeis(update: Update, imeis: list):
    msg = await update.message.reply_text("⏳ စစ်ဆေးနေသည်...")
    results = []

    for i, imei in enumerate(imeis):
        try:
            await msg.edit_text(f"🔐 ALTCHA solving... ({i+1}/{len(imeis)})")
            token = await get_altcha_token()

            await msg.edit_text(
                f"🔍 Checking `{imei}`... ({i+1}/{len(imeis)})",
                parse_mode="Markdown"
            )
            result = await check_imei(imei, token)

        except Exception as e:
            log.error(f"Error for {imei}: {e}")
            result = {
                "imei": imei,
                "paymentState": "ERROR",
                "blockState": "ERROR",
                "valid": None
            }

        results.append(result)

    # Build reply message
    lines = ["📊 *CEIR Check Results*\n━━━━━━━━━━━━━━━━━━━━\n"]
    for i, r in enumerate(results):
        lines.append(fmt_result(r, i+1 if len(results) > 1 else None))

    if len(results) > 1:
        ok      = sum(1 for r in results if (r.get("blockState","")).upper() == "UNBLOCKED")
        blocked = sum(1 for r in results if (r.get("blockState","")).upper() == "BLOCKED")
        lines.append(f"━━━━━━━━━━━━━━━━━━━━\n🟢 {ok} OK  🔴 {blocked} Blocked  📦 {len(results)} Total")

    await msg.edit_text("\n".join(lines), parse_mode="Markdown")


# ═══════════════════════════════════════════════════════
#  MAIN
# ═══════════════════════════════════════════════════════

def main():
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help",  cmd_help))
    app.add_handler(CommandHandler("check", cmd_check))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, msg_handler))
    log.info("🤖 CEIR Bot started...")
    app.run_polling(drop_pending_updates=True)

if __name__ == "__main__":
    main()
