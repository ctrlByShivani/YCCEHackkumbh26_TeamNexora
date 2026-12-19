"""Register this machine's public debug certificates for the existing Firebase app.

Backend credentials remain private; only status and public fingerprints are logged.
"""
from pathlib import Path
import base64
import json
import os
import subprocess
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from google.oauth2 import service_account
from google.auth.transport.requests import AuthorizedSession

ROOT=Path(__file__).resolve().parents[1]
PACKAGE='com.anuvad.in'
if __name__=='__main__':
    keytool=Path(os.environ['JAVA_HOME'])/'bin/keytool.exe'
    certificate=subprocess.check_output([str(keytool),'-exportcert','-rfc','-alias','androiddebugkey','-keystore',str(Path.home()/'.android/debug.keystore'),'-storepass','android'],stderr=subprocess.DEVNULL)
    cert=x509.load_pem_x509_certificate(certificate)
    fingerprints={'SHA_1':cert.fingerprint(hashes.SHA1()).hex().upper(),'SHA_256':cert.fingerprint(hashes.SHA256()).hex().upper()}
    private=ROOT/'backend/.secrets/firebase-admin.json'
    project=json.loads(private.read_text())['project_id']
    credentials=service_account.Credentials.from_service_account_file(str(private),scopes=['https://www.googleapis.com/auth/firebase','https://www.googleapis.com/auth/cloud-platform','https://www.googleapis.com/auth/identitytoolkit'])
    result={'project':project,'package':PACKAGE,'certificates':{},'google_provider_enabled':None}
    with AuthorizedSession(credentials) as session:
        response=session.get(f'https://firebase.googleapis.com/v1beta1/projects/{project}/androidApps',timeout=25)
        response.raise_for_status()
        app=next(a for a in response.json().get('apps',[]) if a.get('packageName')==PACKAGE and a.get('state','ACTIVE')=='ACTIVE')
        base=f"https://firebase.googleapis.com/v1beta1/{app['name']}"
        response=session.get(base+'/sha',timeout=25)
        response.raise_for_status()
        existing={(c['certType'],c['shaHash'].replace(':','').upper()) for c in response.json().get('certificates',[])}
        for kind,digest in fingerprints.items():
            if (kind,digest) in existing:
                result['certificates'][kind]={'status':'already_registered','fingerprint':digest}
            else:
                response=session.post(base+'/sha',json={'certType':kind,'shaHash':digest},timeout=25)
                result['certificates'][kind]={'status':'registered' if response.ok else 'failed','http_status':response.status_code,'fingerprint':digest}
                if not response.ok:result['certificates'][kind]['error']=response.json().get('error',{}).get('status')
        response=session.get(base+'/config',timeout=25)
        response.raise_for_status()
        raw=base64.b64decode(response.json()['configFileContents'])
        config=json.loads(raw)
        clients=[c for c in config.get('client',[]) if c.get('client_info',{}).get('android_client_info',{}).get('package_name')==PACKAGE]
        assert clients and config['project_info']['project_id']==project
        (ROOT/'android/app/google-services.json').write_bytes(raw)
        result['android_oauth_client_present']=any(o.get('client_type')==1 for c in clients for o in c.get('oauth_client',[]))
        result['web_oauth_client_present']=any(o.get('client_type')==3 for c in clients for o in c.get('oauth_client',[]))
        response=session.get(f'https://identitytoolkit.googleapis.com/admin/v2/projects/{project}/defaultSupportedIdpConfigs/google.com',timeout=25)
        result['google_provider_status']=response.status_code
        if response.ok:result['google_provider_enabled']=response.json().get('enabled',False)
    (ROOT/'deliverables/firebase-signing-setup.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
    print(json.dumps(result,indent=2))
