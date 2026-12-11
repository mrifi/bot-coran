# bot-coran: contexto del proyecto

Documento de referencia para mantener la consistencia del bot entre sesiones. **Léelo antes de tocar nada** y actualízalo cuando cambie algo importante (sección "Historial" al final).

## 1. Qué es y para quién

Bot **privado** de Telegram (un solo usuario: Rifi / Mohamed Rifi) para leer el Corán cada día sin que se convierta en otra notificación ignorada. Nació de: "leo poco el Corán; quiero algo que me lo recuerde de forma que me eleve la consciencia, como un copy de respuesta directa aplicado al Corán".

- Bot en Telegram: **MiCoran** (usuario creado con @BotFather).
- Repo: `github.com/mrifi/bot-coran` (público; las claves van en `.env`, que no se sube).
- Idioma: español de España, tono cercano y directo.

## 2. Principios de diseño (no romperlos)

1. **La notificación ES la lectura.** El mensaje diario trae la porción completa (árabe, transliteración y traducción). Leer el mensaje ya es cumplir. Cero fricción.
2. **Evitar la habituación.** El gancho de IA cambia de ángulo cada día y no repite ninguno de los últimos 4. Nada de mensajes iguales.
3. **Sin culpa.** Urgencia sí, vergüenza no: la culpa hace que se evite la notificación.
4. **El bot es solo para el Corán y su mundo** (hadices, duas). Se decidió **no** añadir recordatorios de los 5 rezos: diluirían el valor de cada mensaje (ver §10).
5. **La IA nunca genera texto religioso.** Las aleyas, hadices y duas salen de fuentes verificadas. La IA solo escribe ganchos, preguntas de reflexión, resúmenes sencillos de explicaciones existentes, transliteraciones aproximadas (marcadas) y conversación. Tiene prohibido inventar hadices, tafsir u opiniones de sabios; en fiqh deriva a un imam.
6. **Todo lo hecho con IA se marca como tal** en el mensaje.
7. **Avance honesto:** la posición en el mushaf solo avanza al pulsar ✅ Leído. Si un día no se lee, al día siguiente llega la misma porción.

## 3. Funcionamiento para el usuario

### Mensaje diario
- Unos `FAJR_OFFSET_MIN` (15) minutos después de Fajr de su ciudad.
- Contenido: gancho (IA) → referencia → por cada aleya: árabe ﴿n﴾ / transliteración en cursiva / traducción → pregunta de reflexión (IA).
- Botones: **✅ Leído** · **💡 Explícamela** · **➕ Más**.
- **Segundo aviso** si no pulsa Leído en `FOLLOWUP_HOURS` (5 h), con otro ángulo, nunca después de `FOLLOWUP_LATEST` (22:00).

### Botones
- **✅ Leído**: avanza posición, suma racha (días seguidos), totales de aleyas y letras (≈ hasanat ×10, aproximado), y hace la pregunta de reflexión.
- **💡 Explícamela**: explicación sencilla con IA a partir de **solo la traducción**, con "Para tu día:" y remite al tafsir Ibn Kathir. Marcada como IA.
- **➕ Más**: otra porción completa del mismo tamaño, con su propio ✅ Leído (no cuenta hasta pulsarlo).

### Comandos
| Comando | Qué hace |
|---|---|
| `/start` | Registra al dueño y su chat; programa la porción de hoy |
| `/ahora` | Manda la porción ya |
| `/progreso` | Racha, mejor racha, % khatma, khatmas, aleyas, hasanat, siguiente aleya |
| `/porcion corta\|media\|pagina\|doble` | Tamaño diario: 150/300/550/1100 letras árabes (máx. 5/12/25/50 aleyas). Por defecto `media`. Desde `media` puede cruzar de sura |
| `/hadiz` | Hadiz de HadeethEnc con dalil; botones 💡 Explicación sencilla · 🔤 Transliteración · 📜 Otro hadiz |
| `/dua [tema]` | Sin tema: menú de 14 temas en 2 columnas. Con tema: dua directa |
| `/transliteracion on\|off` | Mostrar u ocultar la pronunciación. Sin argumento: estado + leyenda de cómo leer cada símbolo (`main.TL_LEGEND`) |
| `/ciudad Ciudad, País` | Cambia ciudad; zona horaria y método de cálculo se ajustan solos |
| `/posicion 18:1` | Salta a una aleya |
| `/contexto texto` | Guarda contexto de su vida (también vale escribir sin comando) |
| `/ayuda` | Resumen |

