"""Actual ADB UI smoke capture, never supplies auth or voice fixtures."""
from pathlib import Path
import re
import subprocess
import time
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
ADB=Path.home()/'AppData/Local/Android/Sdk/platform-tools/adb.exe'
OUT=ROOT/'deliverables'
PACKAGE='com.anuvad.in'
ACTIVITY='ai.anuvad.app.MainActivity'
def adb(*args):
    result=subprocess.run([str(ADB),*map(str,args)],capture_output=True,timeout=30)
    if result.returncode:raise RuntimeError(result.stderr.decode(errors='replace'))
    return result.stdout.decode(errors='replace')
def tree():
    adb('shell','uiautomator','dump','/sdcard/anuvad-smoke.xml')
    adb('pull','/sdcard/anuvad-smoke.xml',OUT/'ui.xml')
    return ET.parse(OUT/'ui.xml')
def click(label,desc=False,scroll=False):
    for attempt in range(7 if scroll else 1):
        root=tree()
        parents={child:parent for parent in root.iter() for child in parent}
        def actionable(node):
            while node is not None:
                if node.get('clickable')=='true':return True
                node=parents.get(node)
            return False
        nodes=[n for n in root.iter('node') if n.get('content-desc' if desc else 'text')==label and actionable(n)]
        if nodes:
            values=list(map(int,re.findall(r'\d+',nodes[-1].get('bounds'))))
            adb('shell','input','tap',(values[0]+values[2])//2,(values[1]+values[3])//2)
            time.sleep(.25)
            return
        adb('shell','input','swipe',540,1550,540,650,300)
    raise RuntimeError(f'Visible control missing: {label!r}')
def screen(name):
    time.sleep(.3)
    adb('shell','screencap','-p','/sdcard/anuvad-smoke.png')
    adb('pull','/sdcard/anuvad-smoke.png',OUT/name)

if __name__=='__main__':
    click('मराठी')
    click('English')
    screen('home-english.png')
    click('Start learning')
    screen('classroom-idle.png')
    adb('shell','input','keyevent',4)
    click('Settings',desc=True)
    screen('settings.png')
    click('Appearance')
    click('Dark')
    screen('settings-dark.png')
    click('Appearance')
    click('Light')
    click('Backend connection',scroll=True)
    nodes=[n for n in tree().iter('node') if n.get('class')=='android.widget.EditText']
    assert nodes,'Backend URL field missing'
    box=list(map(int,re.findall(r'\d+',nodes[0].get('bounds'))))
    adb('shell','input','tap',(box[0]+box[2])//2,(box[1]+box[3])//2)
    adb('shell','input','text','http://10.0.2.2:8000')
    adb('shell','input','keyevent',4)
    click('Save')
    click('Check connection')
    time.sleep(1)
    screen('backend-health.png')
    assert any(n.get('text')=='Setup required' for n in tree().iter('node'))
    adb('shell','input','keyevent',4)
    click('Engineering mode',scroll=True)
    click('Engineering',scroll=True)
    screen('engineering.png')
    assert any(n.get('text')=='Not measured' for n in tree().iter('node'))
    print('PASS: language change, idle classroom, settings, dark/light theme, real backend health and unknown telemetry.')
