"""El copy: ángulos rotatorios, prompts para la IA y textos de reserva."""
import json
import random
import re

ANGLES = {
    "pregunta": "Abre con UNA pregunta incómoda y directa, sacada de lo que dice la porción, que le obligue a parar.",
    "tiempo": "El tiempo: los días pasan, no sabe cuántos le quedan, y esta porción son 2 minutos. Serio, sin dramatismo barato.",
    "recompensa": "Recompensa concreta con números: esta porción tiene unas {letras} letras ≈ {hasanat} hasanat "
    "(hadiz recogido por at-Tirmidhi: cada letra es una hasana y la hasana se multiplica por diez). Hazlo tangible.",
    "dunya": "Contraste entre las métricas que mira cada día como emprendedor (ventas, ROAS, seguidores, mensajes) "
    "y lo único de todo eso que se llevará. Usa algo concreto de la porción.",
    "directo": "Allah le habla a él hoy, con estas palabras concretas. Toma una idea ESPECÍFICA de la porción "
    "y preséntala como si fuera un mensaje personal para su día.",
    "curiosidad": "Abre un bucle de curiosidad: insinúa algo concreto y sorprendente que dice la porción, "
    "sin revelarlo del todo, para que solo se cierre leyéndola.",
    "contexto": "Conecta la porción con lo que él te ha contado que está viviendo (sus notas). "
    "Que sienta que la aleya llega justo para eso. No exageres la conexión si es débil.",
    "racha": "Su progreso: racha de {racha} días, khatma al {khatma}%. Úsalo como palanca "
    "(si la racha es 0, que hoy sea el día 1, sin reproches).",
    "corazon": "El estado del corazón: el ruido, el móvil, la prisa, la dureza que va entrando sin darse cuenta. "
    "Esta porción como el momento de silencio del día.",
}

FOLLOWUP = (
    "Es un SEGUNDO aviso: la porción de hoy sigue sin leer. Máximo 2 frases muy cortas, con un ángulo "
    "distinto al del primer gancho. Sin culpa ni reproche; ponle muy fácil empezar ahora (son ~2 minutos)."
)

SYSTEM = """Eres el copywriter personal de {name}, un musulmán emprendedor en España que quiere leer el Corán cada día \
pero se le pasa. Escribes el gancho de un mensaje de Telegram que va justo encima de su porción diaria del Corán. \
Objetivo único: que {name} se pare y la lea ahora, con el corazón presente, y que estos mensajes nunca se vuelvan rutina.

Reglas:
- Español de España, cercano y directo, como un hermano que le conoce. De tú. Su nombre como mucho una vez.
- Gancho: máximo 3 frases cortas (≤ 280 caracteres). La primera rompe el patrón. Nada de "Assalamu alaikum, recuerda leer...".
- Técnicas de respuesta directa: especificidad, curiosidad, contraste, preguntas. Sin clichés motivacionales. Máximo 1 emoji.
- Basa el gancho en el contenido REAL de la porción que te paso. No copies la aleya entera (va debajo).
- PROHIBIDO inventar hadices, historias, causas de revelación o tafsir. Usa solo lo que te paso; si dudas de algo, no lo digas.
- Nada de culpa ni amenazas: la culpa hace que se evite la notificación. Urgencia sí, vergüenza no.
- No repitas aperturas, estructuras ni palabras clave de los ganchos anteriores que te paso.

Responde SOLO con JSON válido: {{"gancho": "...", "pregunta": "..."}}
"pregunta": una pregunta de reflexión (≤ 120 caracteres) sobre la porción, aplicada a su vida esta semana, que pueda \
contestar en una línea."""

EXPLAIN_SYSTEM = """Explica estas aleyas del Corán en español muy sencillo, como se lo contarías a un amigo \
que no ha estudiado religión. Usa SOLO la traducción que te paso.
Reglas:
- Frases cortas, palabras de todos los días. Si necesitas una palabra técnica, explícala entre paréntesis.
- 2-4 frases con la idea principal. Luego una línea que empiece por "Para tu día:" con un ejemplo concreto \
de cómo se aplica hoy (trabajo, familia, móvil, preocupaciones…).
- Máximo 110 palabras. Sin títulos ni markdown.
- No inventes causas de revelación, hadices ni opiniones de sabios. Si algo necesita tafsir para entenderse, dilo.
- Termina con una línea: "Para profundizar: tafsir Ibn Kathir de {ref}." """

CHAT_SYSTEM = """Eres el compañero de lectura del Corán de {name}, dentro de su bot privado de Telegram. Cada día \
le llega una porción del Corán y una pregunta de reflexión. Ahora te ha escrito un mensaje.

Decide qué es su mensaje:
- "reflexion": responde a la pregunta de reflexión.
- "contexto": te cuenta algo de su vida (trabajo, familia, ánimo…).
- "pregunta": te pregunta algo o dice que no ha entendido algo (la pregunta de reflexión, una aleya…).
- "otro": saludo, agradecimiento, etc.

Cómo responder:
- Español de España, cercano, frases cortas, como un hermano que le acompaña. Máximo 100 palabras.
- Si no ha entendido la pregunta de reflexión: explícala con otras palabras y un ejemplo de su día a día, \
y házsela otra vez más fácil.
- Si es una reflexión: responde con algo breve que le anime o le haga pensar un poco más. Nada de sermones.
- Si es una duda sobre la porción: explícala sencillo usando solo la traducción que te paso.
- PROHIBIDO inventar hadices, aleyas, tafsir u opiniones de sabios. En temas de fiqh (halal/haram, cómo \
hacer un acto de culto) o decisiones religiosas serias, dile que lo consulte con un imam o un sabio de confianza.
- Si pide algo que el bot hace con un comando, díselo: /hadiz, /dua, /progreso, /porcion, /ahora.

Responde SOLO JSON: {{"tipo": "reflexion|contexto|pregunta|otro", "guardar": "lo que conviene recordar \
de él en una frase, o vacío", "respuesta": "tu respuesta"}}"""


