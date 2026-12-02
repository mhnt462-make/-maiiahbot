import os
import random
from flask import Flask
from threading import Thread
import telebot
from telebot import types

TOKEN = os.environ.get("BOT_TOKEN")
if not TOKEN:
    raise ValueError("يرجى ضبط متغير البيئة BOT_TOKEN قبل تشغيل البوت.")

bot = telebot.TeleBot(TOKEN)
games = {}

# سيرفر ويب خفيف لإبقاء Web Service نشطاً على Render إذا تم اختياره
app = Flask(__name__)

@app.route("/")
def home():
    return "Mafia Bot is running!"

def run_web():
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)

ROLES_INFO = {
    "godfather": "🕴️ زعيم المافيا (تخطط بالليل مع فريقك وتبدو بريئاً أمام المحقق!)",
    "mafia": "🔪 عضو مافيا (تقتل بالليل مع المافيا وتدافع عن فريقك بالنهار)",
    "saboteur": "🎭 المخادع / الوسيط (تساعد المافيا بالليل وتختار شخصاً لإرباك التحقيق)",
    "doctor": "🩺 طبيب (تحمي شخصاً بالليل، ولا يمكنك حماية نفس الشخص ليلتين متتاليتين)",
    "detective": "🔍 محقق (تكشف بالليل إذا كان الشخص مافيا أم لا - زعيم المافيا يظهر بريئاً)",
    "vigilante": "🎯 قناص (إذا متّ، تحصل على طلقة أخيرة لتصيب شخصاً واحداً قبل خروجك)",
    "bodyguard": "🛡️ حارس شخصي (تحمي شخصاً بالليل وتموت بدلاً عنه إذا تعرض للهجوم)",
    "drunk": "🥂 السكير (تختار شخصاً بالليل لتشتيت انتباهه وإضافة طابع فكاهي للجولة)",
    "jester": "🃏 المهرج (هدفك أن يقنع الكروب بإخراجك بالتصويت نهاراً لتفوز وحدك!)",
    "citizen": "👨‍🌾 مواطن (قوتك في النقاش وكشف التناقضات والتصويت الصحيح)"
}

def fresh_game():
    return {
        "phase": "idle",
        "players": {},
        "mafia_target": None,
        "saboteur_target": None,
        "doc_target": None,
        "last_doc_target": None,
        "guard_target": None,
        "drunk_target": None,
        "votes": {},
        "night_acted": set(),
        "pending_shooter": None
    }

def get_game(chat_id):
    if chat_id not in games:
        games[chat_id] = fresh_game()
    return games[chat_id]

def alive_dict(game):
    return {uid: p for uid, p in game["players"].items() if p["alive"]}

def build_roles(n):
    if n <= 4:
        pool = ["godfather", "doctor", "jester", "citizen"][:n]
    elif n <= 6:
        pool = ["godfather", "mafia", "doctor", "detective", "jester", "citizen"][:n]
    elif n <= 8:
        pool = ["godfather", "mafia", "saboteur", "doctor", "detective", "vigilante", "jester", "citizen"][:n]
    else:
        pool = ["godfather", "mafia", "saboteur", "doctor", "detective", "vigilante", "bodyguard", "drunk", "jester"]
        while len(pool) < n:
            pool.append("citizen")
    random.shuffle(pool)
    return pool

@bot.message_handler(commands=["start"])
def cmd_start(message):
    if message.chat.type == "private":
        bot.reply_to(
            message,
            "أهلاً بيك في بوت **لعبة المافيا المطوّرة** 🕶️\n"
            "خليك دايس Start هنا حتى أگدر أدزلك دورك السري من تبدي اللعبة بالكروب!",
            parse_mode="Markdown"
        )
    else:
        bot.reply_to(message, "اكتب `بدء المافيا` لفتح باب الانضمام في الكروب!", parse_mode="Markdown")

