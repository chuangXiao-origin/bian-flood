'use strict';
const ptLabel=p=>p[0].toFixed(5)+'° E，'+p[1].toFixed(5)+'° N';
const field=(name,content)=>'<label class="field">'+name+content+'</label>';
const fieldSelect=(id,o,n)=>'<select id="'+id+'">'+options(o,n)+'</select>';
function setMode(mode,msg){S.mode=mode;hint(msg);map.closePopup();draw()}
function inside([x,y]){return x>=114.322&&x<=114.371&&y>=34.7805&&y<=34.821}
function mapClick(p,name=''){
 if(!S.mode&&S.probe)return inside(p)?inspectTerrain(p):toast('请在古城片区内选择');
 if(!S.mode&&S.tab===0)return inside(p)?inspectCell(p):toast('请选择古城片区内的网格');
 if(!S.mode&&S.tab!==1)return;
 if(!inside(p))return toast('请在古城片区内选择');
 if(S.tab===changeTab)return scopePoint(p);
 if(S.mode==='edit'){
  setMode('');S.edit.point=p;S.tab=3;$('#lab').hidden=false;byTab();return editForm(S.edit)
 }
 if(S.tab===1){
  pause();timeline();S.origin=p;S.originName=name;S.routeIndex=0;setMode('');routes(true)
 }
}
function fit(bounds){
 if(!bounds?.isValid())return;
 const sz=map.getSize(),small=sz.x<=800||sz.y<400;
 const pad1=[small?54:163,small?102:123],pad2=[small?58:95,small?142:167];
 if(sz.y>220)map.fitBounds(bounds,{paddingTopLeft:pad1,paddingBottomRight:pad2,maxZoom:16.8,animate:false})
}
function modeTabs(){
 return seg('travel',[icon('footprints')+'步行',icon('car')+'驾车'],+driving())
}
actions.travel=v=>{
 const next=+v?'drive':'walk';
 if(S.travel===next)return;
 S.travel=next;S.facility=0;S.fromCoverage=false;S.routeIndex=0;setMode('');legend();return content(true)
};
const remaining=p=>p.links?'剩余车位 '+num(p.parking)+' 个':'可接收 '+num(p.free)+' 人';
const tripArgs=()=>({people:party(),cars:driving()?1:0,seats:S.seats,mode:S.travel,avoid:+S.avoid});
const eligible=()=>destinations().filter(facilityOpen);
function terrainToggle(){
 return '<div class="row filters"><label class="flex"><input type="checkbox" id="avoid" '+(S.avoid?'checked':'')+'>避开相对低处</label></div>'
}
function motorFields(){
 return '<div class="motorfields">'+field('车型',fieldSelect('seats',data.profiles.map(p=>[p.seats,p.seats+' 座车']),S.seats))+'</div>'
}
function peopleField(){
 if(!driving())return field('同行人数','<input type="number" id="people" min="1" max="100000" required value="'+(Number.isFinite(S.people)?S.people:'')+'">');
 const opts=Array.from({length:S.seats},(_,i)=>[i+1,(i+1)+' 人']);
 if(!S.riders)opts.unshift([0,'请选择人数']);
 return field('乘车人数（含驾驶员）',fieldSelect('people',opts,S.riders))
}
function routeForm(){
 const start=S.origin?esc(S.originName||ptLabel(S.origin)):'在地图上选择起点';
 const dest=S.fromCoverage&&destinations().find(p=>p.id===S.facility);
 return scenario()+chunk(head('route','避险规划',S.origin?button('resetstart','','清空起点','textbutton'):'')+
 modeTabs()+button('pickstart','',icon('map-pin')+'<span>'+(S.mode==='origin'?'取消选点':start)+'</span>'+icon('crosshair'),'pick wide')+
 (S.fromCoverage?'<div class="row scope"><span>'+esc(dest?.name||'全部候选点')+' · '+num(S.budget)+' 米内</span>'+button('unscope','','解除限制','textbutton')+'</div>':'')+
 (driving()?motorFields():'')+
 '<div class="travelrow">'+peopleField()+button('calculate','',icon('navigation')+'规划','primary')+'</div>'+terrainToggle())+
 '<section class="chunk" id="routeResult" aria-live="polite"></section>'
}
actions.unscope=()=>{S.fromCoverage=false;S.routeIndex=0;routes(true)};
actions.pickstart=()=>{
 if(S.mode==='origin'){setMode('');return routes(false)}
 pause();timeline();setMode('origin','选择出发位置');routes(false)
};
actions.resetstart=()=>{S.origin=null;S.originName='';S.routeIndex=0;setMode('');home();return routes(false)};
actions.origin=v=>{S.origin=v.split(',').map(Number);S.originName=$('.leaflet-popup h3')?.textContent||'';S.fromCoverage=false;return go(1)};
actions.calculate=()=>{
 if(inputError())return planningList();
 if(!S.origin)return S.mode==='origin'?toast('请选择出发位置'):actions.pickstart();
 S.routeIndex=0;setMode('');return routes(true)
};
actions.locate=v=>{const p=destinations().find(x=>x.id==v);focus(p.point);shelterPopup(p)};
function inputError(){
 if(driving())return Number.isInteger(S.riders)&&S.riders>=1&&S.riders<=S.seats?'':'请选择乘车人数';
 if(!Number.isInteger(S.people)||S.people<1||S.people>100000)return '请输入 1 至 100,000 之间的整数人数'
}
function excluded(){
 const items=destinations().filter(p=>!facilityOpen(p));
 if(!items.length)return '';
 return '<details class="other"><summary>已排除 '+items.length+' 处 · 查看原因</summary>'+
 items.map(p=>button('locate',p.id,esc(p.name)+'<small>'+exclusion(p)+'</small>','listitem')).join('')+'</details>'
}
function planningList(){
 const err=inputError(),box=$('#routeResult');
 if(err){box.innerHTML='<p class="error">'+err+'</p>';if(S.origin)revealRoute();return}
 const list=eligible().filter(p=>!S.fromCoverage||!S.facility||p.id===S.facility);
 box.innerHTML=head(driving()?'square-parking':'house-plus',driving()?'候选停车场':'候选集合点','<small>'+list.length+' 处</small>')+
 (S.origin&&!S.mode?button('calculate','','重新规划','neutral wide'):'')+
 list.map(p=>button('locate',p.id,'<div>'+esc(p.name)+'<br><small>'+remaining(p)+'</small></div><small>'+elev(p)+'</small>','listitem')).join('')+
 (list.length?'':'<p class="error">没有符合条件的目的地</p>')+excluded();icons()
}
function bindOptions(){
 for(const key of ['avoid','seats']){
  const el=$('#'+key);
  if(el)el.onchange=()=>{
   S[key]=key==='seats'?+el.value:el.checked;
   if(key==='seats'&&S.riders>S.seats)S.riders=0;
   draw();legend();
   S.routeIndex=0;return content(true)
  }
 }
}
async function routes(zoom=false){
 panel(routeForm());extra.clearLayers();S.paths=null;legend();const id=++opID;
 bindOptions();
 const people=$('#people');
 if(driving()){
  people.onchange=()=>{S.riders=+people.value;S.routeIndex=0;setMode('');return routes(true)}
 }else{
  people.oninput=()=>{
   S.people=people.valueAsNumber;opID++;S.routeIndex=0;S.paths=null;legend();extra.clearLayers();
   if(S.origin)pin(S.origin);
   map.closePopup();planningList();draw()
  };
  people.onkeydown=e=>{if(e.key==='Enter')actions.calculate()}
 }
 if(S.mode==='origin'&&S.fromCoverage&&S.area&&S.area.key===coverageKey()){
  const color=S.gap?'#bd5920':'#2367e6';
  for(const a of S.area.streets)geo(a.shape,{color,weight:3,opacity:.75});
 }
 if(S.mode==='origin'||!S.origin||inputError())return planningList();
 pin(S.origin);$('#routeResult').innerHTML='<small>正在规划…</small>';
 try{
  const r=await api('route',{x:S.origin[0],y:S.origin[1],...tripArgs(),...(S.fromCoverage?{id:S.facility,budget:S.budget}:{})});
  if(id!==opID)return;
  S.paths=r;legend();routeShow(zoom)
 }catch(e){
  if(id!==opID)return;
  $('#routeResult').innerHTML='<div class="error">'+esc(e.message)+'</div>'+excluded();icons();revealRoute();
  if(zoom)focus(S.origin,15.4)
 }
}
function revealRoute(){
 const side=$('#panel'),box=$('#routeResult');
 const target=Math.min(228,side.clientHeight-30,box.offsetHeight);
 const top=side.scrollTop+box.getBoundingClientRect().top-side.getBoundingClientRect().top;
 const required=top+target-side.clientHeight;
 side.scrollTop=side.clientHeight<400?Math.max(0,top-36):required>0?Math.max(required,side.firstElementChild.offsetHeight):0
}
function target(p){
 const type=p.links?'square-parking':'house-plus';
 marker(p.point,'<div class="shield target '+(p.links?'parking':'')+'">'+icon(type)+(p.low_ground?'<b class="lowkey">↓</b>':'')+'</div>',[32,32],extra,{zIndexOffset:2000,interactive:false})
}
function endpoint(p,park=false,above=false){
 target(p);
 marker(p.point,'',[120,26],extra,{interactive:false,zIndexOffset:2010,icon:L.divIcon({className:'symbol',html:'<div class="endlabel '+(park?'parklabel':'')+'">'+esc(p.name)+'</div>',iconAnchor:[60,above?48:-21],iconSize:[120,26]})})
}
function routeCard(sel,dest,walk){
 const part=(ic,name,m,details)=>'<div class="leg"><div class="row"><b class="flex">'+icon(ic)+esc(name)+'</b><strong>'+num(m)+' 米</strong></div><div>'+details+'</div></div>';
 const first=part(driving()?'car':'footprints',sel.name,sel.meters,remaining(dest)+' · 高程'+elev(dest));
 const last=walk?part('footprints',walk.name,sel.walk_m,remaining(walk)+' · 高程'+elev(walk)):'';
 return '<div class="destination '+(walk?'combined':'')+'">'+first+last+'</div>'
}
function routeShow(zoom){
 const r=S.paths,arr=r.routes;
 if(!arr[S.routeIndex])S.routeIndex=0;
 const sel=arr[S.routeIndex],dest=destinations().find(s=>s.id===sel.id);
 const walk=driving()?data.shelters.find(p=>p.id===sel.walk_id):null;
 extra.clearLayers();
 if(r.snap>1){
  pin(S.origin,'#64758d');
  L.polyline([ll(S.origin),ll(r.point)],{color:'#607799',weight:2,dashArray:'4 5',interactive:false}).addTo(extra)
 }
 const bounds=L.geoJSON(sel.line).getBounds().extend(ll(S.origin));
 if(sel.line.type!=='Point'){
  geo(sel.line,{color:'white',weight:9});geo(sel.line,{color:'#1d61e7',weight:5.5,opacity:1})
 }
 if(walk){
  geo(sel.walk_line,{color:'#fff',weight:8,opacity:.85});
  const foot=geo(sel.walk_line,{color:'#008568',weight:5,opacity:1,dashArray:'7 7'});
  bounds.extend(foot.getBounds());endpoint(walk,false,walk.point[1]>dest.point[1])
 }
 pin(r.point);
 if(sel.meters>0)marker(r.point,'',[64,26],extra,{zIndexOffset:2020,interactive:false,icon:L.divIcon({className:'symbol',html:'<div class="mapcaption">'+icon(driving()?'car':'footprints')+'起点</div>',iconSize:[64,26],iconAnchor:[32,39]})});
 endpoint(dest,!!walk,walk&&walk.point[1]<=dest.point[1]);
 if(zoom)fit(bounds);
 const others=arr.map((s,i)=>i===S.routeIndex?'':button('route',i,'<div>'+esc(s.name)+(i===0?'<span class="shortest">最近</span>':'')+'<br><small>'+(walk?'步行至'+esc(s.walk_name):remaining(s))+'</small></div><b>'+num(s.total_m??s.meters)+' 米</b>','listitem')).join('');
 const title=walk?'全程 '+num(sel.total_m)+' 米':S.routeIndex?'当前方案':'最近可达集合点';
 $('#routeResult').innerHTML=head('signpost',title,button('routefile','',icon('download')+'导出路线','textbutton'))+
  routeCard(sel,dest,walk)+
  (others?'<details class="other"><summary>其他方案 · '+(arr.length-1)+' 处</summary>'+others+'</details>':'')+excluded();
 icons();if(zoom)revealRoute()
}
actions.route=i=>{S.routeIndex=+i;routeShow(true)};
actions.routefile=()=>{
 const a=S.paths.routes[S.routeIndex];
 const feature=(geometry,properties)=>({type:'Feature',geometry,properties:{...tripArgs(),scenario:S.s,minute:S.t,usage:'情景推演，非实测',...properties}});
 const features=[feature(a.line,{name:a.name,leg:S.travel,metres:a.meters,parking:a.parking,free:driving()?undefined:a.free})];
 if(driving())features.push(feature(a.walk_line,{name:a.walk_name,leg:'walk',metres:a.walk_m,free:a.free}));
 download({type:'FeatureCollection',features},(driving()?'驾车及步行':'步行')+'避险路线-'+a.name)
};
actions.serve=v=>{
 if(S.tab===0){S.travel='walk';S.people=1;S.avoid=true}
 S.facility=+v;S.gap=false;return go(2)
};
actions.regionfile=()=>{
 const s=destinations().find(v=>v.id===S.facility),name=s?.name||'全部候选点';
 download({type:'FeatureCollection',features:S.area.streets.map(a=>({type:'Feature',geometry:a.shape,properties:{name:a.name,meters:a.meters,destination:name,...tripArgs(),budget:S.budget,covered:!S.gap,scenario:S.s,minute:S.t,usage:'情景推演，非实测'}}))},name+(S.gap?'-未覆盖道路':'-覆盖道路'))
};
function drawCoverage(index=-1,zoom=false){
 extra.clearLayers();const all=L.latLngBounds([]);
 const s=destinations().find(v=>v.id===S.facility);
 const color=S.gap?'#bd5920':'#2367e6';
 for(const a of S.area.streets){
  const g=geo(a.shape,{color,weight:3.5,opacity:index===-1 ? .84 : .24});all.extend(g.getBounds())
 }
 if(index!==-1){
  const g=geo(S.area.streets[index].shape,{color:S.gap?'#953311':'#0b44c4',weight:6,opacity:1});fit(g.getBounds())
 }else if(zoom){
  if(!s||S.gap)home();else fit(all.extend(ll(s.point)))
 }
 if(s)target(s);
 icons()
}
actions.street=(i,b)=>{
 const active=b.classList.contains('selected');
 $$('#regionResult .listitem').forEach(btn=>btn.classList.remove('selected'));
 if(!active)b.classList.add('selected');
 drawCoverage(active?-1:+i,true)
};
actions.gap=v=>{S.gap=!!+v;legend();return analysis(true)};
actions.startHere=async()=>{
 S.origin=null;S.originName='';S.fromCoverage=true;
 await go(1);
 actions.pickstart()
};
actions.group=()=>modal('出行条件',peopleField()+'<div id="groupError"></div>'+button('applyGroup','','应用条件','primary wide'));
actions.applyGroup=()=>{
 const key=driving()?'riders':'people',old=S[key];
 S[key]=driving()?+$('#people').value:$('#people').valueAsNumber;
 const err=inputError();
 if(err){S[key]=old;$('#groupError').innerHTML='<p class="error">'+err+'</p>';return}
 actions.close();draw();analysis(true)
};
const coverageKey=()=>JSON.stringify([S.s,S.t,S.facility,S.budget,S.gap,tripArgs()]);
async function analysis(zoom){
 const id=++opID,opts=eligible().map(p=>[p.id,p.name]);
 if(S.facility&&!opts.some(([n])=>n===S.facility)){S.facility=0;toast('原目的地不符合条件，已切换至全部候选点')}
 const tools='<div class="coverfields">'+field(driving()?'停车场':'集合点',fieldSelect('facility',[[0,'全部（'+opts.length+'）'],...opts],S.facility))+field(driving()?'驾车路程':'最大路程',fieldSelect('budget',[300,500,800,1000,1500,2000,3000,5000].map(v=>[v,num(v)+' 米']),S.budget))+'</div>';
 panel(scenario()+chunk(head('map-pinned','覆盖分析')+modeTabs()+(driving()?motorFields():'')+
  tools+terrainToggle()+'<div class="row guide"><span>'+(driving()?'乘车人数（含驾驶员）':'同行人数')+'</span>'+button('group','',(inputError()?'选择人数':num(party())+' 人')+icon('chevron-right'),'textbutton')+'</div>')+
  '<section class="chunk" id="regionResult" aria-live="polite"><small>正在计算…</small></section>');
 extra.clearLayers();bindOptions();S.area=null;
 for(const key of ['facility','budget'])$('#'+key).onchange=e=>{S[key]=+e.target.value;analysis(true)};
 try{
  if(inputError())throw Error(inputError());
  if(!opts.length)throw Error('没有符合出行条件的目的地');
  const a=await api('coverage',{id:S.facility,budget:S.budget,...tripArgs(),gap:+S.gap});
  if(id!==opID)return;
  a.key=coverageKey();S.area=a;
  const s=destinations().find(v=>v.id===S.facility);
  const kind=driving()?'停车场':'集合点',travel=driving()?'驾车':'步行';
  const range=travel+' '+num(S.budget)+' 米内';
  const target=s?esc(s.name):'至少一处候选'+kind;
  const scope=S.gap?'从橙色路段出发，'+range+'无法到达'+(s?target:'任何候选'+kind)+'。':
    '从蓝色路段出发，'+range+'可到达'+target+'。';
  $('#regionResult').innerHTML=head('route',kind+'路网覆盖',button('startHere','',icon('navigation')+'选起点规划','textbutton'))+
  '<p class="scopeNote">'+scope+'</p>'+
  '<div class="kpis coverage">'+kpi('waypoints','覆盖总长',a.km.toFixed(2),'km','#246be7','#edf5ff')+
  kpi('chart-pie','路网覆盖率',a.pct.toFixed(1),'%','#009a81','#eaf9f4')+'</div>'+
  '<p class="sub">可通行 '+a.total_km.toFixed(2)+' km，未覆盖 '+a.gap_km.toFixed(2)+' km</p>'+
  (s?'<p class="sub">'+elev(s)+' · '+remaining(s)+'</p>':'')+
  seg('gap',['覆盖道路','未覆盖道路'],+S.gap)+
  '<div class="rankhead"><span>路名与总长度</span>'+(a.streets.length?button('regionfile','',icon('download')+'导出路段','textbutton'):'')+'</div>'+
  (a.streets.map((p,i)=>button('street',i,esc(p.name)+'<b>'+num(p.meters)+' 米</b>','listitem')).join('')||'<p class="sub">该范围内无此类路段</p>');
  drawCoverage(-1,zoom)
 }catch(e){if(id===opID){$('#regionResult').innerHTML='<div class="error">'+esc(e.message)+'</div>'+excluded();icons()}}
}
function table(head,rows){
 return '<table><thead><tr>'+head.map(h=>'<th>'+esc(h)+'</th>').join('')+'</tr></thead><tbody>'+rows.map(a=>'<tr>'+a.map(v=>'<td>'+v+'</td>').join('')+'</tr>').join('')+'</tbody></table>'
}
async function lab(){
 if(!canManage())return;
 const pages=[[0,'house-plus','集合点维护'],[1,'waves','降雨与排水'],[2,'square-parking','停车场维护'],[4,'users-round','用户管理'],[3,'history','变更记录']];
 $('#lab').innerHTML='<div class="row"><h2>数据管理</h2></div><div class="labgrid"><div class="box labnav">'+pages.map(([id,sym,name])=>button('lab',id,icon(sym)+name)).join('')+'</div><div id="workbench" class="box"></div></div>';
 return labPage()
}
actions.lab=v=>{S.lab=+v;labPage()};
const actionsFor=p=>'<div class="flex">'+button('edit',p.id,'编辑','textbutton')+button('remove',p.id,'删除','textbutton')+'</div>';
const groupName=()=>'集合点';
const records=()=>data.shelters;
async function labPage(){
 const id=++opID;
 $$('.labnav button').forEach(b=>b.classList.toggle('active',+b.dataset.v===S.lab));
 let h='';
 if(S.lab===0){
  h=head('house-plus','人员集合点 · '+data.shelters.length+' 处',button('edit','',icon('plus')+'新增集合点','primary'))+
  '<p class="sub">初始位置和容量由课设预设，点位匹配到附近的路网节点。所有集合点仅供模拟，未经实地核验。</p>'+
  table(['名称','地表高程','相对周边','可接收 / 总人数','状态','操作'],data.shelters.map(p=>[esc(p.name),elev(p),'<span class="'+(p.low_ground?'lowtext':'')+'">'+relief(p)+'</span>',num(p.free)+' / '+num(p.capacity),'<span class="pill '+(p.available?'':'gray')+'">'+p.state+'</span>'+(p.low_ground?' <span class="lowtext">相对低处</span>':''),actionsFor(p)]))
 }else if(S.lab===2){
  h=head('square-parking','车辆停车场 · '+data.lots.length+' 处')+
  table(['名称','地表高程','相对周边','剩余 / 总车位','状态','操作'],data.lots.map(p=>[esc(p.name),elev(p),relief(p),num(p.parking)+' / '+num(p.spaces),'<span class="pill '+(p.available?'':'gray')+'">'+p.state+'</span>'+(p.low_ground?' <span class="lowtext">相对低处</span>':''),button('parkEdit',p.id,'编辑','textbutton')]))
 }else if(S.lab===1){
  h=stormPanel()
 }else if(S.lab===4){
  return userManagement(id)
 }else{
  const rows=await api('log');if(id!==opID)return;
  h=head('history','变更记录')+(rows.length?table(['时间','类型','对象','名称'],rows.map(r=>[r.stamp,{INSERT:'新增',UPDATE:'编辑',DELETE:'删除'}[r.action],r.entity==='storm'?'降雨与排水':r.entity==='site'?'积水点':r.entity==='parking'?'停车场':'集合点',esc(r.name)])):'<p class="sub">暂无记录</p>')
 }
 $('#workbench').innerHTML=h;icons()
}
actions.parkEdit=id=>{
 const p=data.lots.find(a=>a.id==id);
 modal(esc(p.name),'<form id="parkform"><div class="grid2">'+
  field('总车位','<input type="number" required min="0" max="100000" id="spaces" value="'+p.spaces+'">')+
  field('已停车辆','<input type="number" required min="0" max="100000" id="parked" value="'+p.parked+'">')+
  '</div><label class="field flex"><input id="popen" type="checkbox" '+(p.enabled?'checked':'')+'>开放停车</label><div id="parkError"></div><button class="primary wide">保存记录</button></form>');
 $('#parkform').onsubmit=async e=>{
  e.preventDefault();
  const submit=$('#parkform button');submit.disabled=true;
  try{
   const spaces=$('#spaces').valueAsNumber,parked=$('#parked').valueAsNumber;
   if(parked>spaces)throw Error('已停车辆不能超过总车位');
   await api('saveParking',{id:p.id,revision:p.revision,spaces,parked,enabled:$('#popen').checked},true);
   actions.close();await refresh();toast('记录已保存')
  }catch(e){$('#parkError').textContent=e.message}finally{submit.disabled=false}
 }
};
actions.edit=id=>editForm({...records().find(s=>s.id==id)});
function editForm(p){
 S.edit=p;
 const fields=
 [['capacity','总容量（人）',500,1,100000],['occupied','已用人数',0,0,100000]];
 modal((p.id?'编辑':'新增')+groupName(),'<form id="editform">'+field('名称','<input id="ename" maxlength="32" required value="'+esc(p.name)+'">')+
 '<div class="grid2">'+fields.map(([key,label,def,min,max])=>field(label,'<input type="number" required min="'+min+'" max="'+max+'" id="'+({capacity:'ecap',occupied:'eused'}[key]||key)+'" data-key="'+key+'" value="'+(p[key]??def)+'">')).join('')+'</div>'+
 ('<label class="flex field"><input id="eopen" type="checkbox" '+(p.enabled!==false?'checked':'')+'> 开放接收</label>')+
  '<div class="note">'+(p.point?ptLabel(p.point):'尚未选择位置')+'<div id="placement"></div></div><div id="formError"></div><div class="row" style="margin-top:18px"><button type="button" data-a="pickedit" class="neutral">'+icon('map-pin')+'地图选点</button><button class="primary">保存记录</button></div></form>');
 if(p.point){
  const preview=$('#placement');
  preview.textContent='正在核对选址…';
  api('placement',{x:p.point[0],y:p.point[1]}).then(q=>{
   preview.innerHTML='地表高程'+elev(q)+' · '+relief(q)+
    (q.low_ground?'<div class="lowtext">相对低处</div>':'')+
    (q.wet?'<div class="lowtext">积水影响</div>':'')
  }).catch(e=>{preview.textContent=e.message})
 }
 $('#editform').onsubmit=async e=>{
  e.preventDefault();readForm();
  const submit=$('#editform .primary');
  try{
   if(!p.point)throw Error('请先在地图上选点');
   if(p.occupied>p.capacity)throw Error('已用人数不能超过总容量');

   const payload={id:p.id||0,revision:p.revision||0,name:p.name,enabled:p.enabled,x:p.point[0],y:p.point[1]};
   for(const [key] of fields)payload[key]=p[key];
   submit.disabled=true;submit.textContent='保存中…';
   await api('save',payload,true);
   actions.close();await refresh();toast('记录已保存')
  }catch(e){$('#formError').innerHTML='<p class="error">'+esc(e.message)+'</p>'}
  finally{submit.disabled=false;submit.textContent='保存记录'}
 }
}
function readForm(){
 S.edit.name=$('#ename').value;S.edit.enabled=$('#eopen')?.checked;
 for(const el of $$('#editform [data-key]'))S.edit[el.dataset.key]=el.valueAsNumber
}
actions.pickedit=()=>{
 readForm();actions.close();S.tab=0;$('#lab').hidden=true;byTab();extra.clearLayers();home();setMode('edit','点选'+groupName()+'位置，按 Esc 取消');overview();
};
actions.remove=v=>{
 const p=records().find(s=>s.id==v);modal('删除'+groupName(),'<p>确定删除“'+esc(p.name)+'”吗？</p><div class="row">'+button('close','','取消','neutral')+button('confirmed',v,'确认删除','danger')+'</div>')
};
actions.confirmed=async(v,b)=>{
 const p=records().find(s=>s.id==v);b.disabled=true;
 try{await api('delete',{id:p.id,revision:p.revision},true);actions.close();await refresh();toast('记录已删除')}
 catch(e){actions.close();toast(e.message)}
};

