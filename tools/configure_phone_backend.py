"""Use the native setup controls to connect this USB phone to the local backend."""
import re
import time
from device_smoke import adb,tree,click,PACKAGE

if __name__=='__main__':
    root=tree()
    texts={n.get('text') for n in root.iter('node') if n.get('package')==PACKAGE}
    if 'What are we exploring?' in texts:
        wrong=[n for n in root.iter('node') if n.get('package')==PACKAGE and n.get('class')=='android.widget.EditText' and n.get('text')=='http://127.0.0.1:8000']
        if wrong:
            coordinates=list(map(int,re.findall(r'\d+',wrong[0].get('bounds'))))
            adb('shell','input','tap',(coordinates[0]+coordinates[2])//2,(coordinates[1]+coordinates[3])//2)
            adb('shell','input','keycombination','113','29')
            adb('shell','input','keyevent','67')
            adb('shell','input','keyevent','4')
        click('Settings',desc=True)
        click('Backend connection',scroll=True)
    root=tree()
    texts={n.get('text') for n in root.iter('node') if n.get('package')==PACKAGE}
    assert 'HTTPS backend URL' in texts or 'HTTPS बॅकएंड URL' in texts,'Wrong screen: backend URL label is not visible.'
    fields=[n for n in root.iter('node') if n.get('package')==PACKAGE and n.get('class')=='android.widget.EditText']
    assert fields,'Open the app Backend connection screen before running this helper.'
    field=fields[0]
    coordinates=list(map(int,re.findall(r'\d+',field.get('bounds'))))
    adb('shell','input','tap',(coordinates[0]+coordinates[2])//2,(coordinates[1]+coordinates[3])//2)
    if field.get('text'):
        adb('shell','input','keycombination','113','29')
    adb('shell','input','text','http://127.0.0.1:8000')
    adb('shell','input','keyevent','4')
    click('Save' if 'Save' in texts else 'जतन करा')
    click('Check connection' if 'Check connection' in texts else 'जोडणी तपासा')
    time.sleep(.5)
    root=tree()
    assert any(n.get('text')=='Ready' and n.get('package')==PACKAGE for n in root.iter('node')),'Backend did not report Ready.'
    print('PASS: native app saved local debug backend and received a real Ready health response.')
