from pathlib import Path
import tempfile,os,sys,json,subprocess
ROOT=Path(__file__).resolve().parents[1];text=(ROOT/'admin-contact-filter-install.txt').read_text();source=text.split("<<'RM_ADMIN_CONTACT_FILTER'\n",1)[1].rsplit('\nRM_ADMIN_CONTACT_FILTER',1)[0];n={'__name__':'test'};exec(source,n)
repo=ROOT/'tests/baseline'
with tempfile.TemporaryDirectory(prefix='recruiter-tabs-preflight-') as folder:
 home=Path(folder);admin=home/'admin';back=home/'back';bin=home/'bin';bin.mkdir()
 for root in [admin,back]:
  (root/'src').mkdir(parents=True);(root/'dist').mkdir();(root/'dist'/('index.js' if root==admin else 'main.js')).write_text('// old build');(root/'node_modules').symlink_to(ROOT/'fixture/node_modules',target_is_directory=True)
  (root/'package.json').write_text(json.dumps({'scripts':{'start:prod':'node dist/'+('index.js' if root==admin else 'main.js')}}))
 for name in n['EXISTING']+['src/api/users/users.controller.ts']:
  p=admin/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text((repo/name).read_text())
 (admin/'src/api/users/activity.ts').write_text('// existing card route');(admin/'src/views/users.ejs').write_text('existing users');(admin/'.email-test-smtp.json').write_text('unchanged private SMTP')
 processes=[{'name':'start:prod' if kind=='back' else 'rm-admin','pm_id':i,'pm2_env':{'pm_cwd':str(root),'pm_exec_path':'/usr/bin/npm','args':['run','start:prod'],'exec_mode':'fork_mode','watch':False,'status':'online','env':{}}} for i,(kind,root) in enumerate([('back',back),('admin',admin)])]
 for name,body in [('pm2','#!/usr/bin/env python3\nprint('+repr(json.dumps(processes))+')\n'),('curl','#!/bin/sh\nprintf 200\n')]:
  p=bin/name;p.write_text(body);p.chmod(0o700)
 env=os.environ.copy();args=sys.argv[:];uid=os.geteuid;run=n['run'];stage=n['stage_build']
 try:
  os.environ['PATH']=str(bin)+os.pathsep+os.environ['PATH'];os.geteuid=lambda:0;sys.argv=['installer','--check'];before=n['digest'](admin);backbefore=n['digest'](back);n['main']();assert n['digest'](admin)==before and n['digest'](back)==backbefore
  updates=n['prepare'](admin);backup=home/'manual-backup';backup.mkdir();n['save'](admin,updates,backup);n['write_sources'](admin,updates);assert all(a==b for a,b in n['prepare'](admin).values());n['restore'](admin,updates,backup);assert n['digest'](admin)==before
  sys.argv=['installer','--apply'];calls=[]
  def fail_compile(*args):raise RuntimeError('injected compilation failure')
  n['stage_build']=fail_compile
  try:n['main']();raise AssertionError('compile failure ignored')
  except RuntimeError as e:assert 'injected compilation failure' in str(e)
  assert n['digest'](admin)==before and (admin/'dist/index.js').read_text()=='// old build'
  def fake_stage(root,updates,kind):
   calls.append(kind);assert kind=='admin';temp=Path(tempfile.mkdtemp(prefix='.tabs-build-',dir=root));(temp/'dist/api/users').mkdir(parents=True);(temp/'dist/views/partials').mkdir(parents=True);(temp/'dist/index.js').write_text('// new build');(temp/'dist/api/users/user-contact-filter.js').write_text('// marker');(temp/'dist/api/users/user-search.js').write_text('applyContactFilter');(temp/'dist/views/partials/user-search.ejs').write_text('user-search-contacts');return temp
  n['stage_build']=fake_stage
  def failed_restart(cmd,**kw):
   if len(cmd)>3 and str(cmd[1]).endswith('pm2.cjs') and cmd[2]=='start':raise RuntimeError('injected restart failure')
   return run(cmd,**kw)
  n['run']=failed_restart
  try:n['main']();raise AssertionError('restart failure ignored')
  except RuntimeError:pass
  assert n['digest'](admin)==before and (admin/'dist/index.js').read_text()=='// old build'
  n['run']=run;n['main']();assert (admin/'dist/index.js').read_text()=='// new build' and n['digest'](back)==backbefore and (admin/'src/api/users/activity.ts').write_text('// existing card route');(admin/'src/views/users.ejs').write_text('existing users');(admin/'.email-test-smtp.json').read_text()=='unchanged private SMTP';count=len(calls);n['main']();assert len(calls)==count
  p=admin/'src/api/users/user-contact-filter.ts';p.write_text('// unknown modification')
  try:n['prepare'](admin);raise AssertionError('unknown module accepted')
  except RuntimeError:pass
  sys.argv=['installer','--invalid']
  try:n['main']();raise AssertionError('unknown mode accepted')
  except RuntimeError as e:assert 'Use --check or --apply' in str(e)
 finally:os.environ.clear();os.environ.update(env);sys.argv=args;os.geteuid=uid;n['run']=run;n['stage_build']=stage
print('Read-only preflight, explicit --apply, known-anchor/idempotent updates, compile/restart rollback, repeat no-op, private SMTP/backend preservation and invalid mode/module refusal passed; no database access or SMTP')
