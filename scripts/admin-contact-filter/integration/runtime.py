PM2_HELPER="const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto'),{execFileSync}=require('node:child_process');\nconst [mode,root,backup,kind]=process.argv.slice(2);\nfunction list(){return JSON.parse(execFileSync('pm2',['jlist'],{encoding:'utf8',timeout:15000,maxBuffer:16*1024*1024,stdio:['ignore','pipe','pipe']}));}\nfunction detect(type){return list().filter(p=>{const e=p.pm2_env;if(e.status!=='online')return false;if(type==='back')return p.name==='start:prod';const r=e.pm_cwd;return r&&fs.existsSync(path.join(r,'src/api/users/activity.ts'))&&fs.existsSync(path.join(r,'src/views/users.ejs'));});}\nfunction current(){\n const all=list().filter(p=>{try{return fs.realpathSync(p.pm2_env.pm_cwd)===fs.realpathSync(root)}catch{return false}});\n if(all.length!==1)throw Error('UNEXPECTED_PM2_PROCESS_COUNT');\n const p=all[0],e=p.pm2_env;\n if(e.exec_mode!=='fork_mode'||e.watch)throw Error('UNEXPECTED_PM2_CONFIG');\n const args=Array.isArray(e.args)?e.args:typeof e.args==='string'?e.args.trim().split(/\\s+/).filter(Boolean):[];\n const script=e.pm_exec_path;\n if(['npm','npm-cli.js'].includes(path.basename(script))){\n  if(!['start','run start','run start:prod'].includes(args.join(' ')))throw Error('UNEXPECTED_PM2_ARGS');\n }else if(![path.join(root,'dist',kind==='admin'?'index.js':'main.js'),path.join(root,'dist',kind==='admin'?'index':'main')].includes(script)||args.length)throw Error('UNEXPECTED_PM2_SCRIPT');\n const fingerprint=crypto.createHash('sha256').update(JSON.stringify({env:e.env,script,cwd:e.pm_cwd,interpreter:e.exec_interpreter,node_args:e.node_args})).digest('hex');\n return {id:p.pm_id,args,status:e.status,fingerprint};\n}\ntry{\n if(mode==='discover'){\n  const output={};for(const k of ['back','admin']){const matches=detect(k);if(matches.length!==1)throw Error('EXPECTED_ONE_ATS_AND_ADMIN_PROCESS');output[k]=fs.realpathSync(matches[0].pm2_env.pm_cwd);}console.log(JSON.stringify(output));\n }else{\n  const p=current(),file=backup&&path.join(backup,'pm2-launcher.json');\n  if(mode==='inspect'){if(p.status!=='online')throw Error('PROCESS_NOT_ONLINE');console.log('Existing '+kind+' launcher compatible');}\n  else if(mode==='snapshot')fs.writeFileSync(file,JSON.stringify(p),{mode:0o600,flag:'wx'});\n  else {const old=JSON.parse(fs.readFileSync(file,'utf8'));if(old.id!==p.id||old.fingerprint!==p.fingerprint||JSON.stringify(old.args)!==JSON.stringify(p.args))throw Error('PM2_CONFIG_CHANGED');\n   if(mode==='start'||mode==='restore'){execFileSync('pm2',['restart',String(p.id),...(p.args.length?['--',...p.args]:[])],{stdio:'pipe',timeout:45000,maxBuffer:8*1024*1024});const after=current();if(after.id!==old.id||after.fingerprint!==old.fingerprint||JSON.stringify(after.args)!==JSON.stringify(old.args))throw Error('PM2_RESTART_VERIFICATION_FAILED');}\n   else if(mode!=='verify'||p.status!=='online')throw Error('PM2_CONFIG_CHANGED');\n  }\n }\n}catch(e){console.error('PM2 check: '+(/^[A-Z_]+$/.test(e.message)?e.message:'COMMAND_FAILED'));process.exitCode=1;}\n"
def run(args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)

def safe(root, name):
    if Path(name).is_absolute() or '..' in Path(name).parts:
        raise RuntimeError('Invalid scoped source path')
    target=root/name
    for entry in [target,*target.parents]:
        if entry==root:break
        if entry.is_symlink():raise RuntimeError('Unexpected source symlink: '+name)
    if target.exists() and not target.is_file():raise RuntimeError('Unexpected source type: '+name)
    return target

def digest(root):
    h=hashlib.sha256()
    for name in ['src','scripts','public','package.json','package-lock.json','yarn.lock','index.html','nest-cli.json','.swcrc']:
        item=root/name
        paths=sorted(item.rglob('*')) if item.is_dir() else [item]
        for file in paths:
            if any(part.startswith('.before-') for part in file.relative_to(root).parts):continue
            if file.is_symlink():h.update(str(file.relative_to(root)).encode()+os.readlink(file).encode())
            elif file.is_file():h.update(str(file.relative_to(root)).encode()+file.read_bytes())
    for file in sorted(root.iterdir()):
        if file.is_file() and file.name.startswith(('tsconfig','vite.config','.env')):
            h.update(file.name.encode()+file.read_bytes())
    return h.hexdigest()

