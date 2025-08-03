# ربات نظرسنجی تلگرام کامل
# کد کامل شامل تمام فایل‌ها در یک فایل

import os
import sqlite3
import hashlib
import threading
import logging
from typing import List, Tuple, Optional
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters, ContextTypes, CallbackContext

# تنظیم لاگ
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# متغیرهای سراسری
user_inputs = {}
user_states = {}
db_lock = threading.Lock()

# ==========================
# توابع دیتابیس
# ==========================

def init_database():
    """ایجاد جداول دیتابیس"""
    conn = sqlite3.connect('votes.db')
    cursor = conn.cursor()
    
    # جدول گزینه‌های رأی
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS vote_options (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            poll_id TEXT NOT NULL
        )
    ''')
    
    # جدول رأی‌ها
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS votes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            option_id INTEGER NOT NULL,
            poll_id TEXT NOT NULL,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (option_id) REFERENCES vote_options (id)
        )
    ''')
    
    # جدول ادمین‌ها
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS admins (
            user_id TEXT PRIMARY KEY,
            channel_id TEXT
        )
    ''')
    
    # جدول داده‌های کاربری
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS user_data (
            user_id TEXT PRIMARY KEY,
            current_step TEXT,
            poll_id TEXT,
            channel_id TEXT
        )
    ''')
    
    conn.commit()
    conn.close()

def add_vote_option(option_id: int, name: str, poll_id: str):
    """اضافه کردن گزینه رأی"""
    with db_lock:
        conn = sqlite3.connect('votes.db')
        cursor = conn.cursor()
        cursor.execute(
            "INSERT OR REPLACE INTO vote_options (id, name, poll_id) VALUES (?, ?, ?)",
            (option_id, name, poll_id)
        )
        conn.commit()
        conn.close()

def get_vote_options(poll_id: str) -> List[Tuple[int, str]]:
    """دریافت گزینه‌های رأی"""
    conn = sqlite3.connect('votes.db')
    cursor = conn.cursor()
    cursor.execute(
        "SELECT id, name FROM vote_options WHERE poll_id = ? ORDER BY id",
        (poll_id,)
    )
    result = cursor.fetchall()
    conn.close()
    return result

def cast_vote(user_id: str, option_id: int, poll_id: str):
    """ثبت رأی"""
    with db_lock:
        conn = sqlite3.connect('votes.db')
        cursor = conn.cursor()
        
        # حذف رأی قبلی کاربر
        cursor.execute(
            "DELETE FROM votes WHERE user_id = ? AND poll_id = ?",
            (user_id, poll_id)
        )
        
        # اضافه کردن رأی جدید
        cursor.execute(
            "INSERT INTO votes (user_id, option_id, poll_id) VALUES (?, ?, ?)",
            (user_id, option_id, poll_id)
        )
        
        conn.commit()
        conn.close()

def get_vote_results(poll_id: str) -> List[Tuple[str, int]]:
    """دریافت نتایج رأی‌گیری"""
    conn = sqlite3.connect('votes.db')
    cursor = conn.cursor()
    cursor.execute('''
        SELECT vo.name, COUNT(v.id) as vote_count
        FROM vote_options vo
        LEFT JOIN votes v ON vo.id = v.option_id AND vo.poll_id = v.poll_id
        WHERE vo.poll_id = ?
        GROUP BY vo.id, vo.name
        ORDER BY vote_count DESC, vo.name
    ''', (poll_id,))
    result = cursor.fetchall()
    conn.close()
    return result

def set_admin_channel(user_id: str, channel_id: str):
    """تنظیم کانال ادمین"""
    with db_lock:
        conn = sqlite3.connect('votes.db')
        cursor = conn.cursor()
        cursor.execute(
            "INSERT OR REPLACE INTO admins (user_id, channel_id) VALUES (?, ?)",
            (user_id, channel_id)
        )
        conn.commit()
        conn.close()

def get_admin_channel(user_id: str) -> Optional[str]:
    """دریافت کانال ادمین"""
    conn = sqlite3.connect('votes.db')
    cursor = conn.cursor()
    cursor.execute("SELECT channel_id FROM admins WHERE user_id = ?", (user_id,))
    result = cursor.fetchone()
    conn.close()
    return result[0] if result else None

