'use strict';
// 自动积水区与独立地形筛查使用不同图层。
const changeTab=4;
let terrainScan=null, scanRequest=0;
const lowLabel=p=>(p.name||'未命名道路')+'附近';
const localCompare=point=>button('around',point,icon('scan')+'周边灾情对比','neutral wide');
function themeTabs(){
 return '<div class="terrainTabs" role="group" aria-label="积水与地形">'+
  ['积水深度','地形低处'].map((name,i)=>'<button data-a="toggleLow" data-v="'+i+'" aria-pressed="'+(!!i===!!S.probe)+'">'+icon(i?'mountain':'waves')+name+'</button>').join('')+'</div>'
}
function terrainPanel(){
 const a=terrainScan;
 return chunk(placeHeading()+
  '<p class="scopeNote">节点高程比周边 300 米内的中位数低至少 2 米。</p>'+
  '<div class="kpis terrainStats">'+kpi('map-pin','低处节点',num(a.low),'个','#6940b1','#f5f1fc')+
  kpi('group','低处分组',num(a.groups.length),'组','#246be7','#edf5ff')+'</div>')+
  chunk(head('list-ordered','相对高差排行')+
  '<div class="rankhead"><span>最近道路 · 组内节点</span><span>相对高差</span></div>'+
  (a.groups.map((p,i)=>button('lowSite',i,'<span>'+esc(lowLabel(p))+' <small>'+p.nodes+' 个节点</small></span><b>'+p.relief_m.toFixed(1)+' m</b>','listitem lowrow')).join('')||'<p class="sub">未筛出低处</p>'))
}
function ranking(){
 const all=data.sites,show=all.slice(0,S.limit);
 return chunk(head('list-ordered','积水深度排行')+
  '<div class="basisline"><small>自动识别 '+all.length+' 区</small>'+
  (all.length>5?button('expand','',S.limit===5?'展开全部 '+icon('chevron-right'):'收起 '+icon('chevron-up'),'textbutton'):'')+'</div>'+
  '<div class="rankhead rankcols"><span>排名　 位置</span><span>地表高程</span><span>模拟水深</span></div>'+
  (all.length?'':'<p class="sub">本时刻无达到 5 cm 的积水区</p>')+show.map((p,i)=>{
   const rank=1+all.findIndex(a=>a.depth===p.depth);
   return '<button class="rank" data-a="site" data-v="'+p.id+'" style="--risk:'+risk(p.depth)+'"><span class="ranknum">'+(p.depth?rank:'–')+'</span><div class="detail"><div class="row rankcols"><span>'+esc(p.name)+'</span><small>'+p.elevation_m.toFixed(1)+' m</small><b style="color:var(--risk)">'+p.depth+' cm</b></div><div class="track"><i style="width:'+p.depth/Math.max(1,show[0].depth)*100+'%"></i></div></div></button>'
  }).join(''))
}
actions.toggleLow=async v=>{
 const id=++scanRequest;
 if(!!+v===!!S.probe||S.mode||S.tab!==0)return;
 pause();timeline();
 if(+v&&!terrainScan){
  const d=await api('terrain');
  if(id!==scanRequest||S.tab!==0||S.mode)return;
  terrainScan=d
 }
 S.probe=!!+v;
 map.closePopup();extra.clearLayers();$('#clear').click();S.found=[];
 byTab();timeline();legend();draw();S.baseLayer.draw();overview();$('#panel').scrollTop=0
};
function lowMap(){
 if(!terrainScan)return;
 for(const [i,p] of terrainScan.groups.entries()){
  L.circleMarker(ll(p.point),{color:'white',fillColor:'#7346bc',weight:1.5,radius:Math.min(10,4+Math.sqrt(p.nodes)*.7),fillOpacity:.93,interactive:!S.mode})
   .on('click',e=>{L.DomEvent.stopPropagation(e);actions.lowSite(i)}).addTo(marks)
 }
}
actions.lowSite=i=>{
 cellRequest++;
 const p=terrainScan.groups[i];extra.clearLayers();map.closePopup();
 const group=geo(p.shape,{pointToLayer:(_,coord)=>L.circleMarker(coord,{radius:5,color:'white',fillColor:'#6432bd',weight:1.5,fillOpacity:1,interactive:false})});
 fit(group.getBounds());
 terrainPopup(p,esc(lowLabel(p)),p.nodes+' 个低处节点 · 距道路 '+p.offset_m+' 米')
};
function terrainPopup(p,name,detail){
 cellRequest++;
 popup(p.point,'<h3>'+name+'</h3><small>'+detail+'</small>'+
  '<div class="row"><span>地表高程</span><b>'+elev(p)+'</b></div><div class="row"><span>周边 300 m 中位数</span><b>'+p.nearby_m.toFixed(1)+' m</b></div>'+
  '<div class="row"><span>相对高差</span><b>'+p.relief_m.toFixed(1)+' m</b></div>')
}
async function inspectTerrain(point,name){
 const id=++cellRequest;
 const p=await api('terrain',{x:point[0],y:point[1]});
 if(id!==cellRequest||!S.probe)return;
 if(!p)return toast('150 米内没有可查询的陆地路网节点');
 terrainPopup(p,esc(name||lowLabel(p)),'最近路网节点 · 距所选位置 '+p.distance+' 米')
}
// 同一空间窗口内比较两套情景，地图和列表共享一份裁剪后的结果。
const cmp={ref_s:1,ref_t:90,radius:500,region:{},group:0,visible:new Set(['added','shared','removed']),result:null};
const zoneInfo={added:['新增积水','#e74b3f'],shared:['共同积水','#3866c9'],removed:['减少积水','#008577']};
const clockText=t=>String(Math.floor(t/60)).padStart(2,'0')+':'+String(t%60).padStart(2,'0');
const zoneName=p=>p.active?(p.was_wet?'shared':'added'):(p.was_wet?'removed':'dry');
const siteType=p=>p.kind==='学校'?'school':'hospital';
const areaText=m=>m===0?'0 m²':m<10000?num(m)+' m²':(m/1e6).toFixed(3)+' km²';
function compareForm(){
 const choice=(id,label,opts,value)=>'<select aria-label="'+label+'" id="'+id+'">'+options(opts,value)+'</select>';
 const pair=(tag,label,s,t)=>'<div class="pair '+tag+'"><b>'+label+'</b>'+
   choice(tag+'Rain',label+'降雨',base.scenarios.map(p=>[p.id,p.name]),s)+choice(tag+'Time',label+'时刻',base.times.map(t=>[t,clockText(t)]),t)+'</div>';
 const circle=S.mode==='circle'||(!S.mode&&cmp.region.r>0);
 const box=S.mode==='box'||(!S.mode&&cmp.region.r===0);
 const scope=seg('scopeMode',[icon('map')+'全片区',icon('circle-dashed')+'圆选',icon('scan')+'框选'],box?2:circle?1:0);
 const sizes=[200,300,500,800,1000,1500,2000,3000].map(n=>[n,num(n)+' 米']);
 return '<section class="chunk compareform">'+head('git-compare-arrows','灾情对比',button('swapCases','',icon('arrow-down-up')+'交换情景','textbutton'))+
   pair('ref','基准',cmp.ref_s,cmp.ref_t)+pair('now','当前',S.s,S.t)+scope+
   (circle||box?'<div class="row regionopts">'+(circle?'<label>半径 '+choice('scopeRadius','圆选半径',sizes,cmp.radius)+'</label>':'<small>矩形范围</small>')+
   button('pickScope','',S.mode?'取消选取':icon('crosshair')+'重新选取','textbutton')+'</div>':'')+'</section>'
}
function clearDraft(){
 if(cmp.preview)cmp.preview.remove();
 cmp.preview=null;cmp.corner=null;
 map.off('mousemove',previewScope)
}
function previewScope(e){
 if(S.mode==='box'&&cmp.corner)cmp.preview.setBounds([ll(cmp.corner),e.latlng]);
 if(S.mode==='circle'&&cmp.preview)cmp.preview.setLatLng(e.latlng)
}
function selectScope(mode){
 clearDraft();pause();timeline();
 setMode(mode,mode==='box'?'点选矩形的第一个角':'点选圆心，或搜索地点');
 if(mode==='circle')cmp.preview=L.circle(map.getCenter(),{radius:cmp.radius,interactive:false,weight:2,dashArray:'6 5',fillOpacity:.07}).addTo(map);
 map.on('mousemove',previewScope);renderCompareForm()
}
function applyScope(r){
 clearDraft();cmp.region=r;S.mode='';hint();map.closePopup();return comparison(true)
}
function scopePoint([x,y]){
 if(S.mode==='box'){
  if(!cmp.corner){
   cmp.corner=[x,y];hint('点选矩形的对角');
   cmp.preview=L.rectangle([ll(cmp.corner),ll(cmp.corner)],{interactive:false,weight:2,dashArray:'6 5',fillOpacity:.07}).addTo(map);
   return
  }
  const [x2,y2]=cmp.corner;
  if(Math.abs(x-x2)<.00001||Math.abs(y-y2)<.00001)return toast('请再选一个不同的对角点');
  return applyScope({x,y,x2,y2,r:0})
 }
 return applyScope({x,y,r:cmp.radius})
}
actions.scopeMode=v=>+v?selectScope(+v===1?'circle':'box'):applyScope({});
actions.pickScope=()=>{
 if(!S.mode)return selectScope(cmp.region.r?'circle':'box');
 clearDraft();setMode('');renderCompareForm()
};
actions.around=v=>{
 const [x,y]=v.split(',').map(Number);
 if(!inside([x,y]))return toast('请选择古城片区内的地点');
 cmp.region={x,y,r:cmp.radius};cmp.group=0;return go(changeTab)
};
function setCases(s,t){
 clearDraft();pause();S.s=s;S.t=t;
 return refresh()
}
actions.swapCases=()=>{
 const s=cmp.ref_s,t=cmp.ref_t;cmp.ref_s=S.s;cmp.ref_t=S.t;
 return setCases(s,t)
};
function renderCompareForm(){
 $('.compareform').outerHTML=compareForm();
 for(const id of ['refRain','refTime','nowRain','nowTime']){
  $('#'+id).onchange=()=>{
   cmp.ref_s=+$('#refRain').value;cmp.ref_t=+$('#refTime').value;
   return setCases(+$('#nowRain').value,+$('#nowTime').value)
  }
 }
 if($('#scopeRadius'))$('#scopeRadius').onchange=e=>{
  cmp.radius=+e.target.value;
  if(S.mode==='circle')cmp.preview.setRadius(cmp.radius);
  else applyScope({...cmp.region,r:cmp.radius})
 };
 icons()
}

