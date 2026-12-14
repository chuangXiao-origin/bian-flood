'use strict';
const rainTotal=values=>+values.reduce((sum,v)=>sum+v,0).toFixed(2);
const mm=v=>Number(v.toFixed(2))+' mm';
const stormName=()=>base.scenarios[S.s-1].name;
function modelRow(){
 const m=data.model;
 return '<div class="row modelrow"><span>'+icon('cloud-rain')+'累计 '+mm(m.rain)+'<i></i>排水 '+m.drain+' mm/h</span>'+
  (canManage()?button('storm','',icon('sliders-horizontal')+'推演参数','textbutton'):'')+'</div>'
}
function stormPanel(){
 const m=data.model;
 return head('cloud-rain','降雨与排水',button('storm','',icon('sliders-horizontal')+'调整参数','primary'))+
  seg('scenario',base.scenarios.map(s=>s.name),S.s-1)+
  '<div class="sub">3 小时总雨量 '+mm(rainTotal(m.pattern))+'　基准排水能力 '+m.drain+' mm/h</div>'+
  table(['时段','本段雨量','累计雨量'],m.pattern.map((v,i)=>[clockText(i*30)+' – '+clockText(i*30+30),mm(v),mm(rainTotal(m.pattern.slice(0,i+1)))]))+
  '<h3>第 '+S.t+' 分钟 · 片区平均水量</h3>'+waterBudget(m)+
  '<p class="sub">30 m 网格 · '+num(m.land_cells)+' 个陆地单元 · '+num(m.patches)+' 个积水区</p>'
}
function waterBudget(m){
 return '<div class="waterBudget">'+[['降雨',m.rain],['下渗',m.infiltrated],['排水',m.drained],['入湖',m.lake],['地表留存',m.stored]].map(([k,v])=>'<div><small>'+k+'</small><b>'+mm(v)+'</b></div>').join('')+'</div>'
}
actions.storm=()=>{
 if(!canManage())return;
 pause();timeline();map.closePopup();
 const m=data.model;
 if(m.scenario_id!==S.s||m.minute!==S.t){toast('正在更新情景，请稍后再试');return}
 modal(stormName()+' · 推演参数','<form id="stormForm">'+
 '<div class="row"><b>每半小时雨量（mm）</b><span id="rainTotal"></span></div>'+
 '<div class="raininputs">'+m.pattern.map((v,i)=>field(clockText(30*i)+' – '+clockText(30*i+30),
  '<input type="number" required min="0" max="100" step="0.1" data-rain value="'+v+'">')).join('')+'</div>'+
 field('基准排水能力（mm/h）','<input id="drainRate" type="number" min="0" max="100" required step="0.1" value="'+m.drain+'">')+
 '<div class="sub">仅更新此情景的 7 个时刻。雨量和排水能力为模拟参数。</div><div id="stormError" role="status"></div>'+
 '<div class="row stormbuttons">'+button('resetStorm','','恢复默认','neutral')+'<button type="submit" class="primary">'+icon('refresh-cw')+'重新推演</button></div></form>');
 const form=$('#stormForm'),dlg=$('#dialog');
 const read=()=>$$('[data-rain]').map(e=>e.valueAsNumber);
 const total=()=>{$('#rainTotal').textContent='合计 '+(read().every(Number.isFinite)?mm(rainTotal(read())):'—')};
 form.oninput=total;total();
 $('[data-a=resetStorm]').type='button';
 actions.resetStorm=()=>{$$('[data-rain]').forEach((e,i)=>e.value=m.default_pattern[i]);$('#drainRate').value=m.default_drain;total()};
 form.onsubmit=async e=>{
  e.preventDefault();
  const rain=read(),drain=$('#drainRate').valueAsNumber,submit=$('#stormForm [type=submit]');
  if(rainTotal(rain)>240){$('#stormError').textContent='3 小时总雨量不能超过 240 mm';return}
  const inputs=$$('#dialogbody button,#stormForm input');
  inputs.forEach(b=>b.disabled=true);dlg.oncancel=e=>e.preventDefault();
  submit.textContent='正在推演…';$('#stormError').textContent='';
  try{
   await api('simulate',{rain,drain,revision:m.revision},true);
   S.limit=5;S.area=null;
   await refresh();legend();actions.close();toast(stormName()+'已更新 · '+data.sites.length+' 个积水区')
  }catch(err){$('#stormError').textContent=err.message}
  finally{dlg.oncancel=null;inputs.forEach(b=>b.disabled=false);submit.textContent='重新推演'}
 }
};
let cellRequest=0;
async function inspectCell(point,site=null){
 const id=++cellRequest,snapshot=data;
 const q=await api('cell',site?{cell:site.id}:{x:point[0],y:point[1]});
 if(id!==cellRequest||data!==snapshot||S.mode||S.tab===changeTab||S.tab===3)return;
 const m=data.model,peak=Math.max(1,...q.series);
 const graph=q.series.map((v,i)=>'<div title="'+i*30+' 分钟 · '+v+' cm" style="height:'+Math.max(3,100*v/peak)+'%;background:'+(i*30===S.t?risk(v):'#b6d4ff')+'"></div>').join('');
 popup(point,'<h3>'+esc(site?site.name+' · '+q.cell:'网格 '+q.cell)+'</h3><small>'+stormName()+' · 降雨后 '+S.t+' 分钟 · 累计 '+mm(m.rain)+'</small>'+
  '<div class="row"><span>'+(site?'区内最大水深':'网格水深')+'</span><b class="waterDepth" style="color:'+risk(q.depth)+'">'+q.depth+' cm</b></div>'+
  (site?'<div class="row"><span>积水区面积</span><b>'+num(site.area)+' m²</b></div>':'')+
  '<div class="row"><span>地表高程</span><b>'+elev(q)+'</b></div>'+
  '<div class="row"><span>模拟排水能力</span><b>'+mm(q.ratio*m.drain)+'/h</b></div>'+
  '<div class="spark">'+graph+'</div><div class="row"><small>0 分</small><small>90 分</small><small>180 分</small></div>'+localCompare(point))
}
let mapLabels;
function visibleMapLabels(){
 if(S.tab===changeTab||!(S.probe?layers.relief:layers.depth))return [];
 const sites=S.probe?terrainScan.groups:data.sites;
 const vector=p=>map.latLngToContainerPoint(ll(p.point));
 const facilities=layers.shelter?destinations().map(vector):[];
 const size=map.getSize(),z=map.getZoom(),bounds=$('#map').getBoundingClientRect();
 const controls=$$('#search,#layers,#legend,#timeline,#maptools').map(e=>e.getBoundingClientRect()).filter(e=>e.height);
 const selected=[],taken=[];
 const dx=z<15?110:75,dy=z<15?66:39;
 for(const p of sites){
  const v=vector(p);
  if(v.x<34||v.x>size.x-34||v.y<18||v.y>size.y-18)continue;
  const x=v.x+bounds.left,y=v.y+bounds.top;
  if(controls.some(r=>x>r.left-36&&x<r.right+36&&y>r.top-19&&y<r.bottom+19))continue;
  if(facilities.some(q=>Math.abs(v.x-q.x)<54&&Math.abs(v.y-q.y)<(layers.elevation?54:34)))continue;
  if(taken.some(q=>Math.abs(v.x-q.x)<dx&&Math.abs(v.y-q.y)<dy))continue;
  taken.push(v);selected.push(p)
 }
 return selected
}
function drawMapLabels(){
 if(!mapLabels)mapLabels=L.layerGroup().addTo(map);
 mapLabels.clearLayers();
 for(const p of visibleMapLabels()){
  const terrain=S.probe;
  const label=terrain?'<div class="reliefTag">'+p.relief_m.toFixed(1)+'<small>m</small></div>':
   '<div class="depth" style="--c:'+risk(p.depth)+'">'+p.depth+'<small>cm</small></div>';
  marker(p.point,label,[63,25],mapLabels,{title:terrain?lowLabel(p):p.name,interactive:!S.mode})
   .on('click',()=>terrain?actions.lowSite(terrainScan.groups.indexOf(p)):sitePopup(p))
 }
}
