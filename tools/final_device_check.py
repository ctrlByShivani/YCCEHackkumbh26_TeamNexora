from pathlib import Path
import runpy
from device_smoke import adb,ROOT,click,screen,PACKAGE,ACTIVITY

if __name__=='__main__':
    print(adb('install','-r',ROOT/'android/app/build/outputs/apk/debug/app-debug.apk'))
    print(adb('shell','am','start','-W','-n',f'{PACKAGE}/{ACTIVITY}'))
    screen('onboarding.png')
    click('वगळा')
    screen('signin.png')
    click('अ‍ॅप पहा',scroll=True)
    runpy.run_path(str(ROOT/'tools/device_smoke.py'),run_name='__main__')
    runpy.run_path(str(ROOT/'tools/device_profile.py'),run_name='__main__')
    print('PASS: final APK installation, launch, manual UI flow and responsive profile.')