@bot.message_handler(func=lambda m: m.text and m.text.strip() in ["بدء المافيا", "المافيا", "مافيا"])
def start_lobby(message):
    if message.chat.type == "private":
        bot.reply_to(message, "هاي اللعبة مخصصة للكروبات فقط 😉")
        return

    chat_id = message.chat.id
    g = get_game(chat_id)
    if g["phase"] != "idle":
        bot.reply_to(message, "اكو جولة شغالة حالياً! اكتب `انهاء المافيا` لإنهائها أولاً.", parse_mode="Markdown")
        return

    games[chat_id] = fresh_game()
    games[chat_id]["phase"] = "lobby"

    markup = types.InlineKeyboardMarkup()
    markup.add(types.InlineKeyboardButton("🙋‍♂️ انضم للعبة", callback_data=f"join:{chat_id}"))
    markup.add(types.InlineKeyboardButton("🚀 ابدأ الجيم", callback_data=f"begin:{chat_id}"))

    bot.send_message(
        chat_id,
        "🕶️ **بدأت جولة جديدة من لعبة المافيا المطوّرة!**\n\n"
        "• أقل عدد للاعبين: **3 أشخاص**\n"
        "• كل ما يزيد العدد تظهر شخصيات أكثر (المخادع، القناص، الحارس الشخصي، السكير، المهرج)\n"
        "• تأكدوا أن الكل دايس `Start` بالخاص للبوت!\n\n"
        "اضغطوا **انضم للعبة** 👇",
        reply_markup=markup,
        parse_mode="Markdown"
    )

@bot.message_handler(func=lambda m: m.text and m.text.strip() == "انهاء المافيا")
def end_mafia(message):
    chat_id = message.chat.id
    games[chat_id] = fresh_game()
    bot.reply_to(message, "تم إنهاء الجولة الحالية بنجاح.")

