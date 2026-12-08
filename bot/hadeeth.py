"""Hadices y duas verificados.

- Hadices y duas de la Sunna: HadeethEnc.com (Enciclopedia de Hadices Traducidos), con traducción
  revisada al español, fuente (quién lo registró), grado de autenticidad y explicación de sabios.
- Duas del Corán: texto exacto de la caché del Corán.
Aquí NO interviene la IA: nada de texto religioso generado.
"""
import asyncio
import json
import logging
import os
import random
import time
import unicodedata

import httpx

log = logging.getLogger(__name__)

API = "https://hadeethenc.com/api/v1"
LANG = "es"

# Categorías raíz para /hadiz (id -> peso aproximado = nº de hadices)
HADIZ_CATS = {"5": 684, "3": 416}  # Virtudes y modales · Doctrina

# Categorías de súplicas y dhikr, con tema forzado si aplica.
# (Tawba, 321, se excluye: tiene relatos largos que no son súplicas)
DUA_CATS = {"313": None, "307": "ansiedad", "308": None, "302": None, "301": None}

# Una dua es corta; los relatos largos se descartan aunque estén en estas categorías
DUA_MAX_ES = 900
DUA_MAX_AR = 800
HADIZ_MAX_AR = 1600

THEMES = {
    "rizq": "💰 Rizq (sustento)",
    "proteccion": "🛡️ Protección",
    "perdon": "🌿 Perdón y salvación",
    "hidaya": "🧭 Hidaya (guía)",
    "ansiedad": "🌧️ Ansiedad y dificultad",
    "salud": "🩺 Salud y bienestar",
    "familia": "👨‍👩‍👧 Familia",
}

KEYWORDS = {
    "rizq": ["sustento", "provision", "riqueza", "pobreza", "deuda", "halal", "bienes", "bendicion", "suficien"],
    "proteccion": ["proteg", "refugio", "amparo", "dano", "satan", "shaytan", "envidia", "resguard",
                   "mal de", "maldad"],  # sin "preserv": daba falsos positivos
    "perdon": ["perdon", "pecado", "fuego", "infierno", "paraiso", "arrepent", "misericordia", "salva",
               "absuelv", "faltas"],
    "hidaya": ["guia", "guiame", "rectitud", "firme", "corazon", "conocimiento", "camino recto", "fe "],
    "ansiedad": ["preocupa", "tristeza", "angustia", "afliccion", "ansiedad", "dificultad", "adversidad",
                 "pena", "calamidad", "desgracia", "agobi"],
    "salud": ["salud", "bienestar", "enfermedad", "cura", "sana", "dolor"],
    "familia": ["padres", "hijos", "esposa", "esposo", "familia", "descendencia"],
}

# Duas y dhikr del Corán: (sura, aleya inicial, aleya final, temas)
QURAN_DUAS = [
    (28, 24, 24, {"rizq"}),
    (5, 114, 114, {"rizq"}),
    (23, 29, 29, {"rizq"}),
    (23, 97, 98, {"proteccion"}),
    (113, 1, 5, {"proteccion"}),
    (114, 1, 6, {"proteccion"}),
    (2, 255, 255, {"proteccion"}),
    (2, 201, 201, {"perdon", "rizq"}),
    (7, 23, 23, {"perdon"}),
    (3, 16, 16, {"perdon"}),
    (3, 193, 193, {"perdon"}),
    (25, 65, 66, {"perdon"}),
    (2, 286, 286, {"perdon"}),
    (59, 10, 10, {"perdon"}),
    (1, 6, 7, {"hidaya"}),
    (3, 8, 8, {"hidaya"}),
    (20, 114, 114, {"hidaya"}),
    (18, 10, 10, {"hidaya"}),
    (20, 25, 28, {"hidaya"}),
    (21, 87, 87, {"ansiedad"}),
    (3, 173, 173, {"ansiedad"}),
    (9, 129, 129, {"ansiedad"}),
    (21, 83, 83, {"ansiedad", "salud"}),
    (2, 250, 250, {"ansiedad"}),
    (25, 74, 74, {"familia"}),
    (14, 40, 41, {"familia", "perdon"}),
    (46, 15, 15, {"familia"}),
    (3, 38, 38, {"familia"}),
    (17, 24, 24, {"familia"}),
]


