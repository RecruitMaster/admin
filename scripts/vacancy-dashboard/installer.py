"""Build staged admin code, then install only this dashboard. Embedded by build.py."""
import base64, hashlib, fcntl, json, os, shutil, signal, stat, subprocess, sys, tempfile, time
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import HTTPError
PAYLOAD = {}

def run(args, **kw):
    return subprocess.run(args, check=True, **kw)

def identity():
    rows=json.loads(run(['pm2','jlist'],capture_output=True,text=True,timeout=20).stdout)
    found=[]
    for row in rows:
        env=row.get('pm2_env',{});root=Path(env.get('pm_cwd','/nonexistent'))
        if (root/'src/api/index.ts').is_file() and (root/'src/views/partials/sidebar.ejs').is_file():
            package=json.loads((root/'package.json').read_text())
            if all(x in package.get('dependencies',{}) for x in ['express','typeorm','ejs']):
                if not row.get('pid') or Path('/proc/'+str(row['pid'])).stat().st_uid!=0:raise RuntimeError('Expected the existing root-run admin process')
                found.append({'root':str(root.resolve()),'id':row['pm_id'],'name':row['name'],'status':env.get('status'),'uptime':env.get('pm_uptime')})
    if len(found)!=1 or found[0]['status']!='online':raise RuntimeError('Expected exactly one online admin PM2 app')
    return found[0]

def safe(file):
    if any(p.is_symlink() for p in [file,*file.parents]):raise RuntimeError('Symlink target refused: '+str(file))

def integrate(name,before):
    if name=='src/api/index.ts':
        imp="import vacancies from './vacancies/vacancies.route';"
        route="router.use('/vacancies', checkSessionAndSetUser, vacancies);"
        anchor="router.use('/users', checkSessionAndSetUser, users);"
        if imp in before or route in before:
            if before.count(imp)==1 and before.count(route)==1:return before
            raise RuntimeError('Partial vacancies routing; nothing changed')
        if before.count(anchor)!=1 or "'/vacancies'" in before:raise RuntimeError('Unknown admin router; nothing changed')
        return imp+'\n'+before.replace(anchor,anchor+'\n'+route)
    link='<li class="nav-item"><a class="nav-link" href="/vacancies"><i class="fas fa-briefcase"></i><span>Вакансии пользователей</span></a></li>'
    if link in before and before.count(link)==1:return before
    if '/vacancies' in before or before.count('</ul>')!=1:raise RuntimeError('Unknown sidebar; nothing changed')
    return before.replace('</ul>',link+'\n</ul>')

def changes(root):
    result={}
    for name,body in PAYLOAD.items():
        target=root/name;safe(target)
        before=target.read_text() if target.is_file() else None
        if name in ['src/api/index.ts','src/views/partials/sidebar.ejs']:
            if before is None:raise RuntimeError('Missing '+name)
            after=integrate(name,before)
        else:
            after=body
            if before is not None and before!=after:
                allowed_hashes = {'src/api/vacancies/report.ts': ['9f72c63aaa22e903ddf5a44832fd1e06fea20f229edbcdce5a901353c308f965', 'e18b3fc38cd521106d0f620b2d8845e3fc24d766795ab157fd07f77b71f2da78'], 'src/views/vacancies.ejs': ['9dd8f61e50d95b5f609d5069b76862cffeb3d0a86030304e27d4420539a4b1e8']}
                allowed = hashlib.sha256(before.encode()).hexdigest() in allowed_hashes.get(name, [])
                if not allowed:raise RuntimeError('Existing dashboard file differs: '+name)
        result[name]=(before,after)
    return result

def write(file,body,attrs=None):
    safe(file);file.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=file.parent,prefix='.'+file.name)
    try:
        with os.fdopen(fd,'w') as stream:
            if attrs:os.fchmod(stream.fileno(),stat.S_IMODE(attrs.st_mode));os.fchown(stream.fileno(),attrs.st_uid,attrs.st_gid)
            else:os.fchmod(stream.fileno(),0o644)
            stream.write(body);stream.flush();os.fsync(stream.fileno())
        os.replace(tmp,file)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def health(installed=False):
    for attempt in range(10):
        try:
            with urlopen(Request('https://admin.recruitmaster.net/auth/login',headers={'Cache-Control':'no-cache'}),timeout=5) as response:
                if response.status!=200:raise RuntimeError('Login unavailable')
            if installed:
                try:
                    with urlopen('https://admin.recruitmaster.net/vacancies',timeout=5):raise RuntimeError('Dashboard must deny anonymous access')
                except HTTPError as error:
                    if error.code!=403:raise RuntimeError('Expected protected vacancies route')
            return
        except Exception:
            if attempt==9:raise RuntimeError('Admin health check failed') from None
            time.sleep(1)

