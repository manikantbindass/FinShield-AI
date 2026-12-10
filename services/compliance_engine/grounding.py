import re
from urllib.parse import urlsplit

from services.document_engine.parsing import OBLIGATION, sentences

QUESTION_WORDS = frozenset(
    [
        "a",
        "an",
        "the",
        "for",
        "to",
        "by",
        "on",
        "in",
        "is",
        "are",
        "was",
        "were",
        "be",
        "do",
        "does",
        "did",
        "can",
        "could",
        "would",
        "should",
        "of",
        "how",
        "i",
        "we",
        "me",
        "what",
        "when",
        "where",
        "who",
        "why",
        "which",
        "and",
        "or",
        "as",
        "about",
        "tell",
        "explain",
        "say",
        "says",
        "provide",
        "give",
        "find",
        "show",
        "please",
        "under",
        "according",
        "regarding",
        "specify",
        "specified",
        "state",
        "states",
        "stated",
        "document",
        "has",
        "have",
        "must",
        "shall",
        "required",
        "requirement",
        "requirements",
        "mandatory",
        "obligation",
        "obligations",
        "need",
        "this",
        "that",
    ]
)
MANDATE = re.compile(
    r"\b(?:must|shall|required|mandatory|requirements?|obligations?|need to)\b", re.I
)
CURRENT = re.compile(
    r"\b(?:currently|latest|still in (?:effect|force)|current requirements?|as of today)\b", re.I
)
DURATION_QUESTION = re.compile(r"\bhow long\b", re.I)
TOKEN = re.compile(r"[a-z]+\d*|\d+(?:[.,]\d+)*%?")
QUANTITY = re.compile(
    r"\b(\d+(?:[.,]\d+)*)\s*((?:(?:working|business|calendar)\s+)?"
    r"(?:days?|hours?|minutes?|seconds?|weeks?|months?|years?)\b|%)"
)


def terms(text):
    text = re.sub(r"\b(?:reserve bank of india|r\.b\.i\.?)\b", "rbi", text.casefold())
    words = set()
    for token in TOKEN.findall(text):
        if token in QUESTION_WORDS:
            continue
        if token.isalpha() and len(token) > 4 and token.endswith("ies"):
            token = token[:-3] + "y"
        elif (
            token.isalpha()
            and len(token) > 3
            and token.endswith("s")
            and not token.endswith(("ss", "is", "us"))
        ):
            token = token[:-1]
        words.add(token)
    return words


def quantities(text):
    return {(number, unit.removesuffix("s")) for number, unit in QUANTITY.findall(text.casefold())}


def supported_excerpt(question, source):
    asks_duration = bool(DURATION_QUESTION.search(question))
    question_terms = terms(DURATION_QUESTION.sub("", question))
    if CURRENT.search(question) or not question_terms:
        return None
    if "rbi" in question_terms:
        host = (urlsplit(source["source_url"]).hostname or "").lower()
        if source["synthetic"] or not (host == "rbi.org.in" or host.endswith(".rbi.org.in")):
            return None
    metadata_terms = terms(source["title"] + " " + source["publisher"])
    required = question_terms - {term for term in metadata_terms if not term[0].isdigit()}
    if not required:
        return None
    numeric_phrases = quantities(question)
    mandatory = bool(MANDATE.search(question))
    for excerpt in sentences(source["content"]):
        if len(excerpt) > 1_200 or not excerpt.endswith((".", "!", "?")):
            continue
        for clause in excerpt.split(";"):
            words = terms(clause)
            clause_quantities = quantities(clause)
            if (
                required <= words
                and numeric_phrases <= clause_quantities
                and (not asks_duration or any(unit != "%" for _, unit in clause_quantities))
                and (not mandatory or OBLIGATION.search(clause))
            ):
                return excerpt
    return None
