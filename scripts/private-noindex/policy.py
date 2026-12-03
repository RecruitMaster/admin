import re
INCLUDE='include /etc/nginx/snippets/rm-auth-noindex.conf;'
AUTH_PATHS=['/auth/'+name+suffix for name in ['login','register','forgot'] for suffix in ['', '/']]
ADMIN_HEADER="res.setHeader('X-Robots-Tag', 'noindex, nofollow');"

def admin_app(source):
    addition="        this.express.use((_req, res, next) => {\n            "+ADMIN_HEADER+"\n            next();\n        });\n"
    if source.count(ADMIN_HEADER)==1:return source
    anchor="        this.express.use(express.static(path.resolve(__dirname, '..', 'public')));"
    if source.count(anchor)!=1 or 'X-Robots-Tag' in source:raise RuntimeError('Unknown admin middleware; nothing changed')
    return source.replace(anchor,addition+anchor)

def admin_head(source):
    old='<meta name="robots" content="index, follow" />';new='<meta name="robots" content="noindex, nofollow" />'
    if source.count(new)==1 and old not in source:return source
    if source.count(old)!=1 or new in source:raise RuntimeError('Unknown admin robots meta; nothing changed')
    return source.replace(old,new)

def nginx_server(text):
    masked=re.sub(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|#[^\n]*',lambda m:' '*len(m[0]),text)
    matches=[]
    for m in re.finditer(r'\bserver\s*\{',masked):
        depth=1;end=m.end()
        while end<len(masked) and depth:
            depth+=(masked[end]=='{')-(masked[end]=='}');end+=1
        if depth:raise RuntimeError('Unbalanced nginx server')
        block=text[m.end():end-1]
        names=re.search(r'\bserver_name\s+([^;]+);',block)
        if names and 'lk.recruitmaster.net' in names[1].split() and re.search(r'\blisten\s+[^;]*443\b',block):matches.append((end-1,block))
    if len(matches)!=1:raise RuntimeError('Expected one HTTPS server for lk.recruitmaster.net in this file')
    return matches[0]

def nginx_site(text):
    end,block=nginx_server(text)
    if block.count(INCLUDE)==1:return text
    if INCLUDE in text or re.search(r'\blocation[^\n{]*auth',block,re.I):raise RuntimeError('Existing auth location needs review; nothing forced')
    # Nest under the existing static SPA location to inherit its security/access directives.
    masked=re.sub(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|#[^\n]*',lambda m:' '*len(m[0]),block)
    parents=[]
    for match in re.finditer(r'\blocation\s+(?:\^~\s+)?/\s*\{',masked):
        depth=1;close=match.end()
        while close<len(masked) and depth:
            depth+=(masked[close]=='{')-(masked[close]=='}');close+=1
        if depth:raise RuntimeError('Unbalanced SPA location')
        body=block[match.end():close-1]
        if not re.search(r'\btry_files\b[^;]*/index\.html(?:\s|;)',body) or re.search(r'\b(?:proxy_pass|fastcgi_pass|uwsgi_pass|scgi_pass|return|rewrite)\b',body):raise RuntimeError('Static SPA fallback needs review')
        parents.append(close-1)
    if len(parents)!=1:raise RuntimeError('Expected one static SPA location /')
    position=end-len(block)+parents[0]
    return text[:position]+'    '+INCLUDE+'\n'+text[position:]

def auth_snippet(frontend,gzip_static=False,brotli_static=False):
    if not re.fullmatch(r'/[A-Za-z0-9_./-]+',str(frontend)):raise RuntimeError('Unsupported frontend path')
    result='# Recruit Master auth noindex v1; current SPA index, no add_header override.\n'
    for match,path in [('=','/auth'),('^~','/auth/')]:
        result+=f'''location {match} {path} {{
    root {frontend};
    try_files /index.html =404;
    gzip off;
    if_modified_since off;
    etag off;
    expires -1;
    sub_filter_once on;
    sub_filter '<head>' '<head><meta name="robots" content="noindex,follow">';
'''
        if gzip_static:result+='    gzip_static off;\n'
        if brotli_static:result+='    brotli_static off;\n'
        result+='}\n'
    return result
