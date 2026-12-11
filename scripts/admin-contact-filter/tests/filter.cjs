const assert=require('node:assert/strict'),path=require('node:path');
const root=path.resolve(__dirname,'..'),fixture=path.join(root,'fixture');
const ejs=require(path.join(fixture,'node_modules/ejs'));
const {DataSource,EntitySchema}=require(path.join(fixture,'node_modules/typeorm'));
const {parseContactFilter,applyContactFilter,HAS_USER_CONTACTS_SQL}=require(path.join(fixture,'dist/api/users/user-contact-filter.js'));
const {parseUserSearch,applyUserSearch,userSearchPagination,USER_SEARCH_ROLES}=require(path.join(fixture,'dist/api/users/user-search.js'));
(async()=>{
 for(const value of [undefined,'','yes','no'])assert.equal(parseContactFilter(value),value??'');
 for(const value of ['all','yes OR TRUE',[],['yes'],{},null,1,true])assert.throws(()=>parseUserSearch({contacts:value}));
 const filters=parseUserSearch({search:'  Анна   Иванова ',role:'2',contacts:'no'});
 assert.deepEqual(filters,{search:'Анна Иванова',role:'2',contacts:'no'});
 const user=new EntitySchema({name:'User',tableName:'user',columns:{id:{type:'uuid',primary:true},role:{type:Number},name:{type:String},surname:{type:String},email:{type:String},companyName:{type:String,name:'company_name'}}});
 const db=new DataSource({type:'postgres',entities:[user]});await db.buildMetadatas();
 for(const value of ['yes','no','']){
  const builder=db.getRepository('User').createQueryBuilder('user');
  applyUserSearch(builder,{...filters,contacts:value});const [sql,params]=builder.getQueryAndParameters();
  assert(sql.includes('"user"."role" = $'));assert(params.includes(2));assert(params.includes('%Анна%'));assert(params.includes('%Иванова%'));
  if(value){assert(sql.includes('to_jsonb("user")'));assert.equal(sql.includes('NOT ('),value==='no');assert(sql.includes("'public_max_url'"));assert(sql.includes("'public_phone'"));assert(sql.includes("'public_telegram_username'"));assert(sql.includes("'public_email'"));assert(sql.includes('lower('));assert(sql.includes('[[:space:]]'));}
  else assert(!sql.includes('to_jsonb'));
 }
 // The SQL predicates are exact complements without nullable branches.
 const calls=[];const b={andWhere(sql,p){calls.push([sql,p]);return this}};
 applyContactFilter(b,'yes');applyContactFilter(b,'no');assert.equal(calls[0][0],HAS_USER_CONTACTS_SQL);assert.equal(calls[1][0],`NOT ${calls[0][0]}`);assert(HAS_USER_CONTACTS_SQL.includes('COALESCE'));
 const page=userSearchPagination({query:{page:'99'}},21,filters);assert.equal(page.pageNumber,3);assert.equal(page.offset,20);
 const params=new URLSearchParams(page.pageQuery.slice(1));assert.equal(params.get('contacts'),'no');assert.equal(params.get('role'),'2');assert.equal(params.get('search'),'Анна Иванова');
 assert.equal(userSearchPagination({query:{}},0,filters).offset,0);
 for(const value of ['yes','no','']){
  const html=await ejs.renderFile(path.join(fixture,'src/views/partials/user-search.ejs'),{filters:{search:'',role:'',contacts:value},searchRoles:USER_SEARCH_ROLES,total:21});
  assert(html.includes('Есть контакты'));assert(html.includes('Нет контактов'));assert.equal(html.includes('Сбросить поиск'),!!value);assert(!/<input[^>]+name="page"/.test(html));
  const selected=html.match(/<option value="(yes|no)" selected>/g)||[];assert.equal(selected.length,value?1:0);if(value)assert(selected[0].includes(`value="${value}"`));
 }
 console.log('Filter validation, real TypeORM SQL generation, search/role composition, pagination and EJS selection/reset passed');
})().catch(e=>{console.error(e);process.exit(1)});
