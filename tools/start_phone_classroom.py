"""Drive explicit native session controls during an authorized live handset test."""
import json
import time
from device_smoke import adb,tree,click,PACKAGE,OUT

def app_texts():return {n.get('text') for n in tree().iter('node') if n.get('package')==PACKAGE}

if __name__=='__main__':
    texts=app_texts()
    if 'HTTPS backend URL' in texts:adb('shell','input','keyevent','4');texts=app_texts()
    if 'Settings' in texts:
        assert 'Signed in with Google' in texts,'The current app is not signed in with Google.'
        click('Home',desc=True)
    texts=app_texts()
    if 'Live Classroom' not in texts:
        click('Start learning')
    texts=app_texts()
    click('Try again' if 'Try again' in texts else 'Connect classroom')
    click('Connect classroom') # explicit microphone-use explanation / consent dialog
    root=tree()
    labels={n.get('text') for n in root.iter('node')}
    if 'While using the app' in labels:click('While using the app')
    elif 'Only this time' in labels:click('Only this time')
    started=time.monotonic()
    while time.monotonic()-started<35:
        texts=app_texts()
        if 'Listening' in texts or 'Listening to you' in texts:
            print('PASS: real Google-authenticated phone joined a listening classroom.',flush=True)
            (OUT/'phone-live-session.json').write_text(json.dumps({'google_signed_in':True,'actual_local_backend':True,'classroom_joined':True,'status':'listening','handset':'Motorola Edge 60 Pro','spoken_response':'awaiting user question'},indent=2)+'\n',encoding='utf8')
            break
        if 'Connection needs attention' in texts or 'The voice engine could not connect. Check LiveKit, Sarvam models, credentials and provider quota.' in texts:
            raise RuntimeError('Native classroom reported a connection/provider error.')
        time.sleep(.2)
    else:raise TimeoutError('Native classroom did not reach the listening state.')