function compareLegend(){
 const zones=cmp.result?.zones;
 const keys=Object.entries(zoneInfo).map(([key,[label,color]])=>{
  const area=zones?areaText(zones[key].area_m2):'…';
  return '<button class="zoneKey" data-a="toggleZone" data-v="'+key+'" aria-pressed="'+cmp.visible.has(key)+'"><i class="swatch" style="--c:'+color+'"></i>'+label+'<b>'+area+'</b></button>'
 }).join('');
 $('#legend').innerHTML=button('legend','','积水变化'+icon(S.legend?'chevron-down':'chevron-up'))+(S.legend?keys:'');
 icons()
}
actions.toggleZone=k=>{
 if(cmp.visible.has(k))cmp.visible.delete(k);else cmp.visible.add(k);
 draw();legend()
};
function paintComparison(){
 const a=cmp.result;if(!a)return;
 if('r' in cmp.region){
  geo(a.shape,{weight:2,color:'#175dda',fillOpacity:.035,dashArray:'7 5'},zones);
  if(cmp.region.r>0)L.circleMarker([cmp.region.y,cmp.region.x],{interactive:false,radius:5,color:'white',weight:2,fillColor:'#184ed8',fillOpacity:1}).addTo(zones)
 }
 for(const k of cmp.visible){
  geo(a.zones[k].shape,{color:zoneInfo[k][1],fillOpacity:.48,opacity:.9,weight:1.6},zones)
 }
 for(const [i,p] of a.places.entries()){
  const k=zoneName(p);
  if(!cmp.visible.has(k)||cmp.group===1)continue;
  marker(p.point,'<div class="poimark" style="--c:'+zoneInfo[k][1]+'">'+icon(siteType(p))+'</div>',[28,28],marks,
    {title:p.name+' · '+zoneInfo[k][0],interactive:!S.mode}).on('click',()=>actions.focusPlace(i))
 }
 icons()
}
const deltaClass=d=>d>0?'rise':d<0?'fall':'flat';
function compareRows({reference:a,current:b}){
 const v=[['area_m2','积水面积','km²',1e6],['people','影响人口','人',1],['vehicles','受影响车辆','辆',1],['road_m','受淹道路','km',1000],['motor_m','受淹机动车道','km',1000],['facilities','学校与医疗','处',1]];
 return '<div class="compareTable"><div><span>影响指标</span><span>基准</span><span>当前</span><span>变化</span></div>'+v.map(([k,name,unit,scale])=>{
  if(k==='area_m2'&&Math.max(a[k],b[k])<1e5){scale=1;unit='m²'}
  if(scale===1000&&Math.max(a[k],b[k])<1000){scale=1;unit='m'}
  const fmt=n=>scale===1?num(n):(n/scale).toFixed(3);
  const d=b[k]-a[k],diff=d&&+fmt(Math.abs(d)).replaceAll(',','')===0?'&lt;0.001':fmt(Math.abs(d));
  return '<div><span>'+name+' <small>'+unit+'</small></span><span>'+fmt(a[k])+'</span><b>'+fmt(b[k])+'</b><strong class="'+deltaClass(d)+'">'+(d>0?'+':d<0?'−':'')+diff+'</strong></div>'
 }).join('')+'</div>'
}
function affectedList(){
 const a=cmp.result;
 const places=a.places.map((p,i)=>{
  const k=zoneName(p);if(k==='dry')return '';
  return button('focusPlace',i,icon(siteType(p))+'<span>'+esc(p.name)+'</span><b style="color:'+zoneInfo[k][1]+'">'+({added:'新增影响',shared:'均受影响',removed:'仅基准'})[k]+'</b>','listitem compareitem')
 }).filter(Boolean);
 const choices=seg('compareGroup',['受影响设施 '+places.length,'受淹道路 '+a.streets.length],cmp.group);
 const streets=cmp.group?a.streets.map((p,i)=>{
  const d=p.current_m-p.ref_m;
  return button('focusRoad',i,'<span>'+esc(p.name)+'</span><small>'+num(p.ref_m)+' → '+num(p.current_m)+' 米</small><b class="'+deltaClass(d)+'">'+(d>0?'+':'')+num(d)+'</b>','listitem compareitem')
 }):[];
 return choices+((cmp.group?streets:places).join('')||'<p class="sub">两种情景下均无此类记录</p>')
}
actions.compareGroup=v=>{
 cmp.group=+v;extra.clearLayers();map.closePopup();$('#affected').innerHTML=affectedList();draw()
};
actions.focusRoad=(i,b)=>{
 extra.clearLayers();map.closePopup();
 $$('#affected .listitem').forEach(el=>el.classList.toggle('selected',el===b));
 const p=cmp.result.streets[i],bounds=L.latLngBounds([]);
 for(const [g,c,w] of [[p.ref_shape,'#007462',7],[p.current_shape,'#95294c',4]]){
  if(g)bounds.extend(geo(g,{color:c,weight:w,opacity:.96}).getBounds())
 }
 fit(bounds)
};
actions.focusPlace=i=>{
 const p=cmp.result.places[i];
 pause();timeline();map.closePopup();focus(p.point,16.2);
 const series=p.series.map((wet,k)=>'<button data-a="time" data-v="'+base.times[k]+'" class="'+(wet?'wet ':'')+(S.t===base.times[k]?'now':'')+'" title="'+clockText(base.times[k])+' · '+(wet?'受影响':'未覆盖')+'">'+base.times[k]+'</button>').join('');
 popup(p.point,'<h3>'+esc(p.name)+'</h3><div class="row"><span>基准 · '+clockText(cmp.ref_t)+'</span><b>'+(p.was_wet?'受影响':'未受影响')+'</b></div>'+
  '<div class="row"><span>当前 · '+clockText(S.t)+'</span><b>'+(p.active?'受影响':'未受影响')+'</b></div>'+
  '<small>'+esc(base.scenarios[S.s-1].name)+' · 红色为受影响时段（分）</small><div class="poitimes">'+series+'</div>'+
  localCompare(p.point)+(p.active?'':button('origin',p.point,'设为避险起点','primary wide')))
};
async function comparison(zoom){
 const id=++opID;
 cmp.result=null;extra.clearLayers();draw();legend();
 panel('<section class="compareform"></section><section class="chunk compareresult" aria-live="polite"><small>正在对比…</small></section>');
 renderCompareForm();
 try{
  const a=await api('compare',{ref_s:cmp.ref_s,ref_t:cmp.ref_t,...cmp.region});
  if(id!==opID)return;
  cmp.result=a;
  $('.compareresult').innerHTML=head('chart-no-axes-combined','影响变化','<small>'+('r' in cmp.region?'选区 ':'全片区 ')+areaText(a.area_m2)+'</small>')+
   compareRows(a.metrics)+'<div id="affected">'+affectedList()+'</div>';
  draw();legend();
  if(zoom){
   if('r' in cmp.region)fit(L.geoJSON(a.shape).getBounds());
   else home()
  }
 }catch(e){
  if(id===opID)$('.compareresult').innerHTML='<div class="error">'+esc(e.message)+'</div>'
 }
}