def set_user_data(user_id: str, step: str, poll_id: str = None, channel_id: str = None):
    """تنظیم داده‌های کاربری"""
    with db_lock:
        conn = sqlite3.connect('votes.db')
        cursor = conn.cursor()
        cursor.execute(
            "INSERT OR REPLACE INTO user_data (user_id, current_step, poll_id, channel_id) VALUES (?, ?, ?, ?)",
            (user_id, step, poll_id, channel_id)
        )
        conn.commit()
        conn.close()

def get_user_data(user_id: str) -> Tuple[str, str, str]:
    """دریافت داده‌های کاربری"""
    conn = sqlite3.connect('votes.db')
    cursor = conn.cursor()
    cursor.execute("SELECT current_step, poll_id, channel_id FROM user_data WHERE user_id = ?", (user_id,))
    result = cursor.fetchone()
    conn.close()
    return result if result else (None, None, None)

def clear_poll_data(poll_id: str):
    """پاک کردن داده‌های نظرسنجی"""
    with db_lock:
        conn = sqlite3.connect('votes.db')
        cursor = conn.cursor()
        cursor.execute("DELETE FROM vote_options WHERE poll_id = ?", (poll_id,))
        cursor.execute("DELETE FROM votes WHERE poll_id = ?", (poll_id,))
        conn.commit()
        conn.close()

def get_latest_poll_id() -> str:
    """دریافت آخرین poll_id"""
    conn = sqlite3.connect('votes.db')
    cursor = conn.cursor()
    cursor.execute("SELECT poll_id FROM vote_options ORDER BY ROWID DESC LIMIT 1")
    result = cursor.fetchone()
    conn.close()
    return result[0] if result else None

def get_poll_id_by_message(chat_id: str, message_id: int) -> str:
    """تشخیص poll_id از پیام کانال"""
    return get_latest_poll_id()

# ==========================
# توابع کیبورد
# ==========================

def get_main_keyboard() -> InlineKeyboardMarkup:
    """کیبورد اصلی ربات"""
    keyboard = [
        [InlineKeyboardButton("🏷 تنظیم کانال", callback_data="set_channel")],
        [InlineKeyboardButton("🗳 شروع رأی‌گیری", callback_data="start_vote")],
        [InlineKeyboardButton("📊 نتایج کامل", callback_data="full_results")],
    ]
    return InlineKeyboardMarkup(keyboard)

def get_vote_setup_keyboard() -> InlineKeyboardMarkup:
    """کیبورد تنظیم گزینه‌ها"""
    keyboard = [
        [InlineKeyboardButton("✅ پایان وارد کردن گزینه‌ها", callback_data="finish_setup")]
    ]
    return InlineKeyboardMarkup(keyboard)

def get_calculator_keyboard() -> InlineKeyboardMarkup:
    """کیبورد ماشین‌حساب برای رأی‌گیری"""
    keyboard = [
        [InlineKeyboardButton(str(i), callback_data=f"num_{i}") for i in range(1, 4)],
        [InlineKeyboardButton(str(i), callback_data=f"num_{i}") for i in range(4, 7)],
        [InlineKeyboardButton(str(i), callback_data=f"num_{i}") for i in range(7, 10)],
        [
            InlineKeyboardButton("❌ لغو", callback_data="cancel"),
            InlineKeyboardButton("0", callback_data="num_0"),
            InlineKeyboardButton("✅ تأیید", callback_data="submit")
        ],
        [InlineKeyboardButton("📊 نمایش نتایج", callback_data="results")]
    ]
    return InlineKeyboardMarkup(keyboard)

def get_post_management_keyboard() -> InlineKeyboardMarkup:
    """کیبورد مدیریت پس از انتشار"""
    keyboard = [
        [InlineKeyboardButton("📊 نمایش نتایج فعلی", callback_data="show_results")],
        [InlineKeyboardButton("🆕 ایجاد نظرسنجی جدید", callback_data="new_poll")],
        [InlineKeyboardButton("🏠 بازگشت به منوی اصلی", callback_data="main_menu")]
    ]
    return InlineKeyboardMarkup(keyboard)

def get_results_with_medals(results: List[Tuple[str, int]]) -> str:
    """نمایش نتایج با مدال‌ها"""
    if not results:
        return "هیچ رأیی ثبت نشده است."
    
    text = ""  # حذف سرتیتر اضافی
    medals = ["🥇", "🥈", "🥉"]
    
    for i, (name, count) in enumerate(results[:10]):  # نمایش ۱۰ نتیجه برتر
        if i < 3:
            medal = medals[i]
        else:
            medal = f"{i+1}️⃣"
        
        text += f"{medal} {name}: {count} رأی\n"
    
    return text

