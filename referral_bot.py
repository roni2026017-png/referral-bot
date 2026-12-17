import logging
import sqlite3

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    ChatMemberHandler,
    CommandHandler,
    ContextTypes,
)

# ================= সেটিংস (এগুলো বদলান) =================
BOT_TOKEN = "9288265111:AAEuAfMBeHo4CHgSYJHxLUCCnHcgMympyd8"        # @BotFather থেকে পাওয়া টোকেন
CHANNEL_ID = -1003697938812         # আপনার চ্যানেলের আইডি (-100 দিয়ে শুরু)
ADMIN_ID = 8446155009                # আপনার নিজের টেলিগ্রাম ইউজার আইডি
POINTS_PER_REFERRAL = 1             # প্রতি জয়েনে কত পয়েন্ট
MIN_REDEEM = 10                     # রিডিম করতে সর্বনিম্ন পয়েন্ট
# ========================================================

logging.basicConfig(level=logging.INFO)
db = sqlite3.connect("bot.db", check_same_thread=False)
db.executescript(
    """
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    name TEXT,
    points INTEGER DEFAULT 0,
    invite_link TEXT
);
CREATE TABLE IF NOT EXISTS referrals (
    joined_id INTEGER PRIMARY KEY,   -- একজন একবারই গণনা হবে
    referrer_id INTEGER,
    active INTEGER DEFAULT 1
);
"""
)
db.commit()


def ensure_user(user):
    db.execute(
        "INSERT OR IGNORE INTO users (user_id, name) VALUES (?, ?)",
        (user.id, user.full_name),
    )
    db.commit()


def get_points(uid):
    row = db.execute("SELECT points FROM users WHERE user_id=?", (uid,)).fetchone()
    return row[0] if row else 0


def add_points(uid, n):
    db.execute("UPDATE users SET points = MAX(points + ?, 0) WHERE user_id=?", (n, uid))
    db.commit()


def menu():
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("🔗 রেফার", callback_data="refer")],
            [
                InlineKeyboardButton("⭐ আমার পয়েন্ট", callback_data="points"),
                InlineKeyboardButton("🏆 লিডারবোর্ড", callback_data="board"),
            ],
            [InlineKeyboardButton("🎁 পুরস্কার নিন", callback_data="redeem")],
        ]
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    ensure_user(update.effective_user)
    await update.message.reply_text(
        "স্বাগতম! বন্ধুদের রেফার করে পয়েন্ট জিতুন 👇", reply_markup=menu()
    )


async def get_or_create_link(context, user):
    row = db.execute(
        "SELECT invite_link FROM users WHERE user_id=?", (user.id,)
    ).fetchone()
    if row and row[0]:
        return row[0]
    link = await context.bot.create_chat_invite_link(
        chat_id=CHANNEL_ID, name=str(user.id)[:32]
    )
    db.execute(
        "UPDATE users SET invite_link=? WHERE user_id=?", (link.invite_link, user.id)
    )
    db.commit()
    return link.invite_link


