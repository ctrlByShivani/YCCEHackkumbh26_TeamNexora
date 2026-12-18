"""Subject detection, conservative technical-term ASR correction, and question acceptance control."""
from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata
from protocol import GLOSSARY

SUBJECTS = set(GLOSSARY)
CUES = {
    'Maths': [
        'eigenvalue', 'eigenvector', 'matrix', 'determinant', 'derivative', 'integral',
        'calculus', 'algebra', 'probability', 'trigonometry', 'quadratic', 'differentiate',
        'differentiation', 'integration', 'vector', 'गणित', 'अवकल', 'समाकल', 'समीकरण',
        'त्रिकोणमिति', 'कलन',
    ],
    'Physics': [
        'force', 'acceleration', 'newton', 'kirchhoff', 'velocity', 'momentum', 'voltage',
        'current', 'circuit', 'gravity', 'mass', 'resistance', 'optics', 'semiconductor',
        'electromagnetic induction', 'faraday', 'thermodynamics', 'ohm', 'kinetic energy',
        'बल', 'त्वरण', 'प्रवेग', 'न्यूटन', 'वेग', 'गुरुत्व', 'विद्युत', 'भौतिक',
    ],
    'Chemistry': [
        'molecule', 'catalyst', 'oxidation', 'reduction', 'enthalpy', 'entropy', 'chemical',
        'reaction', 'molar', 'valency', 'periodic table', 'hydrogen', 'oxygen', 'chemistry',
        'equilibrium', 'electron', 'gibbs', 'रसायन', 'अणु', 'अभिक्रिया', 'ऑक्सीकरण', 'आवर्त',
    ],
    'Computer Science': [
        'dijkstra', 'big-o', 'big o', 'recursion', 'binary search', 'algorithm', 'polymorphism',
        'array', 'programming', 'python', 'java', 'compiler', 'database', 'sorting',
        'linked list', 'stack', 'queue', 'priority queue', 'graph', 'संगणक', 'कंप्यूटर',
        'अल्गोरिदम', 'पुनरावृत्ती', 'कोड', 'प्रोग्राम',
    ],
}

# Only unambiguous phonetic/ASR misspellings or spaced variants of STEM terms.
# Never maps distinct valid words onto unrelated terminology.
_CORRECTION_RULES: tuple[tuple[re.Pattern[str], str, set[str] | None], ...] = (
    (re.compile(r'\b(?:kirchoff|kurchof|kirchof|kirchhoffs|kirchhof)\b', re.I), 'Kirchhoff', None),
    (re.compile(r'\b(?:dikstra|dijkstras|dijikstra|dijsktra)\b', re.I), 'Dijkstra', None),
    (re.compile(r'\beigen\s+value(s?)\b', re.I), r'eigenvalue\1', None),
    (re.compile(r'\beigen\s+vector(s?)\b', re.I), r'eigenvector\1', None),
    (re.compile(r'\b(?:igenvalue|iganvalue)(s?)\b', re.I), r'eigenvalue\1', None),
    (re.compile(r'\bbig[\s–-]+o\b', re.I), 'Big-O', None),
    (re.compile(r'\bbig\s+oh\b', re.I), 'Big-O', {'Computer Science', 'Maths', 'Auto'}),
    (re.compile(r'\bpolimorphism\b', re.I), 'polymorphism', None),
    (re.compile(r'\bpoly\s+morphism\b', re.I), 'polymorphism', None),
    (re.compile(r'\bthermo\s+dynamics\b', re.I), 'thermodynamics', None),
    (re.compile(r'\bsemi\s+conductor(s?)\b', re.I), r'semiconductor\1', None),
    (re.compile(r'\benthalphy\b', re.I), 'enthalpy', None),
    (re.compile(r'\bbinary\s+serch\b', re.I), 'binary search', None),
    (re.compile(r'\belectro\s+magnetic\s+induction\b', re.I), 'electromagnetic induction', None),
)

_FILLERS = {
    'uh', 'um', 'hmm', 'hm', 'ok', 'okay', 'ah', 'oh', 'haan', 'ha', 'हूं', 'हम्म', 'अं',
}


def detect_subject(text: str, current: str = 'Auto') -> tuple[str, list[str]]:
    normalized = unicodedata.normalize('NFKC', text).casefold()
    scores = {}
    evidence = {}
    for subject, cues in CUES.items():
        hits = [cue for cue in cues if re.search(r'(?<!\w)' + re.escape(cue) + r'(?!\w)', normalized)]
        scores[subject] = len(hits)
        evidence[subject] = hits
    best = max(scores, key=scores.get)
    if scores[best] == 0:
        return current, []
    tied = [subject for subject, score in scores.items() if score == scores[best]]
    if len(tied) > 1:
        return (current if current in tied else 'Auto'), []
    return best, evidence[best]


def valid_context(subject: str, topic: str) -> bool:
    return subject in SUBJECTS and isinstance(topic, str) and 0 < len(topic.strip()) <= 160


