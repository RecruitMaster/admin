const assert=require('node:assert/strict');
const {parseFilters,vacancyQuery,loadReport,reportUrl}=require('../dist/api/vacancies/report');
const {PGlite}=require(process.env.PGLITE_MODULE || '@electric-sql/pglite');
(async()=>{
 const db=new PGlite();
 await db.exec(`CREATE TABLE "user"(id uuid,name text,surname text,email text,company_name text);
 CREATE TABLE vacancy(id uuid,user_id uuid,position_name text,is_public bool,status int,created_at timestamptz,public_published_at timestamptz);
 CREATE TABLE candidate_vacancy(candidate_id uuid,vacancy_id uuid);
 CREATE TABLE external_application(id uuid,vacancy_id uuid,candidate_id uuid,submitted_at timestamptz);`);
 const id=n=>'00000000-0000-4000-8000-'+String(n).padStart(12,'0');
 const owner=id(900);await db.query('INSERT INTO "user" VALUES($1,$2,$3,$4,$5)',[owner,'Иван','Иванов','test@example.invalid','Компания']);
 for(let n=1;n<=35;n++)await db.query('INSERT INTO vacancy VALUES($1,$2,$3,$4,$5,$6,$7)',[id(n),owner,n===3?'100%_оператор':'Вакансия '+n,n!==2,n===4?3:n===5?2:1,'2026-11-29T21:00:00Z',n===5?null:'2026-11-29T21:00:00Z']);
 // Exclude only the exact demo UUID, never other vacancies sharing its title.
 await db.query('INSERT INTO vacancy VALUES($1,$2,$3,true,1,$4,$4)',['ed183120-9442-49ef-bd84-2ee9a9be5cd7',owner,'Менеджер по подбору персонала','2026-11-29T21:00:00Z']);
 await db.query('UPDATE vacancy SET position_name=$1 WHERE id=$2',['Менеджер по подбору персонала',id(35)]);
 const demoDb={query:async(sql,args)=>(await db.query(sql,args)).rows};
 assert.equal((await loadReport(demoDb,parseFilters({q:'Менеджер по подбору персонала'}))).total,0);
 assert.equal((await loadReport(demoDb,parseFilters({q:'Менеджер по подбору персонала',hideDemo:'0'}))).total,2);
 assert.equal((await loadReport(demoDb,parseFilters({hideDemo:'0'}))).total,36);
 assert.equal(parseFilters({hideDemo:['0','1']}).hideDemo,'1');
 // Repeated submissions by the same candidate count once. Pending and direct-profile submissions do not count.
 for(const [n,v,c,t] of [[1,id(1),id(101),'2026-11-30T01:00Z'],[2,id(1),id(101),'2026-11-30T02:00Z'],[3,id(1),id(102),null],[4,null,id(103),'2026-11-30T02:00Z'],[5,id(1),null,'2026-11-30T03:00Z']])await db.query('INSERT INTO external_application VALUES($1,$2,$3,$4)',[id(n+1000),v,c,t]);
 await db.query('INSERT INTO candidate_vacancy VALUES($1,$2),($3,$2),($4,$2)',[id(101),id(1),id(102),id(104)]);
 const adapter={query:async(sql,args)=>(await db.query(sql,args)).rows};
 let r=await loadReport(adapter,parseFilters({sort:'responses'}));
 assert.equal(r.total,34);assert.equal(r.rows.length,30);assert.equal(r.rows[0].id,id(1));
 assert.equal(r.rows[0].respondents,1);assert.equal(r.rows[0].unlinked,1);assert.equal(r.rows[0].in_pipeline,3);assert.equal(r.rows[0].without_response,2);
 assert.equal(new Date(r.rows[0].last_response).toISOString(),'2026-11-30T03:00:00.000Z');
 r=await loadReport(adapter,parseFilters({sort:'fewest',page:'2'}));assert.equal(r.rows.length,4);
 for(const [status,total] of [['public',31],['private',1],['draft',1],['archived',1]])assert.equal((await loadReport(adapter,parseFilters({status}))).total,total);
 assert.equal((await loadReport(adapter,parseFilters({from:'2026-11-30',to:'2026-11-30'}))).total,34);
 assert.equal((await loadReport(adapter,parseFilters({to:'2026-11-29'}))).total,0);
 assert.equal((await loadReport(adapter,parseFilters({q:'100%_'}))).total,1);
 assert.equal((await loadReport(adapter,parseFilters({q:'Иванов Иван'}))).total,34);
 assert.equal((await loadReport(adapter,parseFilters({q:"' OR true --"}))).total,0);
 for(const f of [{page:'0'},{page:['1','2']},{sort:'__proto__'},{sort:'id;DROP TABLE vacancy'},{from:'2026-02-30'},{from:'2026-12-01',to:'2026-11-01'},{status:'unknown'}])assert.throws(()=>parseFilters(f));
 const url=reportUrl(parseFilters({q:'Иван',sort:'fewest'}),2);assert.ok(url.includes('page=2'));assert.ok(url.includes('sort=fewest'));
 await db.close();console.log('PostgreSQL report: duplicates, drafts, zero responses, filters, Moscow dates, pagination and injection checks passed');
})().catch(e=>{console.error(e);process.exitCode=1});
