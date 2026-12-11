from pathlib import Path
import base64,gzip,json,hashlib,ast
root=Path(__file__).resolve().parents[1]
payload={}
for local,name in [('user-contacts.ts','src/api/users/user-contacts.ts'),('user-contacts.ejs','src/views/partials/user-contacts.ejs')]:
    body=(root/'payload'/local).read_text()
    payload[name]={'body':body,'sha':hashlib.sha256(body.encode()).hexdigest()}
encoded=base64.b64encode(gzip.compress(json.dumps(payload).encode(),mtime=0)).decode()
source="from pathlib import Path\nimport base64,fcntl,gzip,hashlib,json,os,re,shutil,signal,stat,subprocess,sys,tempfile,time\nRELEASE='admin-user-contacts-v1'\nPAYLOAD=json.loads(gzip.decompress(base64.b64decode('"+encoded+"')))\n"
for name in ['runtime.py','patch.py','main.py']:source+=(root/'integration'/name).read_text()+'\n'
source+='''
if __name__=='__main__':
    try:main()
    except Exception as error:
        print('Admin contact installation stopped: '+(str(error) if isinstance(error,RuntimeError) else type(error).__name__),file=sys.stderr);sys.exit(1)
'''
ast.parse(source)
(root/'admin-user-contacts-install.txt').write_text((root/'integration/prefix.sh').read_text()+'python3 - "${RM_ADMIN_CONTACTS_INSTALL_ARGS[@]}" <<\'RM_ADMIN_CONTACTS\'\n'+source+'\nRM_ADMIN_CONTACTS\n')