# ==========================
# توابع کمکی
# ==========================

def generate_poll_id(user_id: str) -> str:
    """تولید شناسه منحصر به فرد برای نظرسنجی"""
    import time
    unique_string = f"{user_id}_{time.time()}"
    return hashlib.md5(unique_string.encode()).hexdigest()[:8]

def format_caption_with_results(original_caption: str, results: List[Tuple[str, int]]) -> str:
    """فرمت کپشن با نتایج"""
    if not results:
        return original_caption
    
    results_text = get_results_with_medals(results[:5])
    
    if original_caption:
        return f"{original_caption}\n\n🏆 نتایج نظرسنجی:\n\n{results_text}"
    else:
        return f"🏆 نتایج نظرسنجی:\n\n{results_text}"

# ==========================
# هندلرها
# ==========================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """شروع ربات"""
    keyboard = get_main_keyboard()
    
    await update.message.reply_text(
        "🤖 سلام! به ربات نظرسنجی خوش آمدید.\n\n"
        "برای شروع، ابتدا کانال خود را تنظیم کنید.",
        reply_markup=keyboard
    )

async def handle_callback_query(update: Update, context: CallbackContext):
    """مدیریت کلیک‌های کیبورد"""
    query = update.callback_query
    await query.answer()
    
    data = query.data
    user_id = str(query.from_user.id)
    
    if data == "set_channel":
        await handle_set_channel(query, context)
    elif data == "start_vote":
        await handle_start_vote(query, context)
    elif data == "full_results":
        await handle_full_results(query, context)
    elif data == "finish_setup":
        await handle_finish_setup(query, context)
    elif data.startswith("num_"):
        await handle_number_input(query, context)
    elif data == "cancel":
        await handle_cancel(query, context)
    elif data == "submit":
        await handle_submit_vote(query, context)
    elif data == "results":
        await handle_results_display(query, context)
    elif data == "show_results":
        await handle_show_results(query, context)
    elif data == "new_poll":
        await handle_new_poll(query, context)
    elif data == "main_menu":
        await handle_main_menu(query, context)

async def handle_set_channel(query, context: CallbackContext):
    """تنظیم کانال"""
    user_id = str(query.from_user.id)
    set_user_data(user_id, "awaiting_channel")
    
    await query.edit_message_text(
        "🏷 لطفاً یکی از پیام‌های کانال خود را Forward کنید تا کانال شما تنظیم شود.\n\n"
        "⚠️ توجه: ربات باید به عنوان ادمین به کانال اضافه شده باشد."
    )

async def handle_start_vote(query, context: CallbackContext):
    """شروع نظرسنجی"""
    user_id = str(query.from_user.id)
    channel_id = get_admin_channel(user_id)
    
    if not channel_id:
        await query.edit_message_text(
            "❌ ابتدا کانال خود را تنظیم کنید!",
            reply_markup=get_main_keyboard()
        )
        return
    
    poll_id = generate_poll_id(user_id)
    set_user_data(user_id, "adding_options", poll_id, channel_id)
    
    keyboard = get_vote_setup_keyboard()
    
    await query.edit_message_text(
        f"🗳 نظرسنجی جدید شروع شد!\n\n"
        f"🆔 شناسه: {poll_id}\n\n"
        f"لطفاً گزینه‌های نظرسنجی را به ترتیب ارسال کنید.\n"
        f"(گزینه اول کد ۱۰۱، دومی ۱۰۲ و ...)\n\n"
        f"حداقل ۲ گزینه لازم است.",
        reply_markup=keyboard
    )

async def handle_full_results(query, context: CallbackContext):
    """نمایش نتایج کامل"""
    user_id = str(query.from_user.id)
    poll_id = get_latest_poll_id()
    
    if not poll_id:
        await query.edit_message_text(
            "❌ هیچ نظرسنجی فعالی وجود ندارد!",
            reply_markup=get_main_keyboard()
        )
        return
    
    results = get_vote_results(poll_id)
    results_text = get_results_with_medals(results)
    
    await query.edit_message_text(
        f"📊 نتایج کامل نظرسنجی:\n\n{results_text}",
        reply_markup=get_main_keyboard()
    )

