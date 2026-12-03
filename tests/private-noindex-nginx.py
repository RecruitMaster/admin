from pathlib import Path
import sys,tempfile,subprocess,socket,time,urllib.request,gzip
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'scripts/private-noindex'))
from policy import auth_snippet,nginx_site,admin_app,admin_head,AUTH_PATHS
nginx=sys.argv[1] if len(sys.argv)>1 else 'nginx'
assert nginx_site('server {listen 443 ssl;server_name lk.recruitmaster.net;location / {try_files $uri /index.html;}}').count('rm-auth-noindex.conf')==1
for source in ['unknown','server {listen 443 ssl;server_name lk.recruitmaster.net;location /auth/ {return 200;}}']:
 try:nginx_site(source)
 except RuntimeError:pass
 else:raise AssertionError('Unknown nginx auth context accepted')
app="before\n        this.express.use(express.static(path.resolve(__dirname, '..', 'public')));\nafter"
assert admin_app(admin_app(app))==admin_app(app)
head='<meta name="robots" content="index, follow" />';assert admin_head(admin_head(head))==admin_head(head)
with tempfile.TemporaryDirectory(prefix='rm-auth-nginx-') as d:
 p=Path(d);front=p/'front';front.mkdir();(front/'assets').mkdir()
 html='<html><head><title>ATS</title><script src="/assets/app.js"></script></head><body><div id="root"></div></body></html>'
 (front/'index.html').write_text(html);(front/'index.html.gz').write_bytes(gzip.compress(html.encode()));(front/'assets/app.js').write_text('window.test=true;')
 snippet=p/'auth.conf';snippet.write_text(auth_snippet(front,True))
 sock=socket.socket();sock.bind(('127.0.0.1',0));port=sock.getsockname()[1];sock.close()
 config=p/'nginx.conf';config.write_text(f'''daemon off;master_process off;pid {p}/nginx.pid;error_log {p}/error.log;events{{worker_connections 64;}}http{{client_body_temp_path {p}/body;proxy_temp_path {p}/proxy;fastcgi_temp_path {p}/fastcgi;uwsgi_temp_path {p}/uwsgi;scgi_temp_path {p}/scgi;access_log off;types{{text/html html;application/javascript js;}}default_type application/octet-stream;server{{listen 127.0.0.1:{port};server_name lk.recruitmaster.net;root {front};gzip_static on;location /api/ {{default_type application/json;return 200 '{{"ok":true}}';}}location /{{add_header X-Frame-Options SAMEORIGIN always;try_files $uri /index.html;include {snippet};}}}}}}''')
 subprocess.run([nginx,'-p',str(p),'-c',str(config),'-t'],check=True)
 process=subprocess.Popen([nginx,'-p',str(p),'-c',str(config)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 try:
  for _ in range(50):
   try:
    urllib.request.urlopen(f'http://127.0.0.1:{port}/',timeout=1).close();break
   except Exception:time.sleep(.1)
  else:raise AssertionError('nginx did not start')
  for path in AUTH_PATHS+['/auth','/auth/reset?token=synthetic','/auth/login?profile=example']:
   req=urllib.request.Request(f'http://127.0.0.1:{port}'+path,headers={'Accept-Encoding':'gzip','If-Modified-Since':'Wed, 31 Dec 2036 00:00:00 GMT'})
   with urllib.request.urlopen(req) as response:
    body=response.read().decode();assert response.status==200
    assert response.headers.get('Content-Encoding') is None
    assert response.headers.get('X-Frame-Options')=='SAMEORIGIN'
    assert body.count('name="robots"')==1 and 'noindex,follow' in body
    assert '/assets/app.js' in body and 'id="root"' in body
  for path in ['/hr/nigina-toxirova','/jobs/example','/hub/recruiters/example','/assets/app.js','/api/v1/auth/login']:
   with urllib.request.urlopen(f'http://127.0.0.1:{port}'+path) as response:
    assert 'noindex' not in response.read().decode()
  assert (front/'index.html').read_text()==html
  print('PASS nginx: auth noindex, query/trailing slash/reset, gzip/static gzip, conditional GET, inherited security header, unchanged SPA/assets/public/API')
 finally:process.terminate();process.wait(timeout=5)
