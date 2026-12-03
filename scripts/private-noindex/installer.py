"""Scoped admin + ATS auth noindex installer. policy.py is embedded by build.py."""
import argparse,fcntl,json,os,shutil,stat,subprocess,tempfile,time,signal
from pathlib import Path
from urllib.request import urlopen,Request
# POLICY

def run(args,**kw):return subprocess.run(args,check=True,**kw)
def safe(path):
    if any(p.is_symlink() for p in [path,*path.parents]):raise RuntimeError('Symlink target refused: '+str(path))
def write(path,body,attrs=None):
    safe(path);path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=path.parent,prefix='.'+path.name)
    try:
        with os.fdopen(fd,'w') as f:
            os.fchmod(f.fileno(),stat.S_IMODE(attrs.st_mode) if attrs else 0o644)
            if attrs:os.fchown(f.fileno(),attrs.st_uid,attrs.st_gid)
            f.write(body);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
def identity():
    rows=json.loads(run(['pm2','jlist'],capture_output=True,text=True,timeout=20).stdout);found=[]
    for row in rows:
        env=row.get('pm2_env',{});root=Path(env.get('pm_cwd','/nonexistent'))
        if (root/'src/api/index.ts').is_file() and (root/'src/views/partials/sidebar.ejs').is_file():
            package=json.loads((root/'package.json').read_text())
            if all(x in package.get('dependencies',{}) for x in ['express','ejs','typeorm']):
                found.append({'root':str(root.resolve()),'id':row['pm_id'],'name':row['name'],'status':env.get('status'),'uptime':env.get('pm_uptime')})
    if len(found)!=1 or found[0]['status']!='online':raise RuntimeError('Expected exactly one online admin PM2 app')
    return found[0]
def read_url(url):
    with urlopen(Request(url,headers={'Cache-Control':'no-cache','Accept':'text/html'}),timeout=8) as response:
        return response.status,response.read(2000000).decode('utf-8','replace'),response.headers

