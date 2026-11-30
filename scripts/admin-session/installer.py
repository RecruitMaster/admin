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
    if name!='src/App.ts':raise RuntimeError('Unknown integration source')
    anchor='saveUninitialized: false,'
    addition='rolling: SESSION_CONFIG.ROLLING,'
    if before.count(addition)==1:return before
    if 'rolling:' in before or before.count(anchor)!=1:raise RuntimeError('Unknown session middleware context; nothing changed')
    return before.replace(anchor,anchor+'\n                '+addition)

def changes(root):
    result={}
    for name,body in PAYLOAD.items():
        target=root/name;safe(target)
        before=target.read_text() if target.is_file() else None
        if name=='src/App.ts':
            if before is None:raise RuntimeError('Missing '+name)
            after=integrate(name,before)
        else:
            after=body
            if before is not None and before!=after:
                allowed_hashes = {'src/config/session.ts': ['b4305cc5b2f15ed80fd696540b297c2cbc69495d348d70bc233b264d5b9da28e'], 'src/api/auth/auth.middleware.ts': ['c798c3c79af07ea22ddc33d32ecd750f6d4ddd9ddb8da2e36c923a0a71836a68']}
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
            url='https://admin.recruitmaster.net/users' if installed else 'https://admin.recruitmaster.net/auth/login'
            with urlopen(Request(url,headers={'Cache-Control':'no-cache','Accept':'text/html'}),timeout=5) as response:
                if response.status!=200 or (installed and '/auth/login' not in response.url):raise RuntimeError('Login check failed')
            return
        except Exception:
            if attempt==9:raise RuntimeError('Admin login/expired-session redirect health check failed') from None
            time.sleep(1)

def main():
    if sys.argv[1:] not in [[],['--check']]:raise RuntimeError('Usage: installer [--check]')
    if os.geteuid()!=0:raise RuntimeError('Run as root')
    if not PAYLOAD:raise RuntimeError('Missing payload')
    for sig in [signal.SIGINT,signal.SIGTERM,signal.SIGHUP]:signal.signal(sig,lambda *_:(_ for _ in ()).throw(RuntimeError('Interrupted')))
    lock=open('/run/recruitmaster-admin-session-install.lock','a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    app=identity();root=Path(app['root']);safe(root/'dist')
    if not (root/'dist/index.js').is_file():raise RuntimeError('Existing build required')
    updates=changes(root);health()
    if sys.argv[1:]==['--check']:
        print('Preflight OK: session source compatible. No changes or restarts.');return
    if all(before==after for before,after in updates.values()) and (root/'dist/.admin-session-8h-v1').is_file():
        health(True);print('Already installed');return
    stage=Path(tempfile.mkdtemp(prefix='.admin-session-build-',dir=root.parent));backup=None;touched=False;moved=False
    try:
        shutil.copytree(root/'src',stage/'src')
        for file in [root/'package.json',*root.glob('tsconfig*.json')]:shutil.copy2(file,stage/file.name)
        (stage/'node_modules').symlink_to(root/'node_modules',target_is_directory=True)
        for name,(_,after) in updates.items():write(stage/name,after)
        run(['npm','run','build'],cwd=stage,timeout=600)
        for name in ['index.js','App.js','config/session.js','config/admin-session.js','api/auth/auth.middleware.js']:
            if not (stage/'dist'/name).is_file():raise RuntimeError('Staged build incomplete')
        (stage/'dist/.admin-session-8h-v1').write_text('v1\n')
        for file in [stage/'dist',*(stage/'dist').rglob('*')]:file.chmod(0o755 if file.is_dir() else 0o644)
        if identity()!=app:raise RuntimeError('Admin process changed during build')
        for name,(before,_) in updates.items():
            file=root/name
            if (file.read_text() if file.is_file() else None)!=before:raise RuntimeError('Source changed during build')
        backup=Path(tempfile.mkdtemp(prefix='.before-admin-session-',dir=root.parent));backup.chmod(0o700)
        originals={name:((root/name).stat() if (root/name).exists() else None) for name in updates}
        for name,(before,_) in updates.items():
            if before is not None:write(backup/'source'/name,before)
        touched=True
        for name,(_,after) in updates.items():write(root/name,after,originals[name])
        (root/'dist').rename(backup/'dist');moved=True;(stage/'dist').rename(root/'dist')
        run(['pm2','restart',str(app['id'])],capture_output=True,timeout=45);health(True)
        print('Installed: admin session defaults to 8h idle, renewed by requests. Sign in again. Backup: '+str(backup))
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
        print('Admin session installation stopped: '+str(error),file=sys.stderr);sys.exit(1)
