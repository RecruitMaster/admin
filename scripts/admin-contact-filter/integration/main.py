def main():
 if sys.argv[1:] not in [[],['--check'],['--apply']]:raise RuntimeError('Use --check or --apply')
 if os.geteuid()!=0:raise RuntimeError('Run as root')
 for command in ['node','npm','pm2','curl']:
  if not shutil.which(command):raise RuntimeError('Missing command: '+command)
 if int(run(['node','-p','process.versions.node'],capture_output=True,text=True).stdout.split('.')[0])<22:raise RuntimeError('Node.js 22+ required')
 with tempfile.TemporaryDirectory(prefix='admin-contact-filter-installer-') as tmp:
  helper=Path(tmp)/'pm2.cjs';helper.write_text(PM2_HELPER)
  try:found=json.loads(run(['node',str(helper),'discover'],capture_output=True,text=True,timeout=20).stdout)
  except Exception:raise RuntimeError('Expected running ATS and admin; nothing changed') from None
  root=Path(found['admin']).resolve()
  if not (root/'src').is_dir() or not (root/'node_modules').is_dir() or not (root/'dist/index.js').is_file() or (root/'dist').is_symlink():raise RuntimeError('Expected deployed admin source/build')
  updates=prepare(root)
  def pm2(mode,backup=None):
   try:run(['node',str(helper),mode,str(root),str(backup or ''),'admin'],capture_output=True,text=True,timeout=60)
   except Exception:raise RuntimeError('Admin launcher verification/restart failed; no credentials printed') from None
  pm2('inspect')
  if not admin_healthy():raise RuntimeError('Existing admin unavailable; nothing changed')
  print('Preflight OK: contact filter and existing user search compatible.',flush=True)
  if sys.argv[1:]==['--check']:
   print('Read-only. No builds, application writes, database/configuration changes, restarts or SMTP connections.',flush=True);return
  with (root/'.email-live-install.lock').open('a') as lock:
   fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
   if prepare(root)!=updates:raise RuntimeError('Sources changed during preflight')
   if all(a==b for a,b in updates.values()) and (root/'dist/api/users/user-contact-filter.js').is_file() and (root/'dist/api/users/user-search.js').is_file() and 'applyContactFilter' in (root/'dist/api/users/user-search.js').read_text() and (root/'dist/views/partials/user-search.ejs').is_file() and 'user-search-contacts' in (root/'dist/views/partials/user-search.ejs').read_text():
    print('Already installed. Nothing changed or restarted.',flush=True);return
   fingerprint=digest(root);stage=None;backup=None;changed=False;swapped=False;restarted=False
   def interrupted(*_):raise RuntimeError('Installation interrupted')
   for sig in [signal.SIGINT,signal.SIGTERM,signal.SIGHUP]:signal.signal(sig,interrupted)
   try:
    print('Building admin in isolation...',flush=True);stage=stage_build(root,updates,'admin')
    if digest(root)!=fingerprint:raise RuntimeError('Sources changed during build; nothing published')
    backup=Path(tempfile.mkdtemp(prefix='.before-admin-contact-filter-',dir=root));backup.chmod(0o700);save(root,updates,backup);permissions(stage/'dist',(root/'dist').stat());pm2('snapshot',backup);pm2('verify',backup)
    if digest(root)!=fingerprint:raise RuntimeError('Sources changed before publication')
    changed=True;write_sources(root,updates);os.replace(root/'dist',backup/'dist');swapped=True;os.replace(stage/'dist',root/'dist');restarted=True;pm2('start',backup)
    for _ in range(20):
     if admin_healthy():break
     time.sleep(1)
    else:raise RuntimeError('Admin did not become ready')
    print('Installed: '+RELEASE+'. Refresh admin with Ctrl+F5.',flush=True)
    print('Contact availability filter added to Users. Existing text/role search and pagination preserved. Read-only display; no migration or database writes. Only admin restarted with its existing launcher. Email settings and sending mode unchanged. Backup contains affected source/build, not a database dump.',flush=True)
    print('Backup: '+str(backup),flush=True)
   except BaseException:
    for sig in [signal.SIGINT,signal.SIGTERM,signal.SIGHUP]:signal.signal(sig,signal.SIG_IGN)
    if changed:restore(root,updates,backup)
    if swapped:
     if (root/'dist').exists():shutil.rmtree(root/'dist')
     os.replace(backup/'dist',root/'dist')
    if restarted:
     try:pm2('restore',backup)
     except Exception:print('Could not restore admin launcher; inspect backup.',file=sys.stderr)
    if backup:print('Previous admin templates/build restored. Existing records/configuration unchanged.',file=sys.stderr)
    raise
   finally:
    if stage:shutil.rmtree(stage,ignore_errors=True)