def schema(root):
    # Read schema only, without importing application code or printing credentials.
    js="""
const req=require('node:module').createRequire(process.cwd()+'/package.json');
req('dotenv').config({path:process.cwd()+'/.env',quiet:true});
const {Client}=req('pg');
const client=new Client({host:process.env.DATABASE_HOST,port:Number(process.env.DATABASE_PORT||5432),user:process.env.DATABASE_USERNAME,password:process.env.DATABASE_PASSWORD,database:process.env.DATABASE_NAME,connectionTimeoutMillis:10000,statement_timeout:10000,ssl:process.env.DATABASE_SSL_ENABLED==='true'?{rejectUnauthorized:process.env.DATABASE_REJECT_UNAUTHORIZED==='true',ca:process.env.DATABASE_CA||undefined,key:process.env.DATABASE_KEY||undefined,cert:process.env.DATABASE_CERT||undefined}:undefined});
(async()=>{try{await client.connect();await client.query('BEGIN READ ONLY');const {rows}=await client.query('SELECT table_name,column_name FROM information_schema.columns WHERE table_schema=current_schema()');const required={vacancy:['id','user_id','position_name','is_public','status','created_at','public_published_at'],user:['id','name','surname','email','company_name','role','status','deleted_at'],external_application:['id','vacancy_id','candidate_id','submitted_at'],candidate_vacancy:['candidate_id','vacancy_id']};for(const [table,cols] of Object.entries(required))for(const col of cols)if(!rows.some(r=>r.table_name===table&&r.column_name===col))throw Error('Missing '+table+'.'+col);await client.query('ROLLBACK');console.log('Database schema compatible; no data changes');}finally{await client.end()}})().catch(()=>{console.error('VACANCY_SCHEMA_CHECK_FAILED');process.exitCode=1});
"""
    run(['node','-e',js],cwd=root,timeout=30)

def main():
    if sys.argv[1:] not in [[],['--check']]:raise RuntimeError('Usage: installer [--check]')
    if os.geteuid()!=0:raise RuntimeError('Run as root')
    if not PAYLOAD:raise RuntimeError('Missing payload')
    for sig in [signal.SIGINT,signal.SIGTERM,signal.SIGHUP]:signal.signal(sig,lambda *_:(_ for _ in ()).throw(RuntimeError('Interrupted')))
    lock=open('/run/recruitmaster-vacancies-install.lock','a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    app=identity();root=Path(app['root']);safe(root/'dist')
    if not (root/'dist/index.js').is_file():raise RuntimeError('Existing build required')
    updates=changes(root);schema(root);health()
    if sys.argv[1:]==['--check']:
        print('Preflight OK: source and database compatible. No changes or restarts.');return
    if all(before==after for before,after in updates.values()) and (root/'dist/.vacancies-dashboard-v3').is_file():
        health(True);print('Already installed');return
    stage=Path(tempfile.mkdtemp(prefix='.vacancies-build-',dir=root.parent));backup=None;touched=False;moved=False
    try:
        shutil.copytree(root/'src',stage/'src')
        for file in [root/'package.json',*root.glob('tsconfig*.json')]:shutil.copy2(file,stage/file.name)
        (stage/'node_modules').symlink_to(root/'node_modules',target_is_directory=True)
        for name,(_,after) in updates.items():write(stage/name,after)
        run(['npm','run','build'],cwd=stage,timeout=600)
        for name in ['index.js','api/vacancies/report.js','api/vacancies/vacancies.route.js','views/vacancies.ejs']:
            if not (stage/'dist'/name).is_file():raise RuntimeError('Staged build incomplete')
        (stage/'dist/.vacancies-dashboard-v3').write_text('v1\n')
        for file in [stage/'dist',*(stage/'dist').rglob('*')]:file.chmod(0o755 if file.is_dir() else 0o644)
        if identity()!=app:raise RuntimeError('Admin process changed during build')
        for name,(before,_) in updates.items():
            file=root/name
            if (file.read_text() if file.is_file() else None)!=before:raise RuntimeError('Source changed during build')
        backup=Path(tempfile.mkdtemp(prefix='.before-vacancies-',dir=root.parent));backup.chmod(0o700)
        originals={name:((root/name).stat() if (root/name).exists() else None) for name in updates}
        for name,(before,_) in updates.items():
            if before is not None:write(backup/'source'/name,before)
        touched=True
        for name,(_,after) in updates.items():write(root/name,after,originals[name])
        (root/'dist').rename(backup/'dist');moved=True;(stage/'dist').rename(root/'dist')
        run(['pm2','restart',str(app['id'])],capture_output=True,timeout=45);health(True)
        print('Installed. Open https://admin.recruitmaster.net/vacancies. Backup: '+str(backup))
        print('Only admin restarted. ATS, parser, SEO observers and database unchanged.')
    except BaseException:
        if touched:
            for name,(before,_) in updates.items():
                if before is None:(root/name).unlink(missing_ok=True)
                else:write(root/name,before,originals[name])
        if moved:
            if (root/'dist').exists():shutil.rmtree(root/'dist')
            (backup/'dist').rename(root/'dist')
            run(['pm2','restart',str(app['id'])],capture_output=True,timeout=45)
            health()
            print('Previous admin restored. Backup: '+str(backup),file=sys.stderr)
        raise
    finally:shutil.rmtree(stage,ignore_errors=True)
if __name__=='__main__':
    try:main()
    except Exception as error:
        print('Vacancies installation stopped: '+str(error),file=sys.stderr);sys.exit(1)
