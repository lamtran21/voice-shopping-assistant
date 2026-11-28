"""Turn the answerer's output into a short, speakable summary, and chunk long text.

The on-screen answer keeps the full detail (tables, citations, links). The voice
reply should be about 15 seconds: a few plain sentences with no markdown,
no citation markers, no URLs, and numbers written so a TTS engine reads them well.
"""

from __future__ import annotations

import re
from typing import Any, Callable, Iterable, Mapping

# --- cleaning --------------------------------------------------------------

_CODE_BLOCK = re.compile(r"```.*?```", re.S)
_INLINE_CODE = re.compile(r"`([^`]*)`")
_TABLE_LINE = re.compile(r"^\s*\|.*\|\s*$|^\s*[:\-| ]{3,}\s*$", re.M)
_MD_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_MD_LINK = re.compile(r"\[([^\]]+)\]\((?:[^)]*)\)")
_URL = re.compile(r"(?:https?://|www\.)\S*[^\s.,;:!?)\]]", re.I)
# [1], [2,3], [doc_123], [doc-id: B07XYZ], [source: ...], [^1], 【1】
_CITATION_BRACKET = re.compile(
    r"\s*\[(?:\^?\d+(?:\s*[,–-]\s*\d+)*|(?:doc|docs|source|sources|ref|refs|sku|asin|id|web|rag|cite)(?:[\s_:=#.\-][^\]]*)?)\]",
    re.I,
)
# Bare id citations: [27dafe72], [B00F3J6V0Y], [27dafe72, 9b1c04aa] (catalog doc_ids are hex hashes)
_CITATION_ID = re.compile(r"\s*\[(?=[^\]]*\d)[A-Za-z0-9_\-]{6,}(?:\s*[,;]\s*[A-Za-z0-9_\-]{6,})*\]")
_CITATION_FULLWIDTH = re.compile(r"\s*【[^】]*】")
# (source: ...), (doc_id: ...), (Sources: rag.search, web.search)
_CITATION_PAREN = re.compile(r"\s*\((?:source|sources|doc_id|doc|ref|citation)s?\s*[:=][^)]*\)", re.I)
_HEADING_LINE = re.compile(r"^\s{0,3}#{1,6}\s.*$", re.M)
_BULLET = re.compile(r"^\s*(?:[-*+•]|\d+[.)])\s+", re.M)
_EMPHASIS = re.compile(r"(?<!\w)(\*\*|__|\*|_|~~)(?=\S)((?:(?!\n\s*\n).)+?)(?<=\S)\1(?!\w)", re.S)
_BLOCKQUOTE = re.compile(r"^\s*>\s?", re.M)
_HR = re.compile(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$", re.M)
_EMOJI = re.compile("[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F000-\U0001F2FF]")
_WS = re.compile(r"[ \t]+")


def clean_for_speech(text: str) -> str:
    """Strip markdown, tables, citations, URLs and emoji; normalise for TTS."""
    if not text:
        return ""
    t = _CODE_BLOCK.sub(" ", text)
    t = _TABLE_LINE.sub("", t)
    t = _MD_IMAGE.sub("", t)
    t = _MD_LINK.sub(r"\1", t)
    t = _CITATION_FULLWIDTH.sub("", t)
    t = _CITATION_BRACKET.sub("", t)
    t = _CITATION_ID.sub("", t)
    t = _CITATION_PAREN.sub("", t)
    t = _URL.sub("", t)
    t = _HR.sub("", t)
    t = _HEADING_LINE.sub("", t)  # headings are visual structure, not speech
    t = _BLOCKQUOTE.sub("", t)
    t = _INLINE_CODE.sub(r"\1", t)
    for _ in range(2):  # nested **_x_**
        t = _EMPHASIS.sub(r"\2", t)
    t = _STARS.sub(lambda m: f"{m.group(1)} stars", t)
    t = _EMOJI.sub("", t)

    # Bullet / list items become sentences.
    lines = []
    for line in t.splitlines():
        line = line.strip()
        if not line:
            continue
        is_item = bool(_BULLET.match(line))
        line = _BULLET.sub("", line).strip()
        if is_item and line and line[-1] not in ".!?:":
            line += "."
        lines.append(line)
    t = " ".join(lines)

    t = normalize_for_tts(t)
    # "See  for details." left behind by a removed URL
    t = re.sub(r"\b(?:see|visit|go to|check)\s+(?:here\s+)?(?:for (?:more )?details|for more(?: info)?)?\s*(?=[.,;!?])", "", t, flags=re.I)
    t = re.sub(r"\(\s*\)", "", t)
    t = re.sub(r"\s+([,.;:!?])", r"\1", t)
    t = re.sub(r"([.!?])\1+", r"\1", t)
    t = re.sub(r"(^|[.!?]\s)[\s.,;:]+", r"\1", t)  # sentences emptied by stripping
    return _WS.sub(" ", t).strip()


_PRICE = re.compile(r"\$\s?(\d{1,3}(?:,\d{3})*|\d+)(?:\.(\d{1,2}))?")
_PER_OZ = re.compile(r"(?:/\s?|\bper\s+)(fl\.? ?oz|oz|lb|ct|count|ml|l)\b", re.I)
_STARS = re.compile(r"(\d(?:\.\d)?)\s*(?:/\s*5|out of 5)?\s*(?:★|stars?)", re.I)
_UNIT_WORDS = {"oz": "ounce", "fl oz": "fluid ounce", "fl. oz": "fluid ounce", "floz": "fluid ounce",
               "lb": "pound", "ct": "count", "count": "count", "ml": "milliliter", "l": "liter"}


def normalize_for_tts(text: str) -> str:
    """Write prices, ratings and units the way a person would say them."""

    def price(m: re.Match) -> str:
        dollars = int(m.group(1).replace(",", ""))
        cents = int((m.group(2) or "0").ljust(2, "0"))
        d = f"{dollars} dollar{'s' if dollars != 1 else ''}"
        return f"{d} {cents}" if cents else d

    def per_unit(m: re.Match) -> str:
        unit = re.sub(r"\s+", " ", m.group(1).lower())
        return f" per {_UNIT_WORDS.get(unit, unit)}"

    text = _PRICE.sub(price, text)
    text = _PER_OZ.sub(per_unit, text)
    text = _STARS.sub(lambda m: f"{m.group(1)} stars", text)
    text = re.sub(r"\bstars\s+rating\b", "star rating", text)
    text = text.replace("&", " and ").replace("%", " percent").replace("w/", "with ")
    return text


# --- summarising -----------------------------------------------------------

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'])")


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENTENCE_SPLIT.split(text) if s.strip()]