def health(installed=False):
    for attempt in range(12):
        try:
            status,body,headers=read_url('https://admin.recruitmaster.net/auth/login')
            if status!=200:raise RuntimeError('Admin login unavailable')
            if installed:
                if 'noindex' not in headers.get('X-Robots-Tag','').lower() or not re.search(r'<meta[^>]+name=["\']robots["\'][^>]+content=["\'][^"\']*noindex',body,re.I):raise RuntimeError('Admin noindex missing')
                for url in ['https://lk.recruitmaster.net/auth/login?profile=noindex-check','https://lk.recruitmaster.net/auth/register','https://lk.recruitmaster.net/auth/forgot']:
                    status,body,_=read_url(url)
                    if status!=200 or 'noindex,follow' not in body or '<script' not in body:raise RuntimeError('ATS auth noindex or SPA shell missing')
                status,body,headers=read_url('https://lk.recruitmaster.net/hr')
                if status!=200 or 'noindex' in headers.get('X-Robots-Tag','').lower() or re.search(r'<meta[^>]+name=["\']robots["\'][^>]+content=["\'][^"\']*noindex',body,re.I):raise RuntimeError('Public ATS route must remain indexable')
            return
        except Exception:
            if attempt==11:raise RuntimeError('Live noindex/login/public-route checks failed') from None
            time.sleep(1)

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--check',action='store_true');a=parser.parse_args()
    if os.geteuid()!=0:raise RuntimeError('Run as root')
    for sig in [signal.SIGINT,signal.SIGTERM,signal.SIGHUP]:signal.signal(sig,lambda *_:(_ for _ in ()).throw(RuntimeError('Interrupted')))
    lock=open('/run/recruitmaster-private-noindex.lock','a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    app=identity();root=Path(app['root']);safe(root/'dist')
    if not (root/'dist/index.js').is_file():raise RuntimeError('Existing admin build required')
    updates={}
    for name,fn in [('src/App.ts',admin_app),('src/views/partials/head.ejs',admin_head)]:
        file=root/name;safe(file);before=file.read_text();updates[file]=(before,fn(before),file.stat())
    version=run(['nginx','-V'],capture_output=True,text=True,timeout=15)
    if '--with-http_sub_module' not in version.stderr+version.stdout:raise RuntimeError('nginx http_sub_module required; nothing changed')
    run(['nginx','-t'],capture_output=True,timeout=20)
    dump=run(['nginx','-T'],capture_output=True,text=True,timeout=20).stdout
    candidates=[]
    for name,body in re.findall(r'# configuration file ([^:\n]+):\n([\s\S]*?)(?=\n# configuration file |\Z)',dump):
        try:nginx_server(body);candidates.append(Path(name).resolve())
        except RuntimeError:pass
    if len(set(candidates))!=1:raise RuntimeError('Cannot identify one HTTPS ATS nginx site')
    site=candidates[0];safe(site);before=site.read_text();updates[site]=(before,nginx_site(before),site.stat())
    front=Path('/home/rm/front/dist');shell=(front/'index.html').read_text()
    if '<head>' not in shell.lower() or re.search(r'<meta\b[^>]*(?:robots|googlebot)',shell,re.I):raise RuntimeError('Unknown frontend head/robots meta; nothing changed')
    snippet=Path('/etc/nginx/snippets/rm-auth-noindex.conf');safe(snippet)
    body=auth_snippet(front,'--with-http_gzip_static_module' in version.stderr+version.stdout,'brotli_static' in dump)
    old=snippet.read_text() if snippet.is_file() else None
    if old is not None and old!=body:raise RuntimeError('Existing auth snippet differs; nothing changed')
    updates[snippet]=(old,body,snippet.stat() if snippet.is_file() else None)
    health()
    if a.check:print('Preflight OK: admin, ATS auth shell and nginx compatible. No changes/restarts.');return
    if all(before==after for before,after,_ in updates.values()) and (root/'dist/.private-noindex-v1').is_file():health(True);print('Already installed');return
    stage=Path(tempfile.mkdtemp(prefix='.private-noindex-build-',dir=root.parent));backup=None;touched=False;moved=False;restarted=False
    try:
        shutil.copytree(root/'src',stage/'src')
        for file in [root/'package.json',*root.glob('tsconfig*.json')]:shutil.copy2(file,stage/file.name)
        (stage/'node_modules').symlink_to(root/'node_modules',target_is_directory=True)
        for file,(_,after,_) in updates.items():
            if file.is_relative_to(root):target=stage/file.relative_to(root);target.parent.mkdir(parents=True,exist_ok=True);target.write_text(after)
        run(['npm','run','build'],cwd=stage,timeout=600)
        if 'noindex, nofollow' not in (stage/'dist/App.js').read_text():raise RuntimeError('Noindex missing from staged build')
        (stage/'dist/.private-noindex-v1').write_text('v1\n')
        for file in [stage/'dist',*(stage/'dist').rglob('*')]:file.chmod(0o755 if file.is_dir() else 0o644)
        if identity()!=app:raise RuntimeError('Admin process changed during build')
        for file,(before,_,_) in updates.items():
            if (file.read_text() if file.is_file() else None)!=before:raise RuntimeError('Source/config changed during build')
        backup=Path(tempfile.mkdtemp(prefix='.before-private-noindex-',dir=root.parent));backup.chmod(0o700)
        for n,(file,(before,_,_)) in enumerate(updates.items()):
            if before is not None:(backup/str(n)).write_text(before)
        (backup/'manifest.json').write_text(json.dumps([str(f) for f in updates]))
        touched=True
        for file,(_,after,attrs) in updates.items():write(file,after,attrs)
        run(['nginx','-t'],capture_output=True,timeout=20)
        (root/'dist').rename(backup/'dist');moved=True;shutil.copytree(stage/'dist',root/'dist')
        run(['pm2','restart',str(app['id'])],capture_output=True,timeout=45);restarted=True
        run(['nginx','-s','reload'],capture_output=True,timeout=20);health(True)
        print('Installed: noindex enabled for admin and ATS /auth/. Backup: '+str(backup))
        print('Admin restarted; nginx reloaded. ATS backend, database, public profiles, vacancies, sitemap and SEO timers unchanged.')
    except BaseException:
        if touched:
            for file,(before,_,attrs) in updates.items():
                if before is None:file.unlink(missing_ok=True)
                else:write(file,before,attrs)
        if moved:
            if (root/'dist').exists():shutil.rmtree(root/'dist')
            (backup/'dist').rename(root/'dist')
            run(['pm2','restart',str(app['id'])],capture_output=True,timeout=45)
        if touched:run(['nginx','-t'],capture_output=True,timeout=20);run(['nginx','-s','reload'],capture_output=True,timeout=20)
        if backup:print('Previous admin build and nginx config restored. Backup: '+str(backup))
        raise
    finally:shutil.rmtree(stage,ignore_errors=True)
if __name__=='__main__':
    try:main()
    except Exception as e:print('Private noindex installation stopped: '+str(e));raise SystemExit(1)