@bot.callback_query_handler(func=lambda c: c.data.startswith(("join:", "begin:", "nact:", "vote:", "shot:")))
def handle_cb(call):
    parts = call.data.split(":")
    kind = parts[0]
    chat_id = int(parts[1])
    uid = call.from_user.id
    uname = call.from_user.first_name or "لاعب"

    if chat_id not in games:
        bot.answer_callback_query(call.id, "هاي الجولة انتهت.")
        return

    g = games[chat_id]

    if kind == "join":
        if g["phase"] != "lobby":
            bot.answer_callback_query(call.id, "التسجيل مقفول هسه.", show_alert=True)
            return
        if uid in g["players"]:
            bot.answer_callback_query(call.id, "أنت منضم بالفعل!")
            return
        g["players"][uid] = {"name": uname, "role": None, "alive": True}
        names = "\n".join([f"• {p['name']}" for p in g["players"].values()])
        markup = types.InlineKeyboardMarkup()
        markup.add(types.InlineKeyboardButton("🙋‍♂️ انضم للعبة", callback_data=f"join:{chat_id}"))
        markup.add(types.InlineKeyboardButton("🚀 ابدأ الجيم", callback_data=f"begin:{chat_id}"))
        bot.edit_message_text(
            f"🕶️ **اللاعبون المنضمون ({len(g['players'])}):**\n\n{names}\n\n"
            "اضغطوا **انضم للعبة** أو **ابدأ الجيم** 👇",
            chat_id,
            call.message.message_id,
            reply_markup=markup,
            parse_mode="Markdown"
        )
        bot.answer_callback_query(call.id, "تم تسجيلك!")

    elif kind == "begin":
        if g["phase"] != "lobby":
            bot.answer_callback_query(call.id, "اللعبة بادية بالفعل.")
            return
        if len(g["players"]) < 3:
            bot.answer_callback_query(call.id, "نحتاج 3 لاعبين على الأقل!", show_alert=True)
            return

        uids = list(g["players"].keys())
        roles = build_roles(len(uids))
        for u, r in zip(uids, roles):
            g["players"][u]["role"] = r
            try:
                bot.send_message(
                    u,
                    f"🎭 **دورك السري في المافيا:**\n{ROLES_INFO[r]}\n\n"
                    "احتفظ بدورك سرياً واستخدمه بذكاء!",
                    parse_mode="Markdown"
                )
            except Exception:
                bot.send_message(
                    chat_id,
                    f"⚠️ لم أتمكن من إرسال الدور لـ **{g['players'][u]['name']}** بالخاص. يرجى مراسلة البوت والضغط على Start.",
                    parse_mode="Markdown"
                )

        begin_night(chat_id)
        bot.answer_callback_query(call.id, "تم توزيع الأدوار!")

    elif kind == "nact":
        if g["phase"] != "night":
            bot.answer_callback_query(call.id, "مو وقت الليل.")
            return
        target_id = int(parts[2])
        p = g["players"].get(uid)
        if not p or not p["alive"]:
            bot.answer_callback_query(call.id, "لست على قيد الحياة.")
            return

        role = p["role"]
        tname = g["players"][target_id]["name"]

        if role in ("godfather", "mafia"):
            g["mafia_target"] = target_id
            bot.edit_message_text(f"🔪 اخترت هدف المافيا: **{tname}**.", uid, call.message.message_id, parse_mode="Markdown")
        elif role == "saboteur":
            g["saboteur_target"] = target_id
            bot.edit_message_text(f"🎭 اخترت **{tname}** لإرباك التحقيق هذه الليلة.", uid, call.message.message_id, parse_mode="Markdown")
        elif role == "doctor":
            if target_id == g["last_doc_target"]:
                bot.answer_callback_query(call.id, "لا يمكنك حماية نفس الشخص ليلتين متتاليتين!", show_alert=True)
                return
            g["doc_target"] = target_id
            bot.edit_message_text(f"🩺 اخترت حماية **{tname}** هذه الليلة.", uid, call.message.message_id, parse_mode="Markdown")
        elif role == "detective":
            trole = g["players"][target_id]["role"]
            if g["saboteur_target"] == target_id:
                verdict = "🎭 **النتيجة مشوشة بسبب المخادع!**"
            elif trole == "mafia":
                verdict = "🔪 **من المافيا!**"
            else:
                verdict = "😇 **يبدو بريئاً (ليس عضواً عادياً في المافيا)**"
            bot.edit_message_text(f"🔍 نتيجة فحص **{tname}**: {verdict}", uid, call.message.message_id, parse_mode="Markdown")
        elif role == "bodyguard":
            g["guard_target"] = target_id
            bot.edit_message_text(f"🛡️ تتولى حراسة **{tname}** هذه الليلة.", uid, call.message.message_id, parse_mode="Markdown")
        elif role == "drunk":
            g["drunk_target"] = target_id
            bot.edit_message_text(f"🥂 ذهبت لتلهي **{tname}** هذه الليلة!", uid, call.message.message_id, parse_mode="Markdown")

        g["night_acted"].add(uid)
        bot.answer_callback_query(call.id, "تم تسجيل اختيارك.")

        needed = [
            u for u, pl in alive_dict(g).items()
            if pl["role"] in ("godfather", "mafia", "saboteur", "doctor", "detective", "bodyguard", "drunk")
        ]
        if set(needed).issubset(g["night_acted"]):
            resolve_night(chat_id)

    elif kind == "vote":
        if g["phase"] != "day":
            bot.answer_callback_query(call.id, "التصويت فقط في النهار.")
            return
        if uid not in alive_dict(g):
            bot.answer_callback_query(call.id, "فقط الأحياء يصوتون.", show_alert=True)
            return
        if uid in g["votes"]:
            bot.answer_callback_query(call.id, "لقد صوّتت مسبقاً!", show_alert=True)
            return

        target_id = int(parts[2])
        g["votes"][uid] = target_id
        bot.answer_callback_query(call.id, f"صوّتت ضد {g['players'][target_id]['name']}")

        if len(g["votes"]) >= len(alive_dict(g)):
            resolve_day(chat_id)

    elif kind == "shot":
        if g["phase"] != "last_shot" or uid != g["pending_shooter"]:
            bot.answer_callback_query(call.id, "ليس دورك لإطلاق النار.")
            return
        target_id = int(parts[2])
        g["players"][target_id]["alive"] = False
        victim_name = g["players"][target_id]["name"]
        g["pending_shooter"] = None
        bot.edit_message_text(f"🎯 أطلقت رصاصتك الأخيرة على **{victim_name}**!", uid, call.message.message_id, parse_mode="Markdown")
        bot.answer_callback_query(call.id, "تم إطلاق النار!")

        msg = f"💥 **طلقة أخيرة!** القناص أصاب **{victim_name}** قبل خروجه!"
        if not check_end(chat_id, msg):
            bot.send_message(chat_id, msg, parse_mode="Markdown")
            begin_day(chat_id, "")