def word_count(text: str) -> int:
    return len(text.split())


def estimate_seconds(text: str, words_per_minute: int = 160) -> float:
    return round(word_count(text) * 60 / max(words_per_minute, 1), 2)


def fit_to_budget(text: str, max_words: int) -> str:
    """Keep whole sentences until the word budget is used; trim the last one if needed."""
    out: list[str] = []
    used = 0
    for sentence in split_sentences(text):
        n = word_count(sentence)
        if used + n <= max_words:
            out.append(sentence)
            used += n
        else:
            if not out:  # first sentence alone is too long: cut it at a clause
                words = sentence.split()[:max_words]
                cut = " ".join(words).rstrip(",;:-")
                out.append(cut if cut.endswith((".", "!", "?")) else cut + ".")
            break
    return " ".join(out)


def _fmt_price(p: Any) -> str | None:
    try:
        return f"${float(p):.2f}"
    except (TypeError, ValueError):
        return None


def _norm_product(p: Mapping[str, Any]) -> dict[str, Any]:
    """Accept both rag.search rows (title, price) and finalize table rows (Product, Price)."""
    return {
        "title": p.get("title") or p.get("Product") or p.get("name"),
        "price": p.get("price", p.get("Price")),
        "rating": p.get("rating", p.get("Rating", p.get("Live rating"))),
        "reason": p.get("reason") or p.get("why") or p.get("highlight"),
    }


