(()=>{
'use strict';
let records=[],loading=null,state={loaded:false,available:0,notice:'收藏夹图片需在本机直接加载。'};
const base='assets/curated-outfits/2026-12-03-collections/';
function normalize(row){const image=row.image||(row.localImage?base+row.localImage:null);return {...row,image,thumb:row.thumb||image,private:true,localOnly:true};}
async function checkImage(row){
 if(row.image){
  try{
   const response=await fetch(row.image,{method:'HEAD',cache:'no-store'});
   if(response.ok&&response.headers.get('Content-Type')?.startsWith('image/'))return row;
  }catch{}
 }
 return {...row,image:null,thumb:null};
}
async function load(){
 if(loading)return loading;
 loading=(async()=>{
  try{
   const response=await fetch('data/curated-outfits/local-collections.json',{cache:'no-store'});
   if(!response.ok)throw Error('收藏夹清单读取失败');
   const data=await response.json();
   records=(Array.isArray(data.items)?data.items:[]).filter(row=>row&&row.status==='active'&&row.private).map(normalize);
   records=await Promise.all(records.map(checkImage));
   const count=records.filter(row=>row.image).length;
   state={loaded:true,available:count,notice:count?'仅本机私人参考；未取得公开转载许可；原图不传 AI。':'当前仅显示来源索引；可在本机预览中查看已保存的图片。'};
  }catch(error){records=[];state={loaded:true,available:0,notice:error.message||'收藏夹清单不可用。'};}
  document.dispatchEvent(new Event('local-collections-updated'));
  return records;
 })();
 return loading;
}
window.LocalCollections={load,entries:()=>records,state:()=>({...state})};
})();
