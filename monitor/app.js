'use strict';
const $ = s => document.querySelector(s);
const initial=JSON.parse($('#snapshot').textContent), live=!initial;
const tabs=['home','trend','metrics','rounds'];
let data, tab=tabs.includes(location.hash.slice(1))?location.hash.slice(1):'home';
let formalJudge='', metricJudge='', metricKey='', detailId='', which='', homeshot='R001', filter='all', fixed=true, keepFollow=true;
let imageToken=0, scale=1, reloading=false, outstanding=false, pictures=new Map();
const fmt=(x,d=2)=>Number.isFinite(x)?x.toLocaleString('zh-CN',{maximumFractionDigits:d}):'—';
const pc=x=>Number.isFinite(x)?fmt(100*x,1)+'%':'—';
const E=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const tag=(s,c='')=>'<span class="tag '+c+'">'+E(s)+'</span>';
const fact=(s,v)=>'<div class="fact"><span>'+E(s)+'</span><b>'+E(v)+'</b></div>';
const factCard=(label,v,txt,unit='')=>'<div class="box kpi"><span>'+E(label)+'</span><strong>'+E(v)+'<span class="unit">'+E(unit)+'</span></strong><small>'+E(txt)+'</small></div>';
const heading=(title,caption,actions='')=>'<section class="title"><div><h1>'+E(title)+'</h1><p>'+E(caption)+'</p></div><div class="row">'+actions+'</div></section>';
const opt=(v,t,selected)=>'<option value="'+E(v)+'"'+(v===selected?' selected':'')+'>'+E(t)+'</option>';
const button=(act,title,cls='')=>'<button data-act="'+E(act)+'" class="'+cls+'">'+E(title)+'</button>';
const dates=t=>t?new Date(t).toLocaleString('zh-CN',{hour12:false}):'—';
const localRun=id=>data.runs.find(x=>x.id===id);
const ver=id=>data.versions.find(x=>x.id===id);
const titleRun=r=>r.id==='G0'?'第 0 轮':r.axis==='judge'?'裁判'+(r.scope==='pilot'?'先导':'复查'):r.scope==='pilot'?'算法先导':r.phase==='closed'&&r.outcome!=='stopped'?'正式第 '+r.at+' 轮':'正式算法';
const phase={work:'执行中',closed:'已结束',screened:'筛查完毕',reading:'独立盲评',decision:'等待判定',paused:'已暂停','judge-proposal':'等待裁判提案','targeted-GT':'研读参考图','human-calibration':'等待人工校准','algorithm-pilot':'等待算法先导'};
const decision={baseline:'冻结起点',promoted:'已晋级',candidate:'暂存候补',inconclusive:'证据不足',rejected:'未通过',pilot:'先导结束',stopped:'中止'};
Object.assign(phase,{'judge-compare':'等待结算','judge-notes':'记录观察'});
Object.assign(decision,{observing:'候补观察',trial:'试用中',retained:'持平保留',waiting:'继续观察',rollback:'已回退'});
const judgeReason={invalid_alternate:'对照公式在新图上无法计算',insufficient_pairs:'可比较的新图对不足',
  judge_runtime_error:'生效公式无法给新成品打分，算法试验中止且不计轮次',basis_changed:'被比较的公式已回退，原比较作废',
  higher_agreement:'新版与盲评一致率更高',lower_agreement:'新版与盲评一致率更低',
  equal_agreement:'同题一致率相同，持平晋级',no_valid_pairs:'本周期无有效图对，保留原裁判',
  equal_after_trial:'试用后仍持平，保留但不计作胜出',tie_with_losses:'持平，但出现原来答对、现在答错的情况',
  simpler_formula:'持平且公式更简洁',measured_effect:'持平且新指标有参考依据并实际影响评分',
  no_new_evidence:'持平，未验证新增能力或简化效果'};
