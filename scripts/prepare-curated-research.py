"""Build a source-only candidate batch from locally captured search/MCP receipts.
No image downloads, no inferred licenses, no claim of global popularity.
"""
import json,re,hashlib
from pathlib import Path
from datetime import datetime,timezone
root=Path(__file__).resolve().parents[1]; research=root/'.local-data/curated-research'
items=[]; used=set();date='2026-12-01';batch='2026-12-01-sources'

def classify(title,domain):
    t=title.lower();types=[];styles=[]
    for tag,words in {'armor':['armor','armour','盔甲'],'cape':['cape','披风'],'outerwear':['coat','jacket','blazer','外套'],'pants':['pants','trouser','jeans','裤'],'skirt':['dress','gown','skirt','裙'],'tops':['shirt','top','blouse','上衣'],'shoes':['shoe','boot','鞋'],'accessories':['accessor','jewel','首饰']}.items():
        if any(re.search(r'\b'+re.escape(w)+r'\b',t) for w in words):types.append(tag)
    for tag,words in {'street':['streetwear'],'workwear':['workwear'],'casual':['casual'],'business':['office','business'],'retro':['retro','vintage'],'traditional':['traditional','historical','heritage'],'fantasy':['fantasy','rpg'],'cyber':['cyber'],'avantgarde':['avant','experimental','wearable art','sculptur'],'minimal':['minimal']}.items():
        if any(re.search(r'\b'+re.escape(w)+r'\b',t) for w in words):styles.append(tag)
    return types or (['look'] if re.search(r'costume|collection|outfit|fashion|clothing|wear|suit|portrait|character',t) else ['unknown']),styles or ['unknown']

def base(ident,title,author,platform,url,domain,metrics,key):
    types,styles=classify(title,domain)
    return dict(id=ident,title=title[:160],author=author[:120],platform=platform,sourceUrl=url,sourceKey=key,batchId=batch,status='active',domains=[domain],types=types,styles=styles,tags=[],rights={'display':'source-only','aiAllowed':False,'license':'unverified','evidenceUrl':'','note':'未确认再分发许可；不托管图片，不自动传图'},review={'status':'source-reviewed','date':date,'note':'公开来源与作者标签初审；尚非逐图视觉审核，未知类型和风格待补充'},popularity=metrics)
for domain in ['daily','game','art','stage','heritage']:
    candidates={}
    for file in research.glob('behance-'+domain+'*.txt'):
        text=file.read_text(); headers=list(re.finditer(r'^(.*?) \((https://www.behance.net/gallery/[^)]+)\)',text,re.M))
        for n,m in enumerate(headers):
            sec=text[m.end():headers[n+1].start() if n+1<len(headers) else len(text)];title=m[1].replace(' :: Behance','');url=m[2].split('?')[0];key=re.search(r'/gallery/(\d+)',url)[1]
            if key in used or any(x in title.lower() for x in ['matte painting','stage design. stage','licensed products','editor go','protagonist costume design concept art (12)','branding','graduation project theatrical set design','blockman editor','theatre projects']):continue
            owner=re.search(r'## Owner\s*\n\s*([^\n]+)',sec);owner=owner[1].strip() if owner else ''
            if not owner:continue
            if owner in ['Follow Following Unfollow','Follow Unfollow']:continue
            stat=re.search(r'\n([\d.,]+[KM]?)\s*\n\s*\n([\d.,]+[KM]?)\s*\n\s*\n([\d.,]+[KM]?)\s*\n\s*\nPublished:',sec)
            def num(v):return float(v.rstrip('KM').replace(',',''))*(1000 if v.endswith('K') else 1000000 if v.endswith('M') else 1)
            metrics={'basis':'公开页面可见指标；检索候选内排序，非全站最高','observedAt':date,'sourceUrl':url,'views':num(stat[2]) if stat else None,'appreciations':num(stat[1]) if stat else None,'rawViews':stat[2] if stat else None,'retrieval':'搜索索引快照，非实时读数'}
            record=base('behance:'+key,title,owner,'behance',url,domain,metrics,'behance:'+key)
            record['types'],record['styles']=classify(title+' '+sec.split('--------------------------------------------------------------------------------')[0],domain)
            candidates[key]=record
    ordered=sorted(candidates.values(),key=lambda r:(r['popularity']['views'] or -1,r['popularity']['appreciations'] or -1),reverse=True)
    chosen=ordered[:10];print(domain,'behance candidates',len(ordered),'chosen',len(chosen))
    for r in chosen:used.add(r['id'].split(':',1)[1]);items.append(r)
    data=json.loads((research/('pinterest-'+domain+'.json')).read_text());pins=data['pins'];pins=sorted(pins,key=lambda p:(p.get('saves') if isinstance(p.get('saves'),(float,int)) else -1,p.get('reactions') if isinstance(p.get('reactions'),(float,int)) else -1),reverse=True)
    count=0
    for pin in pins:
        image=pin.get('image_url','');key=hashlib.sha256(image.encode()).hexdigest()[:20]
        title=pin.get('title') or pin.get('alt_text') or pin.get('description') or ''
        board=pin.get('board') or {};url=pin.get('pin_url') or pin.get('url') or board.get('url')
        if not title or not url or key in used:continue
        metrics={'basis':'收藏数优先，互动数次之；搜索候选内排序，非浏览量榜','observedAt':date,'sourceUrl':url,'saves':pin.get('saves'),'reactions':pin.get('reactions'),'views':None,'query':data['query'],'sourceType':'收藏夹来源；匿名结果可能无独立 Pin 链接'}
        r=base('pinterest:'+key,title,pin.get('pinner') or '来源未标注','pinterest',url,domain,metrics,'pinterest:'+key)
        # Preserve only provenance link, never an embedded/redistributed thumbnail.
        r['types'],r['styles']=classify(title+' '+pin.get('description',''),domain)
        r['originalImageUrl']=image;items.append(r);used.add(key);count+=1
        if count==10:break
    print(domain,'pinterest chosen',count)
out=research/'first-batch.json';out.write_text(json.dumps(items,ensure_ascii=False,indent=2));print('total',len(items))
