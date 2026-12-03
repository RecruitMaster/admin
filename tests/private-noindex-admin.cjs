const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const express=require('express'),session=require('express-session'),ts=require('typescript');
const root=path.resolve(__dirname,'..');
const file=ts.createSourceFile('App.ts',fs.readFileSync(root+'/src/App.ts','utf8'),ts.ScriptTarget.Latest,true);
const cls=file.statements.find(ts.isClassDeclaration);const method=cls.members.find(x=>x.name?.text==='setMiddlewares');
const js=ts.transpileModule('function configure() '+method.body.getText(file),{compilerOptions:{target:ts.ScriptTarget.ES2022}}).outputText;
const app=express();app.set('view engine','ejs');app.set('views',root+'/src/views');
class Store extends session.MemoryStore{constructor(){super()}}
const ctx={express,session,RedisStore:Store,bodyParser:require('body-parser'),cors:require('cors'),helmet:require('helmet'),path,__dirname:root+'/dist',SESSION_CONFIG:{SECRET:'synthetic-test-only-secret',SECURE:false,MAX_AGE:28800000}};
vm.createContext(ctx);vm.runInContext(js,ctx);ctx.configure.call({express:app,redisClient:{}});
app.get('/auth/login',(_,res)=>res.render('login'));app.get('/api/private',(_,res)=>res.status(403).json({message:'Forbidden'}));
(async()=>{
 const server=app.listen(0,'127.0.0.1');await new Promise(r=>server.once('listening',r));const base='http://127.0.0.1:'+server.address().port;
 try{
  for(const route of ['/auth/login','/api/private','/js/app.js']){
   const r=await fetch(base+route);assert.ok(r.headers.get('x-robots-tag').includes('noindex'));
   if(route==='/auth/login'){assert.equal(r.status,200);const html=await r.text();assert.ok(html.includes('content="noindex, nofollow"'));assert.ok(!html.includes('content="index, follow"'));assert.ok(html.includes('password'))}
   if(route==='/api/private')assert.equal(r.status,403);
  }
  console.log('PASS admin: actual middleware puts noindex on login/API/static and login renders noindex meta');
 }finally{await new Promise(r=>server.close(r))}
})().catch(e=>{console.error(e);process.exitCode=1});
