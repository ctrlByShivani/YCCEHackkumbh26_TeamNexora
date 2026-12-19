"""Protocol primitives independent of providers, clocks and network I/O."""
from __future__ import annotations
from dataclasses import dataclass
import json
import math
from urllib.parse import urlencode

GLOSSARY = {
    'Maths': [
        'eigenvalue', 'eigenvector', 'matrix', 'determinant', 'derivative', 'differentiation',
        'integral', 'integration', 'probability', 'vector', 'quadratic', 'calculus',
        'logarithm', 'trigonometry', 'tangent', 'limit',
    ],
    'Physics': [
        'Kirchhoff', 'acceleration', 'momentum', 'entropy', 'velocity', 'resistance',
        'voltage', 'current', 'force', 'Newton', 'Ohm', 'electromagnetic induction',
        'Faraday', 'Lenz', 'semiconductor', 'thermodynamics', 'kinetic energy',
    ],
    'Chemistry': [
        'entropy', 'enthalpy', 'Gibbs free energy', 'molecule', 'catalyst', 'equilibrium',
        'oxidation', 'reduction', 'electron', 'activation energy', 'molarity', 'covalent',
        'periodic table', 'pH',
    ],
    'Computer Science': [
        'Dijkstra', 'Big-O', 'recursion', 'iteration', 'algorithm', 'binary search',
        'graph', 'priority queue', 'stack', 'queue', 'polymorphism', 'inheritance',
        'linked list', 'dynamic programming', 'hash table', 'time complexity',
    ],
}

TOPIC_KEYTERMS = {
    'kirchhoff': ['Kirchhoff', 'KCL', 'KVL', 'current', 'voltage', 'junction', 'closed loop', 'Ohm'],
    'circuit': ['Kirchhoff', 'Ohm', 'resistance', 'voltage', 'current', 'resistor', 'capacitor'],
    'induction': ['electromagnetic induction', 'Faraday', 'Lenz', 'magnetic flux', 'emf'],
    'semiconductor': ['semiconductor', 'p-n junction', 'diode', 'doping', 'silicon', 'bandgap'],
    'thermodynamics': ['thermodynamics', 'entropy', 'enthalpy', 'internal energy', 'Gibbs free energy'],
    'eigen': ['eigenvalue', 'eigenvector', 'determinant', 'matrix', 'characteristic polynomial'],
    'calculus': ['differentiation', 'derivative', 'integration', 'integral', 'limit', 'chain rule'],
    'dijkstra': ['Dijkstra', 'shortest path', 'priority queue', 'weighted graph', 'Big-O'],
    'search': ['binary search', 'sorted array', 'Big-O', 'logarithmic', 'divide and conquer'],
    'oop': ['polymorphism', 'inheritance', 'encapsulation', 'abstraction', 'overriding'],
    'recursion': ['recursion', 'base case', 'call stack', 'iteration', 'Big-O'],
}

MAX_KEYTERMS = 50
MAX_KEYTERM_CHARS = 64
MAX_KEYTERMS_ENCODED_BYTES = 7600


def _encoded_size(terms: list[str]) -> int:
    return len(urlencode({'keyterms': json.dumps(terms, ensure_ascii=False)}))


def keyterms(subject: str, topic: str = '', extra: list[str] | tuple[str, ...] = ()) -> list[str]:
    """Build up to 50 topic-aware keyterms within Sarvam's URL-encoded byte limit."""
    topic_norm = (topic or '').casefold()
    dynamic: list[str] = []
    for cue, mapped in TOPIC_KEYTERMS.items():
        if cue in topic_norm:
            dynamic.extend(mapped)
    words = [x.strip()[:MAX_KEYTERM_CHARS] for x in topic.replace(';', ',').split(',') if x.strip()]
    base = GLOSSARY.get(subject, []) if subject != 'Auto' else [
        'Kirchhoff', 'Dijkstra', 'eigenvalue', 'eigenvector', 'Big-O', 'recursion',
        'polymorphism', 'thermodynamics', 'semiconductor', 'differentiation', 'integration',
        'electromagnetic induction', 'acceleration', 'momentum', 'entropy', 'enthalpy',
        'derivative', 'integral', 'matrix', 'probability', 'catalyst', 'equilibrium',
        'oxidation', 'electron', 'binary search',
    ]
    candidates = list(dict.fromkeys(list(extra) + dynamic + base + words))
    selected: list[str] = []
    for term in candidates:
        clean = term.strip()[:MAX_KEYTERM_CHARS]
        if not clean or clean in selected:
            continue
        if len(selected) >= MAX_KEYTERMS:
            break
        if _encoded_size([*selected, clean]) > MAX_KEYTERMS_ENCODED_BYTES:
            continue
        selected.append(clean)
    return selected


def percentile(values: list[float], p: float) -> float | None:
    if not 0 <= p <= 1:
        raise ValueError('p must be between 0 and 1')
    vals = sorted(v for v in values if math.isfinite(v) and v >= 0)
    return vals[max(0, math.ceil(len(vals) * p) - 1)] if vals else None


@dataclass
class TurnGate:
    turn: int = 0
    sequence: int = 0

    def invalidate(self) -> int:
        self.turn += 1
        return self.turn

    def valid(self, turn: int) -> bool:
        return self.turn == turn

    def event(self, session_id: str, kind: str, payload: dict, turn: int | None = None) -> bytes:
        self.sequence += 1
        return json.dumps(
            dict(
                schema_version=1,
                session_id=session_id,
                turn_id=self.turn if turn is None else turn,
                sequence=self.sequence,
                type=kind,
                payload=payload,
            ),
            ensure_ascii=False,
        ).encode()


def control(data: bytes, session_id: str) -> dict | None:
    if len(data) > 15000:
        return None
    try:
        e = json.loads(data)
        if e.get('schema_version') != 1 or e.get('session_id') != session_id or e.get('type') not in {'interrupt', 'barge_candidate', 'barge_confirmed', 'sync', 'keyterms', 'mute'}:
            return None
        if type(e.get('sequence')) is not int or e['sequence'] < 0 or not isinstance(e.get('payload', {}), dict):
            return None
        return e
    except (ValueError, TypeError, AttributeError):
        return None
