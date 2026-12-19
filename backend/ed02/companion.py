"""Lightweight synced visual companion: a formula card or a few code lines, generated in
parallel with the spoken answer (never on the audio critical path) and validated before display."""
from __future__ import annotations

import ast
import json
import re

from verifier import verify_smartboard_item

CARD_SYSTEM = (
    'You make a tiny visual board card for a voice STEM tutor. Return ONLY one JSON object: '
    '{"kind":"formula"|"code"|"steps","title":"<=6 words","lines":["..."],"lang":"python"|null}. '
    'Rules: 2 to 5 lines, each under 70 characters. formula: one equation or definition per line in plain '
    'Unicode (e.g. "V = I × R", "λ: det(A − λI) = 0"), and a last line naming the symbols. code: minimal '
    'correct Python, no comments longer than 4 words. steps: short numbered algorithm steps. '
    'Line order must follow the order a tutor would explain it. English technical terms in Latin script. '
    'No markdown, no LaTeX, no prose outside JSON.'
)

_JSON = re.compile(r'\{.*\}', re.S)


def card_messages(question: str, evidence: str) -> list[dict]:
    user = f'Learner question: {question}'
    if evidence:
        user += f'\nVerified notes: {evidence[:800]}'
    return [{'role': 'system', 'content': CARD_SYSTEM}, {'role': 'user', 'content': user}]


def parse_card(raw: str) -> dict | None:
    m = _JSON.search(raw or '')
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    kind = obj.get('kind')
    lines = [str(x)[:90] for x in (obj.get('lines') or []) if str(x).strip()][:6]
    if kind not in ('formula', 'code', 'steps') or not lines:
        return None
    card = {'kind': kind, 'title': str(obj.get('title') or '')[:60], 'lines': lines, 'checks': []}
    if kind == 'code':
        src = '\n'.join(lines)
        try:
            ast.parse(src)
            card['checks'].append('python syntax ok')
        except SyntaxError:
            card['kind'] = 'steps'          # never show broken code as code
    elif kind == 'formula':
        for line in lines:
            if verify_smartboard_item('formula', line).get('valid') is False:
                return None          # a numerically false formula is never displayed
        card['checks'].append('SymPy sanity ok')
    return card
