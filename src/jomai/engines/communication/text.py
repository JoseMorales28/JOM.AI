"""Utilidades de texto del Motor 5: normalización, rasgos de estilo y horas.

Todo se compara sobre texto normalizado (minúsculas, sin acentos ni signos) para que
«Quedo atento» y «quedo atento» cuenten igual.
"""

import re
import unicodedata
from datetime import time

EMOJI = re.compile(
    "[\U0001f300-\U0001faff\U00002600-\U000027bf\U0001f000-\U0001f2ff❤♥]"
)
SENTENCE_SPLIT = re.compile(r"(?<=[.!?¡¿])\s+|\n+")
CLAUSE_SPLIT = re.compile(r"[.,;!?¡¿\n]+|:(?!\d)")

_STOPWORDS_TEXT = """
a al algo ante antes asi aun bien como con cual cuando de del desde donde e el ella ellos
en entre era es esa ese eso esta este esto estos fue ha hay la las le les lo los mas me mi
mis muy no nos o para pero por porque que se si sin sobre su sus te ti tu tus un una uno unos
y ya yo hoy manana tarde vez van voy vas ir tengo tiene tienes estoy estas esta estan ser
haber hacer hago hace eso alla aqui ahi
"""
STOPWORDS = frozenset(_STOPWORDS_TEXT.split())

FORMAL_MARKERS = frozenset({
    "usted", "ustedes", "estimado", "estimada", "cordial", "cordialmente", "atentamente",
    "agradeceria", "solicitar", "solicito", "podrian", "podria", "le", "les", "su", "sus",
    "adjunto", "recepcion", "favor", "buenos", "dias",
})
INFORMAL_MARKERS = frozenset({
    "epa", "dale", "va", "listo", "jaja", "jajaja", "pana", "chamo", "mijo", "ma", "tranqui",
    "fino", "oye", "porfa",
})
GREETING_STARTS = ("buenos dias", "buenas tardes", "buenas noches", "buenas", "hola", "epa",
                   "estimado", "estimada", "hey")

TIME_PATTERNS = (
    re.compile(r"\b(\d{1,2}):(\d{2})\s*(am|pm|a\.m\.|p\.m\.)?"),
    re.compile(r"\b(\d{1,2})\s*(am|pm|a\.m\.|p\.m\.)"),
    re.compile(r"\blas (\d{1,2})\b(?!:)"),
)


def normalize(text: str) -> str:
    """Minúsculas, sin acentos ni signos de puntuación, espacios simples (conserva dígitos)."""
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z0-9:]+", " ", plain.lower()).split())


def words(text: str) -> list[str]:
    return [w for w in normalize(text).replace(":", " ").split() if w]


def content_words(text: str, exclude: set[str] | frozenset[str] = frozenset()) -> list[str]:
    """Palabras con significado: sin vacías, números ni las excluidas (p. ej. nombres)."""
    return [w for w in words(text)
            if w not in STOPWORDS and w not in exclude and not w.isdigit() and len(w) > 1]


def has_emoji(text: str) -> bool:
    return bool(EMOJI.search(text))


def contains_phrase(text: str, phrase: str) -> bool:
    return f" {normalize(phrase)} " in f" {normalize(text)} "


def formality_of(text: str) -> float:
    """0 = muy informal, 1 = muy formal."""
    tokens = words(text)
    formal = sum(1 for t in tokens if t in FORMAL_MARKERS)
    informal = sum(1 for t in tokens if t in INFORMAL_MARKERS)
    score = 0.5 + 0.12 * formal - 0.12 * informal - (0.1 if has_emoji(text) else 0.0)
    return round(min(1.0, max(0.0, score)), 4)


def sentences(text: str) -> list[str]:
    return [s.strip() for s in SENTENCE_SPLIT.split(text.strip()) if s.strip()]


def clauses(text: str) -> list[str]:
    """Fragmentos entre signos de puntuación, normalizados."""
    return [n for c in CLAUSE_SPLIT.split(text) if (n := normalize(EMOJI.sub("", c)))]


def first_name(contact_name: str | None) -> str | None:
    """«Ana (Jefa)» → «Ana»."""
    if not contact_name:
        return None
    clean = re.sub(r"\(.*?\)", "", contact_name).strip()
    return clean.split()[0] if clean else None


def extract_greeting(text: str, name: str | None) -> str | None:
    """Apertura del mensaje («Hola Carlos,» → «hola {nombre}») si empieza con un saludo."""
    head = re.split(r"[,!.\n]", text.strip(), maxsplit=1)[0]
    norm = normalize(EMOJI.sub("", head))
    if not norm.startswith(GREETING_STARTS) or len(norm.split()) > 4:
        return None
    if name and normalize(name) in norm.split():
        norm = " ".join("{nombre}" if w == normalize(name) else w for w in norm.split())
    return norm


def extract_closing(text: str) -> str | None:
    """Última frase si el mensaje tiene ≥ 2 y es corta (≤ 6 palabras)."""
    parts = sentences(text)
    if len(parts) < 2:
        return None
    last = parts[-1]
    return normalize(EMOJI.sub("", last)) if 0 < len(words(last)) <= 6 else None


def parse_time(text: str) -> time | None:
    """Primera hora mencionada: «9am», «17:30», «3pm», «a las 5» (1–7 sin am/pm ⇒ tarde)."""
    low = text.lower()
    for i, pattern in enumerate(TIME_PATTERNS):
        match = pattern.search(low)
        if not match:
            continue
        hour = int(match.group(1))
        minute = int(match.group(2)) if i == 0 else 0
        suffix = (match.group(3) if i == 0 else match.group(2) if i == 1 else None) or ""
        if "p" in suffix and hour < 12:
            hour += 12
        elif "a" in suffix and hour == 12:
            hour = 0
        elif not suffix and 1 <= hour <= 7:
            hour += 12  # «a las 5» en una conversación es por la tarde
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            return time(hour, minute)
    return None
