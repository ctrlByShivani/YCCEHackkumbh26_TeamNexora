from stem import detect_subject,valid_context

def test_subject_switches_from_actual_code_mixed_speech():
    assert detect_subject('Explain binary search and recursion','Physics')[0]=='Computer Science'
    assert detect_subject('बल आणि acceleration यांचे नाते काय?','Auto')[0]=='Physics'
    assert detect_subject('matrix का eigenvalue निकालो','Auto')[0]=='Maths'
    assert detect_subject('Explain catalyst and oxidation','Maths')[0]=='Chemistry'

def test_ambiguous_followup_retains_context():
    assert detect_subject('और दूसरा वाला समझाओ','Physics')[0]=='Physics'
    assert detect_subject('Hello','Auto')[0]=='Auto'

def test_english_word_boundaries_avoid_false_domain_matches():
    assert detect_subject('community and massive celebration','Auto')[0]=='Auto'

def test_model_context_is_strict_and_bounded():
    assert valid_context('Maths','Eigenvalues')
    assert not valid_context('History','Roman empire')
    assert not valid_context('Physics','x'*161)
