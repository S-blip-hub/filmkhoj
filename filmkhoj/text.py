"""Small text helpers shared by every search method."""
import re
import unicodedata

STOP = set("a an and are as at be but by for from has he her his in into is it its of on or she so that the their them they this to was were when where which while who with film movie about".split())

# Sentences about how a film was made say nothing about its story, so semantic
# search leaves them out.
MAKING = re.compile(
    r"\b(directed|written|produced|distributed|co-produced|executive produc\w+|screenplay|soundtrack|score was|"
    r"box office|grossed|gross(?:es|ing)|budget|academy awards?|oscars?|nominat\w+|award\w*|critics?|critical\w*|reviews?|"
    r"rotten tomatoes|metacritic|premiered|was released|were released|theatrically|film festival|national film registry|"
    r"filming|filmed|shot in|principal photography|sequel to|installment|remake|franchise|blu-ray|dvd|streaming|"
    r"release date|ensemble cast|also stars?|co-stars?|supporting roles?)\b", re.I)
SENTENCE = re.compile(r"(?<=[.!?])(?<![A-Z]\.)(?<!Jr\.)(?<!Dr\.)(?<!Mr\.)(?<!Mrs\.)(?<!St\.)\s+(?=[A-Z\"“])")
STORY = re.compile(
    r"\b(plot|tells? the|story (?:of|follows|centers|centres|focuses|revolves|concerns|is about|takes)|follows|centers|centres|"
    r"revolves|focuses|depicts|chronicles|portrays|in which|about an?|in the film|must|discovers?|tries|falls? in love|"
    r"set in|as an?|where|when)\b", re.I)
CAST_LIST = re.compile(r"^(?:it|the film|the movie|the cast)\b[^.]{0,40}\b(?:stars?|features?|includes?)\b", re.I)


def fold(text: str) -> str:
    """Lower-case, strip accents and turn punctuation into spaces."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    text = text.replace("&", " and ").replace("'", "").replace("’", "")
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def words(text: str) -> list[str]:
    return fold(text).split()


def stem(word: str) -> str:
    """A light stemmer: enough to match 'robots' with 'robot'."""
    for end, new in (("ies", "y"), ("sses", "ss"), ("ing", ""), ("ed", ""), ("es", "e"), ("s", "")):
        if word.endswith(end) and len(word) - len(end) >= 3 and not word.endswith("ss"):
            return word[: len(word) - len(end)] + new
    return word


def terms(text: str) -> list[str]:
    """Words worth matching on: no stop words, lightly stemmed."""
    return [stem(w) for w in words(text) if w not in STOP]


def story(plot: str) -> str:
    """Keep the sentences that describe the story and drop the production notes."""
    parts = SENTENCE.split(plot)
    keep = []
    for part in parts:
        tells = bool(STORY.search(part))
        if (MAKING.search(part) or CAST_LIST.search(part)) and not tells:
            continue
        keep.append(part)
    return " ".join(keep) if keep else plot


def story_sentences(plot: str) -> list[str]:
    """The story sentence by sentence, leaving out fragments too short to mean much."""
    return [s for s in SENTENCE.split(story(plot)) if len(s) > 45]