### Mensajes libres (conversación con IA)
La IA clasifica cada mensaje como `reflexion` (responde a la pregunta), `contexto` (algo de su vida), `pregunta` (duda o "no he entendido") u `otro`, y responde en ≤100 palabras. Guarda reflexiones y contexto en `notes`. Recibe: porción y pregunta del día, notas, últimos 6 mensajes. Si no hay IA → comportamiento básico (guardar y "Anotado").

### Temas de duas (`hadeeth.THEMES`)
rizq, shukr (agradecimiento), proteccion, perdon, hidaya, sabr, ansiedad, salud, familia, conocimiento, decisiones, viaje, manana (mañana y tarde), dormir. Alias en `main.DUA_ALIASES` (p. ej. `agradecimiento`→`shukr`).

## 4. Arquitectura

Python 3.12 · python-telegram-bot 22.8 (con JobQueue/APScheduler) · httpx · SQLite · Docker Compose.

```
bot/
  main.py         Bot: handlers, botones, envíos, planificador, formato de mensajes (pack, format_*)
  config.py       Lectura del .env (dataclass Config)
  db.py           SQLite: kv, deliveries, notes, seen, chat
  quran.py        Descarga/caché del Corán (uthmani + traducción + transliteración), porciones, conteo de letras
  prayer.py       Fajr vía Aladhan + zona horaria de la ciudad; método por país (Marruecos=21)
  copywriting.py  Ángulos del gancho, prompts (gancho, explicación, chat), parseo y textos de reserva
  ai.py           Llamada mínima a Anthropic o a cualquier API compatible con OpenAI (DeepSeek, Groq…)
  hadeeth.py      HadeethEnc: hadices, índice de duas (Corán + Sunna), temas y palabras clave
  assist.py       IA sobre textos verificados: parte recitable + transliteración, transliteración, explicación sencilla
tests/test_logic.py  Tests offline (Corán sintético, HadeethEnc e IA simulados)
```

### Planificador
- `planner`: `run_repeating` cada hora → `schedule_today` (idempotente). Aguanta reinicios y cambios de zona horaria.
- `schedule_today`: si ya hay diaria hoy, reprograma el segundo aviso si falta; si no, pide Fajr y programa `daily`. Si la hora ya pasó y son antes de las 21:00 → envía en 20 s (recuperación tras reinicio o /start).
- La zona horaria efectiva es `db.tz` (la devuelve Aladhan para la ciudad), si no la del `.env`.

### Base de datos (`/data/bot.db`)
- `kv`: owner_user_id, owner_chat_id, position, streak, best_streak, last_read_day, khatmas, total_ayat, total_letters, awaiting_reflection, portion, translit, city, country, tz.
- `deliveries`: day, kind (`daily`/`manual`/`extra`), start_ayah, end_ayah, angle, hook, question, sent_at, read_at, followup_sent.
- `notes`: kind `contexto`/`reflexion`.
- `seen`: hadices y duas ya mostrados (para no repetir).
- `chat`: historial corto de la conversación.

### Cachés en `/data`
- `quran_<traducción>.json`: 6236 aleyas con `ar`, `es`, `tl` y `tl_src`. Si `tl_src` no es `quran.com`, al arrancar se descarga la transliteración de quran.com (~200 peticiones, 1-2 min la primera vez). Si falla, se queda la que hubiera y se reintenta en el siguiente reinicio.
- `hadeethenc/`: listas de IDs por categoría (se renuevan cada 30 días) y cada hadiz.
- `ia_cache/`: `recita2_<id>`, `tl2_hadiz_<id>`, `sencilla_<id>`. Un `{}` en `recita2_` significa "comprobado y no válido". (El `2` marca el esquema de transliteración de Quran.com; los `recita_`/`tl_` antiguos se ignoran.)

## 5. Fuentes de datos