def norm(s: str) -> str:
    s = unicodedata.normalize("NFD", s.lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def themes_for(text: str) -> set[str]:
    t = norm(text)
    return {theme for theme, words in KEYWORDS.items() if any(w in t for w in words)}


def link(hid: str) -> str:
    return f"https://hadeethenc.com/{LANG}/browse/hadith/{hid}"


class HadeethEnc:
    def __init__(self, data_dir: str):
        self.dir = os.path.join(data_dir, "hadeethenc")
        os.makedirs(self.dir, exist_ok=True)
        self.lock = asyncio.Lock()
        self._duas: list[dict] | None = None

    async def _get(self, path: str, **params):
        params["language"] = LANG
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.get(f"{API}{path}", params=params)
            r.raise_for_status()
            return r.json()

    def _cache(self, name: str):
        return os.path.join(self.dir, name)

    async def ids(self, cat: str) -> list[str]:
        path = self._cache(f"ids_{cat}.json")
        if os.path.exists(path) and time.time() - os.path.getmtime(path) < 30 * 86400:
            with open(path) as f:
                return json.load(f)
        out, page = [], 1
        while True:
            data = await self._get("/hadeeths/list/", category_id=cat, page=page, per_page=100)
            out += [str(h["id"]) for h in data.get("data", [])]
            if page >= int(data.get("meta", {}).get("last_page", 1)):
                break
            page += 1
        with open(path, "w") as f:
            json.dump(out, f)
        return out

    async def one(self, hid: str) -> dict:
        path = self._cache(f"{hid}.json")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        data = await self._get("/hadeeths/one/", id=hid)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        return data

    async def random_hadiz(self, seen: set[str], max_len: int = 1400) -> dict | None:
        cats = list(HADIZ_CATS)
        cat = random.choices(cats, weights=[HADIZ_CATS[c] for c in cats])[0]
        all_ids = await self.ids(cat)
        fresh = [i for i in all_ids if i not in seen]
        old = [i for i in all_ids if i in seen]
        random.shuffle(fresh)
        random.shuffle(old)
        for hid in (fresh[:8] + old[:4]):  # primero no vistos; si ninguno vale, se repite alguno
            h = await self.one(hid)
            if h.get("hadeeth") and len(h["hadeeth"]) <= max_len and len(h.get("hadeeth_ar", "")) <= HADIZ_MAX_AR:
                return h
        return None

    async def duas(self, quran) -> list[dict]:
        """Índice de duas (Corán + Sunna) con sus temas. Se construye una vez y se cachea."""
        async with self.lock:
            if self._duas is not None:
                return self._duas
            items, failed = [], False
            for s, a, b, themes in QURAN_DUAS:
                start = quran.find(s, a)
                if start:
                    items.append({"key": f"q:{s}:{a}:{b}", "source": "quran", "start": start,
                                  "end": start + (b - a), "themes": sorted(themes)})
            for cat, forced in DUA_CATS.items():
                try:
                    for hid in await self.ids(cat):
                        h = await self.one(hid)
                        if len(h.get("hadeeth", "")) > DUA_MAX_ES or len(h.get("hadeeth_ar", "")) > DUA_MAX_AR:
                            continue  # relato largo, no una súplica
                        th = themes_for(f"{h.get('title', '')} {h.get('hadeeth', '')}")
                        if forced:
                            th.add(forced)
                        items.append({"key": f"h:{hid}", "source": "hadeeth", "id": hid, "themes": sorted(th)})
                        await asyncio.sleep(0.1)
                except Exception as e:  # si HadeethEnc no responde, al menos quedan las del Corán
                    failed = True
                    log.warning("No pude cargar duas de la categoría %s: %s", cat, e)
            merged: dict[str, dict] = {}
            for it in items:
                if it["key"] in merged:
                    merged[it["key"]]["themes"] = sorted(set(merged[it["key"]]["themes"]) | set(it["themes"]))
                else:
                    merged[it["key"]] = it
            result = list(merged.values())
            self._duas = None if failed else result  # si algo falló, se reintenta la próxima vez
            return result

    @property
    def duas_ready(self) -> bool:
        return self._duas is not None

    async def random_dua(self, quran, theme: str | None, seen: set[str]) -> dict | None:
        items = await self.duas(quran)
        pool = [d for d in items if theme is None or theme in d["themes"]]
        fresh = [d for d in pool if d["key"] not in seen] or pool
        return random.choice(fresh) if fresh else None
