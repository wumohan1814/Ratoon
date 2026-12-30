'use strict';
const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const paths = {
  plus:'M12 5v14M5 12h14', close:'M6 6l12 12M6 18L18 6', right:'m9 6 6 6-6 6',
  arrow:'M4 12h16m-6-6 6 6-6 6', up:'M12 20V4m-6 6 6-6 6 6',
  refresh:'M20 10a8 8 0 1 0-2 8M20 4v6h-6', folder:'M3 7V5a1 1 0 0 1 1-1h5l3 3h8a1 1 0 0 1 1 1v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2ZM3 10h18',
  settings:'M3 7h5m4 0h9M3 17h10m4 0h4M8 7a2 2 0 1 0 4 0 2 2 0 1 0-4 0m5 10a2 2 0 1 0 4 0 2 2 0 1 0-4 0',
  monitor:'M3 4h18v13H3zM9 21h6m-3-4v4', search:'M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0Zm-2 5 6 6',
  todo:'M4 5l2 2 4-4m3 3h8M4 12l2 2 4-4m3 3h8M4 19l2 2 4-4m3 3h8',
  review:'M3 3h18v15H3zM8 11l3 3 5-6M8 21h8', decision:'M5 21V4m0 1q4-3 8-1t7 0v10q-3 2-7 0t-8 1',
  skill:'m12 3 10 5-10 5L2 8Zm-10 9 10 5 10-5M2 16l10 5 10-5',
  log:'M12 3a9 9 0 1 0 0 18 9 9 0 1 0 0-18Zm0 5v5l3 2',
  copy:'M8 8h12v13H8zM4 16V3h11', check:'m4 12 5 5L20 6', file:'M5 3h9l5 5v13H5zm9 0v6h5m-11 4h8m-8 4h8',
};
function icon(name,size=17) {
  return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[name]}"/></svg>`;
}
const pages = {home:'总览',projects:'项目',tasks:'待办',skills:'Skill 库',logs:'Log'};
const code = s => `<code>${esc(s)}</code>`;
const kv = (k,html) => `<div class="kv"><dt>${esc(k)}</dt><dd>${html}</dd></div>`;
const btn = (action, label, name='', primary=false, value='') => `<button type="button" class="btn ${primary?'primary':''}" data-action="${action}" data-value="${esc(value)}">${name?icon(name):''}${esc(label)}</button>`;
const tool = (action,label,name,value='')=>`<button class="icon" type="button" data-action="${action}" data-value="${esc(value)}" aria-label="${esc(label)}" title="${esc(label)}">${icon(name,19)}</button>`;
const tag = (s, tone='')=>`<span class="tag ${tone}">${esc(s)}</span>`;
const blank = (text,ico='folder',extra='')=>`<div class="blank">${icon(ico,24)}<div>${esc(text)}</div>${extra}</div>`;
const heading = (title,desc,buttons='')=>`<div class="heading"><div><h1>${esc(title)}</h1><p>${esc(desc)}</p></div><div class="actions">${buttons}</div></div>`;
const section = (name,ico,body,go='',label='查看全部',filter='')=>`<section class="card"><div class="sectionhead"><h2>${ico?icon(ico,19):''}${esc(name)}</h2>${go?`<button class="link" data-go="${go}" data-filter="${filter}">${label}${icon('right',14)}</button>`:''}</div>${body}</section>`;
const warning = items => items.length ? `<div class="warning"><ul>${items.map(s=>`<li>${esc(s)}</li>`).join('')}</ul></div>` : '';
const join = (parent,name) => parent.replace(/[\\/]+$/, '')+(parent.includes('\\')?'\\':'/')+name;
const panel=$('#panel'), picker=$('#picker');
let token;
function launchToken() {
  const key=location.hash.slice(1);
  try {
    if(!key) return sessionStorage.getItem('ratoon');
    sessionStorage.setItem('ratoon',key);
    history.replaceState(null,'',location.pathname);
  } catch {
    // Restricted browsers can still use the key from the launch URL.
  }
  return key;
}
let data, page='home', projects, tasks, logs, activeFilter='', timer, draft, busy=false;
const project = path => data.projects.find(p=>p.path===path);
const projectNumber = path=>data.projects.findIndex(p=>p.path===path);
const done = t=>t.queue==='完成';
const review = t=>t.queue==='待验收';
const waiting = t=>t.queue==='等拍板';
const active = t=>!done(t)&&t.queue!=='待收尾';
const countOpen = p=>p.tasks.filter(active).length;
const mine = t=>waiting(t)||review(t);
const work = t=>['待办','进行中','等外部'].includes(t.queue);
const tone = t=>review(t)?'blue':waiting(t)?'amber':t.queue==='记录冲突'?'bad':done(t)?'gray':'';
const timeLabel = ts => new Date(ts*1000).toLocaleString('zh-CN',{year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false});
const today = ()=>new Date().toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit',hour12:false});
function toast(message) {
  clearTimeout(timer);
  $('#toast').textContent=message;
  timer=setTimeout(()=>$('#toast').textContent='',3400);
}
function fail(err) {
  const box = picker.open?$('#picker .error'):panel.open?$('#panel .error'):$('#settings-error');
  if (box) {
    box.textContent=err.message;
    box.scrollIntoView({block:'nearest'});
  } else if (data) toast(err.message);
  else $('#content').innerHTML=warning([err.message]);
}
async function api(action,payload={}) {
  // Only time out reads. A confirmed write may still be completing on disk.
  const controller=action==='state'?new AbortController():null;
  const timeout=controller && setTimeout(()=>controller.abort(),15000);
  try {
    const res=await fetch('/api/'+action,{method:'POST',signal:controller?.signal,
      headers:{'Content-Type':'application/json','X-Ratoon-Token':token||''},body:JSON.stringify(payload)});
    const result=await res.json();
    if(!res.ok) throw Error(result.error||'请求失败');
    return result;
  } catch(error) {
    if(controller?.signal.aborted) throw Error('读取本机数据超过 15 秒。请检查终端窗口是否仍在运行，或稍后重试。');
    if(error instanceof TypeError) throw Error('无法连接本机服务，请检查终端窗口是否仍在运行。');
    if(error instanceof SyntaxError) throw Error('本机服务返回了无法识别的内容，请使用启动窗口里的完整链接。');
    throw error;
  } finally {
    clearTimeout(timeout);
  }
}
async function start() {
  if(location.protocol==='file:') return;
  const content=$('#content');
  try {
    token=token||launchToken();
    if(!token) throw Error('此页面缺少启动凭据。请打开终端中显示的完整链接，保留 # 及其后面的内容。');
    content.innerHTML='<p role="status">正在读取本机数据…</p>';
    load(await api('state'));
    $('.brand').disabled=false;
  } catch(error) {
    data=undefined;
    for(const selector of ['nav','.tools','#issues','footer']) $(selector).innerHTML='';
    content.innerHTML=`<section class="card startup" role="alert">
      <h1>无法打开 Ratoon Index</h1><p>${esc(error.message)}</p>
      <p>如果已关闭终端，请在 Ratoon 根目录双击 <strong>Ratoon Index.command</strong>，使用新打开的页面。</p>
      ${token?btn('retry','重新连接','refresh',true):''}</section>`;
  }
}
function load(result) {
  data=result;
  data.updated=today();
  projects=data.projects.filter(p=>p.bound);
  tasks=projects.flatMap(p=>p.tasks);
  logs=data.logs.flatMap((g,i)=>g.rows.map(row=>({...row,group:i}))).sort((a,b)=>b.ts-a.ts);
  render();
}
function go(next,filter='') {
  if(panel.open) panel.close();
  page=next;
  activeFilter=filter;
  render();
  window.scrollTo(0,0);
}
function render() {
  $('nav').innerHTML=Object.entries(pages).map(([key,label])=>`<button data-go="${key}" ${page===key?'aria-current="page"':''}>${label}</button>`).join('');
  $('.tools').innerHTML=`<small>${data.updated} 更新</small>`+tool('refresh','刷新本机数据','refresh')+tool('settings','设置','settings');
  if(page==='settings') $('[data-action="settings"]').setAttribute('aria-current','page');
  $('footer').innerHTML=`<span>${icon('monitor',15)}仅本机运行 · Ratoon Index v${esc(data.version)}</span><span>协议 ${esc(data.protocol||'未连接')} · ${data.settings.roots.length} 个搜索目录</span>`;
  $('#issues').innerHTML=warning(data.warnings.slice(0,6));
  $('#content').innerHTML=({home,projects:projectList,tasks:taskList,skills:skillList,logs:logList,settings:settingsView})[page]();
  if($('#results')) filtered();
}
const openProject = btn('new','新建项目','plus',true);
const choose = btn('settings','设置搜索范围','folder');
function projectRow(p) {
  const i=projectNumber(p.path);
  const tone={'已接入':'','待完善':'amber','绑定异常':'bad','其他绑定':'gray'}[p.status];
  return `<button class="row" data-action="project" data-value="${i}"><span class="tile t${i%4}">${icon('folder',20)}</span>
    <span class="grow"><b>${esc(p.name)}</b><small class="clip">${esc(page==='projects'?p.path:(p.next||p.issues[0]||p.path))}</small></span>
    <span class="tail">${p.bound?countOpen(p)+' 项待处理':''}${tag(p.status,tone)}${icon('right',15)}</span></button>`;
}
function taskRow(t,selectable=false) {
  const i=tasks.indexOf(t), name=project(t.project).name;
  const context=t.prompt||t.feedback||'';
  const row=`<button class="row" data-action="task" data-value="${i}">
    <span class="grow"><b>${esc(t.title)}</b><small>${esc(name)} · #${t.number}${context?' · '+esc(context):''}</small></span>
    <span class="tail">${tag(t.queue,tone(t))}${icon('right',15)}</span></button>`;
  return selectable?`<div class="taskline"><input type="checkbox" class="taskpick" aria-label="选择 #${t.number}" value="${i}">${row}</div>`:row;
}
function logName(i) {
  const g=data.logs[i];
  if(g.archive) return '历史归档';
  return g.projects.length>1?`共用日志 · ${g.projects.length} 个项目`:project(g.projects[0]).name;
}
function logProject(row) {
  if(row.owner) return project(row.owner).name;
  return row.project||'未标注项目';
}
function logRow(row,compact=false) {
  const label=logProject(row)+(row.section?' · #'+row.section:'');
  const skills=(row.skills||[]).map(s=>tag(s,'blue')).join('');
  return `<div class="row logrow"><span class="grow">
    <span>${esc(row.summary)}</span><small>${esc(label)} · ${esc(row.agent)}${compact?' · '+timeLabel(row.ts):''}</small>
    ${skills&&!compact?`<span class="line logskills">${skills}</span>`:''}
    </span>${compact?'':`<time class="logtime">${timeLabel(row.ts)}</time>`}</div>`;
}
function bamboo() {
  return `<svg viewBox="0 0 410 235" aria-hidden="true" preserveAspectRatio="xMaxYMid slice" fill="currentColor">
    <circle cx="238" cy="138" r="117" opacity=".055"/><circle cx="238" cy="138" r="92" opacity=".07"/>
    <g opacity=".12"><path d="M360 245l-8-91 21-4 9 98zm-9-95-9-90 20-4 10 90zm-10-94-8-68h19l9 63z"/>
    <path d="M369 157q-39-72-113-103 61 17 113 103m-27-36q-41-8-74 11 22-25 74-11m-31-31q-4-34-36-57 9 37 36 57m-1-2q-37-7-72 9 47 6 72-9"/></g>
    <g opacity=".6"><path d="M192 242l32-103 21 4-31 99zm33-108 26-90 21 5-26 90zm28-95 16-52h20l-17 57z"/>
    <path d="M231 145q32-49 121-77-81 32-121 89zm25-18q0-49 54-87-13 57-54 87m35-29q30-37 97-34-57 32-97 34m-16 7q42-8 87 33-67-7-87-33m-27 24q57-12 85 47-66-20-85-47"/>
    <path d="M234 139Q185 76 87 76q88 7 144 72m-14-30Q195 61 146 39q18 52 71 79m-48-24Q113 50 60 74q66 11 109 20m-7-4q-62-3-95 51 63-21 95-51m33 14q-45 1-68 60 54-31 68-60"/></g>
  </svg>`;
}
function home() {
  const open=tasks.filter(work);
  const focus=tasks.filter(mine);
  const counts=[['项目','folder',projects.length,'projects','bound'],['待推进','todo',open.length,'tasks','work'],
    ['等我拍板','decision',tasks.filter(waiting).length,'tasks','等拍板'],['等我验收','review',tasks.filter(review).length,'tasks','待验收']];
  const metrics=`<div class="card metrics">${counts.map(([s,ico,n,key,f])=>`<button class="metric" data-go="${key}" data-filter="${f}">${icon(ico,18)}<span>${s}</span><b>${n}</b></button>`).join('')}</div>`;
  const top=heading('项目总览',projects.length?'已绑定到当前 Ratoon 的项目与工作进展':'在本机查看项目、待办和积累的方法',(projects.length?btn('settings','搜索范围','folder'):'')+openProject);
  const other=data.projects.filter(p=>!p.bound).length;
  const intro=!projects.length?`<section class="hero">${bamboo()}<h2>${data.settings.roots.length?'尚未找到已绑定的项目':'从一个工作区开始'}</h2>
    <p>选择存放项目的文件夹，自动发现其中已绑定 Ratoon 的项目。</p>
    ${btn('settings','选择项目目录','folder',true)}</section>`:'';
  const skillIntro=section('Skill 库 · '+data.skills.length,'skill',
    ['生效','候选','内置','停用'].map(s=>`<button class="row" data-go="skills" data-filter="${s}"><span class="grow">${s}</span>${data.skills.filter(k=>k.状态===s).length}${icon('right',14)}</button>`).join(''),'skills');
  const notices=other?`<div class="warning between">另有 ${other} 个目录绑定异常或指向其他 Ratoon。<button class="link" data-go="projects" data-filter="other">检查绑定 ${icon('arrow')}</button></div>`:'';
  const decisions=section('需要你处理 · '+focus.length,'decision',focus.slice(0,5).map(t=>taskRow(t)).join('')||blank('暂无待拍板或待验收的事项','check'),'tasks','查看全部','mine');
  const group=section('项目','folder',projects.slice(0,6).map(projectRow).join('')||blank('添加搜索目录或新建项目后，这里会显示项目进度。'),'projects');
  const recent=section('最近活动','log',logs.filter(l=>!data.logs[l.group].archive).slice(0,5).map(l=>logRow(l,true)).join('')||blank('暂无可读的日志记录','log'),'logs');
  return top+notices+intro+metrics+`<div class="columns"><div class="stack">${projects.length?decisions+group:skillIntro}</div><div class="stack">${recent}${projects.length?skillIntro:''}</div></div>`;
}
function filters(placeholder,choices,defaults='',projectFilter=false) {
  const options=(items,val)=>items.map(([k,v])=>`<option value="${esc(k)}" ${val===k?'selected':''}>${esc(v)}</option>`).join('');
  return `<div class="filters"><label>${icon('search')}<input type="search" aria-label="${placeholder}" id="query" placeholder="${placeholder}"></label>
    ${projectFilter?`<select id="byproject" aria-label="所属项目">${options([['','全部项目'],...projects.map(p=>[p.path,p.name])],'')}</select>`:''}
    <select id="filter" aria-label="筛选范围">${options(choices,activeFilter||defaults)}</select></div><div id="results"></div>`;
}
function projectList() {
  return heading('项目',`当前绑定 ${projects.length} 个 · 另有 ${data.projects.length-projects.length} 个目录可检查`,choose+openProject)+
    filters('搜索名称或路径',[['','全部目录'],['bound','当前绑定'],['已接入','已接入'],['待完善','待完善'],['绑定异常','绑定异常'],['other','其他目录']]);
}
function taskList() {
  const choices=[['open','全部待处理'],['mine','等我处理'],['work','待推进'],...['待办','进行中','等外部','等拍板','待验收','待收尾','记录冲突','完成'].map(s=>[s,s]),['all','全部节']];
  return heading('待办','点开一项可拍板、验收或调整状态。选择项目后可批量处理。')+
    '<div id="queueTabs" class="queueTabs"></div>'+
    filters('搜索节号、标题、项目或反馈',choices,'open',true);
}
function taskResults(owner,f,match) {
  const scoped=tasks.filter(t=>!owner||t.project===owner);
  const fits=(t,filter)=>filter==='all'||(filter==='open'?active(t):filter==='mine'?mine(t):filter==='work'?work(t):t.queue===filter);
  $('#queueTabs').innerHTML=[['open','待处理'],['等拍板','等我拍板'],['待验收','等我验收'],['待收尾','已验收待收尾'],['记录冲突','记录冲突'],['完成','已完成']].map(([key,name])=>
    `<button class="queueTab" data-action="queue" data-value="${key}" aria-pressed="${f===key}">${name} <strong>${scoped.filter(t=>fits(t,key)).length}</strong></button>`).join('');
  const list=scoped.filter(t=>fits(t,f)&&match('#'+t.number,t.title,t.trigger,t.prompt,t.feedback,project(t.project).name));
  const selectable=t=>owner&&active(t);
  const some=list.some(selectable);
  const hint=f==='待收尾'?'已记录你的验收结果。Agent 补齐证据、入口与索引后，再把节移到完成。':
    f==='记录冲突'?'这些节的目录、状态或交付记录不一致。请先打开核对，系统不会自动通过验收。':'';
  $('#results').innerHTML=(hint?`<p class="note">${hint}</p>`:'')+`<div class="taskbar between">
    <div class="line">${some?'<label><input id="pickAll" type="checkbox"> 全选当前结果</label>':''}<small role="status">共 ${list.length} 项</small></div>
    ${some?'<button class="btn primary" id="batch" data-action="batch" disabled>批量处理</button>':''}</div>
    <div class="card">${list.map(t=>taskRow(t,selectable(t))).join('')||blank('暂无符合条件的记录','check')}</div>`;
}
function skillList() {
  return heading('Skill 库',`个人库与领域内置共 ${data.skills.length} 项，使用项目以登记记录为准。`)+
    filters('搜索名称、用途、领域或使用项目',[['','全部状态'],...['生效','候选','内置','停用'].map(s=>[s,s])]);
}
function logList() {
  const notices=data.logs.filter(g=>g.notice).map(g=>g.file+' · '+g.notice);
  const sources=data.logs.map((g,i)=>[String(i),logName(i)+' · '+g.file.split(/[\\/]/).pop()]);
  return heading('Log','每份日志显示最近 200 行中的有效记录。项目筛选只显示归属明确的记录。',btn('settings','读取设置','settings'))+
    warning(notices)+filters('搜索项目、节号、Skill、执行者或摘要',[['','全部当前日志'],...sources],'',true);
}
function filtered() {
  const q=$('#query').value.trim().toLowerCase(), f=$('#filter').value, owner=$('#byproject')?.value;
  const match=(...s)=>s.join(' ').toLowerCase().includes(q);
  let html='', n=0;
  if(page==='projects') {
    const list=data.projects.filter(p=>match(p.name,p.path,p.next)&&(!f||(f==='bound'?p.bound:f==='other'?!p.bound:p.status===f)));
    n=list.length;
    html=list.map(projectRow).join('');
  } else if(page==='tasks') {
    return taskResults(owner,f,match);
  } else if(page==='skills') {
    const list=data.skills.filter(s=>(!f||s.状态===f)&&match(s.名称,s.用途与触发,s.适用领域,s.用过的项目));
    n=list.length;
    html=list.map(s=>`<button class="card skill" data-action="skill" data-value="${data.skills.indexOf(s)}">
       <span class="between"><b>${esc(s.名称)}</b>${tag(s.状态,({候选:'amber',停用:'gray',内置:'blue'})[s.状态])}</span>
       <small class="clip">${esc(s.用途与触发)}</small>
       <span class="line"><small>${esc(s.适用领域)}</small><small>·</small>${code(s.版本)}<span class="grow"></span>${icon('right',15)}</span></button>`).join('');
  } else {
    const list=logs.filter(r=>(f?String(r.group)===f:!data.logs[r.group].archive)&&(!owner||r.owner===owner)
      &&match(r.agent,r.summary,logProject(r),r.section?'#'+r.section:'',...(r.skills||[])));
    n=list.length;
    html=list.map(l=>logRow(l)).join('');
  }
  $('#results').innerHTML=`<div class="seclabel" role="status">共 ${n} 项</div><div class="${page==='skills'&&n?'grid':'card'}">${html||blank('暂无符合条件的记录','search')}</div>`;
}