const optionNames={discover:'发现',correct:'修正',weight:'调整',simplify:'精简',redesign:'重构',keep:'沿用'};
const statusText=r=>r.rollback!=null?'已回退':decision[r.outcome||r.status]||phase[r.phase]||'进行中';
const outcome=r=>tag(statusText(r),r.rollback!=null?'warn':({promoted:'good',rejected:'warn',stopped:'warn',inconclusive:'warn',baseline:'blue'}[r.outcome||r.status]||''));
const side=v=>({A:'上一版',B:'提案版',T:'相当',U:'无法判断',split:'分歧'}[v]||'未判定');
const dirs={lower:'越低越好',higher:'越高越好',neutral:'方向未指定'};
const labels={length:'线长',crossings:'交叉',bends:'折角',seconds:'耗时',cost:'代价'};
const rawKeys=['length','crossings','bends','seconds'];
const value=(p,common=fixed)=>p?.[common?'common':'mean'];
const sample=(p,common=fixed)=>p?.[common?'commonN':'n'];
function diff(a,b,unit=''){
  if(!Number.isFinite(a)||!Number.isFinite(b))return '—';
  const d=b-a;return (d>0?'+':'')+fmt(d)+unit;
}
function legend(){return '<div class="legend"><span><i class="line"></i>每轮结束时保留</span><span><i class="line alt"></i>该轮提案</span></div>'}
function versionSelect(id,key){
 return '<label>重算公式 <select id="'+id+'">'+[...data.versions].reverse().map(v=>opt(v.id,v.id+' · '+(v.id===data.meta.current.judge.basis?'当前生效':statusText(v)),key)).join('')+'</select></label>';
}
function mode(){
 return '<label>统计范围 <select id="mode">'+opt('fixed','同一批有效图',fixed?'fixed':'all')+opt('all','各轮有效图',fixed?'fixed':'all')+'</select></label>';
}
function jump(id,txt){return '<button data-round="'+E(id)+'" class="subtle">'+E(txt||id)+'</button>'}
function codeBox(title,code,open=false){return '<details '+(open?'open':'')+'><summary>'+E(title)+'</summary><pre>'+E(code||'无变化')+'</pre></details>'}
function placeholder(message){return '<div class="empty">'+E(message)+'</div>'}
function table(head,body,cls=''){
 return '<div class="scroll '+cls+'"><table><thead><tr>'+head.map(x=>'<th>'+E(x)+'</th>').join('')+'</tr></thead><tbody>'+body+'</tbody></table></div>';
}
function runTable(runs){
 return table(['研究记录','内容','采用裁判','成功 / 已跑','线长总计','总交叉','总折角','盲评胜率','结论'],runs.map(r=>{
 const t=r.b, n=r.axis==='judge';
 return '<tr><td>'+jump(r.id,titleRun(r)+' · '+r.id)+'</td><td style="text-align:left;white-space:normal;min-width:165px;max-width:380px">'+E(r.goal)+'</td><td>'+E(r.judge)+'</td><td>'+(t?t.ok+' / '+t.n:n?'—':r.done+' 已提交')+'</td><td>'+fmt(t?.length)+'</td><td>'+fmt(t?.crossings)+'</td><td>'+fmt(t?.bends)+'</td><td>'+(n?'—':pc(r.vote?.win_rate))+'</td><td>'+outcome(r)+'</td></tr>';
 }).join(''));
}
function progress(){
 let m=data.meta, r=localRun(m.active), anchor=m.next_review;
 let stages=['先导','正式回归','盲评','裁判复查','人工校准'];
 let current=m.status==='human-calibration'?4:m.status==='reading'?2:r?.axis==='judge'||['targeted-GT','judge-proposal','judge-notes','judge-compare'].includes(m.status)?3:r?.scope==='full'?1:0;
 let html='<div class="bar"><h2>当前进度</h2>'+tag(phase[m.status]||m.status,'good')+'</div><div class="stages">'+stages.map((s,i)=>'<span class="'+(i===current?'focus':'')+'">'+s+'</span>').join('')+'</div>';
 if(r){
   html+='<div class="bar"><b>'+jump(r.id,r.id+' · '+titleRun(r))+'</b><small>开始于 '+dates(r.started)+'</small></div><p class="text">'+E(r.goal)+'</p>';
   if(r.count)html+='<div class="step"><i style="width:'+(100*r.done/r.count)+'%"></i></div><small>'+r.done+' / '+r.count+' 张已写入账本</small>';
   else html+=m.judge_cycle?'<div class="sub">正在核查公式与历史记录。登记后共用算法盲评。</div>':'<div class="sub">独立验证已登记 '+r.reserved+' 组，其中有效 '+r.valid+' 组</div>';
   if(m.status==='reading')html+='<div class="sub">已收 '+r.receipts+' / '+r.expected+' 份回执，已封卷 '+r.seats+' / 3 席。结束后开放本轮复盘。</div>';
   if(data.pauseRequested)html+='<p class="hint">已请求暂停，等待当前步骤结束。'+E(data.pauseRequested)+'</p>';
   if(m.status==='paused'&&r.last_pause)html+='<p class="hint">'+E(r.last_pause)+'</p>';
 }else{
   const action={'targeted-GT':'已到裁判复查点，等待登记要研究的分歧。','judge-proposal':'已登记参考图，等待提交裁判方案。','human-calibration':'已到人工校准点，等待真实问卷。','algorithm-pilot':m.formal||m.pilots?'等待下一次先导实验。':'已核验第 0 轮的 30 张成品。尚未提出第一个算法方案。'};
   Object.assign(action,{'targeted-GT':'研读探索集中的人工参考图，复查分歧或主动提出问题。',
     'judge-compare':'判定已完成的正式轮，继续运行即可恢复。','judge-notes':'正在比较两版公式。本轮只登记观察。'});
   html+='<p>'+E(action[m.status]||'暂无在途任务。')+'</p>';
   if(data.runs.length>1){let last=data.runs.at(-1);html+='<div class="row sep">最近一次 '+jump(last.id,titleRun(last)+' · '+last.id)+outcome(last)+'</div>'}
 }
 const examined=m.judge_cycle?.reviewed??data.runs.filter(r=>r.axis==='judge'&&r.scope==='full'&&r.phase==='closed'&&r.outcome!=='stopped').length;
 html+='<div class="sep bar"><span>正式算法轮 <b>'+m.formal+'</b>　裁判复查 <b>'+examined+'</b>　人工校准 <b>'+data.human+'</b></span><span class="muted">复查后累计误判 '+anchor.mistakes+' / 5</span></div>';
 if(m.rules){
   const q=m.rules;
   html+='<div class="pills sep">'+tag('先导已测试 '+q.pilot_covered+' / '+q.pilot_total)+tag('正式回归至少改变 '+q.min_changed+' / '+q.families)+'<small>'+E(q.version)+(q.effective_after==null?' · 从起点生效':' · 第 '+q.effective_after+' 轮后生效')+'</small></div>';
 }
 return html;
}
function home(){
 const m=data.meta, a=m.current.algorithm.basis,j=m.current.judge.basis, now=localRun(a), t=now.b, base=data.runs[0].b;
 const next=(data.human+1)*m.human_every, review=m.next_review, algos=data.runs.filter(r=>r.axis==='algorithm'&&r.scope==='full'&&r.outcome==='promoted');
 let h=heading('实验总览','第 '+m.formal+' 轮完成 · '+m.pilots+' 次先导登记 · 最近写入 '+dates(data.updated),button('go-trend','查看算法趋势 →','primary'));
 h+='<div class="grid kpis">'+factCard('当前生成算法',a,'正式晋级 '+algos.length+' 次，含后续回退')+factCard('当前量化裁判',j,'已评估 '+(data.versions.length-1)+' 份裁判提案')+factCard('当前版本成功出图',t.ok+' / '+t.n,'回归样例 · '+pc(t.ok/t.n))+factCard('当前版本平均耗时',fmt(t.seconds/t.n,3),'原始计时合计 '+fmt(t.seconds)+' 秒','秒 / 图')+'</div>';
 h+='<div class="grid wide"><section class="box">'+progress()+'</section><section class="box"><div class="bar"><h2>复查计划</h2>'+tag('只读观察')+'</div>'+fact('裁判复查',review.error_trigger||review.periodic?'已到复查点':'第 '+review.next_round+' 轮或累计 5 项误判')+fact('人工校准','第 '+next+' 轮后')+fact('探索图已研读',data.read+' / 40')+(m.judge_cycle?fact('裁判验证',m.judge_cycle.source==='X+R'?'本周期先导和正式盲评':'共用正式轮盲评'):fact('独立验证家族已用',m.independent_used+' / 192'))+'</section></div>';
 if(m.judge_cycle)h+=judgeOverview(m.judge_cycle);
 h+='<section class="box block"><div class="bar"><h2>当前成品与人工参考</h2><div class="row"><small>30 张固定回归 · 点击图片放大</small>'+casePicker(now,homeshot)+'</div></div>';
 h+='<div class="pills" style="margin-top:8px">'+rawKeys.slice(0,3).map(k=>tag('总'+labels[k]+' '+fmt(t[k])+(a==='G0'?'':'  ('+diff(base[k],t[k])+')'))).join('')+'<small>'+(a==='G0'?'冻结基线 · 全集总量':'括号为相对 G0 的总量变化')+'</small></div>';
 h+=viewer(now,homeshot,true)+'</section>';
 h+='<div class="box block"><div class="bar"><h2>最新记录</h2>'+button('go-rounds','全部复盘 →','subtle')+'</div>'+runTable(data.runs.slice(-6).reverse())+'</div>';
 return h;
}
function casePicker(r,key){
 const rows=r.rows||[],idx=rows.findIndex(x=>x.key===key);
 return '<div class="switch"><button data-act="back" aria-label="上一张" '+(idx<=0?'disabled':'')+'>‹</button><select id="case" aria-label="电路编号">'+rows.map(x=>opt(x.key,x.key+' · '+x.devices+' 个器件'+(x.b.status==='ok'?'':' · 失败'),key)).join('')+'</select><button data-act="next" aria-label="下一张" '+(idx===rows.length-1?'disabled':'')+'>›</button></div>';
}
function viewer(r,key,overview=false){
 let row=r.rows?.find(x=>x.key===key);
 if(!row)return '';
 let types=[['gt','人工参考 GT']];
 if(r.id!=='G0'&&!overview)types.push(['a','上一版 · '+r.before]);
 types.push(['b',(overview?'当前版本 · ':r.id==='G0'?'冻结基线 · ':'本轮提案 · ')+r.id]);
 return '<div class="imgs" id="pics" data-img="'+r.id+'/'+row.key+'" style="--cols:'+types.length+'">'+types.map(([k,t])=>{
   let f=row[k],txt=!f?row.key:f.status==='ok'?'线长 '+fmt(f.length)+'　交叉 '+f.crossings+'　折角 '+f.bends:'未出图';
   return '<figure><figcaption><b>'+E(t)+'</b><span>'+E(txt)+'</span></figcaption><div data-side="'+k+'">'+placeholder(f&&f.status!=='ok'?f.status+' '+(f.message||''):'读取图像…')+'</div></figure>';
 }).join('')+'</div>';
}
async function images(){
 const box=$('#pics'), token=++imageToken;
 if(!box)return;
 const key=box.dataset.img;
 let items;
 try{
  if(!live){
    let refs=data.images.refs[key]; items=Object.fromEntries(Object.entries(refs).map(([k,v])=>[k,data.images.pool[v]]));
  }else{
    items=pictures.get(key);
    if(!items){items=await fetchJSON('images/'+key); if(pictures.size>=6)pictures.delete(pictures.keys().next().value);pictures.set(key,items)}
  }
  if(token!==imageToken)return;
  for(const [k,src] of Object.entries(items)){
    let part=box.querySelector('[data-side="'+k+'"]'); if(!part)continue;
    const img=new Image(), b=document.createElement('button');
    img.alt=key+' · '+part.parentElement.querySelector('b').textContent;
    img.src='data:image/svg+xml;base64,'+src;
    img.onerror=()=>part.replaceChildren('原图无法显示，请检查文件。');
    b.dataset.act='zoom'; b.title='点击放大'; b.append(img);part.replaceChildren(b);
  }
 }catch(err){if(token===imageToken)box.textContent='图片不可用 · '+err.message}
}
let exportsSVG=[];
function chart(title,values,description,opts={}){
 const W=550,H=188,left=67,right=W-22,top=16,bottom=151;
 let series=values.map(a=>a.map(x=>opts.bare?x:value(x)));
 let ns=series.flat().filter(Number.isFinite), latest=series.map(a=>a.at(-1));
 const human=x=>opts.percent?pc(x):fmt(x,opts.precision??3);
 let lo=opts.percent?0:Math.min(...ns),hi=opts.percent?1:Math.max(...ns);
 if(!ns.length)return '<section class="box chart"><h2>'+E(title)+'</h2>'+placeholder(opts.empty||'暂无适用的数据。')+'<small>'+E(description)+'</small></section>';
 if(lo===hi){const pad=Math.abs(lo)*.1||.5;lo-=pad;hi+=pad;if(lo<0&&ns.every(x=>x>=0))lo=0}
 const count=series[0].length, X=n=>count===1?(left+right)/2:left+(right-left)*n/(count-1),Y=y=>bottom-(y-lo)/(hi-lo)*(bottom-top);
 const defs=['#007869','#5268b1'],names=opts.names||['每轮保留','本轮提案'];
 let svg='<svg xmlns="http://www.w3.org/2000/svg" role="img" aria-label="'+E(title)+'" viewBox="0 0 '+W+' '+H+'" font-size="12" font-family="Segoe UI,Microsoft YaHei,sans-serif" fill="#547079">';
 for(let i=0;i<=3;i++){
   let y=lo+(hi-lo)*i/3,h=Y(y);
   svg+='<path stroke="#dde6e7" d="M'+left+' '+h+' H'+right+'"/><text x="'+(left-9)+'" y="'+(h+4)+'" text-anchor="end">'+E(opts.percent?Math.round(100*y)+'%':fmt(y,(hi-lo)<.05?4:2))+'</text>';
 }
 const stride=Math.ceil(count/10);
 for(let n=0;n<count;n++){
  if(n!==count-1&&(n%stride||(count-1-n<stride&&n>0)))continue;
  svg+='<text x="'+X(n)+'" y="174" text-anchor="middle">'+E(opts.x?.[n]??n)+'</text>';
 }
 if(opts.birth!=null&&opts.birth<count&&opts.birth>0){
  const x=X(opts.birth);
  svg+='<path stroke="#b8802e" stroke-dasharray="3,4" d="M'+x+' '+top+' V'+bottom+'"/><text x="'+(x>445?x-4:x+4)+'" text-anchor="'+(x>445?'end':'start')+'" y="11" fill="#996616">提出</text>';
 }
 for(let idx=series.length-1;idx>=0;idx--){
  let points=series[idx],d='',gap=true,marks='';
  points.forEach((v,n)=>{
    if(!Number.isFinite(v)){gap=true;return}
    let x=X(n),y=Y(v);
    d+=(gap?'M':'L')+x+' '+y+' ';gap=false;
    let rid=opts.runs?.[n]||data.points[n]?.attempt||'G0';
    let tt='第 '+(opts.x?.[n]??n)+' 轮 · '+rid+'　'+series.map((a,i)=>names[i]+' '+human(a[n])+(opts.bare?'':'（'+sample(values[i][n])+' 张）')).join('　');
    marks+='<circle class="point" data-round="'+E(rid)+'" tabindex="0" cx="'+x+'" cy="'+y+'" r="'+(idx?5.3:3.6)+'" stroke="'+defs[idx]+'" stroke-width="1.6" fill="'+(idx?'white':defs[idx])+'"><title>'+E(tt)+'</title></circle>';
  });
  svg+='<path stroke="'+defs[idx]+'" stroke-width="'+(idx?1.9:2.5)+'" '+(idx?'stroke-dasharray="5 4"':'')+' fill="none" d="'+d+'"/>'+marks;
 }
 svg+='</svg>';
 const id=exportsSVG.push({title,svg,description,names:names.slice(0,values.length)})-1;
 let text=names.slice(0,series.length).map((name,i)=>'<span>'+E(name)+' '+human(latest[i])+(opts.bare?'':' · '+sample(values[i].at(-1))+' 张')+'</span>').join('');
 return '<section class="box chart"><div class="bar"><h2>'+E(title)+'</h2><button class="mini subtle" data-svg="'+id+'">下载 SVG</button></div><div class="sub">'+E(description)+'</div><div class="graph">'+svg+'</div><div class="foot">'+text+'</div></section>';
}
function curve(title,pair,key,desc,birth){
 return chart(title,[pair.kept[key],pair.attempt[key]],desc,{birth});
}
function trend(){
 let v=ver(formalJudge), points=data.points;
 let h=heading('算法趋势','横轴为已结束的正式算法轮。第 0 轮是冻结的 G0，先导与裁判复查单独记录。',button('csv','导出数据 CSV','primary'));
 h+='<section class="box block"><div class="bar">'+legend()+'<div class="row">'+versionSelect('fJudge',v.id)+mode()+'</div></div>';
 h+='<p class="sub" style="margin-bottom:0">'+(points.length===1?'目前只有一个实测起点，首轮正式实验结束后开始连线。':'悬停查看数值，点击数据点复盘。')+' 每条曲线的同批范围取该指标在所有保留版和提案版均有实测值的样例交集。未出图或不适用不计为零。</p></section>';
 let stats=points.map(p=>localRun(p.attempt));
 h+='<div class="grid">'+curve('固定起点评分 · E0',ver('E0').curves,'cost','每图原始代价的均值 · 越低越好');
 if(v.id!=='E0')h+=curve('统一回算 · '+v.id,v.curves,'cost','对所有历史成品用同一版裁判重算 · 越低越好',v.at);
 h+=chart('盲评胜率',[stats.map(r=>r.vote?.win_rate)],'每题按多数票计一次，提案胜数 ÷ 有明确胜负的图对数。',{percent:true,bare:true,names:['提案胜率'],empty:'还没有产生明确胜负的正式盲评。'});
 for(const k of rawKeys)h+=curve('平均'+labels[k],data.raw,k,k==='seconds'?'秒 / 成功图 · 使用原始单图耗时，不重复运行':'每张成功图的'+labels[k]+'均值 · 不单独决定晋级');
 h+=chart('成功出图率',['kept','attempt'].map(side=>points.map(p=>{let r=localRun(p[side]);return r.b.ok/r.count})),'已成功出图的样例数 ÷ 全部 30 张回归样例',{percent:true,bare:true});
 h+=chart('盲评与量化裁判的一致率',[stats.map(r=>r.vote?.comparison?.current?.agreement)],'使用当轮裁判及当轮盲评题，跨轮样本会变化。',{percent:true,bare:true,names:['意见一致率'],empty:'暂无可比较的正式盲评。'});
 h+='</div><section class="box block"><div class="bar"><h2>每轮变更与判定</h2><small>盲评以有胜负的图对为分母，平局和未决另列。</small></div>';
 h+=table(['正式轮','提案','实验假设','保留版','当轮裁判','胜 / 负','平 / 未决','胜率','结论'],points.map(p=>{
  let r=localRun(p.attempt),c=r.vote?.counts;
  return '<tr><td>'+p.n+'</td><td>'+jump(r.id)+'</td><td style="white-space:normal;text-align:left;max-width:470px;min-width:175px">'+E(r.goal)+'</td><td>'+E(p.kept)+'</td><td>'+E(p.judge)+'</td><td>'+(c?(c.B||0)+' / '+(c.A||0):'—')+'</td><td>'+(c?(c.T||0)+' / '+((c.U||0)+(c.split||0)):'—')+'</td><td>'+pc(r.vote?.win_rate)+'</td><td>'+outcome(r)+'</td></tr>';
 }).join(''),'smalltable')+'</section>';
 return h;
}
function judgeOverview(c){
 const a=c.active, last=c.last;
 let h='<section id="parallel" class="box block"><div class="bar"><h2>裁判对比</h2>'+tag('当前生效　'+c.official,'good')+'</div>';
 if(a){
   h+='<div class="bar"><p>'+E(a.mode==='trial'?'新版试用中，旧版用于回退':'候补观察中，旧版决定算法评分')+'</p>'+jump(a.proposal,'查看公式与依据 →')+'</div>';
   h+=scoreFacts(a);
 }else{
   h+='<p class="sub">暂无候补。每次最多两版公式共用三位评审的答案。登记之后的新图对才参与比较。</p>';
 }
 if(last){
   h+='<div class="bar sep"><span>第 '+last.at+' 轮后　'+jump(last.proposal)+tag(decision[last.outcome])+'</span><span>'+E(judgeReason[last.reason])+'</span></div>';
   if(last.source==='X+R')h+=scoreFacts(last);
 }
 if(c.source==='X+R')h+='<p class="sub">每次复查结算一次。领先或持平即晋级，落后或没有有效题则保留原裁判。下个周期重新计分。</p>';
 if(c.last_fault)h+='<p class="hint">最近一次评分异常发生于 '+jump(c.last_fault.round)+'。当时恢复至 '+E(c.last_fault.restore)+'，该试验未计入正式轮数。</p>';
 return h+'</section>';
}
function scoreFacts(a){
 const ratio=(rate,n)=>pc(rate)+' ('+n+'/'+a.compared+')';
 const cycle=a.source==='X+R';
 return (a.retrospective?'<p class="sub">升级回算 · 用登记时冻结的候选公式补算本期先导判断。旧版结算与原始投票保留。</p>':'')+
   (cycle?fact('有效图对 '+a.compared,'先导 '+a.pilot_pairs+' · 正式 '+a.formal_pairs):fact('有效拓扑 / 最少需要',a.compared+' / '+a.minimum))+
   fact('旧版 '+a.old+' · 新版 '+a.new,a.compared?ratio(a.old_rate,a.old_hits)+' → '+ratio(a.new_rate,a.new_hits):'无有效图对')+
   fact('纠正 / 新增未命中',a.corrected+' / '+a.broken)+
   '<small>共 '+a.ballots+' 组。重复 '+a.repeats+'，平局或未决 '+a.unclear+(cycle?'':'，由较新图对取代 '+a.superseded)+'，计算异常 '+a.invalid+'。</small>';
}
function scoreSource(a){
 if(a.source!=='X+R')return a.mode==='trial'?'旧版试用':'旧版正式拓扑';
 return (a.retrospective?'升级回算 · ':'')+'先导 '+a.pilot_pairs+' · 正式 '+a.formal_pairs;
}
function comparisonTable(list){
 return table(['正式轮后','旧版','新版','计分依据','有效题','旧版一致率','新版一致率','纠正 / 损失','结论','原因'],
   list.map(a=>'<tr><td>'+a.at+'</td><td>'+E(a.old)+'</td><td>'+jump(a.new)+'</td><td>'+E(scoreSource(a))+'</td><td>'+a.compared+'</td><td>'+pc(a.old_rate)+'</td><td>'+pc(a.new_rate)+'</td><td>'+a.corrected+' / '+a.broken+'</td><td>'+outcome(a)+'</td><td>'+E(judgeReason[a.reason])+'</td></tr>').join(''),'smalltable');
}
function judgeScreen(r){
 if(r.decisions){
   const a=data.meta.judge_cycle?.active, base=r.screen?.recent;
   const at=r.adopted==null?'尚未启用':'第 '+r.adopted+' 轮后';
   let h='<div class="bar"><h2>公式比较记录</h2>'+outcome(r)+'</div>'+fact('首次生效',at);
   if(base)h+=fact('历史答对数 · 旧 → 新',base.old+' → '+base.new+' / '+base.n);
   if(r.screen?.size)h+=fact('公式语法节点 · 旧 → 新',r.screen.size.join(' → '));
   if(r.notes?.choice)h+=fact('本次选择',optionNames[r.notes.choice])+fact('依据',r.notes.support.join('、'));
   if(r.notes?.metric)h+=fact('申报的新能力',r.notes.metric);
   if(a?.proposal===r.id)h+='<div class="sep">'+scoreFacts(a)+'</div>';
   for(const q of r.decisions){
     h+='<div class="sep bar"><b>第 '+q.at+' 轮后</b>'+outcome(q)+'</div>'+scoreFacts(q)+'<p class="text">'+E(judgeReason[q.reason])+'</p>';
   }
   return h+'<p class="sub">登记前的历史数据只用于诊断。持平晋级不代表准确率提高。</p>';
 }
 let q=r.vote?.comparison;
 return '<div class="bar"><h2>该裁判的验收证据</h2>'+outcome(r)+'</div>'+fact('历史分歧复查 · 净收益',fmt(r.screen?.net_gain))+
 fact(r.rules==='p90-rules-v2'?'主比较 · 每类最近一次明确胜负':'主比较 · 每类首次盲评',fmt(r.screen?.primary_families))+
 fact('独立验证 · 有效 / 登记',fmt(r.valid)+' / '+fmt(r.reserved))+fact('新旧均表态且有胜负的题数',fmt(q?.common))+
 fact('纠正 / 新增误判',fmt(q?.corrected)+' / '+fmt(q?.broken))+fact('独立验证一致率 · 旧 → 新',pc(q?.current?.agreement)+' → '+pc(q?.proposed?.agreement))+'<p class="sub">仅展示汇总。未进入独立验证、没有适用题时显示横线。</p>';
}
function metrics(){
 let v=ver(metricJudge), r=localRun(v.id);
 let field=v.fields.find(f=>f.key===metricKey)||v.fields.find(f=>f.kind==='named')||v.fields[0];
 metricKey=field.key;
 let h=heading('裁判与新指标','在同一批历史图上重算各个版本。回算结果仅供研究，不更改过去的晋级结论。',versionSelect('mJudge',v.id)+button('metricCSV','导出逐图 CSV'));
 if(data.comparisons?.length)h+='<section class="box block"><div class="bar"><h2>周期盲评一致率</h2>'+button('judgeCSV','导出比较 CSV')+'</div><p class="sub">本周期内每对先导或正式改图只计一次。两版使用相同分母，盲评有胜负而裁判同分计为未命中。旧版记录按当时的正式拓扑口径展示。</p>'+comparisonTable(data.comparisons)+'</section>';
 if(data.observationOnly?.length)h+='<details class="box block"><summary>仅记录观察的复查 · '+data.observationOnly.length+' 次</summary>'+data.observationOnly.map(r=>'<p class="text">第 '+r.after+' 轮后　'+E(r.pattern)+'<br>'+E(r.gap)+'<br>'+E(r.change)+'</p>').join('')+'</details>';
 let types={score:'返回值',named:'显式指标',auto:'中间变量',term:'表达式'};
 let changes={added:'首次出现或恢复',changed:'定义有变化',same:'直接表达式沿用'};
 h+='<div class="grid detail"><aside class="box"><div class="bar"><h2>'+E(v.id)+' 的计算项</h2>'+tag(v.fields.length+' 项')+'</div><div class="list">'+v.fields.map(f=>'<button class="'+(f.key===field.key?'selected':'')+'" data-field="'+E(f.key)+'"><div class="bar"><b>'+E(f.label)+'</b>'+tag(types[f.kind],f.kind==='named'?'good':'')+'</div><small>'+E(f.key)+' · '+dirs[f.direction]+'</small></button>').join('')+'</div>';
 h+='<p class="sub">变量与子表达式只用作诊断，不能自动认定为独立评价维度。</p></aside><div>';
 h+='<div class="box block"><div class="bar"><h2>'+E(field.label)+' · '+E(field.key)+'</h2><div class="row">'+tag(dirs[field.direction],'good')+tag(field.unit||'未标单位')+'</div></div><p class="sub">首次记录 '+E(field.introduced)+'　首次采用 '+E(field.firstKept||'暂无')+'　'+E(changes[field.change])+(field.mask?'　适用条件 '+E(field.mask)+' > 0':'')+'</p><pre>'+E(field.expr)+'</pre>';
 if(v.id==='E0')h+='<div class="hint">初始代价 =（信号线长 ÷ 150 ＋ 交叉数 ＋ 折角数）÷ max(1, 非供电连接数)。先按图计算，再对回归图取平均。</div>';
 if(v.warnings.length||v.removed.length||Object.keys(v.errors).length)h+='<p class="hint">'+E(v.warnings.join(' · '))+(v.removed.length?' 本版不再列出 '+E(v.removed.join('、')):'')+' 历史回算异常 '+Object.keys(v.errors).length+' 张。</p>';
 h+='<div class="sep">'+codeBox('查看完整公式和上下游变量 · '+v.sha.slice(0,12),v.code)+(v.id==='E0'?'':codeBox('相对 '+r.before+' 的变更',r.diff))+'</div></div>';
 h+='<section class="box block"><div class="bar">'+legend()+mode()+'</div><p class="sub">横轴为正式算法轮。标记之前的数值来自事后回算，不代表当时使用了这个指标。</p></section>';
 h+=curve(field.label+' · '+v.id+' 同版回算',v.curves,field.key,'有效样例均值 · 不适用或计算失败的图不参与均值',v.at);
 h+='</div></div>';
 h+='<div class="grid"><div class="box"><h2>裁判版本沿革</h2><div class="list">'+[...data.versions].reverse().map(u=>'<button class="'+(u.id===v.id?'selected':'')+'" data-ver="'+u.id+'"><div class="bar"><b>'+u.id+' · 第 '+u.at+' 轮后</b>'+outcome(u)+'</div><small>'+E(u.id==='E0'?'冻结的起点评价公式':localRun(u.id).goal)+'</small></button>').join('')+'</div></div>';
 h+='<div class="box">'+(v.id==='E0'?'<h2>新指标如何进入看板</h2><p class="sub">裁判提案结束后，看板自动读取公式和标注，并用新公式回算第 0 轮以来保留的正式图和未晋级提案。可以选择未通过的版本做分析。</p>'+fact('当前有效裁判',data.meta.current.judge.basis)+fact('已关闭的裁判提案',data.versions.length-1):judgeScreen(r)+jump(r.id,'查看复查依据与判定 →'))+'</div></div>';
 h+='<section class="box block"><div class="bar"><h2>逐图变化 · '+E(field.label)+'</h2><small>仅比较 '+v.id+' 下的成品，本表不使用其他版本分数。</small></div>';
 const last=data.points.at(-1), vals=data.scores[v.id];
 h+=table(['回归图','冻结 G0','末轮提案 '+last.attempt,'末轮保留 '+last.kept,'保留版变化','可用性'],data.runs[0].rows.map(row=>{
  const points=['G0',last.attempt,last.kept].map(rid=>vals[rid]?.[row.key]?.[field.key]);
  return '<tr data-key="'+row.key+'" data-to="'+last.attempt+'"><td>'+row.key+'</td>'+points.map(x=>'<td>'+fmt(x,4)+'</td>').join('')+'<td>'+diff(points[0],points[2])+'</td><td>'+(points.every(Number.isFinite)?tag('可比较','good'):tag('存在缺失'))+'</td></tr>';
 }).join(''),'smalltable')+'</section>';
 if(Object.keys(v.errors).length)h+=codeBox('无法回算的样例与原因',Object.entries(v.errors).map(([k,s])=>k+'　'+s).join('\n'));
 return h;
}
const reasonText={
  incomplete_or_invalid_delivery:'成品缺失或验收未通过',no_changed_drawing:'没有改变成品',too_few_changed_families:'有效变化的拓扑家族太少',
  low_decision_coverage:'量化裁判表态不足',too_many_adverse_families:'出现退步的家族过多',weak_family_evidence:'家族层面的收益证据不足',
  negative_cohort:'分组结果退步',negative_size_band:'规模分层退步',runtime_regression:'运行时间退步',low_visual_win_rate:'胜率未达标',
  no_decisive_pairs:'没有明确胜负',development_gain_too_small:'历史复查净收益不足',reader_disagreement:'评审有较大分歧',
  too_many_unresolved:'未决图对过多',lost_historical_engineer_preference:'历史工程师偏好表现退步',reduced_coverage:'覆盖率下降',
  preference_regression:'偏好符合度退步',more_forced_ties:'出现更多强制平局'
};
function reasons(r){
 if(r.id==='G0')return 'G0 与 E0 是固定比较起点，不参与晋级。';
 if(r.phase!=='closed')return '本次记录尚未结束。显示已提交进度，图对、席位意见及票数在结束后开放。';
 if(r.fault)return judgeReason.judge_runtime_error+'。'+r.fault.key+'　'+r.fault.failed+' → '+r.fault.restore;
 if(r.rollback==='basis_changed')return judgeReason.basis_changed;
 if(r.rollback!=null)return '曾经启用，后来已回退。'+(judgeReason[r.rollback]||r.rollback);
 if(r.decisions?.length)return judgeReason[r.decisions.at(-1).reason];
 if(r.outcome==='observing')return '等待新图对验证。只有正式生效的裁判参与算法判定。';
 if(r.scope==='pilot'&&r.canExpand)return '达到扩展条件，可申请全量验证。先导不会直接替换正式版本。';
 if(r.reasons?.length)return r.reasons.map(x=>{let label=reasonText[String(x).split('.')[0]];return label?label+'（'+x+'）':x}).join(' · ');
 if(r.outcome==='promoted')return '通过本轮协议的晋级检查，已记录为当时保留版本。';
 if(r.scope==='pilot')return '先导不直接替换正式版本。是否进入全量回归由控制器判定。';
 return '本轮结束，未替换上一版。';
}
function detailImages(r){
 if(!r.rows?.length)return placeholder('本轮无已提交的图对。');
 let row=r.rows.find(x=>x.key===which)||r.rows.find(x=>x.vote&&x.vote.target!==x.decision)||r.rows.find(x=>x.same===false)||r.rows[0];
 which=row.key;
 let h='<section class="box block" id="example"><div class="bar"><h2>图纸复核</h2>'+casePicker(r,which)+'</div>'+viewer(r,which);
 if(row.a){
  h+='<div class="pills sep">'+rawKeys.map(k=>tag(labels[k]+' '+diff(row.a[k],row.b[k],k==='seconds'?' s':''))).join('')+tag(row.same?'画法相同':row.same===false?'画法变化':'未成对')+'</div>';
  h+='<div class="bar sep"><h3>当轮裁判 '+r.judge+' · '+(row.decision?'偏好'+side(row.decision):row.delta===0?'同分':'无可用判定')+'</h3><span class="muted">上一版代价 − 提案代价　'+fmt(row.delta,5)+'</span></div>';
  if(row.vote){
   if(row.parallel)h+=row.parallel.error?'<p class="hint">对照公式未算出结果。</p>':fact('两版判断 · '+r.parallel.old+' → '+r.parallel.proposal,
     side(row.parallel.old)+' → '+side(row.parallel.new));
   h+='<div class="sub">独立盲评 · '+side(row.vote.target)+'。以下已将各席位的左右随机顺序还原。</div>';
   for(const seat of row.vote.seats)h+='<div class="reason"><b>评审 '+E(seat.seat)+'</b>'+tag(side(seat.vote),seat.vote==='B'?'good':'')+'<p>'+E(seat.reason)+'</p></div>';
  }else h+='<p class="sub">该图没有已归档的独立意见，不按平局处理。</p>';
 }
 h+='</section><section class="box block"><h2>逐图明细</h2><p class="sub">点击一行切换到对应电路。数值按上一版 → 本轮提案排列。</p>';
 h+=table(['电路','器件','线长','交叉','折角','秒','量化','盲评','出图'],r.rows.map(x=>'<tr data-key="'+x.key+'" class="'+(x.key===which?'pick':'')+'"><td>'+x.key+'</td><td>'+x.devices+'</td>'+rawKeys.map(k=>'<td>'+(x.a?fmt(x.a[k],3)+' → ':'')+fmt(x.b[k],3)+'</td>').join('')+'<td>'+(x.decision?side(x.decision):x.delta===0?'相当':'—')+'</td><td>'+(x.vote?side(x.vote.target):'—')+'</td><td>'+tag(x.b.status==='ok'?'通过':x.b.status,x.b.status==='ok'?'good':'warn')+'</td></tr>').join(''),'smalltable');
 return h+'</section>';
}
function rounds(){
 let filtered=data.runs.filter(r=>filter==='all'||(filter==='judge'?r.axis==='judge':r.axis==='algorithm'&&r.scope===filter)).reverse();
 let r=filtered.find(x=>x.id===detailId)||filtered[0];
 let h=heading('逐轮复盘','R 编号是登记流水号，先导、正式算法与裁判复查共用编号。', '<label>显示 <select id="filter">'+Object.entries({all:'全部记录',pilot:'算法先导',full:'正式算法',judge:'裁判试验'}).map(([k,v])=>opt(k,v,filter)).join('')+'</select></label>'+button('latest',keepFollow?'跟随最新记录':'回到最新记录',keepFollow?'primary':''));
 if(!r)return h+placeholder('该类别目前没有记录。');
 detailId=r.id;
 h+='<div class="grid detail"><aside class="box"><div class="bar"><h2>实验记录</h2>'+tag(filtered.length+' 项')+'</div><div class="list">'+filtered.map(x=>'<button data-round="'+x.id+'" class="'+(x===r?'selected':'')+'"><span class="bar"><b>'+x.id+'</b>'+outcome(x)+'</span><small>'+titleRun(x)+'</small></button>').join('')+'</div></aside><div>';
 h+='<section class="box block"><div class="bar"><h2>'+titleRun(r)+' · '+r.id+'</h2>'+outcome(r)+'</div><p class="sub">'+dates(r.started)+(r.finished?' — '+dates(r.finished):' 起')+'　'+(r.pilot?'由 '+r.pilot+' 扩展 · ':'')+'版本 '+E(r.sha.slice(0,12))+'</p><p class="text">'+E(r.goal)+'</p>';
 h+='<div class="pills sep">'+tag('上一版 '+r.before)+tag('当时采用 '+r.judge,'blue')+(r.kept?tag('结束时保留 '+r.kept,'good'):tag('已提交 '+r.done+' / '+r.count))+'</div><div class="hint">'+E(reasons(r))+'</div>';
 if(r.rules)h+=fact('本次登记规则',E(r.rules));
 if(r.firstVisits!=null)h+=fact('先导首次测试 / 实际处理',r.firstVisits+' / '+r.done);
 if(r.requiredFamilies!=null)h+=fact('成品有变化的电路 / 最低要求',fmt(r.changedFamilies)+' / '+r.requiredFamilies);
 if(r.phase==='closed'&&r.id!=='G0'&&r.axis==='algorithm'){
  if(r.vote){let c=r.vote.counts;h+='<div class="sep bar"><h3>盲评胜率 '+pc(r.vote.win_rate)+'</h3><span>标准 ≥ '+pc(r.vote.required_share)+'</span></div>'+fact('提案胜 / 上一版胜 / 相当 / 未决',(c.B||0)+' / '+(c.A||0)+' / '+(c.T||0)+' / '+((c.U||0)+(c.split||0)))+fact('量化裁判与盲评相反',fmt(r.vote.miss)+' 题')}
  else h+='<p class="sub">没有完整盲评汇总。</p>';
  h+=fact('成功出图 / 实际处理',r.b.ok+' / '+r.b.n)+fact('总线长 · 总交叉 · 总折角',rawKeys.slice(0,3).map(k=>fmt(r.a[k])+' → '+fmt(r.b[k])).join('　·　'));
 }
 h+='<div class="sep">'+(r.id==='G0'?'':codeBox('查看相对 '+r.before+' 的代码改动',r.diff))+codeBox('查看登记程序',r.code)+'</div></section>';
 if(r.phase==='closed'&&r.axis==='algorithm')h+=detailImages(r);
 if(r.axis==='judge'&&r.phase==='closed'){
  h+='<section class="box block">'+judgeScreen(r)+'<button data-ver="'+r.id+'">查看公式及历史回算 →</button></section>';
  if(r.notes){
    h+='<section class="box"><h2>本轮参考图研读</h2>';
    for(let [k,s] of [['gap','发现的缺口'],['pattern','共同规律'],['change','评价调整'],['counterexample','可推翻假设的反例']])if(r.notes[k])h+='<div class="sep"><b>'+s+'</b><p class="text">'+E(r.notes[k])+'</p></div>';
    for(let [k,s] of Object.entries(r.notes.options||{}))h+='<p class="text"><b>'+E(optionNames[k])+'　</b>'+E(s)+'</p>';
    for(let [key,txt] of Object.entries(r.notes.observations||{}))h+='<div class="reason"><b>'+E(key)+'</b><p>'+E(txt)+'</p></div>';
    h+='</section>';
  }
 }
 return h+'</div></div>';
}
function download(text,name,type){
 let a=document.createElement('a'), url=URL.createObjectURL(new Blob([text],{type}));
 a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),3000);
}
function downloadSVG(n){
 let c=exportsSVG[n],x='';if(!c)return;
 x='<svg xmlns="http://www.w3.org/2000/svg" width="1100" height="580" viewBox="0 0 550 290" font-family="Segoe UI,Microsoft YaHei,sans-serif" fill="#163f43"><rect width="550" height="290" fill="white"/><text x="16" y="25" font-size="16" font-weight="600">'+E(c.title)+'</text><text x="16" y="46" font-size="11">'+E(c.description)+'</text><g transform="translate(0 57)">'+c.svg.replace('viewBox="0 0 550 188"','width="550" height="188" viewBox="0 0 550 188"')+'</g>';
 x+='<text x="275" y="250" font-size="12" text-anchor="middle">正式算法轮次</text>';
 c.names.forEach((s,i)=>{let l=15+i*150;x+='<path d="M'+l+' 271 h20" stroke="'+(i?'#5268b1':'#007869')+'" stroke-width="2" '+(i?'stroke-dasharray="4 3"':'')+'/><text x="'+(l+25)+'" y="275" font-size="11">'+E(s)+'</text>'});
 x+='<text x="535" y="275" font-size="10" text-anchor="end">'+E(data.meta.journal.slice(0,12))+'</text></svg>';
 download(x,'P90-'+c.title.replace(/[\\/:*?"<>|]/g,'_')+'.svg','image/svg+xml');
}
function csvCell(v){
 let x=v==null?'':String(v);if(typeof v==='string'&&/^\s*[-=+@]/.test(x))x="'"+x;
 return '"'+x.replace(/"/g,'""')+'"';
}
function judgeCSV(){
 const rows=[['账本','公式登记','观察阶段','开始轮后','复查轮后','旧版','新版','计分口径','先导有效图对','正式有效图对','有效题','原始图对','重复','平局或未决','被新图取代','不可计算','旧版命中','新版命中','旧版一致率','新版一致率','纠正','新增未命中','新指标实测生效','结论','原因','图对指纹']];
 for(const a of data.comparisons)rows.push([data.meta.journal,a.proposal,a.mode,a.since,a.at,a.old,a.new,scoreSource(a),a.pilot_pairs??'',a.formal_pairs??'',a.compared,a.ballots,a.repeats,a.unclear,a.superseded,a.invalid,a.old_hits,a.new_hits,a.old_rate,a.new_rate,a.corrected,a.broken,a.effects,decision[a.outcome],judgeReason[a.reason],a.pairs]);
 download('\ufeff'+rows.map(row=>row.map(csvCell).join(',')).join('\r\n'),'P90-裁判对比.csv','text/csv;charset=utf-8');
}
function csv(detail){
 let lines=[], key=detail?metricJudge:formalJudge,v=ver(key);
 if(detail){
   lines.push(['账本','正式轮','提案','序列','算法','公式','公式SHA','电路','变量','计算项','类别','方向','单位','值','缺失或错误','直接表达式']);
   for(let p of data.points)for(let s of ['attempt','kept'])for(let item of data.runs[0].rows)for(let f of v.fields){
    let id=p[s],caseId=item.key, value=data.scores[key][id]?.[caseId]?.[f.key];
    lines.push([data.meta.journal,p.n,p.attempt,s,id,key,v.sha,caseId,f.key,f.label,f.kind,f.direction,f.unit,value,
       value!=null?'':v.errors[id+'/'+caseId]||'缺失或不适用',f.expr]);
   }
 }else{
   lines.push(['账本','正式轮','提案','结论','实验假设','当轮裁判','保留算法','序列','算法','指标','公式版本','公式SHA','均值','有效张数','共同样本均值','共同张数','成功','总数','胜','负','平','未决','提案胜率']);
   for(let p of data.points)for(let s of ['attempt','kept']){
     const r=localRun(p.attempt),b=localRun(p[s]).b, v0=ver('E0'), c=r.vote?.counts, attempt=s==='attempt';
     let cols=rawKeys.map(k=>[k,'','',data.raw[s][k][p.n]]);
     for(let f of key==='E0'?[v0]:[v0,v])cols.push(['cost',f.id,f.sha,f.curves[s].cost[p.n]]);
     for(let [metric,id,sha,q] of cols)lines.push([data.meta.journal,p.n,r.id,statusText(r),r.goal,p.judge,r.kept,s,p[s],metric,id,sha,q.mean,q.n,q.common,q.commonN,b.ok,b.n,...(attempt&&c?[c.B||0,c.A||0,c.T||0,(c.U||0)+(c.split||0),r.vote.win_rate]:[null,null,null,null,null])]);
   }
 }
 download('\ufeff'+lines.map(row=>row.map(csvCell).join(',')).join('\r\n'),'P90-'+(detail?'指标明细-':'迭代趋势-')+key+'.csv','text/csv;charset=utf-8');
}
function render(){
 if(!data)return;
 exportsSVG=[];
 $('#name').textContent=data.name;
 document.title=data.name+' · P90';
 document.querySelectorAll('nav button').forEach(b=>b.setAttribute('aria-current',String(b.dataset.tab===tab)));
 if(!ver(formalJudge))formalJudge=data.meta.current.judge.basis;
 if(!ver(metricJudge))metricJudge=data.meta.current.judge.basis;
 const disclosures=Array.from(document.querySelectorAll('details[open] summary')).map(x=>x.textContent);
 const pos=$('.list')?.scrollTop;
 $('#app').innerHTML=({home,trend,metrics,rounds})[tab]();
 if(pos&&$('.list'))$('.list').scrollTop=pos;
 document.querySelectorAll('details summary').forEach(s=>{if(disclosures.includes(s.textContent))s.parentElement.open=true});
 $('#footer').innerHTML='<div class="bar"><span>'+E(data.meta.profile+' · '+data.meta.protocol+' · '+data.meta.judge)+'　研究者专用 · 不向提案者或评审分享</span><span>记录 '+data.events+'　账本 <code>'+E(data.meta.journal.slice(0,16))+'</code></span></div>';
 images();
}
function go(t){
 if(!tabs.includes(t)||!data)return;
 if(t!==tab){tab=t;history.replaceState(null,'','#'+t);window.scrollTo(0,0)}
 render();
}
function setRound(id,key=''){
 detailId=id;filter='all';keepFollow=false;which=key;go('rounds');
 if(key)$('#example')?.scrollIntoView();
}
function zoom(n){
 scale=Math.max(1,Math.min(n,8));
 $('#canvas img').style.width=$('#canvas img').style.height=scale*100+'%';
}
document.addEventListener('click',e=>{
 if(!data)return;
 let el=e.target.closest('button,[data-key],[data-round]');
 if(!el||el.disabled)return;
 let a=el.dataset;
 if(a.tab)return go(a.tab);
 if(a.round)return setRound(a.round);
 if(a.key)return setRound(a.to||detailId,a.key);
 if(a.ver){metricJudge=a.ver;metricKey='';go('metrics');window.scrollTo(0,0);return}
 if(a.field){metricKey=a.field;render();return}
 if(a.svg!=null)return downloadSVG(+a.svg);
 switch(a.act){
  case 'go-trend':go('trend');break;
  case 'go-rounds':go('rounds');break;
  case 'csv':csv(false);break;
  case 'metricCSV':csv(true);break;
  case 'judgeCSV':judgeCSV();break;
  case 'back':case 'next':{
    const sel=$('#case');sel.selectedIndex+=(a.act==='back'?-1:1);
    sel.dispatchEvent(new Event('change',{bubbles:true}));break}
  case 'latest':keepFollow=true;filter='all';detailId=data.runs.at(-1).id;which='';render();break;
  case 'zoom':{
    let img=el.querySelector('img'); $('#caption').textContent=img.alt;
    $('#canvas img').src=img.src;zoom(1);$('#zoom').showModal();break}
  case 'minus':zoom(scale/1.45);break;
  case 'plus':zoom(scale*1.45);break;
  case 'reset':zoom(1);break;
  case 'close':$('#zoom').close();break;
 }
});
document.addEventListener('change',e=>{
 const q=e.target,v=q.value;
 switch(q.id){
 case 'fJudge':formalJudge=v;break;
 case 'mJudge':metricJudge=v;metricKey='';break;
 case 'filter':filter=v;detailId=which='';keepFollow=false;break;
 case 'mode':fixed=v==='fixed';break;
 case 'case':if(tab==='home')homeshot=v;else{which=v;keepFollow=false}break;
 default:return;
 }
 render();
});
document.addEventListener('keydown',e=>{
 if($('#zoom').open)return;
 if(e.key==='Enter'&&e.target.dataset.round){setRound(e.target.dataset.round);return}
 if(!$('#case')||['SELECT','INPUT','TEXTAREA'].includes(e.target.tagName))return;
 if(e.key==='ArrowLeft')$('[data-act="back"]')?.click();
 if(e.key==='ArrowRight')$('[data-act="next"]')?.click();
});
async function fetchJSON(route){
 let res=await fetch(route,{cache:'no-store'}), d=await res.json();
 if(!res.ok)throw new Error(d.error||res.status);
 return d;
}
function signal(s,cls=''){
 $('#signal').textContent=s;$('#signal').className=cls;
}
async function load(){
 if(reloading){outstanding=true;return}
 reloading=true;
 try{
   let d=live?await fetchJSON('data'):initial;
   if(!data||formalJudge===data.meta.current.judge.basis)formalJudge=d.meta.current.judge.basis;
   if(!data||metricJudge===data.meta.current.judge.basis)metricJudge=d.meta.current.judge.basis;
   if(keepFollow)detailId=d.runs.at(-1).id;
   data=d;render();$('#alert').hidden=true;
   signal(live?'实时同步':'离线快照',live?'live':'');
 }catch(e){
   $('#alert').hidden=false;$('#alert').textContent='未能读取最新记录，保留最后一次显示。'+e.message;signal('读取失败','bad');
 }finally{
   reloading=false;
   if(outstanding){outstanding=false;load()}
 }
}
$('#reload').onclick=()=>live?load():location.reload();
if(live){
 const sse=new EventSource('events');
 sse.onmessage=event=>{if(!data||event.data!==data.meta.journal+(data.pauseRequested?'.pause':''))load();else signal('实时同步','live')};
 sse.onerror=()=>signal('连接中断','bad');
 window.addEventListener('pagehide',()=>sse.close());
 window.addEventListener('pageshow',event=>{if(event.persisted)location.reload()});
}else $('#reload').hidden=true;
load();
