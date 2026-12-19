import math
import time
import pytest

from protocol import keyterms, _encoded_size, MAX_KEYTERMS, MAX_KEYTERMS_ENCODED_BYTES
from rag import retrieve_stem_passages, format_rag_context
from stem import correct_technical_terms, evaluate_question_acceptance
from verifier import (
    safe_parse_math,
    verify_dimensional_consistency,
    verify_python_syntax,
    verify_question_math,
    verify_smartboard_item,
)


def test_dynamic_keyterms_respect_sarvam_limits_and_topic():
    terms = keyterms('Physics', 'Kirchhoff circuit, electromagnetic induction, ' + ','.join(f'extra{i}' for i in range(60)))
    assert len(terms) <= MAX_KEYTERMS
    assert _encoded_size(terms) <= MAX_KEYTERMS_ENCODED_BYTES
    assert 'Kirchhoff' in terms and 'KCL' in terms and 'KVL' in terms


def test_technical_term_correction_is_conservative_and_preserves_raw():
    raw = 'Explain kirchoff law and dijsktra algorithm with eigen value and big o'
    corrected, applied = correct_technical_terms(raw, subject='Auto')
    assert 'Kirchhoff' in corrected
    assert 'Dijkstra' in corrected
    assert 'eigenvalue' in corrected
    assert 'Big-O' in corrected
    assert len(applied) == 4
    # Must NOT rewrite legitimate distinct words like 'recurrence' or 'velocity'
    untouched, changes = correct_technical_terms('Explain recurrence relation and velocity', subject='Computer Science')
    assert untouched == 'Explain recurrence relation and velocity'
    assert changes == []


def test_acceptance_controller_rejects_unverified_and_clarifies_ambiguous():
    assert evaluate_question_acceptance('Explain force', 'Explain force', speaker_verified=False).action == 'reject'
    assert evaluate_question_acceptance('um', 'um', speaker_verified=True).action == 'reject'

    amb = evaluate_question_acceptance("Kirchhoff's law?", "Kirchhoff's law?", language='en-IN', speaker_verified=True)
    assert amb.action == 'clarify'
    assert 'Current Law' in (amb.clarification or '')

    low_stt = evaluate_question_acceptance(
        'Explain this', 'Explain this', language='hi-IN',
        speaker_verified=True, stt_confidence=0.2, stt_confidence_provided=True,
    )
    assert low_stt.action == 'clarify'

    ok = evaluate_question_acceptance(
        'Explain Newton second law with F=ma',
        'Explain Newton second law with F=ma',
        language='en-IN',
        speaker_verified=True,
        similarity=0.72,
        threshold=0.50,
        snr_db=14.0,
    )
    assert ok.action == 'accept'


def test_rag_retrieval_is_fast_and_ignores_greetings():
    t0 = time.perf_counter()
    passages = retrieve_stem_passages('How does Dijkstra algorithm find shortest path in a graph?', 'Computer Science')
    elapsed_ms = (time.perf_counter() - t0) * 1000
    assert elapsed_ms < 25.0
    assert passages and passages[0].id == 'cs-dijkstra'
    assert 'CLRS' in format_rag_context(passages)

    mr_passages = retrieve_stem_passages('बल आणि acceleration यांचे नाते काय?', 'Auto')
    assert mr_passages and mr_passages[0].id == 'phys-newton-2'

    assert retrieve_stem_passages('Hello good morning', 'Auto') == ()


def test_sympy_verifier_math_physics_and_ast_safety():
    # Safe parser blocks arbitrary code injection
    assert safe_parse_math("__import__('os').system('echo pwned')") is None
    assert safe_parse_math('x^2 + 3*x + 2') is not None

    f_res = verify_question_math('A body has mass 2 kg and acceleration 3 m/s^2. Find force in newtons.')
    assert f_res and f_res['verified'] and f_res['numeric'] == pytest.approx(6.0)
    assert f_res['dimensional_check'] is True

    ohm = verify_question_math('Calculate voltage if current is 4 A and resistance is 5 ohm.')
    assert ohm and ohm['numeric'] == pytest.approx(20.0) and ohm['unit'] == 'V'

    ke = verify_question_math('What is the kinetic energy of a 2 kg mass moving at 5 m/s?')
    assert ke and ke['numeric'] == pytest.approx(25.0) and ke['unit'] == 'J' and ke['dimensional_check'] is True

    deriv = verify_question_math('What is the derivative of x^3 + 2*x?')
    assert deriv and deriv['result'] == '3*x**2 + 2'

    integ = verify_question_math('Find integral of 3*x^2 dx')
    assert integ and 'x**3' in integ['result']

    eig = verify_question_math('Find eigenvalues of [[2, 1], [1, 2]]')
    assert eig and '1' in eig['result'] and '3' in eig['result']

    arith = verify_question_math('What is (125 * 16 + 48) / 4?')
    assert arith and arith['numeric'] == pytest.approx(512.0)

    assert verify_dimensional_consistency('N', [('kg', 1), ('m/s^2', 1)])['verified'] is True
    assert verify_dimensional_consistency('N', [('kg', 1), ('m/s', 1)])['verified'] is False

    assert verify_python_syntax('def f(x):\n    return x * 2')['valid'] is True
    assert verify_python_syntax('def f(:\n    pass')['valid'] is False
    assert verify_smartboard_item('formula', '2 + 2 = 4')['valid'] is True
    assert verify_smartboard_item('formula', '2 + 2 = 5')['valid'] is False
