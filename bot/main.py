import html
import logging
import os
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from telegram import BotCommand, InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.error import BadRequest
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from . import ai, prayer
from .assist import Assist
from . import hadeeth as hz
from . import config as config_mod
from . import copywriting as cw
from .db import DB
from .quran import (
    TOTAL_AYAT,
    Quran,
    ayah_parts,
    letters_of,
    ref,
    translation_block,
)

log = logging.getLogger("bot-coran")
HTML = ParseMode.HTML
MAX_MSG = 3900

# Tamaños de porción: (letras árabes mínimas, máx. aleyas, descripción)
PORTIONS = {
    "corta": (150, 5, "2-5 aleyas · ~1 min"),
    "media": (300, 12, "~media página · 2-3 min"),
    "pagina": (550, 25, "~1 página del mushaf · ~5 min"),
    "doble": (1100, 50, "~2 páginas · ~10 min"),
}


def esc(s: str) -> str:
    return html.escape(s or "", quote=False)


def esc_ayah(s: str) -> str:
    """Escapa una pieza de aleya y pone la transliteración en cursiva."""
    return esc(s).replace("\x00", "<i>").replace("\x01", "</i>")


def keyboard(delivery_id: int, read: bool = False) -> InlineKeyboardMarkup:
    rows = []
    if not read:
        rows.append([InlineKeyboardButton("✅ Leído", callback_data=f"read:{delivery_id}")])
    rows.append(
        [
            InlineKeyboardButton("💡 Explícamela", callback_data=f"explain:{delivery_id}"),
            InlineKeyboardButton("➕ Más", callback_data=f"more:{delivery_id}"),
        ]
    )
    return InlineKeyboardMarkup(rows)


def pack(parts: list[tuple[str, str]]) -> list[str]:
    """Junta (texto, separador) en mensajes de ≤ MAX_MSG sin partir piezas salvo que una sola no quepa."""
    msgs, cur = [], ""
    for text, sep in parts:
        while len(text) > MAX_MSG:  # pieza enorme: se corta por el último espacio
            if cur:
                msgs.append(cur)
                cur = ""
            cut = text.rfind(" ", 0, MAX_MSG)
            if cut <= 0:
                cut = MAX_MSG
            msgs.append(text[:cut])
            text = text[cut:].lstrip()
        if cur and len(cur) + len(sep) + len(text) > MAX_MSG:
            msgs.append(cur)
            cur = text
        else:
            cur += (sep if cur else "") + text
    if cur:
        msgs.append(cur)
    return msgs


def format_portion(hook: str, portion: list[dict], question: str, translit: bool = True) -> list[str]:
    """Cabecera, cada aleya (árabe + transliteración + traducción) y pregunta, sin cortar aleyas."""
    head = f"<b>{esc(hook)}</b>\n\n📖 <b>{esc(ref(portion))}</b>" if hook else f"📖 <b>{esc(ref(portion))}</b>"
    parts = [(head, "")]
    parts += [(esc_ayah(t), "\n\n") for t in ayah_parts(portion, translit)]
    if question:
        parts.append((f"<i>🤔 {esc(question)}</i>", "\n\n"))
    return pack(parts)


def format_hadeeth(h: dict, title: str, recite: tuple[str, str] | None = None) -> list[str]:
    parts = [(f"<b>{title}</b>", "")]
    if recite:
        parts.append((f"🗣️ <b>Para recitar:</b>\n{esc(recite[0])}\n<i>{esc(recite[1])}</i>", "\n\n"))
    if h.get("hadeeth_ar"):
        parts.append((esc(h["hadeeth_ar"]), "\n\n"))
    parts.append((esc(h.get("hadeeth", "")), "\n\n"))
    dalil = " · ".join(x for x in (h.get("attribution"), h.get("grade")) if x)
    parts.append((f"📚 <b>Dalil:</b> {esc(dalil)}\n🔗 <a href=\"{hz.link(h['id'])}\">Ver en HadeethEnc</a>", "\n\n"))
    if recite:
        parts.append(("<i>Transliteración aproximada hecha con IA.</i>", "\n"))
    return pack(parts)


def format_explanation(h: dict) -> list[str]:
    parts = [("💡 <b>Explicación</b>", ""), (esc(h.get("explanation") or "Sin explicación disponible."), "\n\n")]
    hints = [x for x in (h.get("hints") or []) if x]
    if hints:
        parts.append(("<b>Beneficios:</b>", "\n\n"))
        parts += [(f"• {esc(x)}", "\n") for x in hints]
    parts.append(("<i>Fuente: Enciclopedia de Hadices Traducidos (HadeethEnc.com)</i>", "\n\n"))
    return pack(parts)


