"""Single-instance localhost backend supervisor and USB bridge for Windows login."""
import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import sysconfig
import time
import urllib.request
from dotenv import dotenv_values

BACKEND=Path(__file__).resolve().parent
RUNTIME=BACKEND/'.runtime'
RUNTIME.mkdir(exist_ok=True)
ROOT=BACKEND.parent
ADB=Path(os.getenv('ANDROID_HOME',str(Path.home()/'AppData/Local/Android/Sdk')))/'platform-tools/adb.exe'
FLAGS=getattr(subprocess,'CREATE_NO_WINDOW',0)

def healthy():
    try:
        with urllib.request.urlopen('http://127.0.0.1:8000/health',timeout=2) as response:
            return json.load(response).get('service')=='Anuvad AI'
    except Exception:return False

def bridge():
    if not ADB.is_file():return None
    env=dotenv_values(BACKEND/'.env')
    serial=env.get('ANDROID_DEVICE_SERIAL')
    if not serial:
        output=subprocess.run([str(ADB),'devices'],capture_output=True,text=True,timeout=4,creationflags=FLAGS).stdout
        devices=[line.split()[0] for line in output.splitlines()[1:] if line.rstrip().endswith('\tdevice')]
        phones=[device for device in devices if not device.startswith('emulator-')]
        candidates=phones if phones else devices
        if len(candidates)!=1:return None
        serial=candidates[0]
    state=subprocess.run([str(ADB),'-s',serial,'get-state'],capture_output=True,text=True,timeout=3,creationflags=FLAGS)
    if state.stdout.strip()!='device':return None
    mapping=subprocess.run([str(ADB),'-s',serial,'reverse','--list'],capture_output=True,text=True,timeout=3,creationflags=FLAGS)
    if 'tcp:8000 tcp:8000' not in mapping.stdout:
        subprocess.run([str(ADB),'-s',serial,'reverse','tcp:8000','tcp:8000'],capture_output=True,timeout=3,creationflags=FLAGS,check=True)
    return serial

def main():
    handle=(RUNTIME/'supervisor.lock').open('a+b')
    try:
        if os.name=='nt':
            import msvcrt
            handle.write(b'0');handle.flush();handle.seek(0)
            msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except OSError:return
    child=None
    log=(RUNTIME/'backend.log').open('ab',buffering=0)
    failures=0
    healthy_since=None
    try:
        while True:
            if child is None or child.poll() is not None:
                if child is not None:
                    healthy_since=None
                    failures+=1;time.sleep(min(15,2**min(failures,4)))
                if not healthy():
                    # Windows venv python.exe is a launcher with a second child.
                    # Run its base interpreter against this exact venv's packages
                    # so the supervised PID actually owns the listening server.
                    child_env=os.environ.copy()
                    child_env['PYTHONPATH']=sysconfig.get_path('purelib')
                    child_env['PYTHONNOUSERSITE']='1'
                    child_env['ANUVAD_LOCAL_DIAGNOSTICS']='1'
                    executable=getattr(sys,'_base_executable',sys.executable) if os.name=='nt' else sys.executable
                    child=subprocess.Popen([executable,'-m','uvicorn','server:app','--host','127.0.0.1','--port','8000','--no-access-log','--log-level','warning'],cwd=BACKEND,env=child_env,stdout=log,stderr=log,creationflags=FLAGS)
            serial=None
            try:serial=bridge()
            except (OSError,subprocess.SubprocessError):pass
            ready=healthy()
            if ready:
                if healthy_since is None:healthy_since=time.monotonic()
                elif time.monotonic()-healthy_since>=30:failures=0
            else:healthy_since=None
            status={'service':'Anuvad AI local supervisor','supervisor_pid':os.getpid(),'backend_pid':child.pid if child and child.poll() is None else None,'url':'http://127.0.0.1:8000','healthy':ready,'usb_bridge_active':serial is not None,'updated_at':datetime.datetime.now(datetime.UTC).isoformat()}
            pending=RUNTIME/'status.tmp'
            pending.write_text(json.dumps(status,indent=2)+'\n',encoding='utf8')
            pending.replace(RUNTIME/'status.json')
            time.sleep(3)
    finally:
        if child and child.poll() is None:child.terminate()
        handle.close();log.close()

if __name__=='__main__':main()
