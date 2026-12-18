"""Deterministic SymPy verification, SI dimensional checking, and safe AST syntax validation.

Never executes arbitrary LLM-generated code. Mathematical expressions are parsed through
an explicit Python AST allowlist before any SymPy symbolic evaluation.
"""
from __future__ import annotations

import ast
import math
import re
import unicodedata
from typing import Any

import sympy as sp

_ALLOWED_FUNCS = {
    'sin': sp.sin,
    'cos': sp.cos,
    'tan': sp.tan,
    'asin': sp.asin,
    'acos': sp.acos,
    'atan': sp.atan,
    'sqrt': sp.sqrt,
    'log': sp.log,
    'ln': sp.log,
    'exp': sp.exp,
    'abs': sp.Abs,
    'Abs': sp.Abs,
}
_ALLOWED_CONSTS = {
    'pi': sp.pi,
    'e': sp.E,
    'E': sp.E,
}
_ALLOWED_VARS = {ch: sp.Symbol(ch, real=True) for ch in 'xyzabcnmtvrmfuhk'}

# SI base dimension vector: (mass M, length L, time T, current I, temp K, amount mol)
SI_DIMENSIONS: dict[str, tuple[int, ...]] = {
    '1': (0, 0, 0, 0, 0, 0),
    'kg': (1, 0, 0, 0, 0, 0),
    'm': (0, 1, 0, 0, 0, 0),
    's': (0, 0, 1, 0, 0, 0),
    'A': (0, 0, 0, 1, 0, 0),
    'K': (0, 0, 0, 0, 1, 0),
    'mol': (0, 0, 0, 0, 0, 1),
    'm/s': (0, 1, -1, 0, 0, 0),
    'm/s^2': (0, 1, -2, 0, 0, 0),
    'N': (1, 1, -2, 0, 0, 0),
    'kg*m/s': (1, 1, -1, 0, 0, 0),
    'J': (1, 2, -2, 0, 0, 0),
    'W': (1, 2, -3, 0, 0, 0),
    'Pa': (1, -1, -2, 0, 0, 0),
    'C': (0, 0, 1, 1, 0, 0),
    'V': (1, 2, -3, -1, 0, 0),
    'ohm': (1, 2, -3, -2, 0, 0),
    'Hz': (0, 0, -1, 0, 0, 0),
    'J/(mol*K)': (1, 2, -2, 0, -1, -1),
    'J/K': (1, 2, -2, 0, -1, 0),
}

_PHYSICS_ALIASES = {
    'newton': 'N', 'newtons': 'N', 'n': 'N',
    'joule': 'J', 'joules': 'J', 'j': 'J',
    'watt': 'W', 'watts': 'W', 'w': 'W',
    'volt': 'V', 'volts': 'V', 'v': 'V',
    'ampere': 'A', 'amperes': 'A', 'amp': 'A', 'amps': 'A', 'a': 'A',
    'ohm': 'ohm', 'ohms': 'ohm', 'ω': 'ohm',
    'kilogram': 'kg', 'kilograms': 'kg', 'kg': 'kg',
    'meter': 'm', 'meters': 'm', 'metre': 'm', 'metres': 'm', 'm': 'm',
    'second': 's', 'seconds': 's', 's': 's',
    'm/s': 'm/s', 'meters per second': 'm/s', 'metre per second': 'm/s',
    'm/s^2': 'm/s^2', 'm/s2': 'm/s^2', 'meters per second squared': 'm/s^2',
    'kg*m/s': 'kg*m/s', 'hertz': 'Hz', 'hz': 'Hz', 'pascal': 'Pa', 'pa': 'Pa',
}