function show(title,body,actions='') {
  panel.innerHTML=`<div class="paneltop"><h2 id="panel-title">${esc(title)}</h2>${tool('close','关闭','close')}</div><div class="dialogbody">${body}</div>
    <div class="error" role="alert"></div>${actions?`<div class="dialogactions">${actions}</div>`:''}`;
  if(!panel.open) panel.showModal();
  panel.scrollTop=0;
}
function detail(i,success='') {
  const p=data.projects[i];
  const ids=data.logs.findIndex(g=>g.projects.includes(p.path));
  const pending=p.tasks.filter(active);
  const used=data.skills.filter(s=>s.用过的项目?.split(/[、，,；;]/).some(v=>v.trim()===p.name));
  show(p.name,`${success?`<div class="note" role="status">${esc(success)}</div>`:''}<div class="between">${tag(p.status,p.status==='已接入'?'':'amber')}${p.bound?`<small>${pending.length} 项待处理 · ${p.tasks.filter(done).length} 项已完成 · ${p.tasks.filter(t=>t.queue==='待收尾').length} 项待收尾</small>`:''}</div>
    ${warning(p.issues)}<dl>${kv('项目目录',code(p.path))}${kv('Ratoon',code(p.root||'无法解析'))}${kv('Log',code(p.log||'无法解析'))}
    ${p.description?kv('简介',esc(p.description)):''}
    ${p.products.length?kv('产物线',p.products.map(esc).join('<br>')):''}
    ${p.bound?kv('下一步',esc(p.next||'入口未填写')):''}</dl>
    <div class="actions">${btn('repair','检查与修复绑定','settings',false,i)}${ids>=0?btn('showLog','查看日志','log',false,i):''}</div>
    ${p.bound?`<div class="between"><h3>未完成的节</h3><button class="link" data-action="showTasks" data-value="${i}">查看全部节</button></div>
    <div class="card">${pending.map(t=>taskRow(t)).join('')||blank('暂无可显示的未完成节','check')}</div>`:''}
    ${p.bound&&used.length?`<h3>Skill 索引中的同名项目</h3><div class="actions">${used.map(s=>btn('skill',s.名称,'skill',false,data.skills.indexOf(s))).join('')}</div>`:''}`,
    btn('copy','复制项目路径','copy',false,p.path)+btn('close','完成','',true));
}
let editing;
const itemRef=t=>({number:t.number,rev:t.rev});
const taskActions={accept:'验收通过',changes:'退回修改',decide:'记录拍板',review:'标为待验收',ask:'标为等拍板',start:'设为进行中',todo:'移回待办',external:'等待外部'};
const taskHint={
  accept:'请确认你已检查并认可所选成品。通过后不再催验，交由 Agent 收尾。已在完成目录的节会保留原位置。',
  changes:'说明哪里需要修改。退回后由 Agent 继续处理，重新交付后再验收。',
  decide:'写明你的选择和边界。拍板后进入进行中，不代表已验收。',
  review:'说明需要检查的成品和验收方法。此操作会把节放入等我验收。',
  ask:'写一个需要决定的具体问题。此操作会把节放入等我拍板。',
  external:'写明正在等待的人或事项，开始日期自动记录。',
  todo:'回到待办列表，保留之前的操作记录。',start:'继续推进，移出拍板和验收列表。'
};
async function taskDetail(i) {
  const t=tasks[i];
  const extra=await api('task-detail',{project:t.project,...itemRef(t)});
  const body=`<div class="between">${tag(t.queue,tone(t))}${btn('project',project(t.project).name,'folder',false,projectNumber(t.project))}</div>
    ${t.prompt?`<div class="note">${esc(t.prompt)}</div>`:''}
    <dl>${kv('原状态',esc(t.status))}${kv('交付状态',esc(t.delivery||'未填写'))}
    ${t.feedback?kv('用户反馈',esc(t.feedback)):''}${kv('触发',esc(t.trigger||'—'))}${kv('结论',esc(t.outcome||'—'))}</dl>
    <details class="evidence"><summary>验收依据和节文件</summary>
      ${Object.entries(extra).map(([k,v])=>`<h3>${esc(k)}</h3><p>${esc(v)}</p>`).join('')||'<p>节文件没有填写相关依据。</p>'}
      <p>${code(t.file)}</p>${btn('copy','复制节路径','copy',false,t.file)}</details>`;
  const title='#'+t.number+' · '+t.title;
  if(done(t)||t.status==='完成'&&t.queue==='待收尾') return show(title,body,btn('close','关闭详情','',true));
  editing={title,body,rows:[t],note:'',action:t.queue==='待收尾'?'changes':waiting(t)?'decide':review(t)||t.status==='完成'?'accept':''};
  taskForm();
}
function batchTasks() {
  const rows=$$('.taskpick:checked').map(input=>tasks[+input.value]);
  if(!rows.length)return;
  editing={title:'批量处理 · '+rows.length+' 项',body:`<p>${esc(project(rows[0].project).name)} · 已选择 ${rows.length} 项</p>`,rows,note:'',action:''};
  taskForm();
}
function taskForm() {
  const {rows,action,body,title,note}=editing;
  const choices=Object.entries(taskActions).filter(([key])=>rows.every(t=>t.status==='完成'?key==='accept':t.queue==='待收尾'?key==='changes':rows.length===1||!['decide','ask'].includes(key)));
  show(title,body+`<label class="field" for="taskAction">处理方式</label>
    <select id="taskAction"><option value="">选择操作</option>${choices.map(([k,v])=>`<option value="${k}" ${k===action?'selected':''}>${v}</option>`).join('')}</select>
    <p id="taskHint"></p><label class="field" for="taskNote">决定或备注</label>
    <input id="taskNote" maxlength="320" value="${esc(note)}">`,
    btn('close','取消')+btn('taskPreview','预览变更','right',true));
  actionHint();
}
function actionHint(){
  const a=$('#taskAction').value;
  $('#taskHint').textContent=taskHint[a]||'';
  $('#taskNote').placeholder=['decide','ask','changes','external'].includes(a)?'必填，请写明具体内容':'可选，留给项目 Agent';
  $('[data-action="taskPreview"]').disabled=!a;
}
async function taskPreview() {
  const rows=editing.rows;
  editing.action=$('#taskAction').value;
  editing.note=$('#taskNote').value.trim();
  const plan=await api('task-preview',{project:rows[0].project,items:rows.map(itemRef),action:editing.action,note:editing.note});
  const summary=`<p>${esc(project(rows[0].project).name)} · 将写入 ${rows.length} 份节文件</p>
    <div class="note">${esc(taskHint[editing.action])}</div>${plan.note?`<p>备注 · ${esc(plan.note)}</p>`:''}
    <div class="card previews">${plan.rows.map(t=>`<div class="row"><span class="grow"><b>#${t.number} · ${esc(t.title)}</b><small>${esc(t.before)} → ${esc(t.status)} · ${esc(t.delivery)}</small></span></div>`).join('')}</div>
    <p>${esc(plan.index)}</p><p>保留原有记录，项目 Agent 下次读取时可见。</p>`;
  show('确认'+plan.label,summary,btn('taskBack','返回修改')+btn('taskApply','确认写入 '+rows.length+' 项','check',true,plan.token));
}
async function taskApply(token) {
  const previous=page==='tasks'?['#byproject','#filter','#query'].map(id=>[id,$(id).value]):[];
  const result=await api('task-apply',{token});
  panel.close();
  try {
    load(await api('state'));
    for(const [id,value] of previous) $(id).value=value;
    if(previous.length)filtered();
    toast('已写入 '+result.count+' 项 · '+taskActions[editing.action]);
  } catch { toast('变更已写入，请刷新本机数据。'); }
  editing=null;
}
function skillDetail(i) {
  const s=data.skills[i];
  show(s.名称,`<dl>${Object.entries(s).filter(([k])=>k!=='名称').map(([k,v])=>kv(k==='path'?'文件':k,k==='path'?code(v):esc(v))).join('')}</dl>`,
    btn('copy','复制 Skill 路径','copy',false,s.path)+btn('close','完成','',true));
}
let sequence=0;
function pathField(id,label,value='',file=false,placeholder='输入路径或选择文件夹') {
  return `<div class="fields"><label class="field" for="${id}">${label}</label>
    <div class="actionline"><input id="${id}" type="text" value="${esc(value)}" autocomplete="off" placeholder="${placeholder}">
    ${btn(file?'pickfile':'pick','浏览','folder',false,id)}</div></div>`;
}
function pathLine(key,value) {
  const id='dir'+(++sequence), files=key==='external';
  return `<li class="actionline"><input type="text" aria-label="${files?'外部日志路径':'项目搜索路径'}" id="${id}" value="${esc(value)}" autocomplete="off" placeholder="${files?'选择允许读取的 .jsonl 文件':'输入路径或选择项目目录'}">
  ${btn(files?'pickfile':'pick','浏览','folder',false,id)}${tool('remove','移除此路径','close')}</li>`;
}
function settingsView() {
  const s=data.settings;
  return `<div class="settings">${heading('设置','配置仅保存在本机。移除搜索路径不会删除文件。')}
    <section class="card formcard"><div class="between"><h2>Ratoon 目录</h2><button class="link" data-action="defaultRoot">使用随附目录</button></div>
    <p>切换后将从所选目录读取协议、模板和 Skill 库，已有项目的绑定保持不变。</p>
    ${pathField('root','协议文件夹',s.root)}</section>
    <section class="card formcard"><h2>项目搜索范围</h2>
    <p>选择一个或多个工作区，也可单独选择一个项目。仅搜索其中的 .ratoon.local，跳过备份、隐藏子目录、依赖和符号链接。</p>
    <ul id="roots">${(s.roots.length?s.roots:['']).map(v=>pathLine('roots',v)).join('')}</ul>
    <button class="link" data-action="line" data-value="roots">${icon('plus')}添加搜索目录</button></section>
    <section class="card formcard"><h2>外部和共用日志</h2>
    <p>共用日志按项目名区分。要查看旧账，请单独添加 log-archive.jsonl，再到 Log 页选择历史归档。</p>
    <ul id="external">${s.external.map(v=>pathLine('external',v)).join('')}</ul>
    <button class="link" data-action="line" data-value="external">${icon('plus')}允许读取一份日志</button></section>
    <div id="settings-error" class="error" role="alert"></div>
    <div class="between"><div class="actions">${btn('save','保存并扫描','check',true)}${btn('cancelSettings','取消')}</div>
    <button class="link" data-action="exit">退出本机服务</button></div></div>`;
}
let inputTarget, asFile;
async function browse(path) {
  if(!picker.open) picker.showModal();
  picker.innerHTML=`<div class="paneltop"><h2 id="picker-title">${asFile?'选择日志文件':'选择文件夹'}</h2>${tool('dismiss','关闭浏览','close')}</div>
    <div class="dialogbody"><div class="actionline">${tool('homeDir','个人目录','folder')}<input aria-label="当前目录" id="here" value="${esc(path)}">${btn('gotoDir','前往')}</div>
    <div id="location"></div></div><div class="error" role="alert"></div>`;
  const view=await api('browse',{path,files:asFile});
  $('#here').value=view.path;
  $('#location').innerHTML=`<div class="between"><button class="link" data-action="dir" data-value="${esc(view.up)}">${icon('up')}上一级</button>
    ${asFile?'<small>仅显示 .jsonl 文件</small>':btn('chooseDir','选择此文件夹','check',true,view.path)}</div>
    <div class="pickerlist">${[...view.dirs,...view.files].map((name,i)=>`<button class="pickrow" data-action="${i<view.dirs.length?'dir':'chooseDir'}" data-value="${esc(join(view.path,name))}">${icon(i<view.dirs.length?'folder':'file')}${esc(name)}</button>`).join('')||blank('当前目录没有可选项')}</div>`;
}
function edit(change) {
  draft=change;
  const repair=change.mode==='repair';
  const p=repair?project(change.path):null;
  const root=data.settings.roots.length===1?data.settings.roots[0]:'';
  const scope=change.parent||(project(root)?root.slice(0,Math.max(root.lastIndexOf('/'),root.lastIndexOf('\\'))):root);
  show(repair?'检查与修复绑定':'新建项目',
    (repair?`<dl>${kv('项目',code(p.path))}${kv('原协议目录',code(p.root||'未识别'))}${kv('原 Log',code(p.log||'未识别'))}</dl>${warning(p.issues)}`:
    `<div class="fields"><label class="field" for="name">项目名称</label><input id="name" placeholder="也是项目文件夹名" maxlength="100" value="${esc(change.name)}"></div>
    ${pathField('parent','存放项目的上级目录',scope)}
    <div class="fields"><label class="field" for="description">一句话简介（可选）</label><input id="description" maxlength="240" placeholder="给谁使用，解决什么问题" value="${esc(change.description)}"></div>`)+
    `<div class="fieldset"><div class="between"><h3>绑定 Ratoon</h3><small>可在设置中切换</small></div>${code(data.settings.root)}</div>
    <h3>Log 位置</h3>
    ${p?.suggestLocal?'<div class="note">旧路径失效，已在当前项目内找到同名日志。建议沿用该文件。</div>':''}
    <label class="radio"><input name="mode" type="radio" value="own" ${!change.custom?'checked':''}>项目内独立日志</label>
    <small id="autoLog"></small>
    <label class="radio"><input name="mode" type="radio" value="custom" ${change.custom?'checked':''}>自定义路径或沿用已有日志</label>
    <div id="custom">${pathField('log','Log 文件',change.log||'',true,'输入 .jsonl 绝对路径')}</div>
    <div class="note">${repair?'只更新本机绑定及忽略规则，必要时创建空日志。原日志会保留。':'创建项目骨架并加入搜索范围。项目入口保留待填写的模板，已有内容会在写入前检查。'}</div>`,
    btn('close','取消')+btn('preview','预览变更','arrow',true));
  updateEdit();
  if(!repair) $('#name').focus();
}
function updateEdit() {
  const own=$('[name="mode"]:checked').value==='own';
  $('#custom').hidden=own;
  $('#autoLog').hidden=!own;
  const p=draft.mode==='repair'?draft.path:join($('#parent').value||'项目位置',$('#name').value||'项目名称');
  $('#autoLog').textContent=join(p,'.ratoon-log.jsonl');
}
async function preview() {
  const repair=draft.mode==='repair';
  if(!repair) {
    draft.parent=$('#parent').value.trim();
    draft.name=$('#name').value.trim();
    draft.description=$('#description').value.trim();
    if(!draft.name||/[\/\\]/.test(draft.name)||draft.name.startsWith('.')) throw Error('请填写不含路径分隔符的项目名称');
    if(!draft.parent) throw Error('请选择项目的上级目录');
    draft.path=join(draft.parent,draft.name);
  }
  draft.custom=$('[name="mode"]:checked').value==='custom';
  draft.log=draft.custom?$('#log').value.trim():'';
  if(draft.custom&&!draft.log) throw Error('请填写日志文件路径');
  const plan=await api('preview',draft);
  const old=plan.previous;
  const summary=`<dl>${kv('项目目录',code(plan.path))}
    ${repair?kv('原 Ratoon',code(old.ratoon||'未知'))+kv('原日志',code(old.log||'未知')):''}
    ${kv('绑定目录',code(plan.root))}${kv('日志文件',code(plan.log))}</dl>
    ${plan.existingLog?warning(['将沿用这份现有日志，其他项目也可能正在写入。不会覆盖或搬移原日志。']):''}
    ${plan.dirs.length?`<h3>新建目录</h3><small>${plan.dirs.map(esc).join('、')}</small>`:''}
    <h3>文件变更</h3>${plan.files.map(r=>`<div class="row">${code(r.path)}${tag(r.action,'gray')}</div>`).join('')}
    <p>本机设置会保存搜索范围。外部或共用日志须另行允许读取。</p>`;
  show('确认变更',summary,btn('edit','返回修改')+btn('apply',repair?'确认修复':'确认创建','check',true,plan.token));
}
async function run(target) {
  const a=target.dataset.action, v=target.dataset.value;
  if(a==='retry') return start();
  if(target.dataset.go) return go(target.dataset.go,target.dataset.filter);
  switch(a) {
    case 'settings': return go('settings');
    case 'cancelSettings': return go('home');
    case 'line':
      $('#'+v).insertAdjacentHTML('beforeend',pathLine(v,''));
      return $('#'+v+' li:last-child input').focus();
    case 'remove': return target.closest('li').remove();
    case 'defaultRoot': $('#root').value=data.defaultRoot; return;
    case 'save': {
      const list=id=>$$(id+' input').map(input=>input.value.trim()).filter(Boolean);
      const updated=await api('save',{root:$('#root').value.trim(),roots:list('#roots'),external:list('#external')});
      page='home'; activeFilter=''; load(updated); window.scrollTo(0,0); toast('已保存 · 找到 '+projects.length+' 个当前项目');return;
    }
    case 'refresh': load(await api('state')); toast('本机数据已刷新');return;
    case 'dir': return browse(v);
    case 'homeDir': return browse(data.home);
    case 'gotoDir': return browse($('#here').value.trim());
    case 'pick':case 'pickfile': {
      inputTarget=$('#'+v);
      asFile=a==='pickfile';
      let path=inputTarget.value.trim();
      if(asFile)path=path.slice(0,Math.max(path.lastIndexOf('/'),path.lastIndexOf('\\'),0));
      return browse(path||data.home);
    }
    case 'chooseDir': inputTarget.value=v;picker.close();inputTarget.dispatchEvent(new Event('input',{bubbles:true})); return;
    case 'dismiss':return picker.close();
    case 'new':return edit({mode:'new'});
    case 'repair': {
      const p=data.projects[+v];
      return edit({mode:'repair',path:p.path,custom:!p.suggestLocal&&!!p.log&&p.log!==join(p.path,'.ratoon-log.jsonl'),log:p.log});
    }
    case 'edit': return edit(draft);
    case 'preview':return preview();
    case 'apply': {
      const result=await api('apply',{token:v});
      panel.close();page='projects';activeFilter='';
      load(await api('state'));
      const i=projectNumber(result.path);
      if(i!==-1) detail(i,draft.mode==='new'?'项目已创建。确认蓝图后，在 00_根/入口.md 和全貌.md 中补齐项目内容。':'已更新本机绑定，原日志内容已保留。');
      else toast('文件已写入，请检查搜索范围');
      return;
    }
    case 'project':return detail(+v);
    case 'showTasks':go('tasks','all');$('#byproject').value=data.projects[+v].path;filtered();return;
    case 'showLog':go('logs');$('#byproject').value=data.projects[+v].path;filtered();return;
    case 'exit':return show('退出本机服务','<p>这会关闭本次启动的 Index 服务。项目和日志会保留，下次可以重新启动。</p>',btn('close','取消')+btn('stop','确定退出','',true));
    case 'stop':
      await api('stop');
      token=null;
      try { sessionStorage.removeItem('ratoon'); } catch { /* Storage may be unavailable. */ }
      document.body.innerHTML='<main class="shell"><h1>Ratoon Index 已退出</h1><p>可以关闭此标签页了。</p></main>';
      return;
    case 'task':return taskDetail(+v);
    case 'queue':$('#filter').value=v;filtered();return;
    case 'batch':return batchTasks();
    case 'taskBack':return taskForm();
    case 'taskPreview':return taskPreview();
    case 'taskApply':return taskApply(v);
    case 'skill':return skillDetail(+v);
    case 'copy':await navigator.clipboard.writeText(v);target.textContent='已复制';return;
    case 'close':return panel.close();
  }
}
document.addEventListener('input',e=>{
  if(['query','filter','byproject'].includes(e.target.id)) filtered();
  if(e.target.id==='taskAction')actionHint();
  if(e.target.id==='pickAll'||e.target.classList.contains('taskpick')){
    const items=$$('.taskpick');
    if(e.target.id==='pickAll')items.forEach(el=>el.checked=e.target.checked);
    const count=items.filter(el=>el.checked).length;
    $('#pickAll').checked=count===items.length;
    $('#pickAll').indeterminate=count>0&&count<items.length;
    $('#batch').disabled=!count;
    $('#batch').textContent=count?'批量处理 '+count+' 项':'批量处理';
  }
  if(panel.open && $('#autoLog'))updateEdit();
});
document.addEventListener('keydown',e=>{
  if(e.target.id==='here'&&e.key==='Enter') $('[data-action="gotoDir"]').click();
});
document.addEventListener('click',async e=>{
  const button=e.target.closest('button');
  if(!button || busy) return;
  busy=true;
  const canWait=['save','apply','preview','refresh','taskPreview','taskApply'].includes(button.dataset.action);
  const previous=button.innerHTML;
  if(canWait) {button.disabled=true;button.textContent='处理中…';}
  try { await run(button); } catch(error){ fail(error); }
  finally {
    if(canWait&&button.isConnected){button.disabled=false;button.innerHTML=previous;}
    busy=false;
  }
});
start();
