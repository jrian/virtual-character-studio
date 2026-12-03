(function(root){
'use strict';
const taxonomy={domains:{daily:'日常与职业',game:'游戏与幻想',art:'艺术与先锋',stage:'影视与舞台',heritage:'历史与传统'},types:{look:'整体造型 / 服装系列',tops:'上衣',pants:'裤装',skirt:'裙装',onepiece:'连体装',outerwear:'外套',suit:'套装',armor:'盔甲',cape:'披风',shoes:'鞋靴',accessories:'配饰',unknown:'待确认'},styles:{minimal:'简约',casual:'休闲',business:'商务',street:'街头',sport:'运动',workwear:'工装',retro:'复古',traditional:'传统',gothic:'哥特',punk:'朋克',techwear:'科技机能',cyber:'赛博',fantasy:'奇幻',avantgarde:'先锋',unknown:'待确认'}};
function safeURL(s){try{const u=new URL(s);return u.protocol==='https:'&&!u.username&&!u.password?u.href:'';}catch{return '';}}
function validate(row,dict=taxonomy){
 const errors=[];if(!row||typeof row!=='object')return ['记录必须为对象'];
 if(!/^[a-z0-9][a-z0-9:_-]{2,120}$/.test(row.id||''))errors.push('id 无效');
 for(const key of ['title','author','platform','sourceUrl','batchId'])if(typeof row[key]!=='string'||!row[key].trim())errors.push(key+' 必填');
 if(!safeURL(row.sourceUrl))errors.push('来源必须为 HTTPS 链接');
 for(const key of ['domains','types','styles'])if(!Array.isArray(row[key])||!row[key].length||row[key].some(t=>!Object.hasOwn(dict[key],t)))errors.push(key+' 包含未知分类或为空');
 if(!['active','withdrawn'].includes(row.status))errors.push('status 无效');
 if(!['source-only','redistributable'].includes(row.rights?.display))errors.push('缺少展示许可状态');
 if(typeof row.rights?.aiAllowed!=='boolean')errors.push('缺少 AI 使用状态');
 if(row.rights?.display==='source-only'&&(row.image||row.thumb||row.rights.aiAllowed))errors.push('仅来源记录不可包含图片或允许 AI 传图');
 if(row.rights?.display==='redistributable'&&(!safeURL(row.rights.evidenceUrl)||!row.rights.license||!/^assets\/curated-outfits\/[a-zA-Z0-9/_-]+\.(png|jpg|webp)$/.test(row.image||'')))errors.push('托管图片须有许可证据和库内安全路径');
 if(row.rights?.display==='redistributable'&&/^(unverified|unknown|all rights reserved)$/i.test(row.rights.license||''))errors.push('未确认或保留所有权利的许可不可标记为可转载');
 const privateImages='assets/curated-outfits/2026-12-03-collections/';
 if([row.image,row.thumb].some(value=>typeof value==='string'&&value.replace(/\/+/g,'/').startsWith(privateImages)))errors.push('私人收藏夹图片不可导入或用于 AI');
 if(row.thumb&&!/^assets\/curated-outfits\/[a-zA-Z0-9/_-]+\.(png|jpg|webp)$/.test(row.thumb))errors.push('缩略图路径无效');
 if(!row.review||!['source-reviewed','image-reviewed','pending'].includes(row.review.status))errors.push('缺少审核状态');
 return errors;
}
function labels(row,dict=taxonomy){return ['domains','types','styles'].flatMap(k=>(row[k]||[]).map(x=>dict[k][x]||x)).concat(row.tags||[]);}
function filter(rows,{domain='',type='',style='',query='',media=''}={},dict=taxonomy){const words=query.normalize('NFKC').toLowerCase().split(/[\s,，]+/).filter(Boolean);return rows.filter(r=>r.status==='active'&&(!media||(media==='images'?!!r.image:!r.image))&&(!domain||r.domains.includes(domain))&&(!type||r.types.includes(type))&&(!style||r.styles.includes(style))&&words.every(w=>{const text=[r.title,r.author,r.platform,...labels(r,dict)].join(' ').toLowerCase();return w.startsWith('-')?!text.includes(w.slice(1)):text.includes(w);}));}
function parseCSV(text){const rows=[];let row=[],cell='',quote=false;for(let i=0;i<text.length;i++){const c=text[i];if(c==='"'){if(quote&&text[i+1]==='"'){cell+='"';i++;}else quote=!quote;}else if(c===','&&!quote){row.push(cell);cell='';}else if((c==='\n'||c==='\r')&&!quote){if(c==='\r'&&text[i+1]==='\n')i++;row.push(cell);if(row.some(Boolean))rows.push(row);row=[];cell='';}else cell+=c;}if(quote)throw Error('CSV 引号未闭合');row.push(cell);if(row.some(Boolean))rows.push(row);const header=rows.shift()||[];return rows.map(r=>Object.fromEntries(header.map((h,i)=>[h,r[i]||''])));}
function parse(text,format){const rows=format==='csv'?parseCSV(text):JSON.parse(text);const list=Array.isArray(rows)?rows:rows.items;if(!Array.isArray(list))throw Error('需要 JSON 数组或含 items 的对象');return list.map(r=>{if(format!=='csv')return r;return {...r,domains:r.domains.split('|').filter(Boolean),types:r.types.split('|').filter(Boolean),styles:r.styles.split('|').filter(Boolean),tags:(r.tags||'').split('|').filter(Boolean),rights:JSON.parse(r.rights),review:JSON.parse(r.review),popularity:r.popularity?JSON.parse(r.popularity):{}};});}
function audit(rows,existing=[],dict=taxonomy){const seen=new Map(existing.map(r=>[r.id,r])),sources=new Map(existing.map(r=>[r.sourceKey||r.sourceUrl,r.id])),hashes=new Map(existing.filter(r=>r.sha256).map(r=>[r.sha256,r.id])),report={added:[],updated:[],duplicate:[],failed:[]},batchIds=new Set();for(const row of rows){if(row?.id&&batchIds.has(row.id)){report.duplicate.push({id:row.id,existingId:row.id});continue;}if(row?.id)batchIds.add(row.id);const errors=validate(row,dict);if(errors.length){report.failed.push({id:row?.id,errors});continue;}const key=row.sourceKey||row.sourceUrl,duplicate=sources.get(key)||hashes.get(row.sha256);if(duplicate&&duplicate!==row.id){report.duplicate.push({id:row.id,existingId:duplicate});continue;}if(seen.has(row.id)){report.updated.push(row.id);}else report.added.push(row.id);seen.set(row.id,row);sources.set(key,row.id);if(row.sha256)hashes.set(row.sha256,row.id);}return report;}
const api={taxonomy,safeURL,validate,labels,filter,parse,audit};if(typeof module!=='undefined')module.exports=api;root.CuratedOutfitsCore=api;
})(typeof window==='undefined'?globalThis:window);