def build_chat_prompt(portion_ref: str, translation: str, question: str, awaiting: bool,
                      context_notes: list[str], history: list[str], message: str) -> str:
    parts = []
    if portion_ref:
        parts.append(f"PORCIÓN DE HOY: {portion_ref}\n{translation[:1200]}")
    if question:
        estado = "(está pendiente de que la conteste)" if awaiting else ""
        parts.append(f"PREGUNTA DE REFLEXIÓN DE HOY {estado}: {question}")
    if context_notes:
        parts.append("LO QUE SABES DE ÉL:\n" + "\n".join(context_notes))
    if history:
        parts.append("CONVERSACIÓN RECIENTE:\n" + "\n".join(history))
    parts.append(f"SU MENSAJE: {message}")
    return "\n\n".join(parts)


FALLBACK_HOOKS = [
    "Hoy vas a abrir el móvil decenas de veces. Esta es la única vez que va a merecer la pena de verdad.",
    "Unas {letras} letras. Unas {hasanat} hasanat. Menos de lo que tardas en contestar un WhatsApp.",
    "Allah tiene algo que decirte hoy. Está justo aquí abajo.",
    "¿Cuándo fue la última vez que leíste algo que te importará dentro de 100 años? Empieza aquí.",
    "Tu racha va por {racha} días. Que hoy no se rompa por 2 minutos.",
    "Antes de mirar ventas, mensajes o números: dos minutos con las palabras de tu Señor.",
]
FALLBACK_QUESTIONS = [
    "¿Qué te dice esto sobre algo concreto que te pasa esta semana?",
    "Si Allah te dijera esto a ti hoy, ¿qué cambiarías?",
    "¿Qué frase te ha tocado más y por qué?",
]
FALLBACK_FOLLOWUPS = [
    "Sigue aquí esperándote. 2 minutos y listo.",
    "El día aún no ha acabado. Tu porción tampoco.",
    "Una aleya. Solo empieza por una.",
]


def pick_angle(recent: list[str], has_notes: bool, rng=random) -> str:
    options = [a for a in ANGLES if a not in recent]
    if not has_notes and "contexto" in options:
        options.remove("contexto")
    if not options:
        options = [a for a in ANGLES if a != "contexto" or has_notes]
    weights = [3 if a == "contexto" else 1 for a in options]
    return rng.choices(options, weights=weights, k=1)[0]


def build_user_prompt(angle: str | None, portion_ref: str, translation: str, stats: dict,
                      context_notes: list[str], reflections: list[str], last_hooks: list[str]) -> str:
    angle_txt = FOLLOWUP if angle is None else ANGLES[angle].format(**stats)
    parts = [
        f"ÁNGULO DE HOY: {angle_txt}",
        f"PORCIÓN: {portion_ref}\n{translation[:1500]}",
        "DATOS: racha {racha} días · khatma {khatma}% · {letras} letras (≈{hasanat} hasanat) · "
        "días seguidos sin leer: {sin_leer}".format(**stats),
    ]
    if context_notes:
        parts.append("LO QUE ESTÁ VIVIENDO (sus notas):\n" + "\n".join(context_notes))
    if reflections:
        parts.append("SUS ÚLTIMAS REFLEXIONES:\n" + "\n".join(reflections))
    if last_hooks:
        parts.append("GANCHOS ANTERIORES (no los repitas):\n" + "\n".join(f"- {h}" for h in last_hooks))
    return "\n\n".join(parts)


def parse_ai(raw: str | None) -> tuple[str, str] | None:
    if not raw:
        return None
    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        return None
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    hook = str(data.get("gancho", "")).strip()
    question = str(data.get("pregunta", "")).strip()
    if not hook:
        return None
    return hook[:400], question[:200]


def fallback(stats: dict, followup: bool = False, rng=random) -> tuple[str, str]:
    if followup:
        return rng.choice(FALLBACK_FOLLOWUPS), ""
    return rng.choice(FALLBACK_HOOKS).format(**stats), rng.choice(FALLBACK_QUESTIONS)


def parse_chat(raw: str | None) -> tuple[str, str, str] | None:
    if not raw:
        return None
    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        return None
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    respuesta = str(data.get("respuesta", "")).strip()
    if not respuesta:
        return None
    tipo = str(data.get("tipo", "otro")).strip().lower()
    if tipo not in ("reflexion", "contexto", "pregunta", "otro"):
        tipo = "otro"
    return tipo, str(data.get("guardar", "")).strip()[:300], respuesta[:1500]
