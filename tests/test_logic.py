"""Tests offline: Corán sintético, sin Telegram ni IA."""
import asyncio
import json
import random
from datetime import time, timedelta
from types import SimpleNamespace

import pytest

from bot import config as config_mod
from bot import copywriting as cw
from bot.db import DB
from bot.main import CoranBot, build_app, format_portion, keyboard
from bot.quran import TOTAL_AYAT, Quran, count_letters, ref

# 114 suras sintéticas que suman 6236 aleyas
SIZES = [7, 286] + [52] * 112
SIZES[-1] += TOTAL_AYAT - sum(SIZES)


def fake_quran() -> Quran:
    ayat, n = [], 1
    for s, size in enumerate(SIZES, start=1):
        for a in range(1, size + 1):
            # árabe con harakat: "بِسْمِ" -> 3 letras
            ar = "بِسْمِ " * (60 if (s, a) == (2, 282) else 10)
            ayat.append({"n": n, "surah": s, "surah_name": f"Sura{s}", "surah_ar": "س", "ayah": a,
                         "ar": ar.strip(), "es": f"Traducción {s}:{a} <tag> & cosas", "tl": f"translit {s}:{a}"})
            n += 1
    return Quran(ayat)


@pytest.fixture
def bot(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    cfg = config_mod.load()
    return CoranBot(cfg, DB(str(tmp_path / "t.db")), fake_quran())


def test_count_letters_ignores_harakat():
    assert count_letters("بِسْمِ") == 3
    assert count_letters("ٱللَّهِ") == 4  # alif wasla, lam, lam, ha


def test_portion_stops_at_min_letters_and_surah_end():
    q = fake_quran()
    p = q.portion(1, 150, 5)  # 30 letras por aleya -> 5 aleyas
    assert [a["ayah"] for a in p] == [1, 2, 3, 4, 5]
    p = q.portion(6, 150, 5)  # sura 1 acaba en la 7
    assert [a["ayah"] for a in p] == [6, 7]
    assert ref(p) == "Sura1 (1:6-7)"
    long = q.find(2, 282)
    assert len(q.portion(long, 150, 5)) == 1


def test_read_advances_streak_and_khatma(bot):
    p = bot.q.portion(1, 150, 5)
    bot.register_read(p)
    assert bot.db.get_int("position") == 6
    assert bot.current_streak() == 1
    # mismo día no suma racha
    bot.register_read(bot.q.portion(6, 150, 5))
    assert bot.current_streak() == 1
    # ayer leído -> racha 2
    yesterday = (bot.now().date() - timedelta(days=1)).isoformat()
    bot.db.set("last_read_day", yesterday)
    bot.register_read(bot.q.portion(8, 150, 5))
    assert bot.current_streak() == 2
    # hace 3 días -> racha rota
    bot.db.set("last_read_day", (bot.now().date() - timedelta(days=3)).isoformat())
    assert bot.current_streak() == 0
    # khatma
    bot.db.set("position", TOTAL_AYAT)
    assert bot.register_read([bot.q.get(TOTAL_AYAT)]) is True
    assert bot.db.get_int("position") == 1 and bot.db.get_int("khatmas") == 1


def test_format_escapes_and_splits():
    q = fake_quran()
    msgs = format_portion("Gancho <b>", q.portion(1, 150, 5), "¿Pregunta?")
    assert len(msgs) == 1 and "&lt;tag&gt; &amp;" in msgs[0] and "Gancho &lt;b&gt;" in msgs[0]
    big = [dict(a, es="x" * 1500) for a in q.portion(1, 150, 5)]
    assert all(len(m) <= 3900 for m in format_portion("h", big, "q"))


def test_parse_ai_and_fallback():
    assert cw.parse_ai('blah {"gancho": "Hola", "pregunta": "¿Y tú?"} blah') == ("Hola", "¿Y tú?")
    assert cw.parse_ai("no json") is None
    assert cw.parse_ai('{"gancho": ""}') is None
    stats = {"racha": 3, "khatma": "1.0", "letras": 100, "hasanat": 1000, "sin_leer": 0}
    for _ in range(30):
        h, q = cw.fallback(stats)
        assert "{" not in h and h


def test_pick_angle_rotates():
    rng = random.Random(1)
    for _ in range(50):
        a = cw.pick_angle(["pregunta", "tiempo"], has_notes=False, rng=rng)
        assert a not in ("pregunta", "tiempo", "contexto")
    stats = {"racha": 0, "khatma": "0.0", "letras": 10, "hasanat": 100, "sin_leer": 2}
    for angle in cw.ANGLES:
        assert cw.build_user_prompt(angle, "R", "T", stats, ["n"], [], ["h"])
    assert "SEGUNDO aviso" in cw.build_user_prompt(None, "R", "T", stats, [], [], [])


class FakeBot:
    def __init__(self):
        self.sent = []

    async def send_message(self, chat, text, **kw):
        self.sent.append((chat, text, kw.get("reply_markup")))

    async def send_chat_action(self, chat, action):
        pass


def test_send_portion_without_ai_uses_fallback(bot):
    fb = FakeBot()
    assert asyncio.run(bot.send_portion(fb)) is None  # sin /start no envía
    bot.db.set("owner_chat_id", 42)
    did = asyncio.run(bot.send_portion(fb))
    # porción por defecto (300 letras, cruza de sura): 10 aleyas de 30 letras
    assert did and fb.sent[0][0] == 42 and "Sura1 1:1 – Sura2 2:3" in fb.sent[0][1]
    assert "— Sura2 (2) —" in fb.sent[0][1]
    d = bot.db.delivery(did)
    assert d["angle"] in cw.ANGLES and d["hook"]
    assert bot.db.daily_for_day(bot.today())["id"] == did
    assert bot.db.unread_streak() == 1


def test_buttons_flow(bot):
    bot.db.set("owner_chat_id", 42)
    fb = FakeBot()
    did = asyncio.run(bot.send_portion(fb))

    class Q:
        def __init__(self, data):
            self.data = data
            self.answers = []

        async def answer(self, text=None):
            self.answers.append(text)

        async def edit_message_reply_markup(self, markup):
            self.markup = markup

    ctx = SimpleNamespace(bot=fb)
    upd = lambda q: SimpleNamespace(callback_query=q, effective_user=SimpleNamespace(id=1))
    q = Q(f"read:{did}")
    asyncio.run(bot.on_button(upd(q), ctx))
    assert bot.db.delivery(did)["read_at"] and bot.db.get_int("position") == 11
    assert "Racha: <b>1</b> día ·" in fb.sent[-1][1]
    assert bot.db.get("awaiting_reflection") == str(did)
    q2 = Q(f"read:{did}")
    asyncio.run(bot.on_button(upd(q2), ctx))
    assert q2.answers == ["Ya estaba contada ✅"] and bot.db.get_int("position") == 11
    q3 = Q(f"more:{did}")
    asyncio.run(bot.on_button(upd(q3), ctx))
    assert "Sura2 (2:4-13)" in fb.sent[-1][1]
    extra = bot.db.conn.execute("SELECT id FROM deliveries WHERE kind='extra'").fetchone()["id"]
    assert bot.db.get_int("position") == 11  # no cuenta hasta pulsar Leído
    asyncio.run(bot.on_button(upd(Q(f"read:{extra}")), ctx))
    assert bot.db.get_int("position") == 21
    q4 = Q(f"explain:{did}")
    asyncio.run(bot.on_button(upd(q4), ctx))
    assert "tafsir Ibn Kathir" in fb.sent[-1][1]


def test_keyboard():
    assert len(keyboard(1).inline_keyboard) == 2
    assert len(keyboard(1, read=True).inline_keyboard) == 1


def test_build_app(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("TELEGRAM_TOKEN", "123456:ABCDEF")
    q = fake_quran()
    for a in q.ayat:
        a["tl_src"] = "quran.com"  # sin red en los tests
    with open(tmp_path / "quran_es.garcia.json", "w", encoding="utf-8") as f:
        json.dump(q.ayat, f)
    app = build_app(config_mod.load())
    names = [j.name for j in app.job_queue.jobs()]
    assert "planner" in names


class FakeJQ:
    def __init__(self):
        self.jobs = []

    def get_jobs_by_name(self, name):
        return [j for j in self.jobs if j["name"] == name]

    def run_once(self, cb, when, data=None, name=None):
        self.jobs.append({"cb": cb, "when": when, "data": data, "name": name})


def test_schedule_today(bot, monkeypatch):
    from bot import prayer

    async def fajr(*a):
        return time(6, 40), None

    monkeypatch.setattr(prayer, "fajr_time", fajr)
    jq = FakeJQ()
    ctx = SimpleNamespace(job_queue=jq)
    asyncio.run(bot.schedule_today(ctx))
    daily = jq.get_jobs_by_name("daily")
    now = bot.now()
    if now.time() < time(6, 55):
        assert daily and daily[0]["when"].time() == time(6, 55)
    elif now.time() < time(21, 0):
        assert daily and daily[0]["when"] > now
    else:
        assert not daily
    # con la diaria ya enviada y sin leer -> programa el segundo aviso (si cabe hoy)
    bot.db.set("owner_chat_id", 1)
    did = asyncio.run(bot.send_portion(FakeBot()))
    jq2 = FakeJQ()
    asyncio.run(bot.schedule_today(SimpleNamespace(job_queue=jq2)))
    asyncio.run(bot.schedule_today(SimpleNamespace(job_queue=jq2)))
    assert len(jq2.get_jobs_by_name(f"followup-{did}")) <= 1
    assert not jq2.get_jobs_by_name("daily")


def test_city_command_and_tz(bot, monkeypatch):
    from bot import prayer

    calls = []

    async def fajr(day, city, country, method):
        calls.append((city, country, method))
        return time(5, 41), "Africa/Casablanca"

    monkeypatch.setattr(prayer, "fajr_time", fajr)
    replies = []
    msg = SimpleNamespace(reply_text=lambda t: replies.append(t) or asyncio.sleep(0))
    jq = FakeJQ()
    upd = SimpleNamespace(effective_user=SimpleNamespace(id=1), message=msg)
    ctx = SimpleNamespace(args=["Tetouan,", "Morocco"], job_queue=jq)
    asyncio.run(bot.cmd_ciudad(upd, ctx))
    assert calls[-1] == ("Tetouan", "Morocco", 21)
    assert bot.city() == ("Tetouan", "Morocco") and str(bot.tz) == "Africa/Casablanca"
    assert "05:41" in replies[-1]


def test_porcion_command_and_long_split(bot):
    from bot.main import PORTIONS

    replies = []
    msg = SimpleNamespace(reply_text=lambda t: replies.append(t) or asyncio.sleep(0))
    upd = SimpleNamespace(effective_user=SimpleNamespace(id=1), message=msg)
    asyncio.run(bot.cmd_porcion(upd, SimpleNamespace(args=[])))
    assert "/porcion pagina" in replies[-1]
    asyncio.run(bot.cmd_porcion(upd, SimpleNamespace(args=["Página"])))
    assert bot.portion_size()[0] == "pagina"
    asyncio.run(bot.cmd_porcion(upd, SimpleNamespace(args=["doble"])))
    p = bot.next_portion()
    assert sum(len(a["ar"]) for a in p) > 0 and len(p) == min(PORTIONS["doble"][1], 37)
    big = [dict(a, es="palabra " * 120) for a in p]
    msgs = format_portion("gancho", big, "¿pregunta?")
    assert len(msgs) > 1 and all(len(m) <= 3900 for m in msgs)
    joined = "".join(msgs)
    assert joined.count("palabra") == 120 * len(big)  # nada cortado
    assert msgs[-1].endswith("</i>")


# ---------- hadices y duas (HadeethEnc simulado) ----------
FAKE_HADEETH = {
    "1": {"id": "1", "title": "Súplica de sustento", "hadeeth": "Oh Al-lah, te pido un sustento halal y bueno.",
          "hadeeth_ar": "اللهم إني أسألك رزقا طيبا", "attribution": "Registrado por Ibn Mayah", "grade": "Auténtico",
          "explanation": "Explicación <de> prueba.", "hints": ["Beneficio 1", "Beneficio 2"]},
    "2": {"id": "2", "title": "Refugio", "hadeeth": "Me refugio en Al-lah del mal de lo que ha creado.",
          "hadeeth_ar": "أعوذ بكلمات الله", "attribution": "Registrado por Muslim", "grade": "Auténtico",
          "explanation": "Otra explicación.", "hints": []},
    "3": {"id": "3", "title": "Hadiz", "hadeeth": "Las acciones son según las intenciones.",
          "hadeeth_ar": "إنما الأعمال بالنيات", "attribution": "Hadiz acordado", "grade": "Auténtico",
          "explanation": "Sobre la intención.", "hints": ["Purifica tu intención"]},
    "4": {"id": "4", "title": "Historia de Ka'b", "hadeeth": "Relato largo... espero que Al-lah me preserve. " * 60,
          "hadeeth_ar": "قصة طويلة " * 400, "attribution": "Hadiz acordado", "grade": "Auténtico",
          "explanation": "Larga.", "hints": []},
}


def fake_get(fail=False):
    async def _get(self, path, **params):
        if fail:
            raise RuntimeError("sin red")
        if path == "/hadeeths/list/":
            ids = {"313": ["1", "2", "4"], "307": ["2"], "321": ["4"], "5": ["3", "4"], "3": ["3"]}.get(params["category_id"], [])
            return {"data": [{"id": i} for i in ids], "meta": {"last_page": "1"}}
        return FAKE_HADEETH[params["id"]]
    return _get


def test_quran_dua_refs_exist_in_real_mushaf():
    from bot.hadeeth import QURAN_DUAS
    real = [7, 286, 200, 176, 120, 165, 206, 75, 129, 109, 123, 111, 43, 52, 99, 128, 111, 110, 98, 135, 112, 78,
            118, 64, 77, 227, 93, 88, 69, 60, 34, 30, 73, 54, 45, 83, 182, 88, 75, 85, 54, 53, 89, 59, 37, 35, 38,
            29, 18, 45, 60, 49, 62, 55, 78, 96, 29, 22, 24, 13, 14, 11, 11, 18, 12, 12, 30, 52, 52, 44, 28, 28, 20,
            56, 40, 31, 50, 40, 46, 42, 29, 19, 36, 25, 22, 17, 19, 26, 30, 20, 15, 21, 11, 8, 8, 19, 5, 8, 8, 11,
            11, 8, 3, 9, 5, 4, 7, 3, 6, 3, 5, 4, 5, 6]
    assert sum(real) == TOTAL_AYAT
    for s, a, b, themes, note in QURAN_DUAS:
        assert 1 <= a <= b <= real[s - 1], (s, a, b)
        assert themes


def test_themes_for():
    from bot.hadeeth import themes_for
    assert "rizq" in themes_for("Te pido un SUSTENTO halal")
    assert "proteccion" in themes_for("me refugio en Ti")
    assert "perdon" in themes_for("Perdóname mis pecados")
    assert "proteccion" not in themes_for("espero que Al-lah me preserve en lo que me queda")


def test_hadiz_and_dua_flow(bot, monkeypatch, tmp_path):
    from bot import hadeeth as hzmod
    monkeypatch.setattr(hzmod.HadeethEnc, "_get", fake_get())
    bot.db.set("owner_chat_id", 42)
    fb = FakeBot()
    for _ in range(10):
        asyncio.run(bot.send_hadiz(fb))
        assert "Relato largo" not in fb.sent[-1][1]  # demasiado largo para /hadiz
    text = fb.sent[-1][1]
    assert "Las acciones son según las intenciones." in text and "Hadiz acordado · Auténtico" in text
    assert "hadeethenc.com/es/browse/hadith/3" in text
    assert bot.db.seen("hadiz") == {"3"}  # el largo nunca se envía

    asyncio.run(bot.send_dua(fb, "rizq"))
    rizq_text = "".join(m[1] for m in fb.sent[-3:])
    assert "Dalil" in rizq_text
    items = asyncio.run(bot.hz.duas(bot.q))
    keys = {d["key"]: d for d in items}
    assert "ansiedad" in keys["h:2"]["themes"] and "proteccion" in keys["h:2"]["themes"]  # forzado + palabras
    assert "rizq" in keys["h:1"]["themes"]
    assert "h:4" not in keys  # los relatos largos no son duas
    for _ in range(20):
        asyncio.run(bot.send_dua(fb, "proteccion"))
    assert any("Me refugio" in m[1] for m in fb.sent)

    class Q:
        data = "hzx:1"
        async def answer(self, *a):
            pass
    upd = SimpleNamespace(callback_query=Q(), effective_user=SimpleNamespace(id=1))
    asyncio.run(bot.on_button(upd, SimpleNamespace(bot=fb)))
    assert "Explicación &lt;de&gt; prueba." in fb.sent[-1][1] and "• Beneficio 1" in fb.sent[-1][1]


def test_hadeethenc_down(bot, monkeypatch):
    from bot import hadeeth as hzmod
    monkeypatch.setattr(hzmod.HadeethEnc, "_get", fake_get(fail=True))
    bot.db.set("owner_chat_id", 42)
    fb = FakeBot()
    asyncio.run(bot.send_hadiz(fb))
    assert "No he podido conectar" in fb.sent[-1][1]
    asyncio.run(bot.send_dua(fb, "hidaya"))  # las del Corán siguen funcionando
    assert "Corán" in fb.sent[-1][1]
    assert not bot.hz.duas_ready  # se reintentará


def test_pack_never_exceeds_limit():
    from bot.main import pack
    msgs = pack([("a" * 9000, ""), ("b" * 100, "\n")])
    assert all(len(m) <= 3900 for m in msgs) and "".join(msgs).count("a") == 9000



# ---------- transliteración, explicación sencilla y conversación ----------
def fake_ai(answer):
    calls = []

    async def complete(cfg, system, user, max_tokens=400):
        calls.append((system, user))
        return answer(system, user) if callable(answer) else answer
    complete.calls = calls
    return complete


def test_translit_in_portion_and_toggle(bot):
    bot.db.set("owner_chat_id", 42)
    fb = FakeBot()
    asyncio.run(bot.send_portion(fb))
    assert "<i>translit 1:1</i>" in fb.sent[-1][1]
    replies = []
    msg = SimpleNamespace(reply_text=lambda t: replies.append(t) or asyncio.sleep(0))
    upd = SimpleNamespace(effective_user=SimpleNamespace(id=1), message=msg)
    asyncio.run(bot.cmd_transliteracion(upd, SimpleNamespace(args=["off"])))
    assert not bot.translit()
    asyncio.run(bot.cmd_ahora(upd, SimpleNamespace(bot=fb)))
    assert "translit" not in fb.sent[-1][1]


def test_recitation_must_be_literal(bot, monkeypatch):
    from bot import ai as aimod
    src = "عن أبي هريرة قال: كان النبي يقول: اللَّهُمَّ إِنِّي أَسْأَلُكَ الْهُدَى وَالتُّقَى"
    monkeypatch.setattr(aimod, "complete", fake_ai('{"arabe": "اللهم إني أسألك الهدى والتقى", '
                                                   '"transliteracion": "Allaahumma innii as\'aluka al-hudaa"}'))
    r = asyncio.run(bot.assist.recitation("10", src))
    assert r and r[1].startswith("Allaahumma")
    monkeypatch.setattr(aimod, "complete", fake_ai('{"arabe": "اللهم ارزقني مالا كثيرا", "transliteracion": "x"}'))
    assert asyncio.run(bot.assist.recitation("11", src)) is None  # inventado: se descarta
    assert asyncio.run(bot.assist.recitation("11", src)) is None  # y queda cacheado como inválido


def test_simple_explanation_buttons(bot, monkeypatch):
    from bot import ai as aimod
    from bot import hadeeth as hzmod
    monkeypatch.setattr(hzmod.HadeethEnc, "_get", fake_get())
    monkeypatch.setattr(aimod, "complete", fake_ai("Idea sencilla.\nPara tu día: algo."))
    bot.db.set("owner_chat_id", 42)
    fb = FakeBot()

    class Q:
        def __init__(self, data):
            self.data = data
        async def answer(self, *a):
            pass
    upd = lambda d: SimpleNamespace(callback_query=Q(d), effective_user=SimpleNamespace(id=1))
    asyncio.run(bot.on_button(upd("hzx:3"), SimpleNamespace(bot=fb)))
    assert "Explicación sencilla" in fb.sent[-1][1] and "Para tu día" in fb.sent[-1][1]
    asyncio.run(bot.on_button(upd("hzo:3"), SimpleNamespace(bot=fb)))
    assert "Sobre la intención." in fb.sent[-1][1]
    asyncio.run(bot.on_button(upd("hzt:3"), SimpleNamespace(bot=fb)))
    assert "Transliteración" in fb.sent[-1][1]


def test_chat_understands_question_vs_reflection(bot, monkeypatch):
    from bot import ai as aimod
    bot.db.set("owner_chat_id", 42)
    fb = FakeBot()
    did = asyncio.run(bot.send_portion(fb))
    bot.db.conn.execute("UPDATE deliveries SET question='¿Qué harás hoy?' WHERE id=?", (did,))
    bot.db.set("awaiting_reflection", did)

    def answer(system, user):
        if "Bismillah" in user or "SU MENSAJE: no he entendido" in user:
            return '{"tipo": "pregunta", "guardar": "", "respuesta": "Te lo explico más fácil: ..."}'
        return '{"tipo": "reflexion", "guardar": "", "respuesta": "Bien visto."}'
    fake = fake_ai(answer)
    monkeypatch.setattr(aimod, "complete", fake)
    replies = []
    chat = SimpleNamespace(id=42)
    mk = lambda t: SimpleNamespace(effective_user=SimpleNamespace(id=1), effective_chat=chat,
                                   message=SimpleNamespace(text=t, reply_text=lambda r: replies.append(r) or asyncio.sleep(0)))
    ctx = SimpleNamespace(bot=fb)
    asyncio.run(bot.on_text(mk("no he entendido bien la pregunta"), ctx))
    assert replies[-1].startswith("Te lo explico")
    assert bot.db.get("awaiting_reflection")  # sigue esperando la reflexión
    assert "¿Qué harás hoy?" in fake.calls[-1][1] and "PORCIÓN DE HOY" in fake.calls[-1][1]
    asyncio.run(bot.on_text(mk("Iba a mirar el móvil primero"), ctx))
    assert replies[-1] == "Bien visto." and not bot.db.get("awaiting_reflection")
    assert any("mirar el móvil" in n for n in bot.db.recent_notes("reflexion", 5))
    assert "Él: no he entendido" in fake.calls[-1][1]  # lleva el historial


def test_chat_without_ai_falls_back(bot):
    replies = []
    upd = SimpleNamespace(effective_user=SimpleNamespace(id=1), effective_chat=SimpleNamespace(id=1),
                          message=SimpleNamespace(text="hola", reply_text=lambda r: replies.append(r) or asyncio.sleep(0)))
    asyncio.run(bot.on_text(upd, SimpleNamespace(bot=FakeBot())))
    assert replies[-1].startswith("Anotado")


def test_new_dua_themes(bot, monkeypatch):
    from bot import hadeeth as hzmod
    from bot.main import DUA_ALIASES
    monkeypatch.setattr(hzmod.HadeethEnc, "_get", fake_get())
    items = asyncio.run(bot.hz.duas(bot.q))
    themes = set().union(*(set(d["themes"]) for d in items))
    for t in ("shukr", "sabr", "viaje", "dormir", "manana", "conocimiento"):
        assert t in themes, t
    assert DUA_ALIASES["agradecimiento"] == "shukr"


# ---------- transliteración de quran.com ----------
def fake_qc_get(sizes, fail_chapter=None):
    calls = []

    def get(url, params=None, timeout=None):
        chapter = int(url.rstrip("/").split("/")[-1])
        calls.append((chapter, params["page"]))
        if chapter == fail_chapter:
            raise RuntimeError("caído")
        n, per, page = sizes[chapter - 1], params["per_page"], params["page"]
        first = (page - 1) * per + 1
        verses = [{"verse_key": f"{chapter}:{a}",
                   "words": [{"char_type_name": "word", "transliteration": {"text": "dhālika"}},
                             {"char_type_name": "word", "transliteration": {"text": f"w{chapter}:{a}"}},
                             {"char_type_name": "end", "transliteration": {"text": None}}]}
                  for a in range(first, min(first + per, n + 1))]
        data = {"verses": verses, "pagination": {"total_pages": (n + per - 1) // per}}
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: data)
    get.calls = calls
    return get


def test_qc_translit_replaces_old_cache(tmp_path, monkeypatch):
    from bot import quran as qmod
    monkeypatch.setattr(qmod.time, "sleep", lambda s: None)
    q = fake_quran()
    for a in q.ayat:
        a["tl"] = "Zaalikal Kitaabu"  # caché antigua de alquran.cloud
    path = tmp_path / "quran_es.garcia.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(q.ayat, f)
    get = fake_qc_get(SIZES)
    qmod.ensure_translit(q.ayat, str(path), get)
    assert q.get(9)["tl"] == "dhālika w2:2" and q.get(9)["tl_src"] == "quran.com"
    assert (2, 6) in get.calls  # Al-Baqara: 286 aleyas → 6 páginas de 50
    with open(path, encoding="utf-8") as f:
        assert json.load(f)[8]["tl"] == "dhālika w2:2"  # guardado
    n_calls = len(get.calls)
    qmod.ensure_translit(q.ayat, str(path), get)
    assert len(get.calls) == n_calls  # ya no se vuelve a descargar


def test_qc_translit_failure_keeps_old(tmp_path, monkeypatch):
    from bot import quran as qmod
    monkeypatch.setattr(qmod.time, "sleep", lambda s: None)
    q = fake_quran()
    qmod.ensure_translit(q.ayat, str(tmp_path / "x.json"), fake_qc_get(SIZES, fail_chapter=50))
    assert q.get(1)["tl"] == "translit 1:1" and "tl_src" not in q.get(1)


def test_translit_legend(bot):
    replies = []
    msg = SimpleNamespace(reply_text=lambda t, **kw: replies.append(t) or asyncio.sleep(0))
    upd = SimpleNamespace(effective_user=SimpleNamespace(id=1), message=msg)
    asyncio.run(bot.cmd_transliteracion(upd, SimpleNamespace(args=[])))
    assert "dh</b> = ذ" in replies[-1] and "<b>d</b> = د" in replies[-1]
