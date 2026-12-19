"""Text utilities: language ID for code-mixed transcripts, spoken-text sanitising, TTS chunking,
and STEM term recall scoring."""
from __future__ import annotations

import re
import unicodedata

_SCRIPTS = {
    'deva': (0x0900, 0x097F),
    'taml': (0x0B80, 0x0BFF),
    'telu': (0x0C00, 0x0C7F),
    'knda': (0x0C80, 0x0CFF),
    'beng': (0x0980, 0x09FF),
    'gujr': (0x0A80, 0x0AFF),
}
_SCRIPT_LANG = {'taml': 'ta-IN', 'telu': 'te-IN', 'knda': 'kn-IN', 'beng': 'bn-IN', 'gujr': 'gu-IN'}

_MARATHI = {
    'आहे', 'आहेत', 'काय', 'कसा', 'कसे', 'कशी', 'कसं', 'मध्ये', 'नाही', 'सांग', 'सांगा', 'करायचा',
    'करायचे', 'म्हणजे', 'आणि', 'होते', 'होतो', 'वापरून', 'वापरायचा', 'कोणता', 'कोणती', 'कुठे', 'तुम्ही',
    'मला', 'आपण', 'याचा', 'त्याचा', 'असतो', 'असते', 'किती', 'कसली', 'झाला', 'पाहिजे', 'शोधतो', 'काढायचे',
    'ठरवतात', 'वाढल्यावर', 'फरक', 'सोप्या', 'भाषेत', 'थांबा', 'समजव', 'समजावून',
}
_HINDI = {
    'है', 'हैं', 'क्या', 'कैसे', 'में', 'नहीं', 'बताओ', 'बताइए', 'समझाओ', 'और', 'होता', 'होती',
    'करते', 'यह', 'इस', 'इसका', 'उसका', 'मुझे', 'हम', 'आप', 'कितना', 'कौन', 'कहाँ', 'क्यों', 'था',
    'थी', 'रहा', 'रही', 'चाहिए', 'मतलब', 'से', 'पर', 'को', 'निकालेंगे', 'मिलती', 'रुको', 'फर्क',
}
_MR_SUFFIX = ('चा', 'ची', 'चे', 'च्या', 'ला', 'ने', 'वर', 'मध्ये', 'तील', 'साठी')
_HI_SUFFIX = ('का', 'की', 'के', 'में', 'को', 'से', 'ने')


def _script(ch: str) -> str | None:
    cp = ord(ch)
    for name, (lo, hi) in _SCRIPTS.items():
        if lo <= cp <= hi:
            return name
    if ('a' <= ch.lower() <= 'z'):
        return 'latn'
    return None


def tokens(text: str) -> list[str]:
    return [t for t in re.split(r'[\s\-–—/,.;:!?।()"\'“”]+', unicodedata.normalize('NFC', text or '')) if t]


def detect_language(text: str, default: str = 'hi-IN') -> dict:
    """Return {'lang', 'code_mix', 'latin_words', 'native_words'} for a transcript.

    Native script decides Tamil/Telugu/Kannada directly; Devanagari is split into Hindi vs
    Marathi with function-word and case-suffix evidence. `code_mix` is the fraction of Latin
    (English) words: Hinglish / Marathi-English mixing is the expected case, not an error.
    """
    words = tokens(text)
    counts: dict[str, int] = {}
    latin = native = 0
    for w in words:
        scripts = [s for s in (_script(c) for c in w) if s]
        if not scripts:
            continue
        s = max(set(scripts), key=scripts.count)
        counts[s] = counts.get(s, 0) + 1
        if s == 'latn':
            latin += 1
        else:
            native += 1
    total = latin + native
    if total == 0:
        return {'lang': default, 'code_mix': 0.0, 'latin_words': 0, 'native_words': 0}
    code_mix = latin / total
    nonlatin = {k: v for k, v in counts.items() if k != 'latn'}
    if not nonlatin:
        lang = 'en-IN'
    else:
        top = max(nonlatin, key=nonlatin.get)
        if top in _SCRIPT_LANG:
            lang = _SCRIPT_LANG[top]
        else:
            mr = hi = 0.0
            for w in words:
                if w in _MARATHI:
                    mr += 2
                elif w in _HINDI:
                    hi += 2
                elif _script(w[0]) == 'deva':
                    if w.endswith(_MR_SUFFIX) and len(w) > 3:
                        mr += 0.5
                    if w.endswith(_HI_SUFFIX) and len(w) > 3:
                        hi += 0.25
            if mr == hi:
                lang = default if default in ('hi-IN', 'mr-IN') else 'hi-IN'
            else:
                lang = 'mr-IN' if mr > hi else 'hi-IN'
    return {'lang': lang, 'code_mix': round(code_mix, 2), 'latin_words': latin, 'native_words': native}