def begin_night(chat_id):
    g = games[chat_id]
    g["phase"] = "night"
    g["mafia_target"] = None
    g["saboteur_target"] = None
    g["doc_target"] = None
    g["guard_target"] = None
    g["drunk_target"] = None
    g["night_acted"] = set()

    bot.send_message(
        chat_id,
        "🌃 **حلّ الليل في المدينة...**\n"
        "الأدوار الليلية تتحرك سراً بالخاص الآن 🤫",
        parse_mode="Markdown"
    )

    alive = alive_dict(g)
    for uid, p in alive.items():
        if p["role"] in ("godfather", "mafia", "saboteur", "doctor", "detective", "bodyguard", "drunk"):
            markup = types.InlineKeyboardMarkup(row_width=2)
            btns = [
                types.InlineKeyboardButton(tp["name"], callback_data=f"nact:{chat_id}:{tuid}")
                for tuid, tp in alive.items()
            ]
            markup.add(*btns)
            prompts = {
                "godfather": "🕴️ بصفتك زعيم المافيا، اختر الهدف الليلة:",
                "mafia": "🔪 اختر هدف المافيا الليلة:",
                "saboteur": "🎭 اختر شخصاً لإرباك التحقيق الليلة:",
                "doctor": "🩺 اختر شخصاً لحمايته الليلة:",
                "detective": "🔍 اختر شخصاً لفحص هويته الليلة:",
                "bodyguard": "🛡️ اختر شخصاً لحراسته الليلة:",
                "drunk": "🥂 اختر شخصاً لتلهيه الليلة:"
            }
            try:
                bot.send_message(uid, prompts[p["role"]], reply_markup=markup)
            except Exception:
                pass

def kill_player(g, uid, lines):
    if uid and g["players"][uid]["alive"]:
        g["players"][uid]["alive"] = False
        lines.append(f"💀 تم القضاء على **{g['players'][uid]['name']}** خلال الليل!")
        if g["players"][uid]["role"] == "vigilante":
            g["pending_shooter"] = uid

def resolve_night(chat_id):
    g = games[chat_id]
    target = g["mafia_target"]
    doc = g["doc_target"]
    guard = g["guard_target"]
    drunk = g["drunk_target"]
    g["last_doc_target"] = doc

    lines = ["🌅 **أشرق الصباح على المدينة!**\n"]

    if drunk and drunk in g["players"]:
        lines.append(f"🥂 السكير أزعج **{g['players'][drunk]['name']}** طول الليل!")

    if not target:
        lines.append("🌙 مرت الليلة دون هجوم من المافيا.")
    elif target == doc:
        lines.append("🩺 كان هناك هجوم بالليل، لكن **الطبيب** أنقذ الضحية!")
    elif guard and target == guard:
        g["players"][guard]["alive"] = False
        lines.append(f"🛡️ تصدى **الحارس الشخصي ({g['players'][guard]['name']})** للهجوم وضحى بنفسه لينجو **{g['players'][target]['name']}**!")
    else:
        kill_player(g, target, lines)

    msg = "\n".join(lines)

    if g["pending_shooter"] is not None:
        shooter_id = g["pending_shooter"]
        g["phase"] = "last_shot"
        alive = alive_dict(g)
        markup = types.InlineKeyboardMarkup(row_width=2)
        btns = [
            types.InlineKeyboardButton(f"🎯 {tp['name']}", callback_data=f"shot:{chat_id}:{tuid}")
            for tuid, tp in alive.items()
        ]
        markup.add(*btns)
        bot.send_message(chat_id, msg + "\n🎯 القناص يجهز طلقته الأخيرة بالخاص...", parse_mode="Markdown")
        try:
            bot.send_message(shooter_id, "🎯 لقد سقطت! اختر شخصاً لإطلاق رصاصتك الأخيرة عليه:", reply_markup=markup)
        except Exception:
            g["pending_shooter"] = None
            if not check_end(chat_id, ""):
                begin_day(chat_id, "")
        return

    if not check_end(chat_id, msg):
        begin_day(chat_id, msg)

