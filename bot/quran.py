"""Texto del Corán (árabe uthmani + traducción) descargado una vez de api.alquran.cloud y cacheado."""
import json
import logging
import os
import unicodedata

import httpx

log = logging.getLogger(__name__)

TOTAL_AYAT = 6236
API = "https://api.alquran.cloud/v1/quran/{edition}"
TRANSLIT = "en.transliteration"
AR_DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")


def _download(edition: str) -> list[dict]:
    r = httpx.get(API.format(edition=edition), timeout=120)
    r.raise_for_status()
    out = []
    for surah in r.json()["data"]["surahs"]:
        for a in surah["ayahs"]:
            out.append(
                {
                    "n": a["number"],
                    "surah": surah["number"],
                    "surah_name": surah["englishName"],
                    "surah_ar": surah["name"],
                    "ayah": a["numberInSurah"],
                    "text": a["text"],
                }
            )
    return out


def count_letters(text: str) -> int:
    """Letras árabes aproximadas (sin harakat ni signos)."""
    return sum(1 for c in text if unicodedata.category(c) == "Lo")


class Quran:
    def __init__(self, ayat: list[dict]):
        self.ayat = ayat  # index 0 -> ayah global 1
        assert len(ayat) == TOTAL_AYAT, f"Corán incompleto: {len(ayat)} aleyas"

    @classmethod
    def load(cls, data_dir: str, translation: str) -> "Quran":
        path = os.path.join(data_dir, f"quran_{translation}.json")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                ayat = json.load(f)
            if "tl" not in ayat[0]:  # caché antigua: añadir transliteración
                try:
                    log.info("Descargando la transliteración del Corán...")
                    for a, t in zip(ayat, _download(TRANSLIT)):
                        a["tl"] = t["text"]
                    with open(path, "w", encoding="utf-8") as f:
                        json.dump(ayat, f, ensure_ascii=False)
                except Exception as e:
                    log.warning("Sin transliteración por ahora: %s", e)
            return cls(ayat)
        log.info("Descargando el Corán (uthmani + %s)...", translation)
        ar = _download("quran-uthmani")
        tr = _download(translation)
        tl = _download(TRANSLIT)
        ayat = []
        for a, t, l in zip(ar, tr, tl):
            item = {k: v for k, v in a.items() if k != "text"}
            item["ar"] = a["text"]
            item["es"] = t["text"]
            item["tl"] = l["text"]
            ayat.append(item)
        os.makedirs(data_dir, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(ayat, f, ensure_ascii=False)
        return cls(ayat)

    def get(self, n: int) -> dict:
        return self.ayat[n - 1]

    def portion(self, start: int, min_letters: int, max_ayat: int, cross_surah: bool = False) -> list[dict]:
        """Aleyas desde `start` hasta llegar a min_letters (cruza de sura solo si cross_surah)."""
        first = self.get(start)
        out = [first]
        letters = count_letters(first["ar"])
        n = start + 1
        while n <= TOTAL_AYAT and len(out) < max_ayat and letters < min_letters:
            a = self.get(n)
            if a["surah"] != first["surah"] and not cross_surah:
                break
            out.append(a)
            letters += count_letters(a["ar"])
            n += 1
        return out

    def find(self, surah: int, ayah: int) -> int | None:
        for a in self.ayat:
            if a["surah"] == surah and a["ayah"] == ayah:
                return a["n"]
        return None


def ref(portion: list[dict]) -> str:
    a, b = portion[0], portion[-1]
    if a["surah"] != b["surah"]:
        return f"{a['surah_name']} {a['surah']}:{a['ayah']} – {b['surah_name']} {b['surah']}:{b['ayah']}"
    rng = f"{a['ayah']}" if a is b else f"{a['ayah']}-{b['ayah']}"
    return f"{a['surah_name']} ({a['surah']}:{rng})"


def letters_of(portion: list[dict]) -> int:
    return sum(count_letters(a["ar"]) for a in portion)


def arabic_parts(portion: list[dict]) -> list[str]:
    return [f"{a['ar']} ﴿{str(a['ayah']).translate(AR_DIGITS)}﴾" for a in portion]


def translation_parts(portion: list[dict]) -> list[str]:
    out, prev = [], portion[0]["surah"]
    for a in portion:
        line = f"({a['ayah']}) {a['es']}"
        if a["surah"] != prev:
            line = f"— {a['surah_name']} ({a['surah']}) —\n{line}"
            prev = a["surah"]
        out.append(line)
    return out


def arabic_block(portion: list[dict]) -> str:
    return " ".join(arabic_parts(portion))


def translation_block(portion: list[dict]) -> str:
    return "\n".join(translation_parts(portion))


def ayah_parts(portion: list[dict], translit: bool = True) -> list[str]:
    """Una pieza por aleya: árabe, transliteración (si hay) y traducción juntas."""
    out, prev = [], portion[0]["surah"]
    for a in portion:
        num = str(a["ayah"]).translate(AR_DIGITS)
        lines = []
        if a["surah"] != prev:
            lines.append(f"— {a['surah_name']} ({a['surah']}) —")
            prev = a["surah"]
        lines.append(f"{a['ar']} ﴿{num}﴾")
        if translit and a.get("tl"):
            lines.append(f"\x00{a['tl']}\x01")  # marcas para poner en cursiva tras escapar
        lines.append(f"({a['ayah']}) {a['es']}")
        out.append("\n".join(lines))
    return out