def stage_build(root, updates, kind):
    stage=Path(tempfile.mkdtemp(prefix='.admin-contact-filter-build-',dir=root))
    try:
        for name in ['src','public']:
            if (root/name).is_dir():shutil.copytree(root/name,stage/name,symlinks=True)
        # Only the new scoped schema runner is needed; no old release archives,
        # node_modules, full repository or private audio directories are copied.
        for file in root.iterdir():
            if file.is_file() and (file.name in ['package.json','package-lock.json','yarn.lock','index.html','nest-cli.json','.swcrc'] or file.name.startswith(('tsconfig','vite.config','.env'))):
                shutil.copy2(file,stage/file.name)
        (stage/'node_modules').symlink_to(root/'node_modules',target_is_directory=True)
        for name,(_,after) in updates.items():
            file=stage/name
            file.parent.mkdir(parents=True,exist_ok=True)
            file.write_text(after)
        package=json.loads((stage/'package.json').read_text())
        expected={'back':'nest build','front':'tsc -b && vite build','admin':'tsc && tsc-alias && rm -rf dist/views && cp -r src/views dist/views'}[kind]
        if package.get('scripts',{}).get('build')!=expected:
            raise RuntimeError('Unrecognized '+kind+' build script; no live files changed')
        if kind=='back':
            config=json.loads((stage/'nest-cli.json').read_text())
            config.setdefault('compilerOptions',{})['typeCheck']=False
            (stage/'nest-cli.json').write_text(json.dumps(config))
        run(['npm','--ignore-scripts','run','build'],cwd=stage,
            env={**os.environ,'NODE_OPTIONS':'--max-old-space-size=1536'},timeout=900)
        expected_dist=['index.js','api/users/user-contact-filter.js','api/users/user-search.js','views/partials/user-search.ejs']
        if any(not (stage/'dist'/name).is_file() for name in expected_dist):
            raise RuntimeError('Staged '+kind+' build incomplete')
        return stage
    except BaseException:
        shutil.rmtree(stage,ignore_errors=True)
        raise

def write_atomic(file,body,owner,mode=0o644):
    file.parent.mkdir(parents=True,exist_ok=True)
    descriptor,temp=tempfile.mkstemp(prefix='.'+file.name+'.summary-',dir=file.parent)
    try:
        with os.fdopen(descriptor,'wb') as stream:
            os.fchmod(stream.fileno(),mode)
            os.fchown(stream.fileno(),owner.st_uid,owner.st_gid)
            stream.write(body)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp,file)
    finally:
        if os.path.exists(temp):os.unlink(temp)

def save(root,updates,backup):
    manifest=[]
    for name,(before,_) in updates.items():
        manifest.append({'path':name,'existed':before is not None})
        if before is not None:
            target=backup/'source'/name
            target.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(root/name,target)
            original=(root/name).stat()
            os.chown(target,original.st_uid,original.st_gid)
    (backup/'manifest.json').write_text(json.dumps(manifest))

def write_sources(root,updates):
    owner=(root/'src').stat()
    for name,(before,after) in updates.items():
        if before==after:continue
        file=safe(root,name)
        missing=[p for p in file.parents if p!=root and root in p.parents and not p.exists()]
        file.parent.mkdir(parents=True,exist_ok=True)
        for directory in missing:
            directory.chmod(0o755)
            os.chown(directory,owner.st_uid,owner.st_gid)
        prior=file.stat() if file.exists() else owner
        write_atomic(file,after.encode(),prior,stat.S_IMODE(prior.st_mode) if file.exists() else 0o644)

def restore(root,updates,backup):
    for name,(before,_) in updates.items():
        file=safe(root,name)
        if before is None:file.unlink(missing_ok=True)
        else:
            original=backup/'source'/name
            attrs=original.stat()
            write_atomic(file,original.read_bytes(),attrs,stat.S_IMODE(attrs.st_mode))

def permissions(directory,owner):
    for file in [directory,*directory.rglob('*')]:
        if file.is_symlink():raise RuntimeError('Unexpected build symlink')
        file.chmod(0o755 if file.is_dir() else 0o644)
        os.chown(file,owner.st_uid,owner.st_gid)

def admin_healthy():
    result=subprocess.run(['curl','--noproxy','*','--resolve','admin.recruitmaster.net:443:127.0.0.1','--max-time','4','-sS','-o','/dev/null','-w','%{http_code}','https://admin.recruitmaster.net/auth/login'],capture_output=True,text=True)
    return result.returncode==0 and result.stdout in ['200','301','302','303']
