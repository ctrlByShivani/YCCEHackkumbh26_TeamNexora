"""Read existing Firebase Android registrations; never create or change cloud apps."""
from pathlib import Path
import base64
import json
from google.oauth2 import service_account
from google.auth.transport.requests import AuthorizedSession

ROOT=Path(__file__).resolve().parents[1]
PACKAGE='com.anuvad.in'

if __name__=='__main__':
    private=ROOT/'backend/.secrets/firebase-admin.json'
    project=json.loads(private.read_text())['project_id']
    credentials=service_account.Credentials.from_service_account_file(str(private),scopes=['https://www.googleapis.com/auth/firebase.readonly'])
    result={'project':project,'required_package':PACKAGE,'matching_client_downloaded':False}
    try:
        with AuthorizedSession(credentials) as session:
            response=session.get(f'https://firebase.googleapis.com/v1beta1/projects/{project}/androidApps',timeout=25)
            result['management_status']=response.status_code
            if response.ok:
                apps=response.json().get('apps',[])
                result['registered_packages']=[app.get('packageName') for app in apps]
                match=next((app for app in apps if app.get('packageName')==PACKAGE and app.get('state','ACTIVE')=='ACTIVE'),None)
                if match:
                    response=session.get(f"https://firebase.googleapis.com/v1beta1/{match['name']}/config",timeout=25)
                    result['config_status']=response.status_code
                    if response.ok:
                        contents=base64.b64decode(response.json()['configFileContents'])
                        config=json.loads(contents)
                        assert config['project_info']['project_id']==project
                        clients=[c for c in config.get('client',[]) if c.get('client_info',{}).get('android_client_info',{}).get('package_name')==PACKAGE]
                        assert clients,'The downloaded config does not match the actual application ID.'
                        (ROOT/'android/app/google-services.json').write_bytes(contents)
                        result['matching_client_downloaded']=True
                        result['web_oauth_client_present']=any(o.get('client_type')==3 for c in clients for o in c.get('oauth_client',[]))
                        sha=session.get(f"https://firebase.googleapis.com/v1beta1/{match['name']}/sha",timeout=25)
                        result['sha_status']=sha.status_code
                        if sha.ok:result['registered_certificate_types']=[c.get('certType') for c in sha.json().get('certificates',[])]
            else:
                # Only a high-level error code; never dump credentials or auth headers.
                result['management_error']=response.json().get('error',{}).get('status','REQUEST_FAILED')
    except Exception as error:
        result['error_type']=type(error).__name__
    report=ROOT/'deliverables/firebase-setup.json'
    report.write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
    print(json.dumps(result,indent=2))
