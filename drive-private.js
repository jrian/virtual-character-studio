(()=>{
'use strict';
let records=[],loading=null,state={loaded:false,configured:false,authorized:false,available:0,notice:'私人 Drive 参考尚未连接本机服务。'};
function normalize(row){return {...row,private:true,localOnly:true,image:row.image||null,thumb:row.thumb||null,rights:row.rights||{display:'private-local',aiAllowed:false,license:'unverified'}};}
function applyApi(data){
 if(!data||typeof data!=='object')return;
 const byId=new Map((Array.isArray(data.items)?data.items:[]).filter(x=>x&&x.id).map(x=>[x.id,x]));
 for(const row of records){
  const next=byId.get(row.id);
  if(next?.image){row.image=next.image;row.thumb=next.thumb||next.image;row.driveFileId=next.driveFileId||row.driveFileId;row.available=true;}
  else{row.image=null;row.thumb=null;row.available=false;}
 }
 state={...state,loaded:true,configured:!!data.configured,authorized:!!data.authorized,available:Number(data.available)||0,notice:data.notice||''};
}
async function load(){
 if(loading)return loading;
 loading=(async()=>{
  try{
   const response=await fetch('data/curated-outfits/drive-private.json',{cache:'no-store'});
   if(!response.ok)throw Error('私人 Drive 清单读取失败');
   const data=await response.json();
   records=(Array.isArray(data.items)?data.items:[]).filter(x=>x&&x.status==='active'&&x.private).map(normalize);
   let api=null;
   try{api=await fetch('/api/private-outfits',{cache:'no-store',headers:{Accept:'application/json'}});}catch{}
   if(api?.ok){
    applyApi(await api.json());
   }else if(api){
    let body={};try{body=await api.json();}catch{}
    const staticPage=api.status===404;
    state={...state,loaded:true,configured:!!body.configured,authorized:!!body.authorized,available:0,notice:staticPage?'当前为静态页面：私人 Drive 图片需在本机启动服务并完成只读授权；GitHub Pages 不读取私人图片。':body.error||'私人 Drive 接口不可用。'};
   }else{
    state={...state,loaded:true,configured:false,authorized:false,available:0,notice:'当前为静态页面：私人 Drive 图片需在本机启动服务并完成只读授权；GitHub Pages 不读取私人图片。'};
   }
  }catch(error){
   records=[];state={...state,loaded:true,configured:false,authorized:false,available:0,notice:error.message||'私人 Drive 清单不可用。'};
  }
  document.dispatchEvent(new Event('private-outfits-updated'));
  return records;
 })();
 return loading;
}
window.DrivePrivateOutfits={load,entries:()=>records,state:()=>({...state})};
})();
