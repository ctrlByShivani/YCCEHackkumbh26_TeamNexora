from speech_phrases import SpeechPhrases

def test_regional_first_sentence_releases_before_following_tokens():
    for sentence in ['Acceleration म्हणजे velocity मधील बदल।','Acceleration का अर्थ velocity में बदलाव है।','Momentum is mass times velocity.']:
        p=SpeechPhrases()
        assert p.push(sentence)==[sentence]
        assert p.finish()==[]

def test_decimal_is_not_split_or_rewritten():
    p=SpeechPhrases();out=[]
    for token in ['The value is 3.','14 meters.',' This is approximate.']:out.extend(p.push(token))
    out.extend(p.finish())
    assert ''.join(out)=='The value is 3.14 meters. This is approximate.'
    assert out[0]=='The value is 3.14 meters.'

def test_incomplete_clause_stays_bounded_and_survives_flush():
    p=SpeechPhrases();assert p.push('Velocity changes with ')==[]
    assert p.finish()==['Velocity changes with ']
    out=p.push('word '*200);out+=p.finish()
    assert ''.join(out)=='word '*200 and all(len(c)<=241 for c in out)
