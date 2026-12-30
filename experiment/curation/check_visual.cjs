const fs=require('node:fs'),path=require('node:path'),zlib=require('node:zlib')
const {chromium}=require(require.resolve('@playwright/test',{paths:[process.env.JUDGE_PLAYWRIGHT_ROOT]}))
const root=path.join(__dirname,'..')
const base=path.join(root,process.argv[2]||'baseline-v2')
;(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:process.env.JUDGE_CHROMIUM})
 try{
 const page=await browser.newPage({viewport:{width:1560,height:1250}})
 const data=JSON.parse(fs.readFileSync(path.join(base,'baseline.json'),'utf8'))
 for(let n=0;n<30;n+=10){
 const cells=[]
 for(const row of data.slice(n,n+10)){
    const q=JSON.parse(zlib.gunzipSync(fs.readFileSync(path.join(base,row.id+'.json.gz'))))
    const gt=fs.readFileSync(path.join(root,'panel/owner/references',row.id+'.svg')).toString("base64")
    cells.push('<article><h5>'+row.id+' · '+row.devices+' devices · '+row.length+' / '+row.crossings+' / '+row.bends+'</h5><img src="data:image/svg+xml;base64,'+gt+'"><img src="data:image/svg+xml;base64,'+(q.proof?.image||'')+'"></article>')
 }
 await page.setContent('<style>body{margin:0;display:grid;grid-template-columns:repeat(2,780px)}*{box-sizing:border-box}article{height:250px;padding:5px;border:1px solid #ccc}h5{height:19px;margin:0 0 2px;color:#136;font:14px Arial}img{width:50%;height:214px;object-fit:contain}</style>'+cells.join(''))
 await page.locator("img").evaluateAll(imgs=>Promise.all(imgs.map(x=>x.decode())))
 await page.screenshot({path:path.join(root,'prep','batch'+n+'.png')})
 }
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