def _ast_to_sympy(node: ast.AST) -> sp.Basic:
    if isinstance(node, ast.Expression):
        return _ast_to_sympy(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        if not math.isfinite(float(node.value)) or abs(node.value)>1e8:
            raise ValueError('Non-finite constant')
        return sp.Integer(node.value) if isinstance(node.value, int) else sp.Float(node.value)
    if isinstance(node, ast.Name):
        if node.id in _ALLOWED_CONSTS:
            return _ALLOWED_CONSTS[node.id]
        if node.id in _ALLOWED_VARS:
            return _ALLOWED_VARS[node.id]
        raise ValueError(f'Unsupported symbol: {node.id}')
    if isinstance(node, ast.UnaryOp):
        val = _ast_to_sympy(node.operand)
        if isinstance(node.op, ast.UAdd):
            return val
        if isinstance(node.op, ast.USub):
            return -val
        raise ValueError('Unsupported unary operator')
    if isinstance(node, ast.BinOp):
        left = _ast_to_sympy(node.left)
        right = _ast_to_sympy(node.right)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            return left / right
        if isinstance(node.op, ast.Pow):
            if not isinstance(right, sp.Number) or abs(float(right)) > 12:
                raise ValueError('Exponent too large')
            return left ** right
        raise ValueError('Unsupported binary operator')
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in _ALLOWED_FUNCS or node.keywords:
            raise ValueError('Unsupported function call')
        if len(node.args) != 1:
            raise ValueError('Function takes one argument')
        if any(isinstance(child,ast.Call) for child in ast.walk(node.args[0])):
            raise ValueError('Nested functions require a more explicit expression')
        arg=_ast_to_sympy(node.args[0])
        if sp.count_ops(arg)>8:raise ValueError('Function argument too complex')
        if arg.is_number and abs(float(arg))>100:raise ValueError('Numeric function argument too large')
        return _ALLOWED_FUNCS[node.func.id](arg)
    raise ValueError(f'Unsupported AST node: {type(node).__name__}')


def _normalize_math(raw: str) -> str:
    s = raw.strip().replace('²', '^2').replace('³', '^3').replace('×', '*').replace('÷', '/').replace('−', '-')
    s = re.sub(r'(\d)\s*([a-zA-Z(])', r'\1*\2', s)
    s = re.sub(r'\)\s*\(', r')*(', s)
    s = re.sub(r'([a-zA-Z])\s*\^', r'\1^', s)
    s = s.replace('^', '**')
    return s


def safe_parse_math(expr_text: str) -> sp.Basic | None:
    """Safely parse a mathematical expression using a strict AST allowlist."""
    if not expr_text or len(expr_text) > 120:
        return None
    normalized = _normalize_math(expr_text)
    try:
        tree = ast.parse(normalized, mode='eval')
        if sum(1 for _ in ast.walk(tree))>60:return None
        value=_ast_to_sympy(tree)
        if value.has(sp.oo,-sp.oo,sp.zoo,sp.nan):return None
        return value
    except Exception:
        return None


def safe_parse_matrix(text: str) -> sp.Matrix | None:
    m = re.search(r'\[\s*\[[^\]]+\](?:\s*,\s*\[[^\]]+\])*\s*\]', text)
    if not m or len(m.group(0)) > 160:
        return None
    try:
        rows = ast.literal_eval(m.group(0))
        if not isinstance(rows, list) or not rows or len(rows) > 4:
            return None
        width = len(rows[0])
        if width == 0 or width > 4:
            return None
        clean = []
        for row in rows:
            if not isinstance(row, list) or len(row) != width:
                return None
            clean.append([sp.Rational(str(v)) if type(v) in (int,float) and math.isfinite(v) and abs(v)<=1e6 else _raise_val() for v in row])
        return sp.Matrix(clean)
    except Exception:
        return None


def _raise_val():
    raise ValueError('Invalid matrix entry')


def _format_number(val: float) -> str:
    if abs(val - round(val)) < 1e-9:
        return str(int(round(val)))
    return f'{val:.6g}'


def verify_dimensional_consistency(lhs_unit: str, factors: list[tuple[str, int]]) -> dict[str, Any]:
    """Check SI dimensional compatibility: product of (unit, power) equals lhs_unit."""
    target = SI_DIMENSIONS.get(lhs_unit)
    if target is None:
        return {'verified': False, 'reason': f'Unknown target unit: {lhs_unit}'}
    accum = [0] * 6
    for unit, power in factors:
        dims = SI_DIMENSIONS.get(unit)
        if dims is None:
            return {'verified': False, 'reason': f'Unknown factor unit: {unit}'}
        for i in range(6):
            accum[i] += dims[i] * power
    ok = tuple(accum) == target
    return {'verified': ok, 'expected_dims': target, 'actual_dims': tuple(accum), 'unit': lhs_unit}


def _extract_unit_value(text: str, patterns: list[str]) -> tuple[float, str] | None:
    for pat in patterns:
        m = re.search(pat, text, re.I)
        if m:
            val = float(m.group(1))
            unit = _PHYSICS_ALIASES.get(m.group(2).strip().lower(), m.group(2).strip())
            return val, unit
    return None


def _verify_physics_word_problem(q: str) -> dict[str, Any] | None:
    ql = q.casefold()
    if re.search(r'friction|incline|pulley|angle|spring|घर्षण|कोन',ql):
        return None # this bounded solver must not ignore additional forces
    # F = m * a (supports "mass 2 kg" or "2 kg mass")
    mass_m = re.search(r'(?:mass|द्रव्यमान|वस्तुमान)\s*(?:of|is|=|आहे|है)?\s*([-+]?\d+(?:\.\d+)?)\s*(kg|kilograms?)', q, re.I) or re.search(r'([-+]?\d+(?:\.\d+)?)\s*(kg|kilograms?)\s*(?:mass|body|object|block)', q, re.I)
    acc_m = re.search(r'(?:acceleration|त्वरण|प्रवेग)\s*(?:of|is|=|आहे|है)?\s*([-+]?\d+(?:\.\d+)?)\s*(m/s\^?2|meters?\s+per\s+second\s+squared)', q, re.I) or re.search(r'([-+]?\d+(?:\.\d+)?)\s*(m/s\^?2|meters?\s+per\s+second\s+squared)', q, re.I)
    if mass_m and acc_m and ('force' in ql or 'newton' in ql or 'बल' in q):
        m_val, a_val = float(mass_m.group(1)), float(acc_m.group(1))
        if m_val<=0 or not math.isfinite(m_val*a_val):return None
        if re.search(r'(?:find|calculate|what is)\s+(?:the\s+)?(?:mass|acceleration)',ql):return None
        f_val = m_val * a_val
        dim = verify_dimensional_consistency('N', [('kg', 1), ('m/s^2', 1)])
        return {
            'verified': True,
            'kind': 'physics_force',
            'formula': 'F = m * a',
            'result': f'{_format_number(f_val)} N',
            'numeric': f_val,
            'unit': 'N',
            'dimensional_check': dim['verified'],
        }

    # V = I * R (Ohm's law)
    curr_m = re.search(r'(?:current|विद्युत\s*प्रवाह)\s*(?:of|is|=)?\s*([-+]?\d+(?:\.\d+)?)\s*(A|amp|amps|amperes?)', q, re.I)
    res_m = re.search(r'(?:resistance|रोध|प्रतिकार)\s*(?:of|is|=)?\s*([-+]?\d+(?:\.\d+)?)\s*(ohm|ohms|Ω)', q, re.I)
    volt_m = re.search(r'(?:voltage|potential difference|विभवांतर)\s*(?:of|is|=)?\s*([-+]?\d+(?:\.\d+)?)\s*(V|volts?)', q, re.I)
    if curr_m and res_m and ('voltage' in ql or 'volt' in ql or 'विभवांतर' in q):
        i_val, r_val = float(curr_m.group(1)), float(res_m.group(1))
        v_val = i_val * r_val
        dim = verify_dimensional_consistency('V', [('A', 1), ('ohm', 1)])
        return {
            'verified': True,
            'kind': 'physics_ohms_law',
            'formula': 'V = I * R',
            'result': f'{_format_number(v_val)} V',
            'numeric': v_val,
            'unit': 'V',
            'dimensional_check': dim['verified'],
        }
    if volt_m and res_m and ('current' in ql or 'amp' in ql):
        v_val, r_val = float(volt_m.group(1)), float(res_m.group(1))
        if r_val != 0:
            i_val = v_val / r_val
            dim = verify_dimensional_consistency('A', [('V', 1), ('ohm', -1)])
            return {
                'verified': True,
                'kind': 'physics_ohms_law',
                'formula': 'I = V / R',
                'result': f'{_format_number(i_val)} A',
                'numeric': i_val,
                'unit': 'A',
                'dimensional_check': dim['verified'],
            }

    # Kinetic energy: KE = 0.5 * m * v^2 or momentum p = m * v
    vel_m = re.search(r'(?:velocity|speed|moving\s+at|वेग)\s*(?:of|is|=)?\s*([-+]?\d+(?:\.\d+)?)\s*(m/s|meters?\s+per\s+second)', q, re.I) or re.search(r'([-+]?\d+(?:\.\d+)?)\s*(m/s|meters?\s+per\s+second)', q, re.I)
    if mass_m and vel_m:
        m_val, v_val = float(mass_m.group(1)), float(vel_m.group(1))
        if 'kinetic energy' in ql or 'energy' in ql or 'ऊर्जा' in q:
            ke = 0.5 * m_val * (v_val ** 2)
            dim = verify_dimensional_consistency('J', [('kg', 1), ('m/s', 2)])
            return {
                'verified': True,
                'kind': 'physics_kinetic_energy',
                'formula': 'KE = (1/2) * m * v^2',
                'result': f'{_format_number(ke)} J',
                'numeric': ke,
                'unit': 'J',
                'dimensional_check': dim['verified'],
            }
        if 'momentum' in ql or 'संवेग' in q:
            p_val = m_val * v_val
            dim = verify_dimensional_consistency('kg*m/s', [('kg', 1), ('m/s', 1)])
            return {
                'verified': True,
                'kind': 'physics_momentum',
                'formula': 'p = m * v',
                'result': f'{_format_number(p_val)} kg*m/s',
                'numeric': p_val,
                'unit': 'kg*m/s',
                'dimensional_check': dim['verified'],
            }
    return None


def _clean_spoken_expr(expr: str) -> str:
    s = expr.strip()
    s = re.sub(r'\bwith respect to [xyz]\b.*$', '', s, flags=re.I)
    s = re.sub(r'\b(?:x\s+)?squared\b', lambda m: 'x^2' if 'x' in m.group(0).lower() else '^2', s, flags=re.I)
    s = re.sub(r'\b(?:x\s+)?cubed\b', lambda m: 'x^3' if 'x' in m.group(0).lower() else '^3', s, flags=re.I)
    s = re.sub(r'\bplus\b', '+', s, flags=re.I)
    s = re.sub(r'\bminus\b', '-', s, flags=re.I)
    s = re.sub(r'\btimes\b|\bmultiplied by\b', '*', s, flags=re.I)
    s = re.sub(r'\bdivided by\b', '/', s, flags=re.I)
    s = re.sub(r'[?.!,।]+$', '', s).strip()
    return s


def verify_question_math(question: str) -> dict[str, Any] | None:
    """Deterministically compute & verify math/physics quantities from a learner question."""
    if not question or len(question) > 400:
        return None
    question=question.replace('²','^2').replace('³','^3')
    question=''.join(str(unicodedata.digit(c)) if c.isdecimal() else c for c in question)
    question=re.sub(r'किलोग्राम|किग्रा|किलो(?=\s|$)','kg',question)
    question=re.sub(r'मीटर\s+प्रति\s+सेक[ंन्]ड\s+(?:वर्ग|स्क्वायर)|मीटर\s+प्रति\s+सेकंद\s+वर्ग','m/s^2',question)
    question=re.sub(r'\bmetres?\b','meters',question,flags=re.I)
    number_words={'zero':0,'one':1,'two':2,'three':3,'four':4,'five':5,'six':6,'seven':7,'eight':8,'nine':9,'ten':10,'दोन':2,'दो':2,'तीन':3,'चार':4,'पाच':5,'पांच':5,'सहा':6,'छह':6}
    pattern=r'(?<!\w)('+ '|'.join(number_words)+r')\s+(?=kg\b|kilograms?\b|meters?\b|m/s|A\b|amperes?\b|ohms?\b|volts?\b)'
    question=re.sub(pattern,lambda m:str(number_words[m.group(1).casefold()])+' ',question,flags=re.I)

    physics = _verify_physics_word_problem(question)
    if physics is not None:
        return physics

    ql = question.casefold()

    # Matrix operations
    mat = safe_parse_matrix(question)
    if mat is not None:
        if 'eigenvalue' in ql and mat.rows == mat.cols:
            vals = mat.eigenvals()
            formatted = ', '.join(f'{sp.simplify(k)} (mult {v})' if v > 1 else str(sp.simplify(k)) for k, v in vals.items())
            return {'verified': True, 'kind': 'matrix_eigenvalues', 'result': formatted, 'dimensional_check': True}
        if 'determinant' in ql or 'det' in ql:
            if mat.rows == mat.cols:
                return {'verified': True, 'kind': 'matrix_determinant', 'result': str(sp.simplify(mat.det())), 'dimensional_check': True}

    # Differentiation
    deriv_m = re.search(r'(?:derivative|differentiate|differentiation|d/dx)\s+(?:of\s+)?(.+)', question, re.I)
    if deriv_m:
        raw_expr = _clean_spoken_expr(deriv_m.group(1))
        raw_expr = re.sub(r'^(?:of|the)\s+', '', raw_expr, flags=re.I)
        expr = safe_parse_math(raw_expr)
        if expr is not None:
            var = sp.Symbol('x', real=True)
            if var not in expr.free_symbols and expr.free_symbols:
                var = sorted(expr.free_symbols, key=lambda s: s.name)[0]
            res = sp.simplify(sp.diff(expr, var))
            return {'verified': True, 'kind': 'derivative', 'expression': str(expr), 'variable': str(var), 'result': str(res), 'dimensional_check': True}

    # Integration
    int_m = re.search(r'(?:integral|integrate|integration)\s+(?:of\s+)?(.+)', question, re.I)
    if int_m:
        raw_expr = _clean_spoken_expr(int_m.group(1))
        raw_expr = re.sub(r'\s*d[xyz]\s*$', '', raw_expr, flags=re.I).strip()
        expr = safe_parse_math(raw_expr)
        if expr is not None:
            var = sp.Symbol('x', real=True)
            if var not in expr.free_symbols and expr.free_symbols:
                var = sorted(expr.free_symbols, key=lambda s: s.name)[0]
            if not expr.is_polynomial(var) or sp.degree(expr,var)>12:return None
            res = sp.integrate(expr, var)
            return {'verified': True, 'kind': 'integral', 'expression': str(expr), 'variable': str(var), 'result': f'{res} + C', 'dimensional_check': True}

    # Equation solving: "solve <lhs> = <rhs>"
    solve_m = re.search(r'(?:solve|roots? of|find x (?:for|in))\s+([^=]+)=([^?.!,]+)', question, re.I)
    if solve_m:
        lhs = safe_parse_math(_clean_spoken_expr(solve_m.group(1)))
        rhs = safe_parse_math(_clean_spoken_expr(solve_m.group(2)))
        if lhs is not None and rhs is not None:
            eq = sp.Eq(lhs, rhs)
            syms = sorted(eq.free_symbols, key=lambda s: s.name)
            if len(syms) == 1:
                difference=lhs-rhs
                if not difference.is_polynomial(syms[0]) or sp.degree(difference,syms[0])>4:return None
                sols = sp.solve(eq, syms[0])
                return {'verified': True, 'kind': 'equation_solve', 'variable': str(syms[0]), 'result': ', '.join(str(sp.simplify(s)) for s in sols), 'dimensional_check': True}

    # Direct arithmetic calculation: "what is 125 * 16 + 48" or "calculate (12 + 8)/5"
    arith_m = re.search(r'(?:what is|calculate|evaluate|compute|value of|कितना होता है|किती होते)\s+([0-9\s+\-*/^().×÷]+)', question, re.I)
    if arith_m:
        expr = safe_parse_math(arith_m.group(1))
        if expr is not None and not expr.free_symbols:
            val = sp.simplify(expr)
            if val.is_number:
                num = float(val.evalf())
                return {'verified': True, 'kind': 'arithmetic', 'expression': str(expr), 'result': _format_number(num), 'numeric': num, 'dimensional_check': True}

    return None


def verify_python_syntax(code: str) -> dict[str, Any]:
    """Validate Python code syntax safely via ast.parse without compiling or executing."""
    if not code or not code.strip():
        return {'valid': False, 'error': 'Empty code'}
    try:
        ast.parse(code)
        return {'valid': True, 'error': None}
    except SyntaxError as exc:
        return {'valid': False, 'error': f'Line {exc.lineno}: {exc.msg}'}


def calculation_requested(question: str) -> bool:
    q=question.casefold()
    if re.search(r'\b(solve|integrate|differentiate|determinant|eigenvalues|calculate|compute|evaluate)\b',q):
        return not q.startswith(('how to ','how do ','explain how '))
    return bool(re.search(r'\d',q) and re.search(r'force|voltage|energy|momentum|derivative|integral|[-+*/=]|बल|ऊर्जा|वेग',q))


def verified_spoken_result(check: dict, language: str) -> str:
    """Speak the actual CAS result, without asking an LLM to restate its numbers."""
    result=check['result']
    words={'en-IN':(' squared',' cubed',' to the power ',' times ',' divided by ',' plus ',' minus '),
           'hi-IN':(' का वर्ग',' का घन',' की घात ',' गुणा ',' बटा ',' जमा ',' घटा '),
           'mr-IN':(' चा वर्ग',' चा घन',' च्या घातांकाला ',' गुणिले ',' भागिले ',' अधिक ',' वजा ')}[language]
    for token,word in zip(('**2','**3','**','*','/','+','-'),words):result=result.replace(token,word)
    result=re.sub(r'\bN\b','newtons',result)
    result=re.sub(r'\bV\b','volts',result)
    result=re.sub(r'\bJ\b','joules',result)
    return {'en-IN':f'The verified result is {result}.',
            'hi-IN':f'गणना के अनुसार उत्तर {result} है।',
            'mr-IN':f'गणनेनुसार उत्तर {result} आहे.'}[language]


def verify_smartboard_item(kind: str, content: str) -> dict[str, Any]:
    """Verify smartboard code syntax or formula sanity without blocking prose explanations."""
    if kind == 'code':
        # Check Python code if it contains clear Python tokens (def, for, while, return, print, :)
        if re.search(r'\b(def|for|while|if|return|import|class)\b', content):
            return verify_python_syntax(content)
        return {'valid': True, 'error': None}
    if kind == 'formula' and '=' in content and len(content) <= 100:
        parts = [p.strip() for p in content.split('=', 1)]
        lhs = safe_parse_math(parts[0])
        rhs = safe_parse_math(parts[1])
        if lhs is not None and rhs is not None and not lhs.free_symbols and not rhs.free_symbols:
            equal = sp.simplify(lhs - rhs) == 0
            return {'valid': bool(equal), 'error': None if equal else 'Formula numerical mismatch'}
    return {'valid': True, 'error': None}
