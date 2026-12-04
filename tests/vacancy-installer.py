import importlib.util,json,tempfile,sys
from pathlib import Path
root=Path(__file__).resolve().parents[1]
source=(root/'scripts/releases/user-vacancies-install-v3.txt').read_text().split("<<'VACANCIES_INSTALLER'\n",1)[1].rsplit('\nVACANCIES_INSTALLER',1)[0]
namespace={'__name__':'test_installer'};exec(compile(source,'installer','exec'),namespace)
# Existing production SEO navigation and code are preserved; repeated integration is stable.
for repo in ['base','seo']:
 for name in ['src/api/index.ts','src/views/partials/sidebar.ejs']:
  before=(root/'tests/fixtures/vacancies'/('router.fixture' if name.endswith('index.ts') else 'sidebar.ejs')).read_text()
  if repo=='base':before='\n'.join(line for line in before.split('\n') if '/seo' not in line)
  after=namespace['integrate'](name,before)
  assert namespace['integrate'](name,after)==after
  if repo=='seo':assert '/seo' in after
try:namespace['integrate']('src/api/index.ts','unknown')
except RuntimeError:pass
else:raise AssertionError('Unknown router accepted')
# An installed v1 report upgrades only when its exact reviewed hash matches.
with tempfile.TemporaryDirectory() as d:
 r=Path(d)
 for name,body in namespace['PAYLOAD'].items():
  p=r/name;p.parent.mkdir(parents=True,exist_ok=True)
  if name=='src/api/index.ts':body=(root/'tests/fixtures/vacancies/router.fixture').read_text()
  elif name=='src/views/partials/sidebar.ejs':body=(root/'tests/fixtures/vacancies/sidebar.ejs').read_text()
  elif name=='src/views/vacancies.ejs':body=(root/'tests/fixtures/vacancies/view-v2.fixture').read_text()
  elif name=='src/api/vacancies/report.ts':body=(root/'tests/fixtures/vacancies/report-v1.fixture').read_text()
  p.write_text(body)
 for version in ['1','2']:
  (r/'src/api/vacancies/report.ts').write_text((root/('tests/fixtures/vacancies/report-v'+version+'.fixture')).read_text())
  updates=namespace['changes'](r)
  assert 'f.hideDemo' in updates['src/api/vacancies/report.ts'][1]
 (r/'src/api/vacancies/report.ts').write_text('unknown changed report')
 try:namespace['changes'](r)
 except RuntimeError:pass
 else:raise AssertionError('Unknown report update accepted')
# Simulate failed post-deploy health: original sources and complete dist must be restored.
with tempfile.TemporaryDirectory() as d:
 r=Path(d)/'admin';r.mkdir();(r/'src/api').mkdir(parents=True);(r/'src/views/partials').mkdir(parents=True)
 for name in ['src/api/index.ts','src/views/partials/sidebar.ejs']:(r/name).write_text((root/'tests/fixtures/vacancies'/('router.fixture' if name.endswith('index.ts') else 'sidebar.ejs')).read_text())
 (r/'package.json').write_text('{}');(r/'tsconfig.json').write_text('{}');(r/'node_modules').mkdir();(r/'dist').mkdir();(r/'dist/index.js').write_text('old build')
 originals={name:(r/name).read_text() for name in ['src/api/index.ts','src/views/partials/sidebar.ejs']}
 app={'root':str(r),'id':1,'name':'rm-admin','status':'online','uptime':1};restarts=[]
 namespace['identity']=lambda:app
 namespace['schema']=lambda _:None
 namespace['health']=lambda installed=False:(_ for _ in ()).throw(RuntimeError('simulated failed health')) if installed else None
 namespace['os'].geteuid=lambda:0
 def run(args,**kw):
  if args[:3]==['npm','run','build']:
   stage=Path(kw['cwd'])
   for name in ['index.js','api/vacancies/report.js','api/vacancies/vacancies.route.js','views/vacancies.ejs']:
    p=stage/'dist'/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('new build')
  elif args[:2]==['pm2','restart']:restarts.append(args)
 namespace['run']=run
 import builtins
 namespace['open']=lambda p,*args,**kw:builtins.open(str(Path(d)/'install.lock') if str(p).startswith('/run/') else p,*args,**kw)
 sys.argv=['installer']
 try:namespace['main']()
 except RuntimeError as e:assert 'simulated failed health' in str(e)
 else:raise AssertionError('Failed health accepted')
 for name,before in originals.items():assert (r/name).read_text()==before
 assert (r/'dist/index.js').read_text()=='old build'
 assert not (r/'src/api/vacancies/report.ts').exists()
 assert len(restarts)==2
print('Installer production integration, idempotence, source guard and rollback passed')