function byTab(){
 const tabs=canManage()?[0,1,2,changeTab,3]:[0,1,2,changeTab];
 $('#nav').innerHTML=tabs.map(i=>button('tab',i,icon(['layout-dashboard','route','map-pinned','settings-2','git-compare-arrows'][i])+panes[i],i===S.tab?'active':'')).join('');
 $('#stage').classList.toggle('comparing',S.tab===changeTab);
 $('#stage').classList.toggle('terrainMode',!!S.probe);
 for(const el of $$('[data-layer]')){
  const k=el.dataset.layer;
  el.parentElement.hidden=S.tab===changeTab?!['labels','border'].includes(k):
   S.probe?['flood','depth','blocked'].includes(k):k==='relief'
 }
 $('[data-layer=shelter] + span').textContent=S.probe?'模拟集合点':'避险点 / 停车场';
 $('#keyword').placeholder=S.probe?'搜索地点、道路或地形低处':S.tab===changeTab?'搜索地点并对比周边灾情':'搜索地点、道路或避险点';
 icons()
}
async function content(zoom=false){
 opID++;extra.clearLayers();map.closePopup();$('#lab').hidden=S.tab!==3;
 if(S.tab===0)overview();
 if(S.tab===1)await routes(zoom||!S.playing);
 if(S.tab===2)await analysis(zoom);
 if(S.tab===3)await lab()
 if(S.tab===changeTab)await comparison(zoom)
}
async function go(v){
 if(+v===3&&!canManage())return;
 if(S.probe){$('#clear').click();S.found=[]}
 scanRequest++;S.probe=false;clearDraft();cmp.result=null;
 pause();S.tab=+v;S.mode='';S.routeIndex=0;hint();byTab();timeline();
 $('main').classList.remove('full');$('#full').innerHTML=icon('maximize');$('#panel').scrollTop=0;
 map.invalidateSize();if(S.tab===0||(S.tab===1&&!S.origin&&!S.fromCoverage))home();legend();draw();S.baseLayer.draw();await content(true)
}
actions.tab=v=>{S.fromCoverage=false;return go(v)};
async function refresh(){
 if(S.mode==='edit'){pause();toast('请先点选位置或按 Esc 取消');S.s=data.metrics.scenario_id;S.t=data.metrics.minute;timeline();return}
 if(S.tab===changeTab)clearDraft();
 const id=++loadID;opID++;S.mode='';hint();
 const d=await api('overview');if(id!==loadID)return;
 data=d;S.routeIndex=0;timeline();draw();S.baseLayer.draw();await content(false)
}
document.addEventListener('keydown',e=>{
 if(e.key==='Escape'&&S.mode){
  if(S.tab===changeTab){actions.pickScope();return}
  if(S.mode==='edit'){setMode('');go(3);editForm(S.edit);return}
  setMode('');content()
 }
});
async function init(){
 const session=await api('session');
 if(!session.authenticated)return location.replace('/');
 S.role=session.role;S.username=session.username;
 if(location.pathname!=='/'+S.role)history.replaceState(null,'','/'+S.role);
 $('#portalName').innerHTML=(canManage()?icon('shield-check')+'管理端':icon('user-round')+'用户端')+'<span class="currentName">'+esc(S.username)+'</span>';
 $('#portalName').title=S.username;
 [base,data]=await Promise.all([api('base'),api('overview')]);
 $('#sidefoot').innerHTML='<i></i>服务在线<span>开封市 · 古城片区</span>';
 initMap();search();await go(canManage()?3:0);$('#loading').hidden=true
}
init().catch(e=>{$('#loading').textContent='加载失败 · '+e.message+'，请检查数据库后刷新';console.error(e)});
