'use strict'
const $=q=>document.querySelector(q), all=q=>[...document.querySelectorAll(q)]
const main=$('main'), dialog=$('dialog'), tools=$('#tools'), tip=$('#tip')
const token=$('meta[name=token]').content,tab=crypto.randomUUID()
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const url=s=>{try{let u=new URL(s);return ['https:','http:'].includes(u.protocol)?esc(u.href):''}catch{return ''}}
const btn=(a,t,id='',c='')=>`<button type="button" data-a="${a}" data-id="${esc(id)}" class="${c}">${esc(t)}</button>`
const field=(name,v='',type='text')=>`<input name="${esc(name)}" type="${type}" value="${esc(v)}">`
const opts=(values,v)=>values.map(x=>`<option ${x===v?'selected':''}>${esc(x)}</option>`).join('')
const select=(k,values,v)=>`<select aria-label="${esc(k)}" name="${esc(k)}">${opts(values,v)}</select>`
const label=(k,s)=>`<label>${esc(k)}${s}</label>`
const external=(s,t)=>url(s)?`<a href="${url(s)}" target="_blank" rel="noopener noreferrer">${esc(t)} ↗</a>`:''
const stamp=s=>(s||'').slice(0,16).replace('T',' ')
const now=()=>new Date(Date.now()+28800000).toISOString().slice(0,19)+'+08:00'
const pages=['新闻导航','新闻档案','新闻回顾','回收站','设置']
let state, page=0, current=null, prefs=JSON.parse(localStorage.prefs||'{"size":19,"line":2,"width":760}'), filters={}, ids=null, sequence=0, limit=60, timer
const row=id=>state.rows.find(r=>r.id===id)
function toast(s){clearTimeout(timer);$('#toast').hidden=false;$('#toast').textContent=s;timer=setTimeout(()=>$('#toast').hidden=true,3600)}
function fail(e){if(dialog.open)$('#err').textContent=e.message;else toast(e.message)}
async function api(action,args={}){
 const res=await fetch('/api',{method:'POST',body:JSON.stringify({action,token,tab,...args})})
 if(!res.headers.get('content-type')?.includes('json'))throw Error('连接已失效，请刷新页面')
 const data=await res.json()
 if(!res.ok)throw Error(data.error)
 return data
}
function modal(title,html,save,caption='保存'){
 dialog.innerHTML=`<form><div class="spread"><h2>${esc(title)}</h2>${btn('close','关闭')}</div>${html}<p class="danger" id="err"></p>${save?`<button class="primary">${caption}</button>`:''}</form>`
 dialog.showModal()
 dialog.scrollTop=0
 dialog.querySelector('form').onsubmit=async e=>{
   e.preventDefault()
   if(!save)return
   e.submitter.disabled=true
   try{await save(Object.fromEntries(new FormData(e.target)),e.target);dialog.close()}catch(err){fail(err)}finally{e.submitter.disabled=false}
 }
}
function theme(){document.documentElement.classList.toggle('dark',!!prefs.dark);localStorage.prefs=JSON.stringify(prefs)}
$('#theme').onclick=()=>{prefs.dark=!prefs.dark;theme()}
theme()
async function update(r,patch){
 const v=await api('update',{id:r.id,rev:r.rev,patch})
 Object.assign(r,v,{short:v.body.length<80})
 return r
}
window.addEventListener('focus',async()=>{
 if(page!==1||current||dialog.open||document.activeElement?.matches('input,textarea,select'))return
 const old=state
 try{const v=await api('scan');if(old===state&&page===1&&!current&&!dialog.open){state=v;await refresh()}}catch(e){fail(e)}
})
function go(n){
 page=n;current=null;ids=null;sequence++;limit=60;filters={}
 render();scrollTo(0,0)
}
function render(){
 tools.hidden=tip.hidden=true
 $('nav').innerHTML=pages.map((p,i)=>btn('page',p,i,i===page?'on':'')).join('')
 if(current)return reader()
 if(page===0)return navigation()
 if(page===4)return settings()
 list()
}
let channel=0,navQuery='',subgroup=''
const sections=['市场强相关','市场低相关','国家和地区']
function inSection(s){return channel===0?s.tier!=='低':s.tier==='低'}
function navGroup(s){return channel===2?s.region||'未分区':s.group}
function matchesSite(s,q){
 return [s.name,s.url,s.group,s.region,s.alias].join(' ').toLowerCase().includes(q.trim().toLowerCase())
}
function navigation(){
 const names=[...new Set(state.sites.filter(inSection).map(navGroup))]
 if(channel===2)names.sort((a,b)=>a.localeCompare(b,'zh-CN'))
 if(!names.includes(subgroup))subgroup=''
 main.innerHTML=`<div class="spread"><h1>新闻导航</h1>${btn('manage','管理网站')}</div>
 <div class="muted">在新闻页按 Ctrl + S 保存到「新闻原文」，再到新闻档案查看。　${btn('folder','打开保存目录')}</div>
 <div id="navBar"><div class="row">${sections.map((s,i)=>btn('channel',s,i,i===channel?'primary':'')).join('')}
 <input class="grow" type="search" id="findSite" value="${esc(navQuery)}" placeholder="搜索全部网站、域名、国家和地区"></div>
 <div class="row" id="subgroups">${channel===2?select('regionFilter',['全部国家和地区',...names],subgroup):['',...names].map(n=>btn('subgroup',n||'全部',n,n===subgroup?'activeGroup':'')).join('')}<small id="navCount"></small></div></div>
 <div id="navBody"></div>`
 $('#findSite').oninput=e=>{navQuery=e.target.value;showSites()}
 const region=$('[name=regionFilter]')
 if(region)region.onchange=()=>{subgroup=region.selectedIndex?region.value:'';showSites()}
 showSites()
}
function showSites(){
 const q=navQuery.trim()
 const list=state.sites.filter(s=>url(s.url)&&(q?matchesSite(s,q):inSection(s)&&(!subgroup||navGroup(s)===subgroup)))
 const regional=channel===2&&!q
 const group=(name,sites)=>`${name?`<h3>${esc(name)}　<small>${sites.length}</small></h3>`:""}<div class="sites${regional?" regional":""}">${sites.map(s=>`<a class="site" href="${url(s.url)}" target="_blank" rel="noreferrer"><span>↗</span>${regional?`<b>${esc(navGroup(s))}</b>`:""}${esc(s.name)}<small>${esc(channel===2&&!q?s.group:s.region)} · ${esc(new URL(s.url).hostname)}</small></a>`).join('')}</div>`
 const pinned=state.sites.filter(s=>s.pin&&url(s.url)&&inSection(s))
 const groups=Object.entries(Object.groupBy(list,s=>q?(s.tier==='低'?sections[1]:sections[0])+' / '+s.group:navGroup(s)))
 if(channel===2&&!q)groups.sort(([a],[b])=>a.localeCompare(b,'zh-CN'))
 $('#subgroups').hidden=!!q
 $('#navCount').textContent=list.length+' 个入口'+(channel===2?' · 仅列市场低相关来源':'')
 $('#navBody').innerHTML=(q?`<p>跨分类搜索 · ${list.length} 个匹配　${btn('channel','清除搜索',channel)}</p>`:pinned.length&&!subgroup?group('常用',pinned):'')+(regional?group('',groups.flatMap(([,sites])=>sites)):groups.map(([n,s])=>group(n,s)).join(''))+(list.length?'':'<p class="empty">没有匹配的网站</p>')
}
function manage(){
 const line=s=>`<div class="panel"><div class="row">${select('tier',['高','低'],s.tier)}${field('region',s.region)}${field('group',s.group)}${field('name',s.name)}</div><div class="row"><input type="hidden" name="alias" value="${esc(s.alias)}"><input class="grow" type="url" name="url" value="${esc(s.url)}" placeholder="https://"><label><input name="pin" type="checkbox" ${s.pin?'checked':''}>置顶</label>${btn('up','↑')}${btn('down','↓')}${btn('remove','移除')}</div></div>`
 modal('管理网站',`<div id="navEdit"><small>依次为市场相关性、国家或地区、分类、网站名称。低相关网站同时按地区展示。</small><div class="row"><input type="search" class="grow" id="searchEdit" placeholder="查找要修改的网站">${btn('newsite','＋ 网站')}<button class="primary">保存</button></div></div><div id="sites">${state.sites.map(line).join('')}</div>`,async()=>{
  const value=all('#sites .panel').map(p=>Object.fromEntries([...p.querySelectorAll('input,select')].map(e=>[e.name,e.type==='checkbox'?e.checked:e.value.trim()])))
  if(value.some(s=>!s.name||!s.group||!url(s.url)))throw Error('请补全分类、名称和 HTTP(S) 地址')
  state=await api('sites',{value});render()
 })
 dialog.querySelector('form > button.primary').remove()
 $('#searchEdit').oninput=e=>{
  const q=e.target.value.trim().toLowerCase()
  for(const p of all('#sites .panel'))p.hidden=![...p.querySelectorAll('input')].some(x=>x.value.toLowerCase().includes(q))
 }
 $('[data-a=newsite]').onclick=()=>{
  $('#sites').insertAdjacentHTML('beforeend',line({group:'自定义',tier:channel?'低':'高',region:channel===2?subgroup:''}))
  $('#sites .panel:last-child [name=name]').focus()
 }
}