def dua_menu() -> InlineKeyboardMarkup:
    buttons = [InlineKeyboardButton(label, callback_data=f"dua:{key}") for key, label in hz.THEMES.items()]
    rows = [buttons[i:i + 2] for i in range(0, len(buttons), 2)]
    rows.append([InlineKeyboardButton("🎲 Cualquiera", callback_data="dua:all")])
    return InlineKeyboardMarkup(rows)


TL_LEGEND = (
    "<b>Cómo leer la transliteración</b> (la de Quran.com, letra a letra):\n"
    "• <b>ā ī ū</b>: vocal larga (alárgala)\n"
    "• <b>th</b> = ث (como la z de «zapato» en España)\n"
    "• <b>dh</b> = ذ (como la d suave de «nada») · <b>d</b> = د\n"
    "• <b>z</b> = ز (z sonora, como una s zumbando) · <b>ẓ</b> = ظ (dh fuerte)\n"
    "• <b>sh</b> = ش · <b>kh</b> = خ (como la j española) · <b>gh</b> = غ (como una r de garganta)\n"
    "• <b>ḥ</b> = ح (h fuerte, desde la garganta) · <b>h</b> = ه (h suave, aspirada)\n"
    "• <b>ṣ ḍ ṭ</b> = ص ض ط (s, d, t enfáticas, más graves)\n"
    "• <b>q</b> = ق (k desde el fondo de la garganta)\n"
    "• <b>ʿ</b> = ع (sonido de garganta) · <b>'</b> = hamza (pequeño corte de voz)\n"
    "• <b>l-</b> / <b>al-</b> = el artículo «al»"
)


DUA_ALIASES = {
    "rizq": "rizq", "sustento": "rizq", "dinero": "rizq", "trabajo": "rizq",
    "proteccion": "proteccion", "protección": "proteccion",
    "perdon": "perdon", "perdón": "perdon", "salvacion": "perdon", "salvación": "perdon", "tawba": "perdon",
    "hidaya": "hidaya", "guia": "hidaya", "guía": "hidaya",
    "ansiedad": "ansiedad", "tristeza": "ansiedad", "dificultad": "ansiedad", "estres": "ansiedad", "estrés": "ansiedad",
    "salud": "salud", "familia": "familia", "hijos": "familia", "padres": "familia",
    "shukr": "shukr", "agradecimiento": "shukr", "gracias": "shukr", "gratitud": "shukr",
    "sabr": "sabr", "paciencia": "sabr",
    "conocimiento": "conocimiento", "estudio": "conocimiento", "examen": "conocimiento",
    "decisiones": "decisiones", "decision": "decisiones", "istikhara": "decisiones", "istijara": "decisiones",
    "viaje": "viaje", "viajar": "viaje",
    "dormir": "dormir", "noche": "dormir",
    "manana": "manana", "mañana": "manana", "tarde": "manana", "adhkar": "manana",
}


