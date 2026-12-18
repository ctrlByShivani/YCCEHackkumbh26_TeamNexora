import importlib.util
from pathlib import Path
import pytest
spec=importlib.util.spec_from_file_location('timings',Path(__file__).parents[1]/'evaluation/analyze_timings.py')
timings=importlib.util.module_from_spec(spec)
spec.loader.exec_module(timings)

def test_missing_capture_does_not_create_audible_metrics():
    assert timings.analyze([])['ttfa_p50_ms'] is None
    assert timings.analyze([])['ttfa_target_met'] is False

def test_same_clock_and_failed_turns_are_explicit():
    rows=[{'utterance_id':'u1','status':'timeout','clock_domain':'unit-monotonic','provenance':'synthetic unit fixture'}]
    result=timings.analyze(rows)
    assert result['attempted']==1 and result['failed']==1 and not result['ttfa_target_met']
    with pytest.raises(ValueError):timings.analyze([{'utterance_id':'x','status':'ok'}])