async def handle_finish_setup(query, context: CallbackContext):
    """پایان تنظیم گزینه‌ها"""
    user_id = str(query.from_user.id)
    step, poll_id, channel_id = get_user_data(user_id)
    
    options = get_vote_options(poll_id)
    
    if len(options) < 2:
        await query.edit_message_text(
            "❌ حداقل ۲ گزینه برای نظرسنجی لازم است!\n\n"
            "لطفاً گزینه‌های بیشتری اضافه کنید.",
            reply_markup=get_vote_setup_keyboard()
        )
        return
    
    # ایجاد متن نظرسنجی
    poll_text = "🗳 نظرسنجی جدید:\n\n"
    for option_id, name in options:
        poll_text += f"🔹 {name} (کد: {option_id})\n"
    
    poll_text += "\n💡 برای رأی دادن، کد گزینه مورد نظر را با کیبورد زیر وارد کنید:"
    
    keyboard = get_calculator_keyboard()
    
    try:
        # ارسال نظرسنجی به کانال
        sent_message = await context.bot.send_message(
            chat_id=channel_id,
            text=poll_text,
            reply_markup=keyboard
        )
        
        # ارسال پیام تأیید به ادمین
        await context.bot.send_message(
            chat_id=user_id,
            text="✅ نظرسنجی با موفقیت در کانال منتشر شد!",
            reply_markup=get_post_management_keyboard()
        )
        
        # پاک کردن وضعیت کاربر
        set_user_data(user_id, "", "", "")
        
    except Exception as e:
        await query.edit_message_text(
            f"❌ خطا در انتشار نظرسنجی: {str(e)}\n\n"
            "لطفاً مطمئن شوید که ربات ادمین کانال است.",
            reply_markup=get_main_keyboard()
        )

async def handle_number_input(query, context: CallbackContext):
    """مدیریت ورودی عددی"""
    user_id = str(query.from_user.id)
    number = query.data.split("_")[1]
    
    if user_id not in user_inputs:
        user_inputs[user_id] = ""
    
    user_inputs[user_id] += number
    
    # محدود کردن به ۳ رقم
    if len(user_inputs[user_id]) > 3:
        user_inputs[user_id] = user_inputs[user_id][:3]
    
    await query.answer(f"ورودی: {user_inputs[user_id]}")

async def handle_cancel(query, context: CallbackContext):
    """لغو ورودی"""
    user_id = str(query.from_user.id)
    user_inputs[user_id] = ""
    await query.answer("ورودی پاک شد.")

async def handle_submit_vote(query, context: CallbackContext):
    """ثبت رأی"""
    user_id = str(query.from_user.id)
    
    if user_id not in user_inputs or not user_inputs[user_id]:
        await query.answer("❌ ابتدا کد گزینه را وارد کنید!", show_alert=True)
        return
    
    try:
        code = int(user_inputs[user_id])
    except ValueError:
        await query.answer("❌ کد وارد شده معتبر نیست!", show_alert=True)
        return
    
    # تشخیص poll_id از پیام
    poll_id = get_poll_id_by_message(
        str(query.message.chat_id), 
        query.message.message_id
    )
    if not poll_id:
        poll_id = get_latest_poll_id()
    
    # بررسی معتبر بودن کد
    options = get_vote_options(poll_id)
    option_name = None
    
    for option_id, name in options:
        if option_id == code:
            option_name = name
            break
    
    if not option_name:
        await query.answer(f"❌ کد {code} معتبر نیست!", show_alert=True)
        return
    
    # بررسی عضویت در کانال
    is_member = True
    try:
        chat_member = await context.bot.get_chat_member(
            chat_id=query.message.chat_id,
            user_id=user_id
        )
        if chat_member.status in ['left', 'kicked']:
            is_member = False
    except:
        continue
    
    if not is_member:
        await query.answer("🔒 برای رأی دادن باید عضو کانال باشید!", show_alert=True)
        return

    # ثبت رأی
    cast_vote(user_id, code, poll_id)
    user_inputs[user_id] = ""
    
    # حذف آپدیت خودکار کپشن - فقط نوتیفیکیشن ثبت رأی
    
    await query.answer(f"🎉 رأی شما به '{option_name}' ثبت شد!", show_alert=True)

async def handle_results_display(query, context: CallbackContext):
    """نمایش نتایج در popup"""
    # تشخیص poll_id از پیام
    poll_id = get_poll_id_by_message(
        str(query.message.chat_id), 
        query.message.message_id
    )
    if not poll_id:
        poll_id = get_latest_poll_id()
    
    results = get_vote_results(poll_id)
    results_text = get_results_with_medals(results[:5])  # فقط ۵ نتیجه برتر
    
    # نمایش در popup به جای ارسال پیام جدید
    await query.answer(f"📊\n{results_text}", show_alert=True)