function settings(){
 const t=state.tags
 main.innerHTML=`<h1>设置</h1><div class="panel"><h2>阅读</h2><div class="row">${[['size','字号',15,30,1],['line','行距',1.3,3,.1],['width','阅读宽度',450,1100,10]].map(([k,n,min,max,step])=>label(n,`<input type="range" min="${min}" max="${max}" step="${step}" name="${k}" value="${prefs[k]}"><output>${prefs[k]}</output>`)).join('')}</div>${btn('folder','打开新闻原文目录')}　${btn('manage','管理网站')}</div>
 <form class="panel" id="config"><h2>预设标签</h2><small>用空格分隔选项。修改仅影响今后可选的内容。</small>${Object.entries(t.choices).map(([k,v])=>label(k,field(k,v))).join('')}
 <h3>高亮颜色与含义</h3>${t.colors.map(([n,c],i)=>`<div class="row">${field('n'+i,n)}${field('c'+i,c,'color')}</div>`).join('')}<button class="primary">保存设置</button></form>`
 all('[type=range]').forEach(e=>e.oninput=()=>{e.nextElementSibling.value=prefs[e.name]=+e.value;theme()})
 $('#config').onsubmit=async e=>{
  e.preventDefault();const f=Object.fromEntries(new FormData(e.target))
  const value={choices:Object.fromEntries(Object.keys(t.choices).map(k=>[k,f[k].trim()])),colors:t.colors.map((_,i)=>[f['n'+i],f['c'+i]])}
  try{state=await api('tags',{value});toast('设置已保存')}catch(err){fail(err)}
 }
}
const choices=k=>state.tags.choices[k].split(/\s+/).filter(Boolean)
const tags=r=>[...Object.values(r.tags).flat(),r.custom,...r.effects.map(x=>[x.name,x.direction,x.level].join(' '))].filter(Boolean).map(t=>`<span class="tag">${esc(t)}</span>`).join('')
const last=r=>r.notes.map(n=>n.updated||n.created).sort().at(-1)||''
function dates(period){
 const end=new Date(state.today), start=new Date(end)
 if(period.includes('周')){
  start.setUTCDate(start.getUTCDate()-(start.getUTCDay()+6)%7-(period==='上周'?7:0))
  end.setTime(+start+6*86400000)
 }else if(period.includes('月')){
  start.setUTCDate(1)
  if(period==='上月')start.setUTCMonth(start.getUTCMonth()-1)
  end.setTime(+start);end.setUTCMonth(start.getUTCMonth()+1,0)
 }else return ['','']
 return [start,end].map(d=>d.toISOString().slice(0,10))
}
function list(){
 const review=page===2,bin=page===3, f=filters
 if(!f.period){f.period=review?'本周':'全部日期';[f.start,f.end]=dates(f.period)}
 const chooser=(k,v)=>select(k,[k,...v],f[k])
 main.innerHTML=`<div class="spread"><h1>${pages[page]}</h1>${bin?btn('empty','清空回收站','','danger'):btn('scan','扫描本地目录')}</div>
 ${bin?'<p>这里的新闻不会自动清理。永久删除后无法恢复。</p>':`<div class="panel" id="filters"><div class="row"><input class="grow" type="search" name="q" value="${esc(f.q)}" placeholder="搜索正文、标题、标签或批注">${select('order',['收藏时间','发布时间','预期影响力','最近批注'],f.order)}${btn('reverse',f.asc?'升序 ↑':'降序 ↓')}${btn('reset','重置')}</div>
 <div class="row">${select('basis',['按收藏日','按发布日'],f.basis)}${select('period',['全部日期','本周','上周','本月','上月','自定义'],f.period)}${field('start',f.start,'date')} 至 ${field('end',f.end,'date')}${review?select('group',['按产业','按新闻性质','按媒体','按影响力','时间线'],f.group):''}</div>
 <div class="row">${chooser('媒体',[...new Set(state.rows.filter(r=>!r.deleted).map(r=>r.source).filter(Boolean))])}${['影响产业','新闻性质','预期影响力','影响方向'].map(k=>chooser(k,choices(k))).join('')}${chooser('状态',['已读','未读','重点关注','有批注'])}</div></div>`}
 <div id="summary" class="muted"></div><div id="results"></div>`
 if(!bin){
  const change=e=>{
   const {name,value}=e.target;f[name]=value;limit=60
   if(name==='group'&&value==='时间线'){f.asc=true;list();return}
   if(name==='period'){[f.start,f.end]=dates(value);list();return}
   if(['start','end'].includes(name)){f.period='自定义';$('[name=period]').value=f.period}
   refresh().catch(fail)
  }
  $('#filters').onchange=change;$('[name=q]').oninput=change
 }
 refresh().catch(fail)
}
async function refresh(){
 const seq=++sequence,f=filters,bin=page===3
 const hit=f.q?new Set((await api('search',{q:f.q})).ids):null
 if(seq!==sequence||!$('#results'))return
 const key=r=>f.basis==='按发布日'?r.published:r.saved.slice(0,10)
 const data=state.rows.filter(r=>{
  if(bin)return r.deleted
  if(r.deleted||hit&&!hit.has(r.id))return false
  const date=key(r)
  if((f.start||f.end)&&!date||f.start&&date<f.start||f.end&&date>f.end)return false
  if(f.媒体&&f.媒体!=='媒体'&&f.媒体!==r.source)return false
  for(const k of ['影响产业','新闻性质','预期影响力','影响方向']){
   if(f[k]&&f[k]!==k&&![r.tags[k]].flat().includes(f[k])&&!(k==='影响方向'&&r.effects.some(x=>x.direction===f[k])))return false
  }
  return ({已读:r.read,未读:!r.read,重点关注:r.star||r.tags.关注程度==='重点关注',有批注:r.notes.length>0})[f.状态]??true
 })
 const sort=r=>bin?r.deleted:f.group==='时间线'?key(r):f.order==='发布时间'?r.published:f.order==='预期影响力'?r.tags.预期影响力||'':f.order==='最近批注'?last(r):r.saved
 data.sort((a,b)=>sort(a).localeCompare(sort(b))*(f.asc?1:-1))
 const stats=fn=>Object.entries(Object.groupBy(data.flatMap(fn).filter(Boolean),x=>x)).map(([k,v])=>esc(k)+' '+v.length).join(' · ')||'暂无'
 $('#summary').innerHTML=`共 ${data.length} 篇　${page===2?`<details><summary>来源、产业与标签分布</summary>来源　${stats(r=>r.source)}<br>产业　${stats(r=>r.tags.影响产业||[])}<br>标签　${stats(r=>[...Object.values(r.tags).flat(),r.custom])}</details>`:''}`
 const grouped=new Map()
 for(const r of data.slice(0,limit)){
  const g=page!==2?'':f.group==='时间线'?key(r):f.group==='按媒体'?r.source:f.group==='按新闻性质'?r.tags.新闻性质:f.group==='按影响力'?r.tags.预期影响力:r.tags.影响产业
  for(const name of [g].flat().length?[g].flat():['未分类']){
   const k=page===2?name||'未分类':''
   if(!grouped.has(k))grouped.set(k,[])
   grouped.get(k).push(r)
  }
 }
 $('#results').innerHTML=data.length?[...grouped].map(([n,v])=>(n?'<h3>'+esc(n)+'</h3>':'')+v.map(card).join('')).join('')+(data.length>limit?btn('more','显示更多'):''):`<div class="panel empty">${bin?'回收站为空':'没有符合条件的新闻。<br>把网页保存为 HTML 到 <code>新闻原文</code>，再扫描本地目录。'}</div>`
}
function card(r){
 const b=(a,t,c)=>btn(a,t,r.id,c)
 return `<section class="card"><div class="spread"><small>${esc(r.source||'来源待补')}　发布 ${esc(r.published||'未知')}　收藏 ${stamp(r.saved)} ${r.deleted?'　删除 '+stamp(r.deleted):''}</small>
 <div class="row">${r.deleted?b('restore','恢复')+b('purge','永久删除','danger'):b('star',r.star?'★ 重点':'☆','gold')+b('read',r.read?'已读':'未读')+b('tags','分类')+`<span data-tip="${r.id}">${b('notes','批注 '+r.notes.length)}</span>`+b('trash','删除')}</div></div>
 ${r.deleted?esc(r.title):b('view',r.title,'title '+(r.read?'seen':''))}<div>${tags(r)}${r.short?' <small>正文较短，请核实</small>':''}${r.missing?' · 文件缺失':''}${r.changed?' · 文件有变化':''}${r.draft?' · 有草稿':''}${state.rows.some(a=>a.id!==r.id&&a.hash===r.hash&&!a.deleted)?' · 内容重复':''}</div>
 ${page===2?r.notes.map(n=>`<blockquote>${stamp(n.created)}　${esc(n.quote||'全文')}<div>${esc(n.text)}</div></blockquote>`).join(''):''}</section>`
}
async function patch(r,data){
 await update(r,data)
 if(current?.id===r.id)current=r
 const y=scrollY,side=$('aside')?.scrollTop
 render();scrollTo(0,y)
 if(side&&$('aside'))$('aside').scrollTop=side
}
const noteLine=n=>`<small>${stamp(n.created)} ${n.updated?' · 修改 '+stamp(n.updated):''}</small>${n.quote?`<blockquote>${esc(n.quote)}</blockquote>`:''}<div class="pre">${esc(n.text)}</div>`
function editTags(r){
 const effect=e=>`<div class="row"><input placeholder="企业或行业" class="grow" value="${esc(e.name)}">${select('direction',['',...choices('影响方向')],e.direction)}${select('level',['',...choices('预期影响力')],e.level)}${btn('remove','×')}</div>`
 const industry=r.tags.影响产业||[]
 modal('分类与影响',Object.keys(state.tags.choices).map(k=>k==='影响产业'?`<details><summary>影响产业 · 多选　${esc(industry.join('、'))}</summary>${[...new Set([...industry,...choices(k)])].map(s=>`<label style="display:inline-block;margin-right:12px"><input name="industry" type="checkbox" value="${esc(s)}" ${industry.includes(s)?'checked':''}>${esc(s)}</label>`).join('')}</details>`:label(k,select(k,[...new Set(['',...choices(k),r.tags[k]||''])],r.tags[k]))).join('')+label('自定义标签',field('custom',r.custom))+'<h3>影响对象 · 方向 · 程度</h3><div id="effects">'+r.effects.map(effect).join('')+'</div>'+btn('effect','＋ 添加对象')+' ',async f=>{
  const tags=Object.fromEntries(Object.keys(state.tags.choices).map(k=>[k,f[k]||'']))
  tags.影响产业=all('[name=industry]:checked').map(x=>x.value)
  const effects=all('#effects .row').map(p=>({name:p.children[0].value,direction:p.children[1].value,level:p.children[2].value})).filter(e=>e.name)
  await patch(r,{tags,effects,custom:f.custom,star:tags.关注程度==='重点关注'})
 })
 $('[data-a=effect]').onclick=()=>$('#effects').insertAdjacentHTML('beforeend',effect({}))
}
function metadata(r){
 modal('修正新闻资料',label('标题',field('title',r.title))+label('来源',field('source',r.source))+label('发布日期',field('published',r.published,'date'))+label('原文网址',field('url',r.url,'url'))+label('阅读正文（不会改动网页文件）',`<textarea rows="12" name="body">${esc(r.body)}</textarea>`),async f=>{
  if(!f.title.trim())throw Error('请填写标题')
  await patch(r,Object.fromEntries(Object.entries(f).filter(([k,v])=>v!==r[k])))
 })
}
function locate(r,n){
 if(!n.quote)return -1
 const t=r.body,q=n.quote
 if(t.slice(n.start,n.start+q.length)===q)return n.start
 let i=t.indexOf(q)
 if(i<0||t.indexOf(q,i+1)<0)return i
 const ctx=n.before+q+n.after,j=t.indexOf(ctx)
 return j>=0&&j===t.lastIndexOf(ctx)?j+n.before.length:-1
}
function annotated(r){
 const spans=r.notes.filter(n=>n.quote).map(n=>({n,i:locate(r,n)})).filter(x=>x.i>=0).sort((a,b)=>a.i-b.i)
 let text='',pos=0
 for(const {n,i} of spans){
  if(i<pos)continue
  text+=esc(r.body.slice(pos,i))+`<mark data-mark="${n.id}" style="background:${color(n.color)}">${esc(n.quote)}</mark>`
  pos=i+n.quote.length
 }
 return text+esc(r.body.slice(pos))
}
const color=i=>state.tags.colors[i]?.[1]||'#ffe38d'
function notes(r){
 return (r.draft?btn('draft','继续未保存的批注',r.id):'')+r.notes.map(n=>`<div class="note" data-note="${n.id}">${noteLine(n)}${n.quote&&r.body!==undefined&&locate(r,n)<0?'<small class="danger">无法定位，请重新选择原文并关联</small>':''}<div class="row">${btn('editNote','编辑',n.id)}${btn('delNote','删除',n.id)}</div></div>`).join('')
}
let folded=false
function reader(){
 const r=current,links=state.rows.filter(a=>!a.deleted&&(r.links.includes(a.id)||a.links.includes(r.id))).sort((a,b)=>(a.published||a.saved).localeCompare(b.published||b.saved))
 main.innerHTML=`<div class="spread"><div class="row">${btn('back','‹ 返回')}${btn('meta','修正资料')}${btn('open','本地原网页')}${external(r.url,'在线原文')}</div><div class="row">${btn('tags','标签与影响',r.id)}${btn('links','关联报道')}${btn('fold',folded?'展开批注':'收起批注')}</div></div>
 <div class="reader"><article class="panel"><h1>${esc(r.title)}</h1><p class="muted">${esc(r.source)}　${esc(r.published)}　收藏于 ${stamp(r.saved)}</p>${tags(r)}
 ${r.short||r.missing||r.changed?'<p class="gold">请核对原文件，正文可能不完整或已有变动。</p>':''}
 <div id="body" style="font-size:${prefs.size}px;line-height:${prefs.line};max-width:${prefs.width}px">${annotated(r)}</div>
 ${links.length?'<h3>关联报道 · 时间线</h3>'+links.map(x=>`<div>${btn('view',(x.published||x.saved.slice(0,10))+'　'+x.title,x.id)}</div>`).join(''):''}</article>
 <aside ${folded?'hidden':''}><div class="panel"><div class="spread"><h2>批注 · ${r.notes.length}</h2>${btn('addNote','＋ 全文批注',r.id,'primary')}</div><p class="muted">选中正文可高亮、批注或复制。</p>${notes(r)}</div></aside></div>`
}
let selection=null,editing=null
function float(el,x,y){
 el.hidden=false
 el.style.left=Math.max(4,Math.min(innerWidth-el.offsetWidth-8,x))+'px'
 el.style.top=Math.max(4,Math.min(innerHeight-el.offsetHeight-8,y+10))+'px'
}
document.addEventListener('mouseup',e=>{
 if(tools.contains(e.target)||dialog.open)return
 tools.hidden=true
 const sel=getSelection(),root=$('#body')
 if(!root||sel.isCollapsed||!root.contains(sel.anchorNode)||!root.contains(sel.focusNode))return
 const range=sel.getRangeAt(0),prefix=document.createRange()
 prefix.selectNodeContents(root);prefix.setEnd(range.startContainer,range.startOffset)
 const start=prefix.toString().length,quote=range.toString(),end=start+quote.length
 if(!quote.trim())return
 selection={quote,start,before:current.body.slice(Math.max(0,start-30),start),after:current.body.slice(end,end+30)}
 const missing=current.notes.filter(n=>n.quote&&locate(current,n)<0)
 tools.innerHTML=state.tags.colors.map(([n,c],i)=>`<button class="swatch" style="background:${c}" title="高亮 · ${esc(n)}" data-a="highlight" data-id="${i}"></button>`).join('')+btn('annotate','批注')+btn('copy','复制')+missing.map(n=>btn('reanchor','重新关联 '+n.quote.slice(0,18),n.id)).join('')
 float(tools,e.clientX,e.clientY)
})
function checkSpan(r,n){
 if(!n.quote)return
 for(const old of r.notes){
  if(!old.quote||old.id===n.id)continue
  const i=locate(r,old),j=locate(r,n)
  if(i>=0&&j>=0&&j<i+old.quote.length&&i<j+n.quote.length)throw Error('选段与已有高亮重叠，请编辑原批注或另选文字')
 }
}
function showNotes(r){
 editing=r
 modal('新闻批注',btn('addNote','＋ 全文批注',r.id,'primary')+notes(r))
}
let queue=Promise.resolve()
function enqueue(fn){queue=queue.catch(()=>{}).then(fn);return queue}
function editor(r,n={}){
 if(r.draft&&r.draft.id===n.id)n=r.draft
 if(r.draft&&r.draft.id!==n.id){if(!confirm('已有草稿，是否先继续该草稿？'))return;n=r.draft}
 n={id:crypto.randomUUID(),color:0,...n}
 checkSpan(r,n)
 const existing=r.notes.some(x=>x.id===n.id)
 modal(n.quote?'划线批注':'全文批注',(n.quote?`<blockquote>${esc(n.quote)}</blockquote>${select('color',state.tags.colors.map(x=>x[0]),state.tags.colors[n.color][0])}`:'')+`<textarea name="text" style="width:100%" rows="7" placeholder="写下你的判断…">${esc(n.text)}</textarea><div class="spread"><small id="draftStatus">输入后自动保留草稿</small>${btn('discard','丢弃草稿')}</div>`,async f=>{
  const value=edited()
  if(!value.quote&&!value.text.trim())throw Error('请输入批注')
  if(existing)value.updated=now();else value.created=now()
  await enqueue(()=>patch(r,{notes:existing?r.notes.map(x=>x.id===n.id?value:x):[...r.notes,value],draft:null}))
 })
 const form=dialog.querySelector('form')
 function edited(){return {...n,text:form.elements.text.value,color:n.quote?form.elements.color.selectedIndex:0}}
 let count=0
 form.oninput=()=>{
  count++
  const status=$('#draftStatus'),draft=edited(),j=count
  status.textContent='保存中…'
  enqueue(async()=>{if(j===count){await update(r,{draft});status.textContent='草稿已保存'}}).catch(fail)
 }
 $('[data-a=discard]').onclick=async()=>{try{await enqueue(()=>patch(r,{draft:null}));dialog.close()}catch(e){fail(e)}}
 form.elements.text.focus()
}
function focusNote(id,fromMark){
 if(folded){folded=false;reader()}
 all('.focus').forEach(x=>x.classList.remove('focus'))
 for(const sel of ['mark[data-mark]','.note[data-note]']){
  const el=all(sel).find(x=>(x.dataset.mark||x.dataset.note)===id)
  if(el){el.classList.add('focus');if((el.tagName!=='MARK')===fromMark)el.scrollIntoView({block:'center'})}
 }
}
document.onmouseover=e=>{
 const el=e.target.closest('[data-tip],mark')
 if(!el||dialog.open){tip.hidden=true;return}
 const notes=el.dataset.tip?row(el.dataset.tip).notes:current.notes.filter(n=>n.id===el.dataset.mark)
 tip.textContent=notes.map(n=>stamp(n.created)+'　'+(n.text||n.quote)).join('\n\n')||'添加批注'
 float(tip,e.clientX,e.clientY)
}
window.addEventListener('scroll',()=>tools.hidden=tip.hidden=true,true)
async function act(e){
 const b=e.target.closest('[data-a]')
 if(!b){
  const m=e.target.closest('mark'),n=e.target.closest('.note')
  if(current&&!dialog.open&&getSelection().isCollapsed){
   if(m){focusNote(m.dataset.mark,true);editor(current,current.notes.find(x=>x.id===m.dataset.mark))}
   else if(n)focusNote(n.dataset.note,false)
  }
  return
 }
 const {a,id}=b.dataset,r=row(id)||current
 tip.hidden=tools.hidden=true
 if(a==='close'){await queue.catch(()=>{});dialog.close();render();return}
 if(a==='folder')return api('folder')
 if(a==='channel'){channel=+id;subgroup=navQuery='';navigation();return}
 if(a==='subgroup'){subgroup=id;navigation();return}
 if(a==='manage')return manage()
 if(a==='up'||a==='down'){
  const p=b.closest('.panel')
  if(a==='up')p.previousElementSibling?.before(p)
  else p.nextElementSibling?.after(p)
  return
 }
 if(a==='remove'){b.closest('#sites .panel,#effects .row').remove();return}
 if(a==='page'||a==='scan'){
  const n=a==='scan'?page:+id
  state=await api(n===1||n===2?'scan':'list')
  if(a==='scan'){render();toast('扫描完成')}else go(n)
  return
 }
 if(a==='reverse'){filters.asc=!filters.asc;list();return}
 if(a==='reset')return go(page)
 if(a==='more'){limit+=60;return refresh()}
 if(a==='star'){const star=!r.star;return patch(r,{star,tags:{...r.tags,关注程度:star?'重点关注':''}})}
 if(a==='read')return patch(r,{read:!r.read})
 if(a==='tags')return editTags(r)
 if(a==='notes')return showNotes(r)
 if(a==='view'){
  Object.assign(r,await api('get',{id}))
  if(!r.read)await update(r,{read:true})
  current=r;render();scrollTo(0,0);return
 }
 if(a==='back'){current=null;render();return}
 if(a==='fold'){folded=!folded;$('aside').hidden=folded;b.textContent=folded?'展开批注':'收起批注';return}
 if(a==='meta')return metadata(r)
 if(a==='open'){if(confirm('将用系统浏览器打开原网页，可能运行网页脚本或请求外部资源。继续？'))await api('open',{id:r.id});return}
 if(a==='links'){
  const others=state.rows.filter(x=>!x.deleted&&x!==r)
  return modal('关联报道',others.map(x=>`<label><input type="checkbox" name="links" value="${x.id}" ${r.links.includes(x.id)?'checked':''}> ${esc(x.title)}${x.links.includes(r.id)?' · 对方已关联':''}</label>`).join('')||'尚无其他新闻',(_,f)=>patch(r,{links:[...new FormData(f).getAll('links'),...r.links.filter(x=>row(x)?.deleted)]}))
 }
 if(a==='copy')return navigator.clipboard.writeText(selection.quote)
 if(a==='highlight'||a==='annotate'){
  const n={...selection,color:+id||0,id:crypto.randomUUID(),text:'',created:now()}
  checkSpan(r,n)
  if(a==='annotate')return editor(r,n)
  return patch(r,{notes:[...r.notes,n]})
 }
 if(a==='reanchor'){
  const n={...r.notes.find(x=>x.id===id),...selection,updated:now()}
  checkSpan(r,n)
  return patch(r,{notes:r.notes.map(x=>x.id===id?n:x)})
 }
 if(['editNote','delNote','draft','addNote'].includes(a)){
  const target=dialog.open?editing:r
  if(a==='delNote'&&!confirm('删除这条批注及其高亮？'))return
  dialog.close()
  if(a==='delNote')return patch(target,{notes:target.notes.filter(n=>n.id!==id),draft:target.draft?.id===id?null:target.draft})
  return editor(target,a==='draft'?target.draft:target.notes.find(n=>n.id===id))
 }
 if(['trash','restore','purge','empty'].includes(a)){
  const keys=state.rows.filter(x=>x.deleted).map(x=>x.id)
  if(a==='empty'&&!keys.length)return
  if((a==='empty'||a==='purge')&&!confirm('永久删除'+(a==='empty'?keys.length+' 篇新闻':'《'+r.title+'》')+'及其所有批注和资源？此操作无法撤销。'))return
  state=await api(a,{id,rev:r?.rev,ids:keys});render()
  toast(a==='trash'?'已移入回收站':a==='restore'?'已恢复':'已永久删除')
 }
}
document.addEventListener('click',e=>act(e).catch(fail))
window.addEventListener('pagehide',()=>navigator.sendBeacon('/api',JSON.stringify({token,tab,action:'bye'})))
api('list').then(v=>{state=v;go(0)}).catch(fail)
