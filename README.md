# bot-coran

Bot privado de Telegram que te manda cada día tu porción del Corán unos minutos después de Fajr. Encima de cada porción va un gancho escrito por IA con estilo de respuesta directa, y cambia de ángulo cada día para que no se vuelva rutina.

- **Leer el mensaje ya es cumplir.** Trae la porción en árabe (uthmani), su traducción y una pregunta de reflexión.
- **Avanza en orden por el mushaf.** Tamaño a elegir con `/porcion`: corta (2-5 aleyas), media (~½ página, por defecto), página o doble. Solo avanza cuando pulsas ✅ Leído.
- **Gancho rotatorio**: pregunta, tiempo, recompensa en hasanat, dunya frente a akhira, curiosidad, tu contexto, racha o corazón. Nunca repite el ángulo de los últimos 4 días.
- **Personalizado**: lo que le escribas al bot (cómo vas, qué te preocupa) y tus reflexiones se usan para elegir cómo hablarte.
- **Segundo aviso** si no la has leído en 5 horas, con otro ángulo y nunca después de las 22:00.
- **Botones**: ✅ Leído · 💡 Explícamela (resumen sencillo, no sustituye a un tafsir) · ➕ Más (otra porción del mismo tamaño).
- **/hadiz**: un hadiz con texto árabe, traducción revisada, dalil (quién lo registró y grado) y botón de explicación de sabios. Fuente: [HadeethEnc](https://hadeethenc.com/es).
- **/dua**: duas del Corán y de la Sunna por tema (rizq, agradecimiento, protección, perdón, hidaya, paciencia, ansiedad, salud, familia, conocimiento, decisiones, viaje, mañana y tarde, antes de dormir), siempre con su dalil.
- **Transliteración** en cada aleya (la de Quran.com, palabra por palabra y letra a letra; leyenda en `/transliteracion`) y en la parte recitable de las duas de la Sunna (aproximada con IA, comprobando que el árabe es literal del hadiz). Se activa o desactiva con `/transliteracion`.
- **Explicaciones sencillas**: la IA resume en lenguaje llano la explicación de los sabios de HadeethEnc, con botón para ver la original.
- **Conversación**: si le escribes, entiende si es tu reflexión, algo de tu vida o una duda, y te contesta.
- **Sin texto religioso inventado**: hadices y duas salen de fuentes verificadas, nunca de la IA.
- **Comandos**: /ahora · /progreso · /hadiz · /dua · /porcion · /ciudad Tetouan, Morocco · /posicion 18:1 · /contexto · /ayuda
- **De viaje**: `/ciudad` cambia la ciudad desde Telegram; la zona horaria y el método de cálculo (p. ej. Marruecos) se ajustan solos.

Si la IA falla o no hay clave, usa textos de reserva y el bot sigue funcionando.

## Desplegar desde el móvil (Contabo)

Necesitas una app de SSH. **Termius** es gratis en Android e iOS. También vale la consola VNC del panel de Contabo.

**1. Crea el bot**: en Telegram, abre @BotFather → `/newbot` → copia el token.
**2. Saca tu ID**: escribe a @userinfobot y copia el número.
**3. Clave de IA**: Anthropic, OpenAI o cualquier API compatible (DeepSeek, Groq). Mira `.env.example`.

**4. En el VPS** (Termius, conectado a tu Contabo):

```bash
git clone https://github.com/mrifi/bot-coran.git && cd bot-coran
cp .env.example .env && nano .env
```

Rellena `TELEGRAM_TOKEN`, `ANTHROPIC_API_KEY`, `OWNER_ID` y tu `CITY`. Guarda con Ctrl+O, Enter, Ctrl+X.

```bash
docker compose up -d --build && docker compose logs -f
```

En el primer arranque descarga el Corán (unos segundos). Cuando veas `Application started`, sal con Ctrl+C. El bot sigue corriendo.

**5. En Telegram**: abre tu bot y pulsa **/start**. Si ya ha pasado la hora de Fajr, te manda la porción de hoy enseguida.

Si el repo es privado, `git clone` te pedirá usuario y token de GitHub (un *fine-grained token* con lectura del repo).

### Actualizar

```bash
cd bot-coran && git pull && docker compose up -d --build
```

### Si ya ibas por una sura

`/posicion 18:1` en el bot y sigue desde ahí.

## Ajustes (.env)

| Variable | Por defecto | Qué hace |
|---|---|---|
| `FAJR_OFFSET_MIN` | 15 | Minutos después de Fajr para el mensaje |
| `FOLLOWUP_HOURS` / `FOLLOWUP_LATEST` | 5 / 22:00 | Segundo aviso si no has leído |
| `MIN_LETTERS` / `MAX_AYAT` | 300 / 12 | Tamaño por defecto (mejor cámbialo con `/porcion`) |
| `TRANSLATION` | es.garcia | `es.garcia`, `es.cortes`, `es.bornez`, `es.asad` |
| `PRAYER_METHOD` | 3 | Método de cálculo de [Aladhan](https://aladhan.com/calculation-methods) |
| `AI_PROVIDER` | anthropic | `anthropic` u `openai` (también DeepSeek o Groq con `OPENAI_BASE_URL`) |

Los datos (racha, progreso, notas) se guardan en `./data/bot.db`.

## Fuentes

- Texto y traducciones: [api.alquran.cloud](https://alquran.cloud/api)
- Transliteración: [api.quran.com](https://api-docs.quran.com) (palabra por palabra)
- Horarios de rezo: [api.aladhan.com](https://aladhan.com/prayer-times-api)
- Hadices y duas de la Sunna: [HadeethEnc.com](https://hadeethenc.com/es) (Enciclopedia de Hadices Traducidos)
- El conteo de letras y hasanat es aproximado (letras árabes sin harakat).

## Tests

```bash
pip install -r requirements.txt pytest && python -m pytest -q
```