async def update_poll_results(context: CallbackContext, message, poll_id: str):
    """آپدیت خودکار نتایج در کپشن"""
    try:
        # دریافت کپشن اصلی
        original_caption = ""
        if message.caption:
            # حذف نتایج قبلی اگر وجود دارد
            lines = message.caption.split('\n')
            caption_lines = []
            in_results = False
            
            for line in lines:
                if "🏆 نتایج نظرسنجی:" in line:
                    in_results = True
                    break
                caption_lines.append(line)
            
            original_caption = '\n'.join(caption_lines).strip()
        
        # دریافت نتایج جدید
        results = get_vote_results(poll_id)
        new_caption = format_caption_with_results(original_caption, results)
        
        # آپدیت کپشن
        keyboard = get_calculator_keyboard()
        
        if message.photo:
            await context.bot.edit_message_caption(
                chat_id=message.chat_id,
                message_id=message.message_id,
                caption=new_caption,
                reply_markup=keyboard
            )
        elif message.video:
            await context.bot.edit_message_caption(
                chat_id=message.chat_id,
                message_id=message.message_id,
                caption=new_caption,
                reply_markup=keyboard
            )
        else:
            await context.bot.edit_message_text(
                chat_id=message.chat_id,
                message_id=message.message_id,
                text=new_caption,
                reply_markup=keyboard
            )
            
    except Exception as e:
        logger.error(f"خطا در آپدیت نتایج: {e}")

async def handle_show_results(query, context: CallbackContext):
    """نمایش نتایج فعلی"""
    await handle_full_results(query, context)

async def handle_new_poll(query, context: CallbackContext):
    """ایجاد نظرسنجی جدید"""
    await handle_start_vote(query, context)

async def handle_main_menu(query, context: CallbackContext):
    """بازگشت به منوی اصلی"""
    keyboard = get_main_keyboard()
    await query.edit_message_text(
        "🏠 منوی اصلی:",
        reply_markup=keyboard
    )

async def handle_text_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """مدیریت پیام‌های متنی"""
    user_id = str(update.message.from_user.id)
    step, poll_id, channel_id = get_user_data(user_id)
    
    if step == "awaiting_channel":
        if update.message.forward_from_chat:
            channel_id = str(update.message.forward_from_chat.id)
            set_admin_channel(user_id, channel_id)
            set_user_data(user_id, "", "", "")
            
            keyboard = get_main_keyboard()
            await update.message.reply_text(
                f"✅ کانال شما تنظیم شد!\n"
                f"🆔 شناسه کانال: {channel_id}",
                reply_markup=keyboard
            )
        else:
            await update.message.reply_text(
                "❌ لطفاً یک پیام از کانال خود را Forward کنید."
            )
    
    elif step == "adding_options":
        option_text = update.message.text.strip()
        if option_text:
            # محاسبه شماره گزینه
            existing_options = get_vote_options(poll_id)
            option_id = 101 + len(existing_options)
            
            if option_id <= 110:  # حداکثر ۱۰ گزینه
                add_vote_option(option_id, option_text, poll_id)
                
                keyboard = get_vote_setup_keyboard()
                await update.message.reply_text(
                    f"✅ گزینه {len(existing_options) + 1} اضافه شد: {option_text}\n"
                    f"کد: {option_id}\n\n"
                    f"گزینه بعدی را ارسال کنید یا روی 'پایان' کلیک کنید.",
                    reply_markup=keyboard
                )
            else:
                await update.message.reply_text(
                    "❌ حداکثر ۱۰ گزینه مجاز است!"
                )

# ==========================
# تابع اصلی
# ==========================

def main():
    """اجرای ربات"""
    # دریافت توکن از متغیر محیطی
    token = os.getenv('TELEGRAM_BOT_TOKEN')
    if not token:
        logger.error("توکن ربات تنظیم نشده است!")
        return
    
    # ایجاد دیتابیس
    init_database()
    
    # ایجاد اپلیکیشن
    application = Application.builder().token(token).build()
    
    # اضافه کردن هندلرها
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CallbackQueryHandler(handle_callback_query))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text_message))
    
    # شروع ربات
    logger.info("ربات شروع به کار کرد...")
    application.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == '__main__':
    main()