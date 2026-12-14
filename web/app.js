'use strict';
const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)];
const icon=n=>'<i data-lucide="'+n+'"></i>';
function icons(){lucide.createIcons({attrs:{'aria-hidden':'true'}})}
const esc=v=>String(v??'').replace(/[&<>"']/g,a=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[a]));
const num=x=>Number(x).toLocaleString('zh-CN'), ll=p=>[p[1],p[0]], xy=p=>[p.lng,p.lat];
const risk=d=>d>=30?'#eb5551':d>=15?'#f28a31':d>0?'#dca425':'#8695a7';
const S={s:2,t:90,tab:0,limit:5,legend:innerWidth>800,playing:false,mode:'',origin:null,people:1,riders:1,seats:5,avoid:true,travel:'walk',routeIndex:0,budget:800,facility:0,gap:false,fromCoverage:false,lab:0};
const driving=()=>S.travel==='drive'&&(S.tab===1||S.tab===2);
const profile=()=>data.profiles.find(p=>p.seats===S.seats);
const elev=p=>'约 '+p.elevation_m.toFixed(1)+' m';
const relief=p=>p.relief_m===0?'与周边持平':'比周边'+(p.relief_m>0?'高 ':'低 ')+Math.abs(p.relief_m).toFixed(1)+' m';
const destinations=()=>driving()?data.lots:data.shelters;
const party=()=>driving()?S.riders:S.people;
function transfer(p){
 for(const link of p.links||[]){
  const s=data.shelters.find(a=>a.id===link.id);
  if(s?.available&&s.free>=S.riders&&(!S.avoid||!s.low_ground))return {...s,meters:link.meters}
 }
}
function exclusion(p){
 if(!p.available)return p.state;
 const planning=S.tab===1||S.tab===2;
 if((!planning||S.avoid)&&p.low_ground)return '相对低处，'+relief(p);
 if(p.links){
  if(!p.inbound_dm)return '无可驶入道路';
  if(p.inbound_dm<profile().min_dm)return '入口过窄';
  if(!S.riders)return '请选择乘车人数';
  if(!transfer(p))return '无可达集合点'
 }else if(planning&&p.free<party())return '接收名额差 '+num(party()-p.free)+' 人';
 return ''
}
const facilityOpen=p=>!exclusion(p);
const symbol=()=>icon(driving()?'square-parking':'house-plus');
const layers={shelter:true,elevation:false,flood:true,depth:true,relief:true,blocked:false,labels:true,border:false};
const panes=['综合态势','避险规划','覆盖分析','数据管理','灾情对比'];
const actions={};
const canManage=()=>S.role==='admin';
let roadID=0,base,data,map,tiles,zones,marks,extra,blocked,toastTimer,loadID=0,opID=0,clock;
const geo=(shape,opt,group=extra)=>shape?L.geoJSON(shape,{interactive:false,...opt}).addTo(group):null;
const marker=(point,html,size,group=marks,opts={})=>L.marker(ll(point),{icon:L.divIcon({className:'symbol',html,iconSize:size}),...opts}).addTo(group);
const pin=(p,color='#2165eb')=>L.circleMarker(ll(p),{color:'white',weight:3,radius:8,fillColor:color,fillOpacity:1}).addTo(extra);
function toast(msg){clearTimeout(toastTimer);$('#toast').textContent=msg;$('#toast').hidden=false;toastTimer=setTimeout(()=>$('#toast').hidden=true,3400)}
function hint(msg=''){$('#hint').hidden=!msg;$('#hint').textContent=msg;$('#stage').classList.toggle('picking',!!msg)}
async function api(name,args={},post=false){
 const p=['terrain','session','logout','users'].includes(name)?args:{s:S.s,t:S.t,...args};
 const query=post?'':new URLSearchParams(p).toString();
 const r=await fetch('/api/'+name+(query?'?'+query:''),post?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(p)}:{});
 if(r.status===401){location.replace('/');throw Error('请重新登录')}
 const v=await r.json();if(v?.error)throw Error(v.error);return v;
}
actions.logout=async(_,button)=>{
 button.disabled=true;
 try{
  await api('logout',{},true);
  location.replace('/')
 }catch(e){button.disabled=false;toast('退出失败，请检查本机服务后重试')}
};
async function checkSession(){
 try{
  const r=await fetch('/api/session');
  if(!r.ok||!S.role)return;
  const session=await r.json();
  if(session.role!==S.role||session.username!==S.username)location.replace('/')
 }catch{/* 本机服务暂时不可用时，保留当前操作。 */}
}
window.addEventListener('pageshow',e=>{if(e.persisted)checkSession()});
document.addEventListener('visibilitychange',()=>{if(!document.hidden)checkSession()});
window.addEventListener('unhandledrejection',e=>toast(e.reason.message||'加载失败'));
function modal(title,html){$('#dialogbody').innerHTML='<div class="row"><h2>'+title+'</h2><button aria-label="关闭" data-a="close">'+icon('x')+'</button></div>'+html;icons();$('#dialog').showModal()}
actions.close=()=>$('#dialog').close();
document.addEventListener('click',e=>{
 const b=e.target.closest('[data-a]');if(b&&!b.disabled)actions[b.dataset.a]?.(b.dataset.v,b);
 if(!e.target.closest('#search'))$('#results').hidden=true;
 if(!e.target.closest('#layermenu,#layers'))$('#layermenu').hidden=true;
});
function download(v,name){
 const a=document.createElement('a'),u=URL.createObjectURL(new Blob([JSON.stringify(v,null,2)],{type:'application/geo+json'}));a.href=u;a.download=name+'.geojson';a.click();setTimeout(()=>URL.revokeObjectURL(u),2000)
}
function panel(html){$('#panel').innerHTML=html;icons()}
const button=(a,v,body,cls='')=>'<button class="'+cls+'" data-a="'+a+'" data-v="'+esc(v)+'">'+body+'</button>';
const head=(sym,name,right='')=>'<div class="row"><div class="title">'+icon(sym)+name+'</div>'+right+'</div>';
const chunk=body=>'<section class="chunk">'+body+'</section>';
function kpi(sym,name,value,unit,c,tint){return '<div class="kpi" style="--color:'+c+';--tint:'+tint+'"><div class="flex">'+icon(sym)+name+'</div><strong>'+value+'</strong><small>'+unit+'</small></div>'}
function options(entries,active){return entries.map(([v,name])=>'<option value="'+esc(v)+'" '+(v==active?'selected':'')+'>'+esc(name)+'</option>').join('')}
function seg(a,list,n){return '<div class="segments">'+list.map((v,i)=>button(a,i,v,i===n?'active':'')).join('')+'</div>'}
function placeHeading(){
 return '<div class="row"><div class="title place">'+icon('map-pin')+'开封古城片区</div><small>'+base.area+' km²</small></div>'
}
function scenario(){
 return chunk(placeHeading()+
 seg('scenario',base.scenarios.map((s,i)=>icon(['cloud-drizzle','cloud-rain','cloud-lightning'][i])+s.name),S.s-1)+(S.tab===0?modelRow():' '))
}
function overview(){
 const tabs=S.mode==='edit'?'':themeTabs();
 if(S.probe)return panel(tabs+terrainPanel());
 const m=data.metrics,open=data.shelters.filter(facilityOpen).length;
 panel(tabs+scenario()+chunk(head('chart-no-axes-combined','影响概览',button('tab',changeTab,icon('git-compare-arrows')+'灾情对比','textbutton'))+
 '<div class="kpis overview">'+kpi('waves','积水面积',m.area.toFixed(2),'km²','#2367eb','#eef5ff')+
 kpi('house-plus','候选避险点',open+'<em> / '+data.shelters.length+'</em>','处','#00a38d','#e9f8f4')+
 kpi('users-round','影响人口',num(m.people),'人','#8761e6','#f4f1fe')+
 kpi('car','受影响车辆',num(m.vehicles),'辆','#496bcc','#eef2ff')+
 kpi('route','受淹道路',m.km.toFixed(2),'km','#ef892e','#fff5ea')+
 kpi('car-front','受淹机动车道',m.motor_km.toFixed(2),'km','#df615a','#fff1ed')+'</div>')+
 ranking())
}
actions.expand=()=>{S.limit=S.limit===5?Infinity:5;overview()};
function timeline(){
 $('#timeline').hidden=!!S.probe;
 if(S.probe){
  $('#status').innerHTML=icon('mountain')+'地形低处';
  $('#timeline').replaceChildren();icons();return
 }
 $('#status').innerHTML=icon(['cloud-drizzle','cloud-rain','cloud-lightning'][S.s-1])+base.scenarios[S.s-1].name+'<span>降雨后 '+S.t+' 分钟</span>';
 $('#timeline').innerHTML='<button id="play" aria-label="'+(S.playing?'暂停':'播放')+'" data-a="play">'+icon(S.playing?'pause':'play')+'</button><div class="timeinfo"><h4>情景推演</h4><small>降雨后 '+S.t+' 分钟</small></div><div class="ticks"><div class="tlrail"></div><div class="tlprogress" style="width:'+S.t/1.8+'%"></div>'+
 base.times.map(t=>'<button class="tick '+(S.t>=t?'past ':'')+(S.t===t?'active':'')+'" style="left:'+t/1.8+'%" data-a="time" data-v="'+t+'"><i></i>'+String(Math.floor(t/60)).padStart(2,'0')+':'+String(t%60).padStart(2,'0')+'</button>').join('')+'</div>';icons()
}
function pause(){clearTimeout(clock);S.playing=false}
actions.play=async()=>{
 if(S.playing){pause();timeline();return}
 S.playing=true;timeline();
 async function next(){if(!S.playing)return;S.t=S.t>=180?0:S.t+30;await refresh();if(S.t===180){pause();timeline()}else if(S.playing)clock=setTimeout(next,1650)}
 clock=setTimeout(next,400)
};
actions.scenario=v=>{pause();S.s=+v+1;return refresh()};
actions.time=v=>{pause();S.t=+v;return refresh()};
function legend(){
 if(S.tab===changeTab)return compareLegend();
 if(S.probe){
  $('#legend').innerHTML=button('legend','','图例'+icon(S.legend?'chevron-down':'chevron-up'))+(S.legend?
   '<div class="legrow"><i class="lowdot"></i>相对低处</div>'+
   (layers.relief?'<div class="legrow"><b class="reliefKey">−2.0 m</b>相对高差</div>':'')+
   (layers.shelter?'<div class="legrow"><i class="legicon">'+symbol()+'</i>模拟集合点</div>':''):'');
  icons();return
 }
 $('#legend').innerHTML=button('legend','','图例'+icon(S.legend?'chevron-down':'chevron-up'))+(S.legend?
 (layers.flood||layers.depth?[['#ec5854','高 · ≥ 30 cm'],['#f38a30','中 · 15 至 &lt;30 cm'],['#e9b633','低 · 5 至 &lt;15 cm']].map(([c,l])=>'<div class="legrow"><i class="swatch" style="--c:'+c+'"></i>'+l+'</div>').join(''):'')+
 (S.tab===2||S.tab===1&&S.paths?'<div class="legrow"><i class="linekey '+(S.tab===2&&S.gap?'gapline':'')+'"></i>'+(S.tab===2?(S.gap?'未覆盖道路':'覆盖道路'):driving()?'驾车路线':'步行路线')+'</div>':'')+
 (driving()&&S.tab===1&&S.paths?'<div class="legrow"><i class="linekey walkline"></i>停车后步行</div>':'')+
 (layers.shelter?'<div class="legrow"><b class="lowkey">↓</b>相对低处</div>':'')+
 (layers.shelter?'<div class="legrow"><i class="legicon '+(driving()?'lotkey':'')+'">'+symbol()+'</i>'+(driving()?'可用停车场':'可用避险点')+'</div><div class="legrow"><i class="legicon" style="background:#8a99aa">'+symbol()+'</i>不可用</div>':'')+(layers.blocked?'<div class="legrow"><i class="swatch" style="--c:#be1732"></i>禁行路段</div>':''):'');icons()
}
actions.legend=()=>{S.legend=!S.legend;legend();drawMapLabels()};
function initMap(){
 map=L.map('map',{zoomControl:false,attributionControl:false,zoomSnap:.1,zoomDelta:.7,minZoom:12.8,maxZoom:18,maxBounds:[[34.754,114.285],[34.848,114.41]],maxBoundsViscosity:1,zoomAnimation:false,preferCanvas:true});
 map.createPane('basepane').style.zIndex=201;
 for(const name of ['zones','blocked','marks','extra'])map.createPane(name);
 map.getPane('zones').style.zIndex=350;
 const CanvasMap=L.Layer.extend({
  onAdd(m){this.c=L.DomUtil.create('canvas','leaflet-layer',m.getPane('basepane'));this.c.style.pointerEvents='none';this.draw()},
  getEvents(){return {moveend:this.draw,resize:this.draw}},
  draw(){
   const sz=map.getSize(),ratio=Math.min(2,devicePixelRatio||1),pad=180;
   const canvas=this.c,w=sz.x+2*pad,h=sz.y+2*pad;
   canvas.width=w*ratio;canvas.height=h*ratio;canvas.style.width=w+'px';canvas.style.height=h+'px';
   L.DomUtil.setPosition(canvas,map.containerPointToLayerPoint([-pad,-pad]));
   const c=canvas.getContext('2d'),z=map.getZoom(),scale=2**(z-14),o=map.getPixelOrigin().subtract(map.containerPointToLayerPoint([0,0]));
   c.scale(ratio,ratio);c.fillStyle='#edf1f4';c.fillRect(0,0,w,h);c.lineCap='round';c.lineJoin='round';
   const project=p=>[p[0]*scale-o.x+pad,p[1]*scale-o.y+pad];
   let paths={},labels=[];
   for(let f of tiles){
    if(f.maxX*scale<o.x-pad||f.minX*scale>o.x+sz.x+pad||f.maxY*scale<o.y-pad||f.minY*scale>o.y+sz.y+pad)continue;
    if(f.kind==='building'&&z<13.7)continue;
    let k=f.kind,path=paths[k]??=new Path2D();
    for(const line of f.lines){
     let a=project(line[0]),prev=a,len=0,best=0,lab;
     path.moveTo(...a);
     for(let i=1;i<line.length;i++){
      let b=project(line[i]);path.lineTo(...b);
      if(f.name&&['main','major','minor'].includes(k)){
       let d=Math.hypot(b[0]-prev[0],b[1]-prev[1]);len+=d;
       if(d>best){best=d;let rot=Math.atan2(b[1]-prev[1],b[0]-prev[0]);if(rot>1.571)rot-=Math.PI;if(rot< -1.571)rot+=Math.PI;lab=[(prev[0]+b[0])/2,(prev[1]+b[1])/2,rot]}
      }prev=b
     }
     if(lab&&len>f.name.length*11&& (k!=='minor'||z>14.55))labels.push({k,name:f.name,lab,len});
    }
   }
   const fill=(k,color)=>{if(paths[k]){c.fillStyle=color;c.fill(paths[k],'evenodd')}};
   const stroke=(k,color,width)=>{if(paths[k]){c.strokeStyle=color;c.lineWidth=width;c.stroke(paths[k])}};
   const a=Math.max(.66,Math.min(3.8,scale**.72));
   fill('block','#e5eaf0');fill('campus','#e1e6f2');fill('green','#c5e6d4');stroke('green','#b6deca',.7);fill('building','#d4dce5');stroke('building','#ccd5df',.5);
   stroke('river','#9ed5f4',4*a);fill('water','#9ad3f5');stroke('water','#81c5ed',1.2);
   stroke('wall','#aac0c5',4*a);stroke('rail','#b2c2ce',2*a);
   stroke('path','#fdfefe',1.9*a);stroke('minor','#d5dfe8',4.8*a);stroke('minor','#fff',3.6*a);
   stroke('major','#d3dce6',7.3*a);stroke('main','#d3dce6',9*a);stroke('major','#fff',5.8*a);stroke('main','#fff',7.4*a);
   if(!layers.labels)return;
   const occ=[];
   function label(x,y,text,font,color,angle=0,halo='#ffffffda',buffer=4){
    if(x<0||x>w||y<0||y>h)return;
    c.font=font;const width=c.measureText(text).width;
    const dx=(width*Math.abs(Math.cos(angle))+13*Math.abs(Math.sin(angle)))/2+buffer,dy=(width*Math.abs(Math.sin(angle))+13*Math.abs(Math.cos(angle)))/2+buffer;
    if(occ.some(([u,v,r,s])=>Math.abs(x-u)<r+dx&&Math.abs(y-v)<s+dy))return;
    occ.push([x,y,dx,dy]);c.save();c.translate(x,y);c.rotate(angle);c.lineWidth=3;c.strokeStyle=halo;c.textBaseline='middle';c.textAlign='center';c.strokeText(text,0,0);c.fillStyle=color;c.fillText(text,0,0);c.restore()
   }
   for(const p of S.tab===changeTab?[]:[...visibleMapLabels(),...(layers.shelter?destinations():[])]){let q=map.latLngToContainerPoint(ll(p.point));occ.push([q.x+pad,q.y+pad,22,14])}
   const key=['清明上河园','龙亭公园','包公湖','铁塔公园','河南大学明伦校区','大相国寺','开封府','汴京公园','大梁门','鼓楼','中国翰园','西北湖','杨家湖','潘家湖','包公祠','铁塔湖','开封体育馆','朱雀门（大南门）','新门（小南门）','宋门','曹门（东门）'];
   for(let p of base.places){
    let important=key.includes(p.name);if(z<15.3&&['中国翰园','大梁门','曹门（东门）','大相国寺'].includes(p.name))continue;
    if(!important&&z<15.1||p.kind==='街区'&&z<16.2)continue;
    const offset=({'龙亭公园':[114.3451,34.80955],'清明上河园':[114.3347,34.80815],'包公湖':[114.3384,34.79012]})[p.name];
    let q=map.latLngToContainerPoint(ll(z<15.3&&offset?offset:p.point)),lake=p.kind==='湖泊',park=/公园|上河园|翰园/.test(p.name);
    label(q.x+pad,q.y+pad,p.name,(important?'600 13':'12')+'px Microsoft YaHei',lake?'#237cac':park?'#288361':'#596e86',0,lake?'#ccefff':'#ffffffdc',6)
   }
   let used=new Map();
   for(const l of labels.sort((p,q)=>q.len-p.len)){
    const [x,y,angle]=l.lab,b=used.get(l.name);
    if(b&&Math.hypot(b[0]-x,b[1]-y)<310)continue;
    label(x,y,l.name,(l.k==='minor'?11:12)+'px Microsoft YaHei','#74859a',angle);used.set(l.name,[x,y])
   }
  }
 });
 tiles=base.features.map(([kind,name,g])=>{
   let lines=g.type==='MultiPolygon'?g.coordinates.flat():g.type==='LineString'?[g.coordinates]:g.coordinates;
   const obj={kind,name,minX:Infinity,maxX:-Infinity,minY:Infinity,maxY:-Infinity};
   obj.lines=lines.map(r=>r.map(q=>{let {x,y}=map.project(ll(q),14);obj.minX=Math.min(x,obj.minX);obj.minY=Math.min(y,obj.minY);obj.maxX=Math.max(x,obj.maxX);obj.maxY=Math.max(y,obj.maxY);return [x,y]}));return obj
 });
 base.features=null;
 map.setView([34.80075,114.3465],14);
 S.baseLayer=new CanvasMap().addTo(map);
 zones=L.layerGroup().addTo(map);blocked=L.layerGroup().addTo(map);marks=L.layerGroup().addTo(map);extra=L.layerGroup().addTo(map);
 L.control.scale({imperial:false,maxWidth:85}).addTo(map);
 map.on('moveend resize',drawMapLabels);
 map.on('click',e=>mapClick(xy(e.latlng)));
 map.on('mousemove',e=>{$('#coord').textContent=e.latlng.lng.toFixed(5)+'° E   '+e.latlng.lat.toFixed(5)+'° N'});
 $('#zoomin').onclick=()=>map.zoomIn(.7);$('#zoomout').onclick=()=>map.zoomOut(.7);$('#home').onclick=home;
 $('#full').onclick=()=>{let wide=$('main').classList.toggle('full');$('#full').innerHTML=icon(wide?'minimize':'maximize');icons();map.invalidateSize()};
 $('#layers').onclick=()=>$('#layermenu').hidden=!$('#layermenu').hidden;
 const names={shelter:'避险点 / 停车场',elevation:'地表高程',flood:'积水范围',depth:'水深标注',relief:'高差标注',blocked:'积水禁行路段',labels:'地名与道路',border:'片区边界'};
 $('#layermenu').innerHTML='<h4>图层显示</h4>'+Object.keys(layers).map(k=>'<label><input type="checkbox" data-layer="'+k+'" '+(layers[k]?'checked':'')+'><span>'+names[k]+'</span></label>').join('');
 $('#layermenu').onchange=e=>{
  layers[e.target.dataset.layer]=e.target.checked;
  if(layers.elevation&&e.target.dataset.layer==='elevation')layers.shelter=true;
  if(!layers.shelter)layers.elevation=false;
  for(const el of $$('[data-layer]'))el.checked=layers[el.dataset.layer];
  legend();draw();S.baseLayer.draw()
 };

 home()
}
function home(){
 map.closePopup();map.invalidateSize();const sz=map.getSize();
 const z=Math.log2(Math.min(sz.x/4.95,Math.max(130,sz.y-136)/4.59)*156543*.821/1000);
 map.setView([34.79865,114.3465],Math.max(12.8,Math.min(z-.09,15.6)),{animate:false})
}
function popup(point,html){
 L.popup({offset:[0,-12],autoPanPaddingTopLeft:[20,76],autoPanPaddingBottomRight:[50,115]}).setLatLng(ll(point)).setContent(html).openOn(map);icons()
}
function focus(p,z=15.6){map.setView(ll(p),Math.max(z,map.getZoom()),{animate:false})}
function sitePopup(p){return inspectCell(p.point,p)}
actions.siteSource=()=>{
 pause();timeline();
 modal('模拟集合点说明',
  '<h3>位置和容量</h3><p>初始点位、容量和已用人数由课设预设。系统将每个位置匹配到附近的路网节点，方便计算路程。点位未经实地核验，不能用于实际避险。</p>'+
  '<h3>何时列为候选</h3><p>集合点需要开放、剩余名额足够，且接入节点位于当前模拟积水范围外。默认还会排除比周边 300 米内地表高程中位数低至少 2 米的点位。这个高差是课设参数。</p>'+
  '<p>选定起点后，系统才会沿可通行路网检查能否抵达。</p>')
};
function shelterPopup(p){
 if(S.probe)return terrainPopup(p,esc(p.name),'模拟集合点');
 const next=p.links&&transfer(p);
 const details=p.links?'<div class="row"><span>剩余车位</span><b>'+num(p.parking)+' / '+num(p.spaces)+' 个</b></div>'+
  (next?'<div class="row"><span>'+esc(next.name)+'</span><b>步行 '+num(next.meters)+' 米</b></div>':''):
  '<div class="row"><span>可接收</span><b>'+num(p.free)+' / '+num(p.capacity)+' 人</b></div>';
 popup(p.point,'<h3>'+esc(p.name)+'</h3><span class="pill '+(facilityOpen(p)?'':'gray')+'">'+(exclusion(p)||'可用')+'</span>'+
  (p.links?'':button('siteSource','','模拟集合点 '+icon('info'),'textbutton simulation'))+
  '<div class="row"><span>地表高程</span><b>'+elev(p)+'</b></div>'+
  '<div class="row"><span>周边 300 m</span><b>'+relief(p)+'</b></div>'+details+
  (facilityOpen(p)&&!!p.links===driving()?button('serve',p.id,'查看覆盖','primary wide'):'')+button('origin',p.point,'设为起点','neutral wide'))
}
actions.site=v=>{let p=data.sites.find(x=>x.id==v);focus(p.point,16.6);sitePopup(p)};
function draw(){
 cellRequest++;zones.clearLayers();marks.clearLayers();blocked.clearLayers();drawMapLabels();
 if(layers.border)geo(base.boundary,{fill:false,color:'#4673b7',dashArray:'7 6',weight:2},zones);
 if(S.tab===changeTab){roadID++;return paintComparison()}
 if(S.probe)lowMap();
 if(!S.probe&&layers.flood)for(const band of data.bands){
  const c=risk(band.depth);
  geo(band.shape,{color:c,fillColor:band.depth<15?'#ffc022':c,fillOpacity:.54,weight:1.15,opacity:.85},zones)
 }
 if(layers.shelter)for(const p of destinations()){
  if(p.links)geo(p.shape,{color:facilityOpen(p)?'#1767c3':'#8394a8',weight:1.2,fillOpacity:.14},zones);
  const badge=p.low_ground?'<b class="lowkey">↓</b>':'';
  const label=layers.elevation?'<span class="heightlabel">'+elev(p)+'</span>':'';
  const reason=S.probe?'':exclusion(p);
  marker(p.point,'<div class="shield '+(p.links?'parking ':'')+(reason?'dim':'')+'">'+symbol()+badge+label+'</div>',[32,32],marks,
   {title:p.name+' · 高程'+elev(p)+' · '+(reason||relief(p)),interactive:!S.mode}).on('click',()=>shelterPopup(p))
 }
 const token=++roadID,id=loadID;
 if(!S.probe&&layers.blocked){
  api('roads',{mode:driving()?'drive':'walk',seats:S.seats}).then(g=>{
   if(id===loadID&&token===roadID)geo(g,{color:'#be1732',opacity:.9,weight:3.5},blocked)
  })
 }
 icons()
}
function search(){
 const k=$('#keyword'),res=$('#results');
 function lookup(){
  const q=k.value.trim().toLowerCase();$('#clear').hidden=!q;res.hidden=!q;
  if(!q)return;
  const sites=S.probe?terrainScan.groups.map((p,i)=>({...p,name:lowLabel(p),kind:'地形低处',group:i})):data.sites.map(p=>({...p,kind:'积水区'}));
  S.found=[...data.shelters.map(p=>({...p,kind:'避险点'})),...(driving()?data.lots.map(p=>({...p,kind:'停车场'})):[]),...sites,...base.places,...base.streets].filter(p=>p.name.toLowerCase().includes(q)).sort((a,b)=>a.name.length-b.name.length).slice(0,24);
  res.innerHTML=S.found.map((p,i)=>button('found',i,icon('map-pin')+esc(p.name)+'<small>'+p.kind+'</small>')).join('')||'<div class="chunk small">没有匹配的地点</div>';icons()
 }
 actions.found=i=>{const p=S.found[i];k.value=p.name;res.hidden=true;focus(p.point,16.1);
  if(S.mode||S.tab===1)return mapClick(p.point,p.name);
  if(S.probe){
   if(p.kind==='地形低处')return actions.lowSite(p.group);
   if(p.kind==='避险点')return shelterPopup(p);
   return inspectTerrain(p.point,p.name)
  }
  if(S.tab===changeTab)return actions.around(p.point.join(','));
  if(p.kind==='避险点'||p.kind==='停车场')shelterPopup(p);else if(p.kind==='积水区')sitePopup(p);else popup(p.point,'<h3>'+esc(p.name)+'</h3><small>'+p.kind+' · OSM</small>'+button('origin',p.point,'设为避险起点','primary wide')+localCompare(p.point))};
 k.oninput=k.onfocus=lookup;k.onkeydown=e=>{if(e.key==='Enter'&&S.found?.length&&k.value)actions.found(0);if(e.key==='Escape')res.hidden=true};
 $('#clear').onclick=()=>{k.value='';lookup();map.closePopup()}
}
