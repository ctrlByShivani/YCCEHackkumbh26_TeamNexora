import numpy as np
from echo_guard import EchoGuard

def pcm(x):return (np.clip(x,-1,1)*32767).astype('<i2').tobytes()
def test_real_reference_match_suppresses_delayed_echo_but_not_double_talk():
    rng=np.random.default_rng(42)
    t=np.arange(32000)/16000
    ref=(.2*np.sin(2*np.pi*(170*t+30*t*t))+.1*np.sin(2*np.pi*320*t))*(.6+.4*np.sin(2*np.pi*3*t))
    g=EchoGuard();g.reference_frame(pcm(ref))
    echo=ref[-8000:]*.3+rng.normal(0,.0004,8000)
    matches=[]
    for i in range(0,len(echo),320):matches.append(g.process(pcm(echo[i:i+320])))
    assert sum(matches)>15
    student=rng.normal(0,.06,8000)
    matches=[]
    for i in range(0,len(student),320):matches.append(g.process(pcm(student[i:i+320]+echo[i:i+320])))
    assert sum(matches)<3
    g.close();assert g.reference_samples==0