| Qué | Fuente | Notas |
|---|---|---|
| Corán árabe | api.alquran.cloud `quran-uthmani` | El bismillah va dentro de la aleya 1 de cada sura |
| Traducción | api.alquran.cloud `es.garcia` (Isa García) | Usa "Dios". Alternativas: `es.cortes`, `es.bornez`, `es.asad` |
| Transliteración Corán | api.quran.com v4 `verses/by_chapter?words=true` (palabra por palabra, unida) | Letra a letra: 2:2 = "dhālika l-kitābu lā rayba fīhi hudan lil'muttaqīna". **No usar** `en.transliteration` de alquran.cloud: estilo fonético indo-pakistaní (ذ→z, asimila letras: "Zaalikal Kitaabu … udal lilmuttaqeen") |
| Horarios | api.aladhan.com `timingsByCity` | Devuelve `meta.timezone` |
| Hadices y duas de la Sunna | hadeethenc.com/api/v1 (Enciclopedia de Hadices Traducidos) | Español revisado, `attribution` (quién lo registró), `grade`, `explanation`, `hints`. Enlace: `hadeethenc.com/es/browse/hadith/<id>` |

- `/hadiz`: categorías raíz 5 (virtudes y modales, 684) y 3 (doctrina, 416). Descarta textos > 1400 caracteres en español o > 1600 en árabe.
- Duas de la Sunna: categorías 313 (súplicas del Profeta), 307 (adversidad → `ansiedad`), 308, 302, 301 (mañana/tarde → `manana`). **La 321 (Tawba) se excluyó**: tiene relatos largos. Límite de dua: 900 caracteres en español, 800 en árabe.
- Duas del Corán: lista fija `hadeeth.QURAN_DUAS` (sura, aleyas, temas, nota con dalil). El test comprueba las referencias contra el número real de aleyas de cada sura.
- Los temas de la Sunna se asignan por palabras clave (`KEYWORDS`). Es imperfecto; se quitó "preserv" por falsos positivos.

## 6. Uso de la IA (dónde y con qué límites)