async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    user = q.from_user
    ensure_user(user)
    data = q.data

    # ---- অ্যাডমিন অ্যাপ্রুভ/রিজেক্ট ----
    if data.startswith(("ok:", "no:")):
        if user.id != ADMIN_ID:
            await q.answer("শুধু অ্যাডমিন", show_alert=True)
            return
        action, uid, pts = data.split(":")
        uid, pts = int(uid), int(pts)
        if action == "ok":
            if get_points(uid) < pts:
                await q.answer("ইউজারের পয়েন্ট কম", show_alert=True)
                return
            add_points(uid, -pts)
            await context.bot.send_message(uid, f"✅ আপনার {pts} পয়েন্টের রিডিম অনুমোদিত হয়েছে।")
            await q.edit_message_text(q.message.text + "\n\n✅ অনুমোদিত")
        else:
            await context.bot.send_message(uid, "❌ আপনার রিডিম রিকোয়েস্ট বাতিল হয়েছে।")
            await q.edit_message_text(q.message.text + "\n\n❌ বাতিল")
        await q.answer()
        return

    await q.answer()

    if data == "refer":
        link = await get_or_create_link(context, user)
        await q.message.reply_text(
            f"🔗 আপনার রেফার লিংক:\n{link}\n\n"
            f"এই লিংক দিয়ে কেউ চ্যানেলে জয়েন করলে আপনি {POINTS_PER_REFERRAL} পয়েন্ট পাবেন।"
        )

    elif data == "points":
        count = db.execute(
            "SELECT COUNT(*) FROM referrals WHERE referrer_id=? AND active=1", (user.id,)
        ).fetchone()[0]
        await q.message.reply_text(
            f"⭐ আপনার পয়েন্ট: {get_points(user.id)}\n👥 সফল রেফার: {count}"
        )

    elif data == "board":
        rows = db.execute(
            "SELECT name, points FROM users ORDER BY points DESC LIMIT 10"
        ).fetchall()
        text = "🏆 সেরা ১০ রেফারার:\n\n" + "\n".join(
            f"{i}. {n} — {p}" for i, (n, p) in enumerate(rows, 1)
        )
        await q.message.reply_text(text)

    elif data == "redeem":
        pts = get_points(user.id)
        if pts < MIN_REDEEM:
            await q.message.reply_text(
                f"রিডিম করতে কমপক্ষে {MIN_REDEEM} পয়েন্ট লাগবে। আপনার আছে {pts}।"
            )
            return
        kb = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("✅ অনুমোদন", callback_data=f"ok:{user.id}:{pts}"),
                    InlineKeyboardButton("❌ বাতিল", callback_data=f"no:{user.id}:{pts}"),
                ]
            ]
        )
        uname = f"@{user.username}" if user.username else "নেই"
        await context.bot.send_message(
            ADMIN_ID,
            f"🎁 রিডিম রিকোয়েস্ট\nনাম: {user.full_name}\nইউজারনেম: {uname}\n"
            f"আইডি: {user.id}\nপয়েন্ট: {pts}",
            reply_markup=kb,
        )
        await q.message.reply_text("✅ রিকোয়েস্ট অ্যাডমিনের কাছে পাঠানো হয়েছে। শিগগিরই যোগাযোগ করা হবে।")


async def track_members(update: Update, context: ContextTypes.DEFAULT_TYPE):
    cm = update.chat_member
    if cm.chat.id != CHANNEL_ID:
        return
    old = cm.old_chat_member.status
    new = cm.new_chat_member.status
    member = cm.new_chat_member.user

    # ---- নতুন জয়েন ----
    if old in ("left", "kicked") and new == "member":
        if not cm.invite_link:
            return
        row = db.execute(
            "SELECT user_id FROM users WHERE invite_link=?", (cm.invite_link.invite_link,)
        ).fetchone()
        if not row:
            return
        referrer = row[0]
        if referrer == member.id:
            return  # নিজের লিংকে নিজে জয়েন
        exists = db.execute(
            "SELECT active FROM referrals WHERE joined_id=?", (member.id,)
        ).fetchone()
        if exists:
            return  # আগেই গণনা হয়েছে, আবার পয়েন্ট নয়
        db.execute(
            "INSERT INTO referrals (joined_id, referrer_id) VALUES (?, ?)",
            (member.id, referrer),
        )
        db.commit()
        add_points(referrer, POINTS_PER_REFERRAL)
        try:
            await context.bot.send_message(
                referrer,
                f"🎉 {member.full_name} আপনার লিংকে জয়েন করেছে! +{POINTS_PER_REFERRAL} পয়েন্ট\n"
                f"মোট পয়েন্ট: {get_points(referrer)}",
            )
        except Exception:
            pass

    # ---- চ্যানেল ছাড়লে পয়েন্ট কাটা ----
    elif old == "member" and new in ("left", "kicked"):
        row = db.execute(
            "SELECT referrer_id FROM referrals WHERE joined_id=? AND active=1", (member.id,)
        ).fetchone()
        if row:
            add_points(row[0], -POINTS_PER_REFERRAL)
            db.execute("UPDATE referrals SET active=0 WHERE joined_id=?", (member.id,))
            db.commit()


# ---------------- অ্যাডমিন কমান্ড ----------------
async def admin_points(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/addpoints <user_id> <সংখ্যা>  (বিয়োগের জন্য ঋণাত্মক সংখ্যা দিন)"""
    if update.effective_user.id != ADMIN_ID:
        return
    try:
        uid, n = int(context.args[0]), int(context.args[1])
    except (IndexError, ValueError):
        await update.message.reply_text("ব্যবহার: /addpoints <user_id> <সংখ্যা>")
        return
    add_points(uid, n)
    await update.message.reply_text(f"হয়েছে। এখন পয়েন্ট: {get_points(uid)}")


def main():
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("addpoints", admin_points))
    app.add_handler(CallbackQueryHandler(on_button))
    app.add_handler(ChatMemberHandler(track_members, ChatMemberHandler.CHAT_MEMBER))
    # chat_member আপডেট ডিফল্টে বন্ধ থাকে, তাই ALL_TYPES দিতে হবে
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
