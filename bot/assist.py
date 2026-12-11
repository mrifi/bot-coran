"""Ayudas con IA sobre textos que vienen de fuentes verificadas.

- Transliteración y explicación sencilla: la IA trabaja SOBRE el texto original y el resultado se
  marca siempre como hecho con IA.
- La extracción de la parte recitable de una dua se comprueba: el árabe que devuelve la IA tiene
  que aparecer literalmente en el hadiz original; si no, se descarta.
Todo se cachea en disco para no gastar llamadas ni cambiar de versión cada vez.
"""
import json
import os
import re
import unicodedata

from . import ai
from .config import Config

TL_SCHEME = """Sistema de transliteración (el mismo que Quran.com, letra a letra): vocales largas con \
macrón (ā, ī, ū); ث = th, ذ = dh, ش = sh, خ = kh, غ = gh; enfáticas con punto debajo: ح = ḥ, ص = ṣ, \
ض = ḍ, ط = ṭ, ظ = ẓ; ع = ʿ; hamza = '; د = d, ز = z, ق = q; artículo con guion (al-, l-). Sin \
asimilaciones fonéticas: cada letra árabe se ve en la transliteración."""

RECITE_SYSTEM = """Te paso un hadiz en árabe que contiene una súplica (dua) o un dhikr. Extrae SOLO las \
palabras que se recitan, copiándolas EXACTAMENTE del texto árabe que te paso, sin cambiar, corregir ni añadir \
nada (omite la cadena de transmisión y el relato). Después escribe su transliteración latina.
""" + TL_SCHEME + """
Responde SOLO JSON: {"arabe": "...", "transliteracion": "..."}
Si no hay ninguna dua o dhikr que recitar, responde {"arabe": "", "transliteracion": ""}."""

TRANSLIT_SYSTEM = """Translitera al alfabeto latino este texto árabe para poder leerlo en voz alta. No traduzcas, \
no resumas, no añadas nada. Devuelve solo la transliteración.
""" + TL_SCHEME

SIMPLE_SYSTEM = """Reescribe esta explicación de un hadiz en español muy sencillo, como se lo contarías a un \
amigo que no ha estudiado religión.
Reglas:
- Usa SOLO la información de la explicación y los beneficios que te paso. No añadas hadices, aleyas, \
opiniones ni datos nuevos.
- Frases cortas. Si sale una palabra técnica (tawhid, shirk, sunna…), explícala entre paréntesis en pocas palabras.
- Máximo 120 palabras.
- Formato: 2-4 frases con la idea principal. Luego una línea que empiece por "Para tu día:" con 1-2 cosas \
concretas que se pueden aplicar, sacadas de los beneficios.
Sin títulos ni markdown."""


def normalize_ar(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if unicodedata.category(c) != "Mn" and c != "ـ")
    s = re.sub("[أإآٱ]", "ا", s).replace("ى", "ي").replace("ة", "ه").replace("ؤ", "و").replace("ئ", "ي")
    s = re.sub(r"[^ء-ي ]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _json(raw: str | None) -> dict | None:
    if not raw:
        return None
    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return None


class Assist:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.dir = os.path.join(cfg.data_dir, "ia_cache")
        os.makedirs(self.dir, exist_ok=True)

    def _load(self, key: str):
        path = os.path.join(self.dir, f"{key}.json")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        return None

    def _save(self, key: str, value) -> None:
        with open(os.path.join(self.dir, f"{key}.json"), "w", encoding="utf-8") as f:
            json.dump(value, f, ensure_ascii=False)

    async def recitation(self, hid: str, hadeeth_ar: str) -> tuple[str, str] | None:
        """(árabe para recitar, transliteración) o None. Comprueba que el árabe es literal del hadiz."""
        key = f"recita2_{hid}"
        cached = self._load(key)
        if cached is not None:
            return (cached["arabe"], cached["tl"]) if cached else None
        data = _json(await ai.complete(self.cfg, RECITE_SYSTEM, hadeeth_ar, 600))
        if data is None:
            return None  # IA caída: no se cachea, se reintentará
        arabe = str(data.get("arabe", "")).strip()
        tl = str(data.get("transliteracion", "")).strip()
        ok = len(normalize_ar(arabe)) >= 8 and tl and normalize_ar(arabe) in normalize_ar(hadeeth_ar)
        self._save(key, {"arabe": arabe, "tl": tl} if ok else {})
        return (arabe, tl) if ok else None

    async def transliterate(self, key: str, arabic: str) -> str | None:
        cache_key = f"tl2_{key}"
        cached = self._load(cache_key)
        if cached:
            return cached["tl"]
        tl = await ai.complete(self.cfg, TRANSLIT_SYSTEM, arabic, 1500)
        if tl:
            self._save(cache_key, {"tl": tl})
        return tl

    async def simple_explanation(self, hid: str, h: dict) -> str | None:
        key = f"sencilla_{hid}"
        cached = self._load(key)
        if cached:
            return cached["text"]
        hints = "\n".join(f"- {x}" for x in (h.get("hints") or []) if x)
        src = f"HADIZ: {h.get('hadeeth', '')}\n\nEXPLICACIÓN: {h.get('explanation', '')}\n\nBENEFICIOS:\n{hints}"
        text = await ai.complete(self.cfg, SIMPLE_SYSTEM, src[:6000], 600)
        if text:
            self._save(key, {"text": text})
        return text
