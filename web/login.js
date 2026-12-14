'use strict';
const form=document.querySelector('#loginForm');
const username=form.elements.username,password=form.elements.password;
const remember=document.querySelector('#remember'),reveal=document.querySelector('#reveal');
const error=document.querySelector('#loginError'),submit=document.querySelector('#login');
const switchMode=document.querySelector('#switchMode'),confirmPassword=document.querySelector('#confirmPassword');
const savedName='bian.account';
let registering=false,loginName='',rememberLogin=false;
lucide.createIcons();
try{
 const name=localStorage.getItem(savedName)||localStorage.getItem('bian.rememberedViewer')||localStorage.getItem('bian.rememberedUser');
 if(name){username.value=name;remember.checked=true}
}catch{/* 关闭站点存储也可以登录。 */}
function showPassword(visible){
 password.type=confirmPassword.type=visible?'text':'password';
 reveal.setAttribute('aria-label',visible?'隐藏密码':'显示密码');
 reveal.innerHTML='<i data-lucide="'+(visible?'eye-off':'eye')+'"></i>';
 lucide.createIcons()
}
reveal.onclick=()=>showPassword(password.type==='password');
switchMode.onclick=()=>{
 registering=!registering;
 if(registering){loginName=username.value;rememberLogin=remember.checked}
 username.value=registering?'':loginName;
 remember.checked=!registering&&rememberLogin;
 password.value=confirmPassword.value=error.textContent='';
 showPassword(false);
 form.classList.toggle('registering',registering);
 form.action=registering?'/api/register':'/api/login';
 document.querySelector('#loginTitle').textContent=registering?'用户注册':'账号登录';
 document.title=(registering?'用户注册':'登录')+' · 汴安 · 开封市洪涝避险系统';
 document.querySelector('#loginHint').textContent=registering?'注册成功后直接进入用户端':'登录后自动进入用户端或管理端';
 username.placeholder=registering?'3–32 位中文、字母、数字或 _ . -':'请输入账号';
 password.placeholder=registering?'请设置 8–128 位密码':'请输入密码';
 password.autocomplete=registering?'new-password':'current-password';
 document.querySelector('#confirmField').hidden=confirmPassword.disabled=!registering;
 reveal.setAttribute('aria-controls',registering?'password confirmPassword':'password');
 submit.querySelector('span').textContent=registering?'注册并登录':'登录系统';
 document.querySelector('.switchMode span').textContent=registering?'已有账号？':'还没有账号？';
 switchMode.textContent=registering?'返回登录':'注册账号';
 username.focus()
};
form.oninput=()=>{error.textContent=''};
form.onsubmit=async event=>{
 event.preventDefault();
 if(submit.disabled)return;
 const name=username.value.trim();
 if(!name){error.textContent='请输入账号';username.focus();return}
 if(registering&&password.value!==confirmPassword.value){error.textContent='两次输入的密码不一致';confirmPassword.focus();return}
 submit.disabled=switchMode.disabled=true;error.textContent='';
 try{
  const response=await fetch(form.action,{
   method:'POST',headers:{'Content-Type':'application/json'},
   body:JSON.stringify({username:name,password:password.value})
  });
  const result=await response.json();
  if(!response.ok||!result.authenticated){
   error.textContent=result.error||'提交失败，请重试';
   const input=response.status===409||error.textContent.startsWith('账号限')?username:password;
   input.focus();input.select();return
  }
  try{
   localStorage.removeItem('bian.rememberedUser');
   localStorage.removeItem('bian.rememberedViewer');
   if(remember.checked)localStorage.setItem(savedName,result.username);
   else localStorage.removeItem(savedName)
  }catch{/* 记住账号是可选功能。 */}
  password.value=confirmPassword.value='';
  location.replace('/'+result.role)
 }catch{error.textContent='连接失败，请检查本机服务'}
 finally{submit.disabled=switchMode.disabled=false}
};
