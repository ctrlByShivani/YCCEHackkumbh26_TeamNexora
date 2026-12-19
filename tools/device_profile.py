"""Reproducible emulator UI checks; no acoustic or representative-phone claims."""
import json
import re
import time
from device_smoke import adb,OUT,tree,screen,click,PACKAGE,ACTIVITY

if __name__=='__main__':
    starts=[]
    for index in range(5):
        adb('shell','am','force-stop',PACKAGE)
        result=adb('shell','am','start','-W','-n',f'{PACKAGE}/{ACTIVITY}')
        starts.append({'run':index+1,'raw':result,'total_ms':int(re.search(r'TotalTime:\s*(\d+)',result).group(1))})
        time.sleep(.3)
    (OUT/'startup-measurements.json').write_text(json.dumps({'scope':'debug APK, emulator, process-cold starts; ART/system caches retained, not voice TTFA','device':adb('shell','getprop','ro.product.model').strip(),'android':adb('shell','getprop','ro.build.version.release').strip(),'starts':starts},indent=2))
    (OUT/'memory.txt').write_text(adb('shell','dumpsys','meminfo',PACKAGE))
    (OUT/'gfxinfo.txt').write_text(adb('shell','dumpsys','gfxinfo',PACKAGE))
    (OUT/'microphone-appops.txt').write_text(adb('shell','cmd','appops','get',PACKAGE,'RECORD_AUDIO'))
    # Change display only for the test and restore it in finally, even on failure.
    original_font=adb('shell','settings','get','system','font_scale').strip()
    try:
        # Unconfigured/authenticated session restoration never pretends to log in.
        click('Explore the app',scroll=True)
        click('Start learning',desc=True)
        adb('shell','wm','size','720x1280')
        adb('shell','wm','density','360')
        adb('shell','settings','put','system','font_scale','1.5')
        time.sleep(1)
        screen('classroom-320dp-large-font.png')
        assert any(n.get('text')=='Connect classroom' for n in tree().iter('node'))
        adb('shell','settings','put','system','font_scale','1.0')
        adb('shell','wm','size','1920x1080')
        adb('shell','wm','density','420')
        time.sleep(1)
        screen('classroom-landscape.png')
        assert any(n.get('text')=='Connect classroom' for n in tree().iter('node'))
        adb('shell','wm','size','1600x2560')
        adb('shell','wm','density','240')
        time.sleep(1)
        screen('classroom-tablet.png')
        assert any(n.get('text')=='Smartboard' for n in tree().iter('node'))
        print('PASS: 320 dp with 1.5x font, landscape and tablet idle classroom controls present.')
    finally:
        adb('shell','settings','put','system','font_scale',original_font if original_font!='null' else '1.0')
        adb('shell','wm','size','reset')
        adb('shell','wm','density','reset')