def summary_from_products(products: Iterable[Mapping[str, Any]], query: str | None = None) -> str:
    """Template summary from structured results, e.g. the answerer's top-3 list.

    Each product may have: title, brand, price, rating, reason/why/highlight.
    """
    items = [_norm_product(p) for p in products if p]
    items = [p for p in items if p.get("title")]
    if not items:
        return ("I couldn't find a product that matches all of your requirements. "
                "Try loosening the budget or the brand. Details are on screen.")
    top = items[0]
    # Long Amazon titles: keep the part before " - ", "|", "(" or ",", at most 8 words.
    name = re.split(r"\s[-–|(]|,", str(top.get("title")))[0].strip()
    name = " ".join(name.split()[:8])
    parts = []
    n = len(items)
    parts.append(f"I found {n} option{'s' if n != 1 else ''} that fit{'s' if n == 1 else ''} your request.")
    detail = []
    if top.get("rating") not in (None, ""):
        detail.append(f"a {top['rating']} star rating")
    price = _fmt_price(top.get("price"))
    if price:
        detail.append(f"a price of {price}")
    why = top.get("reason")
    s = f"My top pick is {name}"
    if detail:
        s += ", with " + " and ".join(detail)
    parts.append(s + ".")
    if why:
        parts.append(str(why).rstrip(".") + ".")
    if n > 1:
        parts.append(f"I compared it with {n - 1} alternative{'s' if n > 2 else ''}.")
    parts.append("Details and sources are on screen.")
    return " ".join(parts)


SUMMARY_PROMPT = """You turn a shopping assistant's written answer into what it says out loud.
Rules:
- At most {max_words} words (about {max_seconds:g} seconds of speech).
- Plain spoken English. No markdown, lists, tables, URLs, document IDs or citation markers.
- Only use facts that appear in the answer. Do not add products, prices or claims.
- Name the top recommendation and its key reason, mention how many alternatives were compared,
  and say that details and sources are on screen.
- If the answer is a refusal or safety warning, say that briefly and kindly.

Written answer:
{answer}

Spoken summary:"""


def make_spoken_summary(
    answer: str | Mapping[str, Any] | None,
    max_words: int = 40,
    products: Iterable[Mapping[str, Any]] | None = None,
    llm: Callable[[str], str] | None = None,
    max_seconds: float = 15.0,
) -> str:
    """Build the voice reply from the answerer output.

    Order of preference:
      1. `llm(prompt)` if given (any model; pass a function that returns text),
      2. the answer text (the graph's `spoken` field, else the written answer),
         cleaned and cut to whole sentences,
      3. a template built from structured `products` / table rows.
    The result is always cleaned and trimmed to `max_words`, so an LLM that
    ignores the limit can't produce a 40 second clip.
    """
    text = ""
    if isinstance(answer, Mapping):
        # Accepts the graph's `final` dict ({"spoken", "text", "table", ...}), the
        # answerer's AnswerOut dict ({"spoken_summary", "recommendation", ...}) or similar.
        products = products or answer.get("products") or answer.get("table") or answer.get("recommendations")
        for key in ("spoken", "spoken_summary", "voice_summary", "summary", "recommendation",
                    "answer", "final_answer", "text"):
            if isinstance(answer.get(key), str) and answer[key].strip():
                text = answer[key]
                break
    elif isinstance(answer, str):
        text = answer

    spoken = ""
    if llm is not None and (text or products):
        try:
            spoken = llm(SUMMARY_PROMPT.format(max_words=max_words, max_seconds=max_seconds,
                                               answer=text or str(list(products or []))))
        except Exception:
            spoken = ""  # fall through to the deterministic summary
    if not spoken.strip() and clean_for_speech(text):
        spoken = text
    if not spoken.strip() and products:
        spoken = summary_from_products(products)

    spoken = clean_for_speech(spoken)
    if not spoken:
        return "Sorry, I don't have an answer to read out. Please check the screen."
    return fit_to_budget(spoken, max_words)


# --- chunking --------------------------------------------------------------


def chunk_text(text: str, max_chars: int) -> list[str]:
    """Split text into pieces no longer than max_chars, on sentence, then word, boundaries."""
    text = text.strip()
    if not text:
        return []
    if len(text) <= max_chars:
        return [text]
    chunks: list[str] = []
    current = ""
    for sentence in split_sentences(text):
        pieces = [sentence]
        if len(sentence) > max_chars:  # very long sentence: split on words
            pieces, buf = [], ""
            for word in sentence.split():
                while len(word) > max_chars:  # pathological token
                    if buf:
                        pieces.append(buf)
                        buf = ""
                    pieces.append(word[:max_chars])
                    word = word[max_chars:]
                if len(buf) + len(word) + 1 > max_chars and buf:
                    pieces.append(buf)
                    buf = word
                else:
                    buf = f"{buf} {word}".strip()
            if buf:
                pieces.append(buf)
        for piece in pieces:
            if len(current) + len(piece) + 1 > max_chars and current:
                chunks.append(current)
                current = piece
            else:
                current = f"{current} {piece}".strip()
    if current:
        chunks.append(current)
    return chunks
