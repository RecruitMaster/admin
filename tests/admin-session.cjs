const assert=require('node:assert/strict'),express=require('express'),session=require('express-session');
const {adminSessionMaxAge}=require('../dist/config/admin-session');
const cfg=require('../dist/config/session').default;
const {checkSessionAndSetUser}=require('../dist/api/auth/auth.middleware');
assert.equal(adminSessionMaxAge(),28800000);assert.equal(adminSessionMaxAge('12h'),43200000);
for(const bad of ['invalid','0','-1h'])assert.equal(adminSessionMaxAge(bad),28800000);
(async()=>{
 const RealDate=Date;let now=Date.now();global.Date=class extends RealDate{constructor(...args){super(...(args.length?args:[now]))}static now(){return now}};
 const app=express();app.use(session({secret:'synthetic-test-session-secret',resave:false,saveUninitialized:false,rolling:cfg.ROLLING,cookie:{httpOnly:true,maxAge:cfg.MAX_AGE}}));
 app.get('/login',(req,res)=>{req.session.user={id:'test'};res.send('ok')});app.post('/logout',(req,res)=>req.session.destroy(()=>res.send('ok')));app.use('/private',checkSessionAndSetUser,(_,res)=>res.send('private'));
 const server=app.listen(0,'127.0.0.1');await new Promise(r=>server.once('listening',r));const url='http://127.0.0.1:'+server.address().port;
 try {
  let r=await fetch(url+'/private',{headers:{Accept:'text/html'},redirect:'manual'});assert.equal(r.status,302);assert.equal(r.headers.get('location'),'/auth/login');
  for(const options of [{headers:{Accept:'application/json'}},{method:'POST',headers:{Accept:'text/html'}}]){r=await fetch(url+'/private',options);assert.equal(r.status,403);assert.deepEqual(await r.json(),{message:'Forbidden'})}
  r=await fetch(url+'/login');const cookie=r.headers.get('set-cookie').split(';')[0];assert.ok(r.headers.get('set-cookie').includes('HttpOnly'));
  now+=7*60*60*1000;
  r=await fetch(url+'/private',{headers:{Cookie:cookie}});assert.equal(r.status,200);let renewed=r.headers.get('set-cookie');assert.ok(renewed);assert.ok(Date.parse(/Expires=([^;]+)/.exec(renewed)[1])>now+7.9*60*60*1000);
  // Beyond the initial 8h limit, the active session still exists after touch/rolling.
  now+=2*60*60*1000;r=await fetch(url+'/private',{headers:{Cookie:cookie}});assert.equal(r.status,200);
  now+=8*60*60*1000+1000;r=await fetch(url+'/private',{headers:{Cookie:cookie,Accept:'text/html'},redirect:'manual'});assert.equal(r.status,302);
  r=await fetch(url+'/login');const logoutCookie=r.headers.get('set-cookie').split(';')[0];await fetch(url+'/logout',{method:'POST',headers:{Cookie:logoutCookie}});r=await fetch(url+'/private',{headers:{Cookie:logoutCookie}});assert.equal(r.status,403);
  console.log('PASS: 8h default, override, renewal during use, idle expiry, logout, HTML redirect and JSON/POST denial');
 }finally{global.Date=RealDate;await new Promise(r=>server.close(r))}
})().catch(e=>{console.error(e);process.exitCode=1});
