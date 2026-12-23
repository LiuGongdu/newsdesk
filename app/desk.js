'use strict'
const $ = id => document.getElementById(id)
const esc = v => String(v??'').replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]))
const paths = {
 paper:'M4 3h13v16q0 2 2 2H5q-2 0-2-2V3z M17 8h4v11a2 2 0 0 1-2 2M7 8h6M7 12h6M7 16h4',
 book:'M6 3h12a1 1 0 0 1 1 1v17l-7-4-7 4V4a1 1 0 0 1 1-1z',
 globe:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M2 12h20M12 2c-6 5-6 15 0 20 6-5 6-15 0-20',
 gear:'M4 7h10m4 0h2M4 17h2m4 0h10M18 7a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0M11 17a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0',
 clock:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 6v6l4 2',
 spark:'M10 3q1 8 8 9-7 1-8 9-1-8-8-9 7-1 8-9M19 2v6m-3-3h6M19 16v5m-2.5-2.5h5',
 refresh:'M20 10A8 8 0 0 0 6 6L3 9m0-6v6h6m-5 5a8 8 0 0 0 14 4l3-3m0 6v-6h-6',
 search:'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0m-2 5 6 6',
 down:'M6 9l6 6 6-6', close:'M6 6l12 12M6 18 18 6', check:'M4 12l5 5L20 6',
 grid:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
 star:'M12 2l3 6 7 1-5 5 1 7-6-3-6 3 1-7-5-5 7-1z',
 folder:'M2 6q0-2 2-2h5l3 3h8q2 0 2 2v9q0 2-2 2H4q-2 0-2-2z',
 trash:'M3 6h18m-15 0 1 15h10l1-15M9 6V3h6v3M10 10v7m4-7v7',
 out:'M6 18 18 6M6 6h12v12', sort:'M8 20V4l-4 4M16 4v16l4-4',
 tag:'M3 3h9l10 10-9 9L3 12zM8 8h.01'
}
const icon=k=>'<svg aria-hidden="true" viewBox="0 0 24 24"><path d="'+paths[k]+'"/></svg>'
document.querySelectorAll('i[data-i]').forEach(el=>el.innerHTML=icon(el.dataset.i))
const token=document.querySelector('meta[name=token]').content,tab=crypto.randomUUID()
let marketOnly=false
let collapseStories=true
let state, page='news', source='', category='', mode='pub', day='', query='', sorted=true
let busy='',selected=new Set(),shown=[],timer,ttl,worldGroup=''
// 按 A 股日常研究优先级排列。只用于生成站外链接，不注册为采集源。
const media=[
 ["全球财经", "路透社", "Reuters", "https://www.reuters.com/", "R", "#c34d19", "全球央行、贸易政策与大宗商品"],
 ["全球财经", "彭博社", "Bloomberg", "https://www.bloomberg.com/", "B", "#18232f", "人民币、跨境资金与全球债市"],
 ["全球财经", "美国财经电视台", "CNBC", "https://www.cnbc.com/", "C", "#26695b", "美股隔夜行情与科技公司财报"],
 ["亚洲市场", "亚洲新闻台", "CNA", "https://www.channelnewsasia.com/", "CNA", "#9e243a", "东盟制造业、转口贸易与区域政策"],
 ["全球财经", "雅虎财经", "Yahoo Finance", "https://finance.yahoo.com/", "Y!", "#613290", "海外公司业绩与行业新闻汇总"],
 ["亚洲市场", "联合早报", "Lianhe Zaobao", "https://www.zaobao.com.sg/", "早", "#a3423d", "中国经济与新加坡视角的区域经贸"],
 ["亚洲市场", "韩联社", "Yonhap News", "https://en.yna.co.kr/", "Y", "#214b85", "韩国存储芯片、电池与出口数据"],
 ["亚洲市场", "日本放送协会", "NHK WORLD-JAPAN", "https://www3.nhk.or.jp/nhkworld/en/news/", "N", "#31395c", "日本央行、日元与汽车供应链"],
 ["政策与深度", "经济学人", "The Economist", "https://www.economist.com/", "E", "#b5342d", "中长期宏观趋势与全球战略"],
 ["科技与能源", "科技财经媒体", "TechCrunch", "https://techcrunch.com/", "TC", "#197744", "人工智能、科技融资与创业公司"],
 ["科技与能源", "石油与能源资讯", "OilPrice.com", "https://oilprice.com/", "OP", "#73482b", "原油供给、天然气与能源运输"],
 ["政策与深度", "美国政治新闻", "POLITICO", "https://www.politico.com/", "P", "#9c3333", "美国立法、关税与出口管制"],
 ["国际新闻", "美联社", "Associated Press", "https://apnews.com/", "AP", "#293a4c", "全球突发事件与重大政策事实核对"],
 ["亚洲市场", "日本共同社", "Kyodo News", "https://english.kyodonews.net/", "K", "#324f83", "日本产业政策与东亚企业动态"],
 ["国际新闻", "卫报", "The Guardian", "https://www.theguardian.com/international", "G", "#174574", "欧洲政治、能源转型与劳资关系"],
 ["国际新闻", "半岛电视台", "Al Jazeera", "https://www.aljazeera.com/", "AJ", "#93631b", "中东局势与红海航运风险"],
 ["政策与深度", "美国政商新闻", "Axios", "https://www.axios.com/", "A", "#205766", "白宫动向、监管与企业并购"],
 ["国际新闻", "英国广播公司", "BBC News", "https://www.bbc.com/news", "BBC", "#a72433", "国际突发与英国经济政策"],
 ["国际新闻", "德国之声", "DW", "https://www.dw.com/en/", "DW", "#185e89", "德国制造业与欧盟对华产业政策"],
 ["科技与能源", "科技新闻", "The Verge", "https://www.theverge.com/", "V", "#504184", "消费电子新品、平台与人工智能"],
 ["科技与能源", "电脑硬件资讯", "Tom’s Hardware", "https://www.tomshardware.com/", "TH", "#973245", "芯片、显卡与数据中心硬件"],
 ["亚洲市场", "澳大利亚广播公司", "ABC News Australia", "https://www.abc.net.au/news", "ABC", "#315765", "铁矿石、锂矿与中澳贸易"],
 ["国际新闻", "法国国际新闻台", "France 24", "https://www.france24.com/en/", "F24", "#0c6992", "欧洲政策与非洲资源国动态"],
 ["国际新闻", "欧洲新闻台", "Euronews", "https://www.euronews.com/", "EN", "#35426d", "欧盟立法、碳关税与对外贸易"]
].map(([group,cn,en,url,mark,color,focus],i)=>({group,cn,en,url,mark,color,focus,rank:i+1}))
const mediaGroups=['',...new Set(media.map(m=>m.group))]
const byGroup=g=>media.filter(m=>!g||m.group===g)
const styles={gov:['政','#ba5444','#fae9e5'],stats:['统','#3563a9','#e6eefc'],cls:['财','#c24145','#ffe8e9'],yicai:['一','#3263a0','#e5edf8'],cns:['中','#337f83','#deefef']}
const styleOf=id=>styles[id.split('_')[0]]||styles.cns
let siteMap=new Map()
const src=id=>siteMap.get(id)?.name||id
const brief=id=>siteMap.get(id)?.publisher||id
const grouped=(items,key)=>{
 const groups=new Map()
 for(const item of items){
  if(!groups.has(item[key]))groups.set(item[key],[])
  groups.get(item[key]).push(item)
 }
 return [...groups]
}
const orderedSources=()=>grouped(state.sources,'site').sort(([,a],[,b])=>{
 const order=['政府机构','政策与综合','证券与市场','宏观与金融','商业与公司','产业与技术']
 return order.indexOf(a[0].group)-order.indexOf(b[0].group)
}).flatMap(([,list])=>list.slice().sort((a,b)=>Number(b.main)-Number(a.main)))
const onId=(k,id)=>!id||id===k||(id==='manual'?state.config.manualIds.includes(k):id==='site:'+siteMap.get(k)?.site)
const onSrc=(a,id)=>!id||Object.keys(a.seen).some(k=>onId(k,id))
function toast(text,ms=3600){
 clearTimeout(timer);$('toast').hidden=false;$('toast').textContent=text
 timer=setTimeout(()=>$('toast').hidden=true,ms)
}
async function post(action,data={}){
 const r=await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({token,tab,action,...data})})
 if(r.status===403) throw Error('本地服务已重启，请刷新页面。')
 const j=await r.json();if(!r.ok)throw Error(j.error||'操作失败')
 return j
}
function use(data){
 state=data
 siteMap=new Map(data.sources.map(s=>[s.id,s]))
 if(source==='manual'&&!state.config.manualIds.length)source=''
 clearTimeout(ttl)
 if(state.articles.length)ttl=setTimeout(()=>{if(!busy&&!$('dialog').open)run('state');else ttl=setTimeout(()=>use(state),3000)},Math.max(150,Math.min(...state.articles.map(a=>a.expires))-Date.now()+100))
 if(category!=='未分类'&&!allCats().includes(category))category=''
}
async function run(action,data={},msg=''){
 if(busy){toast('当前操作尚未完成');return}
 busy=msg||'正在处理';$('pop').hidden=true
 if(state)hero()
 const modal=$('dialog').open
 if(modal){
  if(action==='ai'||action==='impact'){$('confirm').textContent=busy;$('error').textContent=''}
  $('dialog').querySelectorAll('button,input').forEach(b=>b.disabled=true)
  if($('pickCount'))$('pickCount').textContent=busy
 }
 try{
  const result=await post(action,data)
  if(action==='fetch'&&data.saveSelection){source='manual';page='news';query='';category='';day='';selected.clear()}
  if(action==='impact'){if(!selected.size){source='';day='';query='';category=''}marketOnly=true;selected.clear()}
  if(action==='fetch'&&data.saveSelection)marketOnly=false
  use(result)
  if(modal&&action!=='state')$('dialog').close()
  if(action==='tag'||action==='ai')selected.clear()
  if(result.message)toast(result.message,5500)
 }catch(e){
  const text=e.message==='Failed to fetch'?'本地服务未连接，请重新启动新闻日读。':e.message
  if($('dialog').open&&$('error'))$('error').textContent=text
  else toast(text,7000)
 }finally{
  if(action==='ai'&&$('dialog').open&&$('confirm'))$('confirm').textContent='开始分类'
  if(action==='impact'&&$('dialog').open&&$('confirm'))$('confirm').textContent='开始筛查'
  busy='';$('dialog').querySelectorAll('button,input').forEach(b=>b.disabled=false)
  if($('dialog').open&&$('picker'))$('pickQuery').dispatchEvent(new Event('input'))
  if(state)render()
 }
}
function allCats(){return [...new Set([...state.config.categories,...state.articles.map(a=>a.category).filter(Boolean)])]}
function rail(){
 if(page==='policy')return
 const side=(id,text,i,count,active,kind='source')=>'<button class="side '+(active?'active':'')+'" data-'+kind+'="'+esc(id)+'">'+i+'<span class="label">'+esc(text)+'</span><span class="n">'+count+'</span></button>'
 if(page==='world'){
  $('rail').innerHTML='<div class="heading">媒体导航</div>'+mediaGroups.map(v=>side(v,v||'全部媒体',icon(v?'globe':'grid'),byGroup(v).length,v===worldGroup,'group')).join('')
  return
 }
 if(page==='files'){
  $('rail').innerHTML='<div class="heading">收藏管理</div>'+side('files','本地收藏',icon('book'),state.files.length,true,'page')+'<button class="side" data-act="folder">'+icon('folder')+'打开收藏目录</button><button class="side" data-act="paths">'+icon('gear')+'目录设置</button>'
  return
 }
 const totals=new Map()
 for(const a of state.articles){
  const ids=Object.keys(a.seen)
  for(const id of new Set([...ids,...ids.map(k=>'site:'+siteMap.get(k)?.site)]))totals.set(id,(totals.get(id)||0)+1)
 }
 let html='<div class="heading">新闻来源<button title="新闻设置" aria-label="来源设置" data-act="settings">'+icon('gear')+'</button></div>'
 html+=side('','全部来源',icon('grid'),state.articles.length,!source)
 for(const [id,label,i] of [['manual','手动选择','check']]){
  if(id==='manual'&&!state.config.manualIds.length)continue
  html+=side(id,label,icon(i),state.articles.filter(a=>onSrc(a,id)).length,source===id)
 }
 for(const [name,list] of grouped(orderedSources(),'group')){
  html+='<div class="group">'+esc(name)+'</div>'
  for(const [site,items] of grouped(list,'site')){
   const first=items[0],id='site:'+site
   const [mark,color,light]=styleOf(site)
   html+=side(id,first.publisher,'<span class="badge" style="--color:'+color+';--light:'+light+'">'+(styles[site]?mark:esc(first.publisher.replace(/^中国/,'')[0]))+'</span>',totals.get(id)||0,source===id)
   if(source===id||siteMap.get(source)?.site===site)
    for(const s of items)html+=side(s.id,s.section,'<span class="indent"></span>',totals.get(s.id)||0,source===s.id)
  }
 }
 $('rail').innerHTML=html+'<div class="rail-foot">'+icon('clock')+'发布日期限今天和昨天<br>本地收藏长期保留</div>'
}
function hero(){
 if(page==='policy')return
 let buttons='',title='',count=''
 const btn=(act,ico,label,cls='secondary')=>'<button data-act="'+act+'" class="'+cls+'" '+(busy?'disabled':'')+'>'+icon(ico)+esc(label)+'</button>'
 if(page==='news'){
  const main=state.sources.find(s=>s.main&&source==='site:'+s.site)
  title=main?.publisher||({manual:'手动选择','':'全部新闻'}[source]||src(source))
  count=state.articles.filter(a=>onSrc(a,source)).length+' 条'
  buttons=btn('ai','spark','AI 分类','secondary ai')+btn('picker','grid','批量抓取','primary')+(source?btn('fetch','refresh',main?'抓取'+main.section:source==='manual'?'抓取已选':'抓取此来源'):'')
 }else if(page==='files'){
  title='本地收藏';count=state.files.length+' 份'
  buttons=btn('folder','folder','打开目录')+btn('scan','refresh','重新扫描','primary')
 }else{title=worldGroup||'国际媒体';count=byGroup(worldGroup).length+' 家'}
 $('hero').innerHTML='<div class="hero"><h1>'+esc(title)+'<small>'+count+'</small></h1><div class="spacer"></div>'+(busy?'<span class="muted busy">'+icon('refresh')+' '+esc(busy)+'</span>':'')+buttons+'</div>'
}
function render(){
 $('pop').hidden=true
 document.querySelectorAll('nav button').forEach(b=>b.classList.toggle('active',b.dataset.page===page))
 if(page==='policy'){policyPage();return}
 rail();hero()
 if(page==='world'){
  $('tools').innerHTML='<div class="muted">按 A 股研究相关性排序 · 优先关注全球市场、对华政策和亚洲产业链</div>'
  $('result').innerHTML='<div class="world">'+byGroup(worldGroup).map(({en,cn,url,mark,color,rank,focus})=>
    '<a class="card media" href="'+esc(url)+'" target="_blank" rel="noopener noreferrer">'+
    '<span class="mediaTop"><span class="monogram" style="background:'+color+'">'+esc(mark)+'</span>'+
    '<span class="mediaName"><strong>'+esc(en)+'</strong><small>'+esc(cn)+'</small></span>'+icon('out')+'</span>'+
    '<span class="mediaFocus"><b>'+String(rank).padStart(2,'0')+'</b>'+esc(focus)+'</span></a>').join('')+'</div>'
  return
 }
 const news=page==='news'
 $('tools').innerHTML=news?'<div class="toolbar"><button class="chip '+(marketOnly?'active':'')+'" data-act="market" aria-pressed="'+marketOnly+'">市场影响 · '+state.articles.filter(a=>a.market===1).length+'</button><button class="chip scan-market" data-act="impact" '+(busy?'disabled':'')+'>筛查市场影响</button><button class="chip" data-act="duplicates">'+(collapseStories?'展开重复报道':'折叠重复报道')+'</button></div><div class="toolbar">'+['','未分类',...allCats()].map(v=>'<button class="chip '+(category===v?'active':'')+'" data-cat="'+esc(v)+'">'+esc(v||'全部分类')+'</button>').join('')+'</div>':'<p class="small" style="margin-bottom:16px">在浏览器按 Ctrl + S 保存至 '+esc(state.config.folder)+'，返回此页即可查看。'+esc(state.warning)+'</p>'
 const dates=[...new Set(state.articles.flatMap(a=>mode==='capture'?Object.values(a.seen).flat():[a.pub||'未知']))].sort().reverse()
 if(!dates.includes(day))day=''
 $('result').innerHTML='<div class="card"><div class="line"><label class="search">'+icon('search')+'<input id="search" type="search" placeholder="搜索标题" value="'+esc(query)+'"></label><div class="spacer"></div><span id="total" class="muted"></span>'+(news?'<select id="mode" aria-label="日期类型"><option value="capture">采集日</option><option value="pub">发布日期</option></select><select id="day" aria-label="日期"><option value="">全部日期</option>'+dates.map(v=>'<option>'+esc(v)+'</option>').join('')+'</select><button class="mini" data-act="sort">'+icon('sort')+(sorted?'发布优先':'最新采集')+'</button>':'')+'</div><div id="rows"></div></div>'
 $('search').oninput=e=>{query=e.target.value;selected.clear();rows()}
 if(news){
  $('mode').value=mode;$('day').value=day
  $('mode').onchange=e=>{mode=e.target.value;day='';reset()}
  $('day').onchange=e=>{day=e.target.value;reset()}
 }
 rows()
}
function rows(){
 const matches=t=>t.toLowerCase().includes(query.trim().toLowerCase())
 const empty='<div class="empty">'+icon('paper')+'暂无匹配内容</div>'
 if(page==='files'){
  const files=state.files.map((a,i)=>({...a,i})).filter(f=>matches(f.title))
  $('total').textContent=files.length+' 份'
  $('rows').innerHTML=files.map(f=>'<div class="row file"><div><button class="title" data-open="'+f.i+'">'+esc(f.title)+'</button><small class="muted">'+esc(f.name)+'</small></div><span class="date">'+f.day+'</span><button class="icon" title="删除收藏" data-delete="'+f.i+'">'+icon('trash')+'</button></div>').join('')||empty
  return
 }
 shown=state.articles.map((a,i)=>({...a,i})).filter(a=>(!marketOnly||a.market===1)&&onSrc(a,source)&&(!category||category===(a.category||'未分类'))&&matches(a.title)&&(!day||(mode==='pub'?(a.pub||'未知')===day:Object.entries(a.seen).some(([id,days])=>days.includes(day)&&onId(id,source)))))
 if(sorted)shown.sort((a,b)=>(b.pub||'').localeCompare(a.pub||''))
 const stories=new Set(), before=shown.length
 shown=shown.filter(a=>{
  if(!a.story)return true
  if(stories.has(a.story))return !collapseStories
  stories.add(a.story)
  return true
 })
 selected=new Set(shown.filter(a=>selected.has(a.url)).map(a=>a.url))
 $('total').textContent=shown.length+' 条'+(before>shown.length?' · 折叠 '+(before-shown.length)+' 条':'')
 const saved=new Set(state.files.map(f=>f.url))
 let html='<div class="row head"><input type="checkbox" id="all" aria-label="全选当前列表"><span id="batch">新闻标题</span><span>来源</span><span>分类</span><span>发布日期</span><span>收藏</span></div>'
 $('rows').innerHTML=!shown.length?empty:html+shown.map(a=>{
  const ids=Object.keys(a.seen),id=ids.find(k=>onId(k,source))||ids[0],done=saved.has(a.url)
  return '<div class="row"><input type="checkbox" data-pick="'+a.i+'" aria-label="选择新闻"><a class="title" href="'+esc(a.url)+'" target="_blank" rel="noopener noreferrer">'+esc(a.title)+'</a><span class="source" style="--color:'+styleOf(id)[1]+'" title="'+esc(ids.map(src).join('、'))+'">'+esc(brief(id))+'</span><button class="labelbtn '+(a.category?'done':'')+'" data-label="'+a.i+'"><span>'+esc(a.category||'未分类')+'</span>'+icon('down')+'</button><span class="date" title="'+esc(a.basis||'来源未标明日期')+'">'+esc(a.pub||'未知')+(a.basis.startsWith('推算')?'<small>估</small>':'')+'</span><button class="icon '+(done?'saved':'')+'" data-save="'+a.i+'" title="'+(done?'打开本地收藏':'收藏文字版')+'">'+icon('book')+'</button></div>'
 }).join('')
 batch()
}
function batch(){
 if(!$('all'))return
 $('all').checked=shown.length===selected.size;$('all').indeterminate=selected.size>0&&selected.size<shown.length
 document.querySelectorAll('[data-pick]').forEach(b=>{b.checked=selected.has(state.articles[b.dataset.pick].url);b.parentElement.classList.toggle('picked',b.checked)})
 $('batch').innerHTML=selected.size?'已选 '+selected.size+' 条 <button class="labelbtn done" data-label="batch">批量分类 '+icon('down')+'</button>':'新闻标题'
}
function reset(){selected.clear();window.scrollTo(0,0);render()}
function labels(btn){
 const urls=btn.dataset.label==='batch'?[...selected]:[state.articles[btn.dataset.label].url]
 const pop=$('pop'),r=btn.getBoundingClientRect()
 pop.innerHTML=['',...state.config.categories].map(v=>'<button data-value="'+esc(v)+'">'+esc(v||'未分类')+'</button>').join('')
 pop.hidden=false;pop.style.top=Math.max(4,Math.min(r.bottom+4,innerHeight-pop.offsetHeight-6))+'px';pop.style.left=Math.max(4,Math.min(r.left,innerWidth-pop.offsetWidth-6))+'px'
 pop.onclick=e=>{const b=e.target.closest('button');if(b)run('tag',{label:b.dataset.value,urls})}
}
function modal(title,html,ok,fn,tabs=''){
 const d=$('dialog')
 d.innerHTML='<div class="dialogtop"><h2>'+esc(title)+'</h2><button class="icon" data-act="close" aria-label="关闭">'+icon('close')+'</button></div>'+tabs+'<div class="inner">'+html+'<div class="fail" id="error"></div></div>'+(ok?'<div class="actions"><button data-act="close">取消</button><button id="confirm" class="primary">'+esc(ok)+'</button></div>':'')
 if(ok)$('confirm').onclick=fn
 if(!d.open)d.showModal()
}
function settings(section='categories'){
 const config=state.config
 const tabs='<div class="tabs">'+Object.entries({categories:'新闻分类',api:'AI 接口',folder:'收藏目录'}).map(([k,v])=>'<button data-section="'+k+'" class="'+(section===k?'active':'')+'">'+v+'</button>').join('')+'</div>'
 const field=(title,id,val,type='text')=>'<label class="field">'+title+'<input id="'+id+'" type="'+type+'" autocomplete="off" value="'+esc(val)+'"></label>'
 const check=(id,label,val)=>'<label class="check"><input type="checkbox" id="'+id+'" '+(val?'checked':'')+'>'+esc(label)+'</label>'
 const save=data=>run('settings',{section,...data})
 if(section==='categories'){
  modal('设置','<div class="small">每行一个分类，供筛选、手动标注和 AI 初分使用。移除选项不会改写已有标注。</div><label class="field">分类清单<textarea rows="10" id="categories">'+esc(config.categories.join('\n'))+'</textarea></label>','保存分类',()=>save({categories:$('categories').value.split('\n')}),tabs)
 }else if(section==='folder'){
  modal('设置',field('本地收藏目录','folderPath',config.folder)+'<div class="small">使用已存在的文件夹。支持 HTML、HTM、MHTML 和 MHT。切换目录不会移动文件。</div>','保存目录',()=>save({folder:$('folderPath').value}),tabs)
 }else{
  const ds=config.endpoint===state.preset.endpoint&&config.model===state.preset.model
  modal('设置','<label class="field">服务商<select id="provider"><option value="deep">DeepSeek</option><option value="custom">自定义 · Chat Completions</option></select></label><div id="dsinfo" class="note">DeepSeek Flash · '+esc(state.preset.model)+'<br>'+esc(state.preset.endpoint)+'</div><div id="custom">'+field('完整请求地址','endpoint',ds?'':config.endpoint)+field('模型名','model',ds?'':config.model)+'</div>'+field('API Key','key','','password')+'<div class="small">点击新闻页的「AI 分类」并确认后才会分类。此接口仅用于普通新闻。政策库通过本机 ModelBridge 独立自动处理。</div>'+check('remember','用当前 Windows 账户记住密钥，下次无需重新输入',state.remembered)+(state.hasKey?check('clear','清除本机及本次输入的密钥',false):''),'保存接口',()=>{
   const preset=$('provider').value==='deep'
   save({endpoint:preset?state.preset.endpoint:$('endpoint').value,model:preset?state.preset.model:$('model').value,key:$('key').value,remember:$('remember').checked,clear:$('clear')?.checked||false})
  },tabs)
  $('provider').value=ds?'deep':'custom'
  const change=()=>{const deep=$('provider').value==='deep';$('custom').hidden=deep;$('dsinfo').hidden=!deep;$('key').value='';$('remember').checked=deep===ds&&state.remembered;$('key').placeholder=state.hasKey&&deep===ds?'已配置 · 留空不变':'粘贴 API Key'}
  $('provider').onchange=change;change()
 }
}