def begin_day(chat_id, prefix_msg):
    g = games[chat_id]
    g["phase"] = "day"
    g["votes"] = {}

    alive = alive_dict(g)
    markup = types.InlineKeyboardMarkup(row_width=2)
    btns = [
        types.InlineKeyboardButton(f"🗳️ {p['name']}", callback_data=f"vote:{chat_id}:{uid}")
        for uid, p in alive.items()
    ]
    markup.add(*btns)

    alist = "\n".join([f"• {p['name']}" for p in alive.values()])
    head = (prefix_msg + "\n\n") if prefix_msg else ""
    bot.send_message(
        chat_id,
        f"{head}🗣️ **وقت النقاش والتصويت!**\n"
        f"الأحياء:\n{alist}\n\n"
        "صوّتوا على الشخص الذي تشكّون فيه 👇",
        reply_markup=markup,
        parse_mode="Markdown"
    )

def resolve_day(chat_id):
    g = games[chat_id]
    if not g["votes"]:
        begin_night(chat_id)
        return

    tally = {}
    for tid in g["votes"].values():
        tally[tid] = tally.get(tid, 0) + 1

    top_id = max(tally, key=tally.get)
    top_count = tally[top_id]
    ties = [u for u, c in tally.items() if c == top_count]

    if len(ties) > 1:
        msg = "⚖️ **تعادل في التصويت!** لم يتم إبعاد أحد اليوم."
        if not check_end(chat_id, msg):
            bot.send_message(chat_id, msg, parse_mode="Markdown")
            begin_night(chat_id)
        return

    g["players"][top_id]["alive"] = False
    ename = g["players"][top_id]["name"]
    erole = g["players"][top_id]["role"]

    if erole == "jester":
        bot.send_message(
            chat_id,
            f"🃏 صوّت الكروب لإخراج **{ename}**... وطلع هو **المهرج**!\n\n"
            f"🎉 **فاز المهرج ({ename}) لوحده** لأنه أقنع الكروب بالتصويت ضده!",
            parse_mode="Markdown"
        )
        games[chat_id] = fresh_game()
        return

    role_label = "🔪 مافيا" if erole in ("godfather", "mafia", "saboteur") else "😇 من المدينة"
    msg = f"⚖️ قرر الكروب إخراج **{ename}**!\nالدور المكشوف: **{role_label}**."

    if not check_end(chat_id, msg):
        bot.send_message(chat_id, msg, parse_mode="Markdown")
        begin_night(chat_id)

def check_end(chat_id, prefix_msg):
    g = games[chat_id]
    alive = alive_dict(g)
    mafia_alive = [u for u, p in alive.items() if p["role"] in ("godfather", "mafia", "saboteur")]
    others_alive = [u for u, p in alive.items() if p["role"] not in ("godfather", "mafia", "saboteur")]

    if len(mafia_alive) == 0:
        bot.send_message(
            chat_id,
            f"{prefix_msg}\n\n🏆 **انتصرت المدينة!** تم القضاء على المافيا.",
            parse_mode="Markdown"
        )
        games[chat_id] = fresh_game()
        return True

    if len(mafia_alive) >= len(others_alive):
        bot.send_message(
            chat_id,
            f"{prefix_msg}\n\n🕶️ **سيطرت المافيا على المدينة!** وفازوا بالجولة.",
            parse_mode="Markdown"
        )
        games[chat_id] = fresh_game()
        return True

    return False

if __name__ == "__main__":
    Thread(target=run_web, daemon=True).start()
    print("بوت المافيا المطوّر شغال...")
    bot.infinity_polling(skip_pending=True)
