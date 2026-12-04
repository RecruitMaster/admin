const assert=require('node:assert/strict'),path=require('node:path');
const express=require('express');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const root=path.resolve(__dirname,'..');
let role=8,active=true,queries=[];
const row={id:'00000000-0000-4000-8000-000000000001',user_id:'00000000-0000-4000-8000-000000000002',position_name:'Оператор <script>alert(1)</script>',name:'Тест',surname:'Рекрутер',email:'test@example.invalid',company_name:'Пример',is_public:true,status:1,created_at:new Date(),public_published_at:new Date(),respondents:0,unlinked:1,last_response:null,in_pipeline:2,without_response:2};
const db={query:async(sql,args)=>{queries.push({sql,args});if(sql.startsWith('SELECT role'))return [{role,status:active?2:3}];if(sql.includes('SELECT count(*)::int AS total'))return [{total:31}];return [row]},transaction:async(_,fn)=>fn(db)};
const dbFile=require.resolve('../dist/config/database');require.cache[dbFile]={id:dbFile,filename:dbFile,loaded:true,exports:{__esModule:true,default:db}};
const route=require('../dist/api/vacancies/vacancies.route').default;
(async()=>{
 const app=express();app.set('view engine','ejs');app.set('views',root+'/src/views');
 app.use((req,res,next)=>{req.session=req.headers['x-test-auth']==='yes'?{user:{id:row.user_id,name:'Админ',surname:'Тест'}}:{};res.locals.user=req.session.user;next()});app.use('/vacancies',route);
 const server=app.listen(0,'127.0.0.1');await new Promise(r=>server.once('listening',r));const url='http://127.0.0.1:'+server.address().port;
 let browser;
 try{
  let r=await fetch(url+'/vacancies');assert.equal(r.status,403);assert.equal(queries.length,0);
  role=2;r=await fetch(url+'/vacancies',{headers:{'x-test-auth':'yes'}});assert.equal(r.status,403);
  role=8;active=false;r=await fetch(url+'/vacancies',{headers:{'x-test-auth':'yes'}});assert.equal(r.status,403);active=true;
  r=await fetch(url+'/vacancies?sort=bad',{headers:{'x-test-auth':'yes'}});assert.equal(r.status,400);
  browser=await chromium.launch({headless:true,executablePath:'/usr/bin/chromium',args:['--no-sandbox']});
  const page=await browser.newPage({extraHTTPHeaders:{'x-test-auth':'yes'}});let dialogs=0;page.on('dialog',async d=>{dialogs++;await d.dismiss()});
  await page.goto(url+'/vacancies');assert.equal(await page.title()!==null,true);
  assert.ok((await page.locator('h1').innerText()).includes('Вакансии пользователей'));
  assert.equal(await page.locator('tbody tr').count(),1);assert.ok((await page.locator('tbody').innerText()).includes('<script>alert(1)</script>'));assert.equal(dialogs,0);
  assert.equal(await page.locator('tbody script').count(),0);
  assert.equal(await page.locator('input[type=checkbox][name=hideDemo]').isChecked(),true);
  await page.locator('input[type=checkbox][name=hideDemo]').uncheck();
  await page.locator('input[name=q]').fill('Рекрутер');await page.locator('select[name=sort]').selectOption('fewest');await page.getByRole('button',{name:'Показать',exact:true}).click();
  await page.waitForURL('**/vacancies?**');assert.ok(page.url().includes('sort=fewest'));
  await page.getByRole('link',{name:'Далее',exact:true}).click();assert.ok(page.url().includes('page=2'));assert.ok(page.url().includes('hideDemo=0'));assert.equal(await page.locator('input[type=checkbox][name=hideDemo]').isChecked(),false);assert.equal(await page.locator('input[name=q]').inputValue(),'Рекрутер');
  await page.setViewportSize({width:390,height:844});assert.ok(await page.locator('.table-responsive').evaluate(e=>e.scrollWidth>e.clientWidth));
  assert.ok(queries.some(q=>q.sql==='SET TRANSACTION READ ONLY'));
  const original=db.transaction;db.transaction=async()=>{throw Error('database down')};r=await fetch(url+'/vacancies',{headers:{'x-test-auth':'yes'}});assert.equal(r.status,503);assert.ok((await r.text()).includes('не означает нулевое'));db.transaction=original;
  console.log('Admin auth/role/status, filters, pagination, escaped content, mobile table and database failure passed');
 }finally{if(browser)await browser.close();await new Promise(r=>server.close(r))}
})().catch(e=>{console.error(e);process.exitCode=1});
