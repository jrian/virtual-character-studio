(()=>{
'use strict';
let records=[],loading=null,state={loaded:false,available:0,notice:'收藏夹图片需在本机直接加载。'};
const base='assets/curated-outfits/2026-12-03-collections/';
function normalize(row){const image=row.image||(row.localImage?base+row.localImage:null);return {...row,image,thumb:row.thumb||image,private:true,localOnly:true};}
async function available(rows){if(!rows.length)return 0;try{const response=await fetch(rows[0].image,{method:'HEAD',cache:'no-store'});return response.ok?rows.filter(row=>row.image).length:0;}catch{return 0;}}
async function load(){
 if(loading)return loading;
 loading=(async()=>{
  try{
   const response=await fetch('data/curated-outfits/local-collections.json',{cache:'no-store'});
   if(!response.ok)throw Error('收藏夹清单读取失败');
   const data=await response.json();
   records=(Array.isArray(data.items)?data.items:[]).filter(row=>row&&row.status==='active'&&row.private).map(normalize);
   const count=await available(records);
   if(!count){records=records.map(row=>({...row,image:null,thumb:null}));state={loaded:true,available:0,notice:'静态页面只显示来源索引；收藏夹原图仅在本机构建后直接加载。'};}
   else state={loaded:true,available:count,notice:'仅本机私人参考；未取得公开转载许可；原图不传 AI。'};
  }catch(error){records=[];state={loaded:true,available:0,notice:error.message||'收藏夹清单不可用。'};}
  document.dispatchEvent(new Event('local-collections-updated'));
  return records;
 })();
 return loading;
}
window.LocalCollections={load,entries:()=>records,state:()=>({...state})};
})();