function manualPicker(){
 const chosen=new Set(state.config.manualIds)
 let view='site', groups=[]
 const save=fetchNow=>{
  const ids=[...chosen]
  if(fetchNow)run('fetch',{ids,saveSelection:true},'正在抓取 '+ids.length+' 个入口')
  else run('settings',{section:'manual',ids},'正在保存')
 }
 modal('批量抓取',
  '<div id="picker"><div class="pickbar"><div class="tabs"><button data-view="site" class="active">按网站</button><button data-view="section">按栏目</button></div>'+
  '<input id="pickQuery" type="search" aria-label="查找网站或栏目" placeholder="查找网站或栏目"><label class="check"><input type="checkbox" id="pickedOnly">只看已选</label></div>'+
  '<div class="small" id="pickHint"></div><div class="picklist" id="pickList"></div>'+
  '<div class="pickbar"><strong id="pickCount"></strong><span class="spacer"></span><button id="revertPick">恢复已保存</button><button id="clearPick">清空全部</button></div>'+
  '<div class="small">组合保存在本机，仅手动抓取。抓取后可点击「AI 分类」。</div></div>',
  '保存并抓取',()=>save(true))
 $('confirm').insertAdjacentHTML('beforebegin','<button class="secondary" id="savePick">仅保存选择</button>')
 $('savePick').onclick=()=>save(false)
 function refresh(){
  $('pickCount').textContent='已选 '+new Set(state.sources.filter(s=>chosen.has(s.id)).map(s=>s.site)).size+' 个网站 · '+chosen.size+' 个入口'
  $('confirm').disabled=!chosen.size
  $('pickList').querySelectorAll('[data-row]').forEach(el=>{
   const items=groups[el.dataset.row][1], n=items.filter(s=>chosen.has(s.id)).length
   el.checked=n===items.length
   el.indeterminate=n>0&&n<items.length
  })
  $('pickList').querySelectorAll('[data-entry]').forEach(el=>el.checked=chosen.has(el.dataset.entry))
 }
 function draw(){
  const key=$('pickQuery').value.trim().toLowerCase(),site=view==='site'
  const visible=orderedSources().filter(s=>(!$('pickedOnly').checked||chosen.has(s.id))&&
   s.name.toLowerCase().includes(key))
  groups=grouped(visible,site?'publisher':'section')
  if(!site)groups.sort(([a,x],[b,y])=>Number(b.toLowerCase().includes(key))-Number(a.toLowerCase().includes(key))||y.length-x.length||a.localeCompare(b,'zh'))
  $('pickHint').textContent=(site?'勾选网站名可全选本行。只读首页或主列表，选每行首项即可。':'按原站同名栏目分组。勾选栏目名可全选本行，也可单选右侧网站。')+(key||$('pickedOnly').checked?' 行全选仅作用于当前可见项。':'')
  $('pickList').innerHTML=groups.map(([name,items],i)=>
   '<div class="pickrow"><label class="rowcheck"><input type="checkbox" data-row="'+i+'">'+esc(name)+'</label><div class="pickoptions">'+
   items.map(s=>'<label class="option" title="'+esc(s.name)+'"><input type="checkbox" data-entry="'+esc(s.id)+'">'+esc(site?s.section:s.publisher)+'</label>').join('')+'</div></div>'
  ).join('')||'<div class="empty">没有匹配的入口</div>'
  refresh()
 }
 $('picker').querySelectorAll('[data-view]').forEach(b=>b.onclick=()=>{
  view=b.dataset.view
  $('picker').querySelectorAll('[data-view]').forEach(x=>x.classList.toggle('active',x===b))
  draw();$('pickList').scrollTop=0
 })
 $('pickQuery').oninput=$('pickedOnly').onchange=()=>{draw();$('pickList').scrollTop=0}
 $('clearPick').onclick=()=>{chosen.clear();draw()}
 $('revertPick').onclick=()=>{chosen.clear();state.config.manualIds.forEach(k=>chosen.add(k));draw()}
 $('pickList').onchange=e=>{
  const el=e.target
  const ids=el.dataset.entry?[el.dataset.entry]:groups[el.dataset.row][1].map(s=>s.id)
  ids.forEach(id=>el.checked?chosen.add(id):chosen.delete(id))
  if($('pickedOnly').checked)draw()
  else refresh()
 }
 draw()
}
const actions={
 duplicates:()=>{collapseStories=!collapseStories;reset()},
 market:()=>{marketOnly=!marketOnly;reset()},
 impact:()=>{
  if(!state.aiReady){settings('api');return}
  const picked=selected.size>0
  const pool=picked?shown.filter(a=>selected.has(a.url)):state.articles
  if(!pool.length){toast('暂无可筛查的新闻');return}
  const fresh=pool.filter(a=>a.market==null)
  const options=[['new','仅未筛查',fresh],['all','含已筛查，重新处理',pool]]
  modal('筛查市场影响','<p>'+(picked?'已勾选':'全部已抓取新闻（忽略当前筛选）')+' · '+pool.length+' 条</p><label class="field">处理范围<select id="marketScope">'+options.map(([k,name,list])=>'<option value="'+k+'" '+(!list.length?'disabled':'')+' '+(k===(picked||!fresh.length?'all':'new')?'selected':'')+'>'+name+' · '+list.length+' 条</option>').join('')+'</select></label>'+
   '<p class="note">以 A 股及相关市场为主。标题须明确事件、影响对象和直接渠道，例如降准、重大供给中断、业绩大幅变化或正式回购方案。</p><p class="small">排除传闻、预测、泛泛表态和单纯行情涨跌。仅向 '+esc(state.config.model)+' 发送标题和规则，每批最多 25 个不同标题。保留主题分类。筛查后开启市场影响筛选，可与其他条件叠加。</p>',
   '开始筛查',()=>{
    const urls=($('marketScope').value==='new'?fresh:pool).map(a=>a.url)
    
    run('impact',{urls,confirmed:true},'正在筛查 '+urls.length+' 条')
   })
 },
 picker:manualPicker,
 close:()=>$('dialog').close(),settings:()=>settings(),paths:()=>settings('folder'),ai:()=>{
  if(!state.aiReady){settings('api');return}
  const scope=selected.size?'已勾选的新闻':'当前筛选结果'
  const urls=shown.filter(a=>!a.category&&(!selected.size||selected.has(a.url))).map(a=>a.url)
  if(!urls.length){toast(scope+'中没有未分类新闻');return}
  modal('AI 分类','<p>'+scope+'中有 <strong>'+urls.length+' 条</strong>未分类新闻。保留已有分类。本机复用同标题分类，相似标题每组只发一条。分类后折叠重复报道，可展开查看原文链接。</p><p class="small">仅向 '+esc(state.config.model)+' 发送待分类标题和候选分类，每批最多 25 条。</p>',
   '开始分类',()=>run('ai',{urls,confirmed:true},'正在分类 '+urls.length+' 条'))
 },
 folder:()=>run('folder'),scan:()=>run('state'),
 fetch:()=>{
  const main=state.sources.find(s=>s.main&&source==='site:'+s.site)
  const ids=source==='manual'?state.config.manualIds:source?[main?.id||source]:[]
  run('fetch',{ids},'正在抓取')
 },
 sort:()=>{sorted=!sorted;render()},
 log:()=>modal('采集记录','<p class="small">按北京时间保留今天和昨天发布的新闻。保留条数含已见过的链接。</p><p class="note">上次抓取 · '+esc(state.sync||"本次尚未更新")+'</p>'+state.checks.map(([day,id,note])=>'<div class="log"><strong>'+esc(src(id))+' &nbsp; '+day+'</strong>'+esc(note)+'</div>').join(''))
}
document.addEventListener('click',e=>{
 const btn=e.target.closest('button')
 if(!e.target.closest('#pop'))$('pop').hidden=true
 if(!btn||!state)return
 const d=btn.dataset
 if(d.page){page=d.page;query='';reset();if(page==='files'&&!busy)run('state')}
 if(d.source!==undefined){marketOnly=false;source=d.source;day='';query='';category='';reset()}
 if(d.cat!==undefined){category=d.cat;reset()}
 if(d.group!==undefined){worldGroup=d.group;window.scrollTo(0,0);render()}
 if(d.label)labels(btn)
 if(d.section)settings(d.section)
 if(d.act)actions[d.act]()
 if(d.save){
  const url=state.articles[d.save].url,existing=state.files.find(f=>f.url===url)
  if(existing)run('open',{name:existing.name})
  else run('save',{url},'正在收藏')
 }
 if(d.open)run('open',{name:state.files[d.open].name})
 if(d.delete){
  const name=state.files[d.delete].name
  modal('删除收藏','将网页「'+esc(name)+'」移入回收站？同名资源目录将保留。','移入回收站',()=>run('delete',{name}))
 }
})
document.addEventListener('change',e=>{
 const el=e.target
 if(el.id==='all'){selected=new Set(el.checked?shown.map(a=>a.url):[]);batch()}
 if(el.dataset.pick){const url=state.articles[el.dataset.pick].url;el.checked?selected.add(url):selected.delete(url);batch()}
})
document.addEventListener('keydown',e=>{if(e.key==='Escape')$('pop').hidden=true})
document.addEventListener('scroll',e=>{if(e.target!==$('pop'))$('pop').hidden=true},true)
window.addEventListener('focus',()=>{if(state&&page==='files'&&!busy&&!$('dialog').open)run('state')})
window.addEventListener('pagehide',()=>navigator.sendBeacon('/api',JSON.stringify({token,tab,action:'bye'})))
window.addEventListener('pageshow',e=>{if(e.persisted)location.reload()})
async function init(){
 try{
  const initial=await post('state')
  if(!initial.config.manualIds)throw Error('请关闭所有新闻日读页面，等待 6 秒，再启动新版。')
  use(initial);render()

 }catch(e){$('result').textContent='加载失败，请重新启动新闻日读。'+e.message}
}