# -- spoken text ---------------------------------------------------------------------
_MD = [
    (re.compile(r'```.*?```', re.S), ' '),
    (re.compile(r'`([^`]*)`'), r'\1'),
    (re.compile(r'\$+([^$]*)\$+'), r'\1'),
    (re.compile(r'\\(frac|sqrt|cdot|times|left|right|text|mathrm)\b'), ' '),
    (re.compile(r'[*_#>|~]+'), ' '),
    (re.compile(r'^\s*[-•]\s+', re.M), ''),
    (re.compile(r'\[(.*?)\]\((.*?)\)'), r'\1'),
    (re.compile(r'[{}\\]'), ' '),
    (re.compile(r'\s+'), ' '),
]


def speakable(text: str) -> str:
    """Strip markdown/LaTeX so the TTS never reads symbols aloud."""
    out = text
    for pat, rep in _MD:
        out = pat.sub(rep, out)
    return out.strip()


class Chunker:
    """Split a token stream into TTS chunks: a short first clause for fast first audio,
    then sentence-sized chunks for natural prosody."""

    HARD = '।?!॥\n'
    SOFT = ',;:'

    def __init__(self, first_min: int = 14, next_min: int = 40, max_len: int = 180):
        self.buf = ''
        self.first_min, self.next_min, self.max_len = first_min, next_min, max_len
        self.count = 0

    def _cut(self, final: bool) -> int:
        """Return the cut index (exclusive) or -1."""
        b = self.buf
        minimum = self.first_min if self.count == 0 else self.next_min
        best = -1
        for i, ch in enumerate(b):
            end = i + 1
            if ch in self.HARD:
                if end >= minimum or final:
                    return end
            elif ch == '.':
                # sentence dot only when followed by whitespace (not 3.5, not e.g.)
                if end < len(b) and b[end].isspace() and end >= minimum:
                    return end
            elif ch in self.SOFT and self.count == 0 and end >= minimum and end < len(b) and b[end].isspace():
                return end
            if ch.isspace() and end >= self.max_len:
                best = end
                break
        return best

    def push(self, delta: str) -> list[str]:
        self.buf += delta
        out = []
        while True:
            cut = self._cut(False)
            if cut <= 0:
                break
            chunk, self.buf = self.buf[:cut], self.buf[cut:]
            chunk = speakable(chunk)
            if chunk:
                out.append(chunk)
                self.count += 1
        return out

    def flush(self) -> list[str]:
        chunk = speakable(self.buf)
        self.buf = ''
        if chunk:
            self.count += 1
            return [chunk]
        return []


# -- recall --------------------------------------------------------------------------
def _norm(text: str) -> str:
    v = unicodedata.normalize('NFKC', text or '').casefold()
    v = re.sub(r'[\-–—_]+', ' ', v)
    return ' ' + re.sub(r'[^\w]+', ' ', v).strip() + ' '


def term_hits(text: str, terms: list[str]) -> list[str]:
    """Exact-term recall on normalised text (hyphen/space/case insensitive, word-bounded,
    plural `s` allowed). No fuzzy matching: a mangled term is a miss."""
    hay = _norm(text)
    hits = []
    for term in terms:
        t = _norm(term).strip()
        if f' {t} ' in hay or f' {t}s ' in hay or f' {t.replace(" ", "")} ' in hay:
            hits.append(term)
    return hits
