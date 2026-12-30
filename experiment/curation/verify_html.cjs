const fs=require('node:fs'), path=require('node:path'), assert=require('node:assert/strict')
const {pathToFileURL}=require('node:url')
const {chromium}=require(require.resolve('@playwright/test',{paths:[process.env.JUDGE_PLAYWRIGHT_ROOT]}))
const root=path.join(__dirname,'..')
;(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:process.env.JUDGE_CHROMIUM})
 try{
 const page=await browser.newPage({viewport:{width:1360,height:905}})
 const uri=pathToFileURL(path.join(root,'index.html')).href
 const errors=[]
 page.on('pageerror',e=>{console.error(e);errors.push(String(e))})
 page.on('console',e=>{if(e.type()==='error')console.error(e.text().slice(0,250))})
 new (require('vm').Script)(fs.readFileSync(path.join(root,'index.html'),'utf8').split('<script>')[1].split('</script>')[0])
 page.on('request',r=>{if(r.url().startsWith('http'))errors.push("unexpected request")})
 const imgs=()=>page.locator('article img').evaluateAll(async all=>{await Promise.all(all.map(a=>a.decode()));return all.filter(n=>n.naturalWidth>0&&n.naturalHeight>0).length})
 await page.goto(uri);assert.equal(await imgs(),60);assert.equal(await page.locator("article").count(),30)
 await page.screenshot({path:path.join(root,'prep','page.png')})
 await page.locator('#R001 button').first().click();await page.click('#swap');assert.match(await page.innerText('#caption'),/G0/);await page.click('#scale');await page.click('#close')
 await page.locator('#R001 summary').first().click();assert.match(await page.locator('#R001 pre').innerText(),/\.subckt/)
 for (const [key,n] of [['R',3],['X',4]]){
   await page.click('[data-page='+key+']');assert.equal(await imgs(),key==='R'?60:40)
   for(let i=0;i<10;i++){await page.selectOption('#cat',String(i));assert.equal(await page.locator('article').count(),n)}
 }
 await page.click('#reset');await page.fill('#keyword','X010');assert.equal(await imgs(),1)
 await page.click('[data-page=M]');assert.equal(await page.locator('article').count(),0)
 assert.equal(await page.locator('#balance tr').count(),10)
 assert.equal(await page.locator('#nearby tr').count(),30)
 assert.match(await page.innerText('#coverage'),/86\.9%/)
 await page.locator('#method summary').first().click()
 await page.locator('#balance').scrollIntoViewIfNeeded()
 await page.locator('#method').screenshot({path:path.join(root,'prep','distribution.png')})
 for(const [label,range] of [['X','5–20'],['R','5–19'],['T','7–17']])
   assert.equal(await page.innerText('#size-'+label),range)
 await page.goto(uri+'?verify#R027');assert.equal(await imgs(),2);assert.equal(await page.locator('#R027').count(),1)
 assert.match(await page.innerText('#R027'),/19 个器件/)
 for(const id of ['X004','X006','X010']){
  await page.goto(uri+'?verify='+id+'#'+id);assert.equal(await imgs(),1)
  assert.match(await page.innerText('#'+id),/20 个器件/)
 }
 await page.goto(uri+'?view#groups')
 assert.equal(await page.locator('#method').isVisible(),true)
 await page.setViewportSize({width:390,height:840})
 assert(await page.evaluate(()=>document.body.scrollWidth<=innerWidth))
 assert.deepEqual(errors,[])
 console.log('PASS. Offline images 100, 20 filtered subsets, SPICE, switch and zoom, mobile width, named entry.')
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