def correct_technical_terms(raw_text: str, subject: str = 'Auto', topic: str = '') -> tuple[str, list[dict[str, str]]]:
    """Conservative lightweight correction of verified ASR technical-term errors.

    Preserves the original transcript separately; never replaces ambiguous words.
    """
    if not raw_text or not raw_text.strip():
        return raw_text, []
    corrected = raw_text
    applied: list[dict[str, str]] = []
    context=(raw_text+' '+topic).casefold()
    # Dykstra's projection algorithm is a different, valid algorithm. Only
    # resolve this sound-alike when shortest-path context is explicit.
    if 'dykstra' in context and re.search(r'shortest path|shortest-path|priority queue',context) and not re.search(r'projection|convex',context):
        corrected=re.sub(r'\bdykstra\b','Dijkstra',corrected,flags=re.I)
        if corrected!=raw_text:applied.append({'from':'dykstra','to':'Dijkstra'})
    for pattern, repl, allowed_subjects in _CORRECTION_RULES:
        if allowed_subjects is not None and subject not in allowed_subjects:
            continue
        def _sub(match: re.Match[str], r=repl):
            out = match.expand(r)
            if out != match.group(0):
                applied.append({'from': match.group(0), 'to': out})
            return out
        corrected = pattern.sub(_sub, corrected)
    return corrected, applied


@dataclass(frozen=True)
class AcceptanceDecision:
    action: str  # 'accept' | 'clarify' | 'reject'
    reason: str
    clarification: str | None = None


def _clarify_text(language: str, key: str) -> str:
    messages = {
        'kirchhoff': {
            'en-IN': "Did you mean Kirchhoff's Current Law or Kirchhoff's Voltage Law?",
            'hi-IN': 'क्या आपका मतलब Kirchhoff के Current Law से है या Voltage Law से?',
            'mr-IN': 'तुम्हाला Kirchhoff चा Current Law विचारायचा आहे की Voltage Law?',
        },
        'unclear': {
            'en-IN': 'Your question sounded slightly unclear. Could you repeat it clearly?',
            'hi-IN': 'आपका सवाल थोड़ा अस्पष्ट था। कृपया इसे फिर से साफ़ बोलें।',
            'mr-IN': 'तुमचा प्रश्न थोडा अस्पष्ट होता. कृपया तो पुन्हा स्पष्टपणे सांगा.',
        },
        'fragment': {
            'en-IN': 'Could you share your full STEM question so I can help accurately?',
            'hi-IN': 'कृपया अपना पूरा प्रश्न बताएं ताकि मैं सही उत्तर दे सकूँ।',
            'mr-IN': 'कृपया तुमचा पूर्ण प्रश्न सांगा म्हणजे मी अचूक उत्तर देऊ शकेन.',
        },
    }
    return messages[key].get(language, messages[key]['en-IN'])


def evaluate_question_acceptance(
    raw_text: str,
    corrected_text: str,
    language: str = 'en-IN',
    speaker_verified: bool = True,
    similarity: float | None = None,
    threshold: float | None = None,
    snr_db: float | None = None,
    stt_confidence: float | None = None,
    stt_confidence_provided: bool = False,
) -> AcceptanceDecision:
    """Combine speaker confidence, acoustic quality, STT evidence, and completeness."""
    if not speaker_verified:
        return AcceptanceDecision('reject', 'unverified_speaker')
    clean = re.sub(r'[^\w\s\u0900-\u097f\-+?*/=]', ' ', corrected_text).strip()
    words = [w for w in clean.split() if w]
    if not words:
        return AcceptanceDecision('reject', 'empty_transcript')
    if len(words) == 1 and words[0].casefold() in _FILLERS:
        return AcceptanceDecision('reject', 'filler_only')

    # Provider confidence only acted upon if actually provided (never fabricated).
    if stt_confidence_provided and stt_confidence is not None and stt_confidence < 0.35:
        return AcceptanceDecision('clarify', 'low_stt_confidence', _clarify_text(language, 'unclear'))

    low_margin = similarity is not None and threshold is not None and similarity < (threshold + 0.02)
    low_snr = snr_db is not None and snr_db < 2.0
    if len(words) <= 2 and (low_margin and low_snr):
        return AcceptanceDecision('clarify', 'low_acoustic_confidence', _clarify_text(language, 'unclear'))

    norm = clean.casefold()
    # Specific STEM disambiguation check: e.g. bare "Kirchhoff's law" without KCL/KVL/both/circuit
    if ('kirchhoff' in norm or 'किरचॉफ' in norm or 'किर्चॉफ' in norm) and not any(
        k in norm for k in ('current', 'voltage', 'kcl', 'kvl', 'junction', 'loop', 'node', 'both', 'दोनों', 'दोन्ही', 'नियम')
    ) and len(words) <= 5:
        return AcceptanceDecision('clarify', 'ambiguous_kirchhoff_law', _clarify_text(language, 'kirchhoff'))

    # Single bare noun/pronoun fragment (excluding greetings which engine handles conversationally)
    greetings = {'hello', 'hi', 'hey', 'namaste', 'नमस्ते', 'नमस्कार', 'yes', 'no', 'हो', 'नाही', 'हाँ', 'नहीं'}
    if len(words) == 1 and words[0].casefold() not in greetings and len(words[0]) < 14 and '?' not in raw_text:
        return AcceptanceDecision('clarify', 'incomplete_fragment', _clarify_text(language, 'fragment'))

    return AcceptanceDecision('accept', 'verified_and_clear')