| Uso | Entrada | Salvaguarda |
|---|---|---|
| Gancho + pregunta diaria | Traducción de la porción, stats, notas, ganchos anteriores | Prompt prohíbe inventar hadices/tafsir y la culpa; JSON; textos de reserva si falla |
| Segundo aviso | Igual, ángulo `FOLLOWUP` | ≤ 2 frases |
| Explícamela (Corán) | Solo la traducción | Lenguaje llano; remite a Ibn Kathir; marcado como IA |
| Explicación sencilla (hadiz) | Explicación y beneficios de HadeethEnc | "Usa SOLO esta información"; botón a la original; marcado |
| Parte recitable de una dua | `hadeeth_ar` | El árabe devuelto **debe aparecer literalmente** (normalizado) en el original; si no, se descarta |
| Transliteración de hadiz | `hadeeth_ar` | Marcada como aproximada; mismo esquema que Quran.com (`assist.TL_SCHEME`: ā ī ū, th/dh/sh/kh/gh, ḥ ṣ ḍ ṭ ẓ, ʿ, ') |
| Conversación | Mensaje + porción + pregunta + notas + historial | Prohibido inventar; fiqh → imam; ≤ 100 palabras |

Proveedor actual: **DeepSeek** (`AI_PROVIDER=openai`, `OPENAI_BASE_URL=https://api.deepseek.com/v1`, `OPENAI_MODEL=deepseek-chat`). Se eligió frente a Groq por mejor español y modelo estable. Coste: céntimos al mes.

## 7. Configuración (`.env` en el VPS)

Valores del usuario: `TELEGRAM_TOKEN`, `AI_PROVIDER=openai`, `OPENAI_API_KEY` (DeepSeek), `OPENAI_BASE_URL`, `OPENAI_MODEL`, `OWNER_ID`, `CITY=Barcelona`, `COUNTRY=Spain`, `TZ=Europe/Madrid`.
El resto usa los valores por defecto de `config.py` (ver `.env.example`).
La ciudad efectiva puede estar cambiada desde Telegram con `/ciudad` (se guarda en `kv` y tiene prioridad sobre el `.env`). En dic. 2026 estaba en **Tetouan, Morocco** (vacaciones).

**Nunca** pedir ni escribir claves en el chat: se rellenan en el VPS (se hizo con `read -p … > .env && chmod 600 .env`).

## 8. Despliegue

- VPS de **Contabo**, Ubuntu, usuario `root`, Docker Compose v5 ya instalado. En el mismo VPS corren otros proyectos (bot de productos ganadores, streaming de anime): **no tocar "Reinstalar"** en el panel de Contabo.
- Acceso desde el móvil con **Termius** (host guardado con usuario root).
- Carpeta: `~/bot-coran`. Contenedor `bot-coran` con `restart: unless-stopped` y volumen `./data:/data`.
- Primera instalación: `git clone https://github.com/mrifi/bot-coran.git && cd bot-coran` → crear `.env` → `docker compose up -d --build`.
- **Actualizar** (siempre lo mismo):
  ```
  cd bot-coran && git pull && docker compose up -d --build
  ```
- Logs: `docker compose logs -f` (salir con Ctrl+C; el bot sigue corriendo).
- Desde el entorno de Claude no hay acceso SSH al VPS: se trabaja en el repo, se hace push a `main` y el usuario actualiza desde Termius.

## 9. Desarrollo y tests

```
pip install -r requirements.txt pytest && python -m pytest -q
```
- Los tests son offline: Corán sintético de 6236 aleyas, HadeethEnc y `ai.complete` simulados con `monkeypatch`.
- Ojo: en `db.py` el método `DB.set` tapa el builtin `set` en las anotaciones; por eso el archivo lleva `from __future__ import annotations`.
- Mensajes de Telegram: máximo 3900 caracteres; usar siempre `pack()` (no corta piezas; parte por espacios si una sola no cabe).
- Commits en español, con las líneas de atribución de la sesión.

## 10. Decisiones tomadas y por qué

- **Telegram y no web app:** una app más no se abre; Telegram ya lo mira cada día y tenía VPS.
- **Python en el VPS y no n8n:** no tiene n8n en Hostinger.
- **Repo público:** simplifica `git pull` desde el VPS; no contiene secretos.
- **Sin recordatorios de rezo:** ya tiene horarios o adhan; más avisos convierten el bot en ruido y se ignoraría también el Corán. Si algún día hace falta: solo para un rezo concreto que le cueste, o en un bot aparte.
- **HadeethEnc en vez de hadith-api (fawazahmed0):** esta última no tiene español y trae la cadena de transmisión entera en árabe.
- **Transliteración de Quran.com y no la de alquran.cloud:** el usuario no podía leer la antigua (confundía ذ con z, letras asimiladas). La nueva es letra a letra con macrones y puntos; se explica con una leyenda en `/transliteracion`.
- **Consejo dado:** no empezar con `/porcion doble`; mejor constancia con `media` o `pagina` y usar ➕ Más.

## 11. Historial

- **06-12-2026:** versión inicial (porción tras Fajr, gancho rotatorio, racha, khatma, segundo aviso, Docker). Soporte para DeepSeek y Groq. `/ciudad` con zona horaria automática y planificador horario. Foto del bot generada con Higgsfield (mushaf sobre atril al alba, azul noche y dorado). Plural "1 día". `/porcion` y ➕ Más con porción completa. `/hadiz` y `/dua` con HadeethEnc y duas del Corán.
- **08-12-2026:** **bug**: `/dua` de protección devolvió el relato de Ka'b ibn Malik (Tabuk), por la categoría Tawba y la palabra "preservar". Arreglado con límites de longitud, exclusión de la 321 y quitando "preserv". También: `/hadiz` decía "no he podido conectar" cuando solo quedaban hadices largos → ahora repite alguno ya visto. Añadido: transliteración en todo (`/transliteracion`), explicaciones sencillas, 7 temas nuevos de duas (agradecimiento, paciencia, conocimiento, decisiones, viaje, mañana y tarde, dormir) y conversación con IA (antes, a "no he entendido la pregunta" respondía "Anotado").

- **11-12-2026:** el usuario cuenta que gracias al bot ha retomado la lectura del Corán, que tenía abandonada. Cambiada la transliteración a la de Quran.com (palabra por palabra, letra a letra) con leyenda de lectura; las transliteraciones con IA usan el mismo esquema.

## 12. Pendiente / ideas

- Revisar en la primera semana si los ganchos repiten tono (la primera pregunta tiraba un poco hacia la culpa).
- Posible cambio de traducción si prefiere "Allah" en vez de "Dios".
- Al volver a España: `/ciudad Barcelona, Spain`.
- El usuario irá contando mejoras: anotarlas aquí.
