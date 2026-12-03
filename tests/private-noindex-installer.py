from pathlib import Path
import sys,tempfile,json,builtins,types
root=Path(__file__).resolve().parents[1]
source=(root/'scripts/releases/private-pages-noindex-install.txt').read_text().split("<<'PRIVATE_NOINDEX'\n",1)[1].rsplit('\nPRIVATE_NOINDEX',1)[0]
ns={'__name__':'test'};exec(compile(source,'installer','exec'),ns)
with tempfile.TemporaryDirectory() as d:
 p=Path(d);r=p/'admin';r.mkdir();(r/'src/views/partials').mkdir(parents=True);(r/'dist').mkdir();(r/'dist/index.js').write_text('old build');(r/'package.json').write_text('{}');(r/'node_modules').mkdir()
 appsource="before\n        this.express.use(express.static(path.resolve(__dirname, '..', 'public')));\nafter"
 (r/'src/App.ts').write_text(appsource);head='<meta name="robots" content="index, follow" />';(r/'src/views/partials/head.ejs').write_text(head)
 site=p/'ats.conf';original='server {listen 443 ssl;server_name lk.recruitmaster.net;location / {try_files $uri /index.html;}}';site.write_text(original)
 front=p/'front';front.mkdir();(front/'index.html').write_text('<html><head><script src="/assets/test.js"></script></head><body></body></html>')
 snippet=p/'auth.conf'
 ns['Path']=lambda path:snippet if str(path)=='/etc/nginx/snippets/rm-auth-noindex.conf' else front if str(path)=='/home/rm/front/dist' else Path(path)
 app={'root':str(r),'id':1,'name':'rm-admin','status':'online','uptime':1};ns['identity']=lambda:app;ns['os'].geteuid=lambda:0
 ns['open']=lambda path,*a,**kw:builtins.open(str(p/'lock') if str(path).startswith('/run/') else path,*a,**kw)
 ns['health']=lambda installed=False:(_ for _ in ()).throw(RuntimeError('simulated failed health')) if installed else None
 restarts=[];reloads=[]
 def run(args,**kw):
  if args==['nginx','-V']:return types.SimpleNamespace(stdout='',stderr='--with-http_sub_module --with-http_gzip_static_module')
  if args==['nginx','-T']:return types.SimpleNamespace(stdout='# configuration file '+str(site)+':\n'+original,stderr='')
  if args[:3]==['npm','run','build']:
   stage=Path(kw['cwd']);(stage/'dist').mkdir();(stage/'dist/App.js').write_text('noindex, nofollow');(stage/'dist/index.js').write_text('new build')
  if args[:2]==['pm2','restart']:restarts.append(args)
  if args==['nginx','-s','reload']:reloads.append(args)
 ns['run']=run;sys.argv=['installer']
 try:ns['main']()
 except RuntimeError as e:assert 'simulated failed health' in str(e)
 else:raise AssertionError('Unhealthy install accepted')
 assert (r/'src/App.ts').read_text()==appsource
 assert (r/'src/views/partials/head.ejs').read_text()==head
 assert (r/'dist/index.js').read_text()=='old build'
 assert site.read_text()==original and not snippet.exists()
 assert len(restarts)==2 and len(reloads)==2
print('PASS combined installer: restores admin source/build and nginx config/snippet on failed health')