class CoranBot:
    def __init__(self, cfg: config_mod.Config, db: DB, quran: Quran):
        self.cfg, self.db, self.q = cfg, db, quran
        self.hz = hz.HadeethEnc(cfg.data_dir)
        self.assist = Assist(cfg)

    def translit(self) -> bool:
        return self.db.get("translit", "on") != "off"

    # Ciudad y zona horaria: las de /ciudad si existen, si no las del .env
    @property
    def tz(self) -> ZoneInfo:
        try:
            return ZoneInfo(self.db.get("tz") or self.cfg.tz)
        except Exception:
            return ZoneInfo(self.cfg.tz)

    def city(self) -> tuple[str, str]:
        return self.db.get("city") or self.cfg.city, self.db.get("country") or self.cfg.country

    async def fetch_fajr(self, day):
        city, country = self.city()
        fajr, tzname = await prayer.fajr_time(day, city, country, prayer.method_for(country, self.cfg.prayer_method))
        if tzname and tzname != self.db.get("tz"):
            try:
                ZoneInfo(tzname)
                self.db.set("tz", tzname)
            except Exception:
                pass
        return fajr

    # ---------- utilidades ----------
    def now(self) -> datetime:
        return datetime.now(self.tz)

    def today(self) -> str:
        return self.now().date().isoformat()

    def chat_id(self) -> int | None:
        v = self.db.get("owner_chat_id")
        return int(v) if v else None

    def allowed(self, update: Update) -> bool:
        user = update.effective_user
        if not user:
            return False
        if self.cfg.owner_id:
            return user.id == self.cfg.owner_id
        owner = self.db.get("owner_user_id")
        return owner is None or int(owner) == user.id

    def current_streak(self) -> int:
        last = self.db.get("last_read_day")
        if not last:
            return 0
        if (self.now().date() - date.fromisoformat(last)).days > 1:
            return 0
        return self.db.get_int("streak", 0)

    def stats(self, portion: list[dict] | None = None) -> dict:
        pos = self.db.get_int("position", 1)
        letras = letters_of(portion) if portion else 0
        return {
            "racha": self.current_streak(),
            "khatma": f"{(pos - 1) / TOTAL_AYAT * 100:.1f}",
            "letras": letras,
            "hasanat": letras * 10,
            "sin_leer": self.db.unread_streak(),
        }

    def portion_size(self) -> tuple[str, int, int]:
        name = self.db.get("portion")
        if name in PORTIONS:
            letters, max_ayat, _ = PORTIONS[name]
            return name, letters, max_ayat
        return "env", self.cfg.min_letters, self.cfg.max_ayat

    def next_portion(self) -> list[dict]:
        _, letters, max_ayat = self.portion_size()
        pos = self.db.get_int("position", 1)
        return self.q.portion(pos, letters, max_ayat, cross_surah=letters >= 300)

    def portion_of(self, d) -> list[dict]:
        return [self.q.get(n) for n in range(d["start_ayah"], d["end_ayah"] + 1)]

    def register_read(self, portion: list[dict]) -> bool:
        """Avanza posición, racha y totales. Devuelve True si se completa una khatma."""
        khatma_done = False
        pos = self.db.get_int("position", 1)
        if portion[0]["n"] == pos:
            new = portion[-1]["n"] + 1
            if new > TOTAL_AYAT:
                new = 1
                khatma_done = True
                self.db.set("khatmas", self.db.get_int("khatmas") + 1)
            self.db.set("position", new)

        today = self.now().date()
        last = self.db.get("last_read_day")
        if last != today.isoformat():
            if last and (today - date.fromisoformat(last)).days == 1:
                streak = self.db.get_int("streak") + 1
            else:
                streak = 1
            self.db.set("streak", streak)
            self.db.set("best_streak", max(streak, self.db.get_int("best_streak")))
            self.db.set("last_read_day", today.isoformat())

        self.db.set("total_ayat", self.db.get_int("total_ayat") + len(portion))
        self.db.set("total_letters", self.db.get_int("total_letters") + letters_of(portion))
        return khatma_done

    async def make_copy(self, angle: str | None, portion: list[dict]) -> tuple[str, str]:
        stats = self.stats(portion)
        prompt = cw.build_user_prompt(
            angle,
            ref(portion),
            translation_block(portion),
            stats,
            self.db.recent_notes("contexto", 6),
            self.db.recent_notes("reflexion", 3),
            self.db.recent_hooks(6),
        )
        raw = await ai.complete(self.cfg, cw.SYSTEM.format(name=self.cfg.user_name), prompt)
        return cw.parse_ai(raw) or cw.fallback(stats, followup=angle is None)

    # ---------- envíos ----------
    async def send_portion(self, bot, kind: str = "daily") -> int | None:
        chat = self.chat_id()
        if not chat:
            log.info("Nadie ha hecho /start todavía; no envío nada.")
            return None
        portion = self.next_portion()
        has_notes = bool(self.db.recent_notes("contexto", 1))
        angle = cw.pick_angle(self.db.recent_angles(4), has_notes)
        hook, question = await self.make_copy(angle, portion)
        did = self.db.add_delivery(
            self.today(), kind, portion[0]["n"], portion[-1]["n"], angle, hook, question, self.now()
        )
        self.db.set("awaiting_reflection", "")
        msgs = format_portion(hook, portion, question, self.translit())
        for i, m in enumerate(msgs):
            await bot.send_message(chat, m, parse_mode=HTML, reply_markup=keyboard(did) if i == len(msgs) - 1 else None)
        return did

    async def job_daily(self, context: ContextTypes.DEFAULT_TYPE) -> None:
        if self.db.daily_for_day(self.today()):
            return
        did = await self.send_portion(context.bot, "daily")
        if did:
            self.schedule_followup(context.job_queue, did, self.now())

    def schedule_followup(self, jq, did: int, sent_at: datetime) -> None:
        name = f"followup-{did}"
        if jq.get_jobs_by_name(name):
            return
        when = sent_at + timedelta(hours=self.cfg.followup_hours)
        h, m = self.cfg.followup_latest.split(":")
        latest = datetime.combine(when.date(), time(int(h), int(m)), tzinfo=self.tz)
        when = min(when, latest)
        if when <= self.now() + timedelta(minutes=5):
            return
        jq.run_once(self.job_followup, when=when, data=did, name=name)
        log.info("Segundo aviso programado para %s", when)

    async def job_followup(self, context: ContextTypes.DEFAULT_TYPE) -> None:
        d = self.db.delivery(context.job.data)
        if not d or d["read_at"] or d["followup_sent"]:
            return
        portion = self.portion_of(d)
        hook, _ = await self.make_copy(None, portion)
        text = f"<b>{esc(hook)}</b>\n\n👆 Tu porción de hoy: {esc(ref(portion))} · unos 2 min"
        await context.bot.send_message(self.chat_id(), text, parse_mode=HTML, reply_markup=keyboard(d["id"]))
        self.db.mark_followup(d["id"])

    async def schedule_today(self, context: ContextTypes.DEFAULT_TYPE) -> None:
        jq = context.job_queue
        today = self.now().date()
        existing = self.db.daily_for_day(today.isoformat())
        if existing:
            if not existing["read_at"] and not existing["followup_sent"]:
                self.schedule_followup(jq, existing["id"], datetime.fromisoformat(existing["sent_at"]))
            return
        for job in jq.get_jobs_by_name("daily"):
            job.schedule_removal()
        fajr = await self.fetch_fajr(today)
        today = self.now().date()  # por si ha cambiado la zona horaria
        if self.db.daily_for_day(today.isoformat()):
            return
        when = prayer.send_time(today, fajr, self.cfg.fajr_offset_min, self.cfg.fallback_time, self.tz)
        now = self.now()
        if when <= now:
            # Reinicio o /start después de la hora: se envía ya si aún es de día.
            if now.time() < time(21, 0):
                when = now + timedelta(seconds=20)
            else:
                return
        jq.run_once(self.job_daily, when=when, name="daily")
        log.info("Porción de hoy programada para %s (Fajr %s)", when, fajr)

    # ---------- comandos ----------
    async def cmd_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self.allowed(update):
            await update.message.reply_text("Este bot es privado.")
            return
        self.db.set("owner_user_id", update.effective_user.id)
        self.db.set("owner_chat_id", update.effective_chat.id)
        name = self.cfg.user_name
        await update.message.reply_text(
            f"Bismillah, {esc(name)}.\n\n"
            f"Cada día, unos {self.cfg.fajr_offset_min} min después de Fajr ({esc(self.city()[0])}), te llega tu porción "
            "del Corán aquí mismo. Leer el mensaje ya es cumplir. Avanzas en orden por el mushaf.\n\n"
            "• <b>✅ Leído</b>: cuenta la racha y avanza.\n"
            "• <b>💡 Explícamela</b>: la idea central en palabras sencillas.\n"
            "• <b>➕ Más</b>: otra porción si te quedas con ganas.\n\n"
            "Escríbeme cuando quieras cómo vas (trabajo, estrés, familia…). "
            "Lo uso para que los mensajes te hablen a ti.\n\n"
            "/ahora · /progreso · /hadiz · /dua · /porcion · /ciudad · /ayuda",
            parse_mode=HTML,
        )
        context.job_queue.run_once(self.schedule_today, when=2)

    async def cmd_ahora(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self.allowed(update) or not self.chat_id():
            return
        kind = "manual" if self.db.daily_for_day(self.today()) else "daily"
        await self.send_portion(context.bot, kind)

    async def cmd_progreso(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self.allowed(update):
            return
        st = self.stats()
        nxt = self.q.get(self.db.get_int("position", 1))
        letters = self.db.get_int("total_letters")
        await update.message.reply_text(
            f"🔥 Racha: <b>{st['racha']}</b> días (mejor: {self.db.get_int('best_streak')})\n"
            f"📖 Khatma: <b>{st['khatma']}%</b> · khatmas completas: {self.db.get_int('khatmas')}\n"
            f"Aleyas leídas: {self.db.get_int('total_ayat')} · ≈{letters * 10:,} hasanat\n"
            f"Siguiente: {esc(nxt['surah_name'])} {nxt['surah']}:{nxt['ayah']}".replace(",", "."),
            parse_mode=HTML,
        )

    async def cmd_contexto(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self.allowed(update):
            return
        text = " ".join(context.args)
        if not text:
            await update.message.reply_text("Escríbelo así: /contexto esta semana voy agobiado con el negocio")
            return
        self.db.add_note("contexto", text, self.now())
        await update.message.reply_text("Anotado. Lo tendré en cuenta en los próximos mensajes.")

    async def cmd_posicion(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self.allowed(update):
            return
        try:
            s, a = (int(x) for x in context.args[0].split(":"))
            n = self.q.find(s, a)
        except (IndexError, ValueError):
            n = None
        if not n:
            await update.message.reply_text("Usa el formato sura:aleya, por ejemplo /posicion 18:1")
            return
        self.db.set("position", n)
        st = self.stats()
        await update.message.reply_text(f"Hecho. Seguimos desde {s}:{a} (khatma al {st['khatma']}%).")

    async def cmd_ciudad(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self.allowed(update):
            return
        raw = " ".join(context.args)
        if "," not in raw:
            city, country = self.city()
            await update.message.reply_text(
                f"Ahora mismo: {city}, {country}.\nPara cambiar: /ciudad Tetouan, Morocco"
            )
            return
        city, country = (x.strip() for x in raw.split(",", 1))
        fajr, tzname = await prayer.fajr_time(
            self.now().date(), city, country, prayer.method_for(country, self.cfg.prayer_method)
        )
        if not fajr:
            await update.message.reply_text("No encuentro esa ciudad. Prueba en inglés: /ciudad Tetouan, Morocco")
            return
        self.db.set("city", city)
        self.db.set("country", country)
        if tzname:
            self.db.set("tz", tzname)
        await update.message.reply_text(
            f"Hecho: {city}, {country} ({tzname or self.cfg.tz}).\n"
            f"Fajr hoy: {fajr.strftime('%H:%M')}. Tu porción llegará unos {self.cfg.fajr_offset_min} min después."
        )
        context.job_queue.run_once(self.schedule_today, when=1)

    async def cmd_porcion(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self.allowed(update):
            return
        arg = (context.args[0] if context.args else "").lower().replace("á", "a")
        if arg not in PORTIONS:
            current = self.portion_size()[0]
            lines = [f"{'👉 ' if k == current else '• '}/porcion {k} — {v[2]}" for k, v in PORTIONS.items()]
            await update.message.reply_text("Elige el tamaño de tu porción diaria:\n\n" + "\n".join(lines))
            return
        self.db.set("portion", arg)
        await update.message.reply_text(
            f"Hecho: porción {arg} ({PORTIONS[arg][2]}). El botón ➕ Más te da otra igual cuando quieras."
        )

    async def send_msgs(self, bot, msgs: list[str], markup=None) -> None:
        for i, m in enumerate(msgs):
            await bot.send_message(
                self.chat_id(), m, parse_mode=HTML, disable_web_page_preview=True,
                reply_markup=markup if i == len(msgs) - 1 else None,
            )

    async def send_hadiz(self, bot) -> None:
        try:
            h = await self.hz.random_hadiz(self.db.seen("hadiz"))
        except Exception as e:
            log.warning("HadeethEnc falló: %s", e)
            h = None
        if not h:
            await bot.send_message(self.chat_id(), "No he podido conectar con HadeethEnc ahora. Prueba en un rato.")
            return
        self.db.add_seen("hadiz", h["id"], self.now())
        markup = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("💡 Explicación sencilla", callback_data=f"hzx:{h['id']}"),
                InlineKeyboardButton("🔤 Transliteración", callback_data=f"hzt:{h['id']}"),
            ],
            [InlineKeyboardButton("📜 Otro hadiz", callback_data="hz:new")],
        ])
        await self.send_msgs(bot, format_hadeeth(h, "📜 Hadiz"), markup)

    async def send_dua(self, bot, theme: str | None) -> None:
        if not self.hz.duas_ready:
            await bot.send_message(self.chat_id(), "Preparando las duas (solo la primera vez, menos de un minuto)…")
        d = await self.hz.random_dua(self.q, theme, self.db.seen("dua"))
        if not d:
            await bot.send_message(self.chat_id(), "No encuentro duas ahora mismo. Prueba en un rato.")
            return
        self.db.add_seen("dua", d["key"], self.now())
        label = hz.THEMES.get(theme, "🤲 Dua")
        buttons = [InlineKeyboardButton("🤲 Otra", callback_data=f"dua:{theme or 'all'}")]
        if d["source"] == "quran":
            portion = [self.q.get(n) for n in range(d["start"], d["end"] + 1)]
            parts = [(f"<b>{esc(label)}</b>", "")]
            parts += [(esc_ayah(t), "\n\n") for t in ayah_parts(portion, self.translit())]
            dalil = f"📚 <b>Dalil:</b> Corán, {esc(ref(portion))}"
            if d.get("note"):
                dalil += f"\n<i>{esc(d['note'])}</i>"
            parts.append((dalil, "\n\n"))
            msgs = pack(parts)
        else:
            try:
                h = await self.hz.one(d["id"])
            except Exception:
                await bot.send_message(self.chat_id(), "No he podido conectar con HadeethEnc. Prueba otra.")
                return
            recite = None
            if self.translit():
                await bot.send_chat_action(self.chat_id(), "typing")
                recite = await self.assist.recitation(d["id"], h.get("hadeeth_ar", ""))
            msgs = format_hadeeth(h, esc(label), recite)
            buttons.insert(0, InlineKeyboardButton("💡 Explicación sencilla", callback_data=f"hzx:{d['id']}"))
        markup = InlineKeyboardMarkup([buttons, [InlineKeyboardButton("🗂 Temas", callback_data="dua:menu")]])
        await self.send_msgs(bot, msgs, markup)

    async def cmd_hadiz(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self.allowed(update) or not self.chat_id():
            return
        await self.send_hadiz(context.bot)

    async def cmd_dua(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self.allowed(update) or not self.chat_id():
            return
        arg = (context.args[0] if context.args else "").lower()
        theme = DUA_ALIASES.get(arg) or DUA_ALIASES.get(hz.norm(arg))
        if not theme:
            await update.message.reply_text("¿Para qué quieres pedir hoy?", reply_markup=dua_menu())
            return
        await self.send_dua(context.bot, theme)

    async def cmd_transliteracion(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self.allowed(update):
            return
        arg = (context.args[0] if context.args else "").lower()
        if arg not in ("on", "off", "si", "sí", "no"):
            estado = "activada" if self.translit() else "desactivada"
            await update.message.reply_text(
                f"La transliteración está {estado}.\n/transliteracion on · /transliteracion off\n\n" + TL_LEGEND,
                parse_mode=HTML,
            )
            return
        on = arg in ("on", "si", "sí")
        self.db.set("translit", "on" if on else "off")
        await update.message.reply_text("Transliteración activada." if on else "Transliteración desactivada.")

    async def cmd_ayuda(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self.allowed(update):
            return
        await update.message.reply_text(
            "/ahora — te mando la porción ya\n"
            "/progreso — racha, khatma y hasanat\n"
            "/porcion — elegir cuánto lees cada día\n"
            "/hadiz — un hadiz con su dalil (fuente y grado)\n"
            "/dua — duas del Corán y la Sunna por tema (rizq, agradecimiento, protección, hidaya…)\n"
            "/transliteracion — activarla/desactivarla y ver cómo se lee\n"
            "/posicion 18:1 — saltar a una aleya\n"
            "/ciudad Tetouan, Morocco — cambiar ciudad (horario de Fajr)\n"
            "/contexto texto — cuéntame qué estás viviendo\n"
            "También puedes escribirme sin comando: contestar a la pregunta de reflexión, "
            "contarme cómo vas o preguntarme si no entiendes algo."
        )

    # ---------- botones y texto ----------
    async def on_button(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        q = update.callback_query
        if not self.allowed(update):
            await q.answer()
            return
        if q.data.startswith(("dua:", "hz:", "hzx:", "hzo:", "hzt:")):
            await q.answer()
            kind, _, arg = q.data.partition(":")
            if kind == "hz":
                await self.send_hadiz(context.bot)
            elif kind in ("hzx", "hzo", "hzt"):
                try:
                    h = await self.hz.one(arg)
                except Exception:
                    await context.bot.send_message(self.chat_id(), "No he podido conectar con HadeethEnc ahora.")
                    return
                if kind == "hzo":
                    await self.send_msgs(context.bot, format_explanation(h))
                elif kind == "hzx":
                    await context.bot.send_chat_action(self.chat_id(), "typing")
                    simple = await self.assist.simple_explanation(arg, h)
                    if not simple:
                        await self.send_msgs(context.bot, format_explanation(h))
                        return
                    msgs = pack([
                        ("💡 <b>Explicación sencilla</b>", ""),
                        (esc(simple), "\n\n"),
                        ("<i>Resumen hecho con IA a partir de la explicación de los sabios de HadeethEnc.</i>", "\n\n"),
                    ])
                    markup = InlineKeyboardMarkup(
                        [[InlineKeyboardButton("📖 Explicación original", callback_data=f"hzo:{arg}")]]
                    )
                    await self.send_msgs(context.bot, msgs, markup)
                else:
                    await context.bot.send_chat_action(self.chat_id(), "typing")
                    tl = await self.assist.transliterate(f"hadiz_{arg}", h.get("hadeeth_ar", ""))
                    if not tl:
                        await context.bot.send_message(self.chat_id(), "Ahora no puedo hacer la transliteración.")
                        return
                    await self.send_msgs(context.bot, pack([
                        ("🔤 <b>Transliteración</b>", ""),
                        (f"<i>{esc(tl)}</i>", "\n\n"),
                        ("<i>Aproximada, hecha con IA. Para pronunciar bien, mejor escucharlo de alguien que sepa.</i>",
                         "\n\n"),
                    ]))
            elif arg == "menu":
                await context.bot.send_message(self.chat_id(), "¿Para qué quieres pedir?", reply_markup=dua_menu())
            else:
                await self.send_dua(context.bot, None if arg == "all" else arg)
            return
        action, _, did = q.data.partition(":")
        d = self.db.delivery(int(did)) if did.isdigit() else None
        if not d:
            await q.answer("No encuentro esa porción.")
            return
        if action == "read":
            await self.do_read(q, context, d)
        elif action == "explain":
            await self.do_explain(q, context, d)
        elif action == "more":
            await self.do_more(q, context, d)
        else:
            await q.answer()

    async def do_read(self, q, context, d, silent: bool = False) -> None:
        if d["read_at"]:
            if not silent:
                await q.answer("Ya estaba contada ✅")
            return
        if not silent:
            await q.answer("Alhamdulillah ✅")
        portion = self.portion_of(d)
        khatma = self.register_read(portion)
        self.db.mark_read(d["id"], self.now())
        try:
            await q.edit_message_reply_markup(keyboard(d["id"], read=True))
        except BadRequest:
            pass
        st = self.stats()
        text = (
            f"✅ Hecho. Racha: <b>{st['racha']}</b> {'día' if st['racha'] == 1 else 'días'} · Khatma: {st['khatma']}% · "
            f"+≈{letters_of(portion) * 10} hasanat"
        )
        if khatma:
            text += f"\n\n🎉 <b>Has completado el Corán.</b> Khatma nº {self.db.get_int('khatmas')}. Que Allah te la acepte."
        if d["question"] and not silent:
            text += f"\n\n🤔 Si te sale, contéstame en una línea:\n<i>{esc(d['question'])}</i>"
            self.db.set("awaiting_reflection", d["id"])
        await context.bot.send_message(self.chat_id(), text, parse_mode=HTML)

    async def do_explain(self, q, context, d) -> None:
        await q.answer("Un momento…")
        portion = self.portion_of(d)
        r = ref(portion)
        raw = await ai.complete(
            self.cfg, cw.EXPLAIN_SYSTEM.format(ref=r), f"{r}\n{translation_block(portion)}", 500
        )
        body = raw or f"Ahora no puedo generar la explicación. Mira el tafsir Ibn Kathir de {r}."
        await context.bot.send_message(
            self.chat_id(),
            f"💡 <b>{esc(r)}</b>\n\n{esc(body)}\n\n"
            "<i>Explicación sencilla hecha con IA a partir de la traducción. No sustituye a un tafsir.</i>",
            parse_mode=HTML,
        )

    async def do_more(self, q, context, d) -> None:
        await q.answer()
        if not d["read_at"]:
            await self.do_read(q, context, d, silent=True)
        portion = self.next_portion()
        did = self.db.add_delivery(
            self.today(), "extra", portion[0]["n"], portion[-1]["n"], None, None, None, self.now()
        )
        msgs = format_portion("", portion, "", self.translit())
        for i, m in enumerate(msgs):
            await context.bot.send_message(
                self.chat_id(), m, parse_mode=HTML, reply_markup=keyboard(did) if i == len(msgs) - 1 else None
            )

    async def on_text(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self.allowed(update) or not update.message:
            return
        text = update.message.text
        awaiting = bool(self.db.get("awaiting_reflection"))
        last = self.db.last_with_question()
        portion = self.portion_of(last) if last else []
        prompt = cw.build_chat_prompt(
            ref(portion) if portion else "",
            translation_block(portion) if portion else "",
            last["question"] if last else "",
            awaiting,
            self.db.recent_notes("contexto", 5),
            self.db.recent_chat(6),
            text,
        )
        await context.bot.send_chat_action(update.effective_chat.id, "typing")
        data = cw.parse_chat(await ai.complete(self.cfg, cw.CHAT_SYSTEM.format(name=self.cfg.user_name), prompt, 600))
        if not data:  # sin IA: comportamiento básico
            if awaiting:
                self.db.add_note("reflexion", text, self.now())
                self.db.set("awaiting_reflection", "")
                await update.message.reply_text("Guardado 🤍 Lo tendré en cuenta.")
            else:
                self.db.add_note("contexto", text, self.now())
                await update.message.reply_text("Anotado. Lo usaré para hablarte estos días.")
            return
        tipo, guardar, respuesta = data
        if tipo == "reflexion":
            self.db.add_note("reflexion", text, self.now())
            self.db.set("awaiting_reflection", "")
        elif tipo == "contexto":
            self.db.add_note("contexto", guardar or text, self.now())
        elif guardar:
            self.db.add_note("contexto", guardar, self.now())
        self.db.add_chat("user", text, self.now())
        self.db.add_chat("bot", respuesta, self.now())
        await update.message.reply_text(respuesta)

    async def post_init(self, app: Application) -> None:
        app.create_task(self.hz.duas(self.q))
        await app.bot.set_my_commands(
            [
                BotCommand("ahora", "Mándame la porción ya"),
                BotCommand("progreso", "Racha, khatma y hasanat"),
                BotCommand("contexto", "Cuéntame qué estás viviendo"),
                BotCommand("hadiz", "Un hadiz con su dalil"),
                BotCommand("dua", "Duas por tema: rizq, protección, hidaya…"),
                BotCommand("porcion", "Cuánto lees cada día"),
                BotCommand("transliteracion", "Mostrar u ocultar la pronunciación"),
                BotCommand("ciudad", "Cambiar ciudad (ej. Tetouan, Morocco)"),
                BotCommand("posicion", "Saltar a una aleya (ej. 18:1)"),
                BotCommand("ayuda", "Cómo funciona"),
            ]
        )


def build_app(cfg: config_mod.Config) -> Application:
    os.makedirs(cfg.data_dir, exist_ok=True)
    db = DB(os.path.join(cfg.data_dir, "bot.db"))
    quran = Quran.load(cfg.data_dir, cfg.translation)
    bot = CoranBot(cfg, db, quran)
    app = (
        Application.builder()
        .token(cfg.telegram_token)
        .post_init(bot.post_init)
        .build()
    )
    app.add_handler(CommandHandler("start", bot.cmd_start))
    app.add_handler(CommandHandler("ahora", bot.cmd_ahora))
    app.add_handler(CommandHandler("progreso", bot.cmd_progreso))
    app.add_handler(CommandHandler("contexto", bot.cmd_contexto))
    app.add_handler(CommandHandler("posicion", bot.cmd_posicion))
    app.add_handler(CommandHandler("ciudad", bot.cmd_ciudad))
    app.add_handler(CommandHandler("porcion", bot.cmd_porcion))
    app.add_handler(CommandHandler("hadiz", bot.cmd_hadiz))
    app.add_handler(CommandHandler("dua", bot.cmd_dua))
    app.add_handler(CommandHandler("transliteracion", bot.cmd_transliteracion))
    app.add_handler(CommandHandler("ayuda", bot.cmd_ayuda))
    app.add_handler(CallbackQueryHandler(bot.on_button))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, bot.on_text))
    app.job_queue.run_repeating(bot.schedule_today, interval=3600, first=5, name="planner")
    app.bot_data["coran"] = bot
    return app


def main() -> None:
    logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    cfg = config_mod.load()
    if not cfg.telegram_token:
        raise SystemExit("Falta TELEGRAM_TOKEN en el archivo .env")
    build_app(cfg).run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