let pf={offset:0}, policySequence=0
function policyLink(url,label){
 return /^https:\/\/[\w.-]+\.gov\.cn\//.test(url)?'<a class="policyLink" target="_blank" rel="noopener noreferrer" href="'+esc(url)+'">'+esc(label)+icon('out')+'</a>':''
}
async function policyPage(){
 const request=++policySequence
 if(!$('policyRows')){
  $('hero').innerHTML='<div class="hero"><h1>政策库</h1></div>'
  $('rail').innerHTML='';$('tools').innerHTML='';$('result').innerHTML='<p class="muted">正在读取政策库…</p>'
 }
 try{
  const d=await post('policies',pf)
  if(page!=='policy'||request!==policySequence)return
  const choose=(key,value)=>{pf[key]=value;pf.offset=0;policyPage()}
  const facets=(key,title)=>'<div class="heading">'+title+'</div>'+[{label:'',n:d.facets[key].reduce((a,b)=>a+b.n,0)},...d.facets[key]].map(x=>
   '<button class="side '+((pf[key]||'')===x.label?'active':'')+'" data-pf="'+key+'" data-value="'+esc(x.label)+'"><span class="label">'+esc(x.label||'全部'+title)+'</span><span class="n">'+x.n+'</span></button>').join('')
  $('rail').innerHTML=facets('channel','文件来源')+facets('category','政策分类')+'<div class="rail-foot">中国政府网 · 政策文件库<br>独立存档，长期保留</div>'
  $('rail').querySelectorAll('[data-pf]').forEach(b=>b.onclick=()=>choose(b.dataset.pf,b.dataset.value))
  const status=d.run?(d.run.finished?'上次同步 '+d.run.finished.slice(0,16).replace('T',' '):'同步中 · '+d.run.started.slice(0,16).replace('T',' ')):'等待首次同步'
  $('hero').innerHTML='<div class="hero"><h1>政策库<small>'+d.total+' 份</small></h1><div class="spacer"></div><button id="policyStatus" class="secondary">'+icon('clock')+'同步记录</button><button id="policyRefresh" class="primary">'+icon('refresh')+'刷新列表</button></div>'
  $('policyRefresh').onclick=policyPage
  $('policyStatus').onclick=()=>modal('政策同步记录','<p>'+esc(status)+'</p><p>待 API 核验 '+d.pending+' 份 · 附件待补 '+d.missing+' 个</p><p class="note">每天 08:30、18:30 自动同步国务院文件和部门文件，需当前用户登录并联网。系统自动保存正文、可用附件及修订版本。通过本机 ModelBridge 摘录公开标题和正文开头的行业、产品及措施，再在本地匹配分类和产业。标签只提示相关性，不判断利好或利空。</p>'+d.runs.map(r=>'<p class="small">'+esc(r.started.slice(0,16).replace('T',' '))+' · '+(r.finished?'新增 '+r.added+' 份，API 处理 '+r.classified+' 份':'运行中或中断')+'</p>'+JSON.parse(r.errors).map(e=>'<div class="fail">'+esc(e)+'</div>').join('')).join(''))
  const options=(key,title)=>'<select name="'+key+'" aria-label="'+title+'"><option value="">全部'+title+'</option>'+d.facets[key].filter(x=>x.label).map(x=>'<option '+(pf[key]===x.label?'selected':'')+' value="'+esc(x.label)+'">'+esc(x.label)+' ('+x.n+')</option>').join('')+'</select>'
  $('tools').innerHTML='<form id="policySearch" class="card"><div class="line"><label class="search">'+icon('search')+'<input type="search" name="q" value="'+esc(pf.q)+'" placeholder="搜索正文、标题或文号"></label>'+options('tag','产业')+options('agency','发文机关')+'</div><div class="line"><span class="muted">发布日期</span><input type="date" name="since" aria-label="起始日期" value="'+esc(pf.since)+'"> 至 <input type="date" name="until" aria-label="截止日期" value="'+esc(pf.until)+'"><div class="spacer"></div><button type="button" id="policyClear" class="plain">清空</button><button class="secondary">查询</button></div></form>'
  const form=$('policySearch')
  form.onsubmit=e=>{e.preventDefault();pf={...pf,...Object.fromEntries(new FormData(form)),offset:0};policyPage()}
  form.onchange=e=>{if(e.target.tagName==='SELECT'||e.target.type==='date')form.requestSubmit()}
  $('policyClear').onclick=()=>{pf={offset:0};policyPage()}
  $('result').innerHTML='<div class="policyMeta">'+esc(status)+' · '+d.pending+' 份待 API 核验'+(d.run&&JSON.parse(d.run.errors).length?' · 部分未完成，请查看同步记录':'')+'</div><div class="card" id="policyRows">'+
   (d.items.map(r=>'<article class="policyItem"><div class="policyInfo"><b>'+esc(r.category)+'</b> '+esc(r.published)+' · '+esc(r.agency||r.channel)+(r.number?' · '+esc(r.number):'')+'</div><button class="policyTitle" data-doc="'+r.id+'">'+esc(r.title)+'</button><div class="policyTags">'+r.tags.map(t=>'<button data-tag="'+esc(t)+'">'+esc(t)+'</button>').join('')+'<span class="small">'+(r.labeled?'':'本地初分 ')+(r.attachments?'附件 '+r.attachments:'')+'</span><div class="spacer"></div>'+policyLink(r.url,'原文')+'</div></article>').join('')||'<p class="empty">没有符合条件的政策文件</p>')+'</div><div class="policyPages"><button id="pPrev" '+(!pf.offset?'disabled':'')+'>上一页</button>'+ (Math.floor(pf.offset/25)+1)+' / '+Math.max(1,Math.ceil(d.total/25))+'<button id="pNext" '+(pf.offset+25>=d.total?'disabled':'')+'>下一页</button></div>'
  $('pPrev').onclick=()=>{pf.offset-=25;window.scrollTo(0,0);policyPage()}
  $('pNext').onclick=()=>{pf.offset+=25;window.scrollTo(0,0);policyPage()}
  $('policyRows').querySelectorAll('[data-tag]').forEach(b=>b.onclick=()=>choose('tag',b.dataset.tag))
  $('policyRows').querySelectorAll('[data-doc]').forEach(b=>b.onclick=()=>policyDetail(b.dataset.doc))
 }catch(e){if(page==='policy')$('result').textContent='读取失败 · '+e.message}
}
async function policyDetail(doc){
 try{
  const r=await post('policies',{doc})
  if(page!=='policy')return
  modal('政策文件','<section id="policyDetail"><h2>'+esc(r.title)+'</h2><p>'+esc([r.agency,r.number,r.topic].filter(Boolean).join(' · '))+'</p><p class="small">发布 '+esc(r.published)+(r.formed?' · 成文 '+esc(r.formed):'')+' · 收录 '+esc(r.captured.slice(0,16).replace('T',' '))+'</p>'+policyLink(r.url,'查看官方原文')+'<p class="note">'+esc(r.category)+' · '+esc(r.tags.join(' / '))+'<br>'+(r.labeled?(r.evidence.length?'API 摘录并本地匹配':'API 未摘得明确字段，沿用本地分类'):'本地初分，等待 API 核验')+'</p>'+
    (r.validity.length?'<details open><summary>施行、期限及废止条款 · 请核对适用对象</summary>'+r.validity.map(t=>'<p>'+esc(t)+'</p>').join('')+'</details>':'')+
    (r.evidence.length?'<details><summary>查看分类依据</summary>'+r.evidence.map(f=>'<p class="small">'+esc(f.field)+' · '+esc(f.quote)+'</p>').join('')+'</details>':'')+
    (r.versions.length>1?'<label>历史版本 <select id="pVersion">'+r.versions.map(v=>'<option value="'+v.id+'" '+(v.id===r.id?'selected':'')+'>'+esc(v.captured)+'</option>').join('')+'</select></label>':'')+
    r.files.map(f=>'<p>'+policyLink(f.url,f.name)+(f.hash?'　<a class="policyLink" href="/policy-file/'+f.fid+'">下载存档</a>':' · 待补存')+'</p>').join('')+
    '<div class="policyBody">'+esc(r.body)+'</div></section>')
  if($('pVersion'))$('pVersion').onchange=e=>policyDetail(e.target.value)
 }catch(e){toast(e.message)}
}
init()
