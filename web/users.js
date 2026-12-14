'use strict';

async function userManagement(id){
 if(!canManage())return;
 const desk=$('#workbench');
 const query=$('#userQuery')?.value||'',status=$('#userStatus')?.value||'';
 desk.innerHTML='<p class="sub">正在加载用户…</p>';
 let users;
 try{users=await api('users')}
 catch(e){
  if(id===opID)desk.innerHTML='<p class="error">'+esc(e.message)+'</p>'+button('lab',4,'重新加载','neutral wide');
  return
 }
 if(id!==opID||!desk.isConnected)return;
 desk.innerHTML=head('users-round','用户管理 · '+users.length+' 个账号',
  button('createAccount','',icon('plus')+'新增用户','primary'))+
  '<div class="userFilters"><label>'+icon('search')+'<input type="search" autocomplete="off" id="userQuery" placeholder="搜索账号" aria-label="搜索账号"></label>'+
  '<select id="userStatus" aria-label="账号状态"><option value="">全部状态</option><option value="enabled">已启用</option><option value="disabled">已停用</option></select>'+
  '<button data-a="lab" data-v="4" title="刷新列表" aria-label="刷新列表">'+icon('refresh-cw')+'</button></div>'+
  '<div id="userTable"></div><p class="sub">内置账号由系统配置管理，不能在此修改或删除。</p>';
 const search=$('#userQuery'),filter=$('#userStatus');
 search.value=query;filter.value=status;
 function render(){
  const keyword=search.value.trim().toLowerCase();
  const visible=users.filter(u=>u.username.toLowerCase().includes(keyword)&&
   (!filter.value||u.enabled===(filter.value==='enabled')));
  $('#userTable').innerHTML=visible.length?table(['账号','角色','创建时间','状态','操作'],visible.map(u=>[
   '<strong class="accountName">'+esc(u.username)+'</strong>',u.role==='admin'?'管理员':'普通用户',
   u.builtin?'内置账号':esc(u.created),'<span class="pill '+(u.enabled?'':'gray')+'">'+(u.enabled?'已启用':'已停用')+'</span>',
   u.builtin?'<span class="small">—</span>':'<div class="userActions">'+
    button('toggleAccount',u.id,u.enabled?'停用':'启用','textbutton')+
    button('resetAccount',u.id,'重置密码','textbutton')+
    button('deleteAccount',u.id,'删除','textbutton removeAccount')+'</div>'
  ])):'<p class="noUsers">没有符合条件的账号</p>'
 }
 search.oninput=filter.onchange=render;
 const find=uid=>users.find(u=>u.id===Number(uid));
 actions.createAccount=()=>accountDialog('create');
 actions.toggleAccount=uid=>{const u=find(uid);accountDialog(u.enabled?'disable':'enable',u)};
 actions.resetAccount=uid=>accountDialog('reset',find(uid));
 actions.deleteAccount=uid=>accountDialog('delete',find(uid));
 render();icons()
}

function accountDialog(action,user){
 const [title,detail,success]={
  create:['新增用户','新账号可登录用户端。','已新增普通用户'],
  reset:['重置密码','保存后，该账号需要使用新密码重新登录。','密码已重置'],
  disable:['停用账号','当前登录将失效，重新启用后才可登录。','账号已停用'],
  enable:['启用账号','启用后，该用户可以重新登录。','账号已启用'],
  delete:['删除账号','删除后无法恢复，该账号的所有登录将失效。','账号已删除']
 }[action];
 const setPassword=action==='create'||action==='reset';
 const name=user?'<strong>'+esc(user.username)+'</strong>':'';
 modal(title,'<form id="userForm"><p class="userDetail">'+name+detail+'</p>'+
  (user?'':field('账号','<input id="newUser" placeholder="3–32 位中文、字母、数字或 _ . -" autocomplete="off" required>'))+
  (setPassword?field(action==='create'?'密码':'新密码','<input id="newPassword" type="password" placeholder="8–128 位密码" autocomplete="new-password" required>')+
   field('确认密码','<input id="repeatPassword" type="password" autocomplete="new-password" placeholder="请再次输入密码" required>'):'')+
  '<div role="alert" id="userError" class="error" hidden></div><div class="userButtons">'+
  '<button type="button" class="neutral" data-a="close">取消</button>'+
  '<button type="submit" class="'+(action==='delete'||action==='disable'?'danger':'primary')+'">确认'+title+'</button></div></form>');
 const form=$('#userForm'),error=$('#userError'),submit=form.querySelector('[type=submit]');
 $('#dialog').addEventListener('close',()=>form.reset(),{once:true});
 form.querySelector('input,button').focus();
 form.onsubmit=async event=>{
  event.preventDefault();
  if(submit.disabled)return;
  submit.disabled=true;error.hidden=true;
  try{
   const change=user?{action,id:user.id,revision:user.revision}:{action,username:$('#newUser').value.trim()};
   if(setPassword){
    change.password=$('#newPassword').value;
    if(change.password!==$('#repeatPassword').value)throw Error('两次输入的密码不一致')
   }
   await api('users',change,true);
   if(form.isConnected)actions.close();
   if(action==='create'&&$('#userQuery')){$('#userQuery').value='';$('#userStatus').value=''}
   if(S.tab===3&&S.lab===4)await labPage();
   toast(success)
  }catch(e){error.textContent=e.message;error.hidden=false}
  finally{submit.disabled=false}
 }
}
