// KEY=wd_*
// WORKDAY tenant (run on https://{sub}.{dc}.myworkdayjobs.com/{site} after navigate). List: searchText 'Product Manager', offsets 0-220 (2026-11-12: was 0-140. Tested on Citi/NVIDIA/Wells Fargo: product titles sit in the first ~160 relevance-ranked results, and a 'Product Owner' search added 0 new product roles, so it is not used; CFG.queries can override) + JD details + dump. Then get_page_text once per chunk.
var CFG=/*CFG*/;
var R={rows:[],stat:{co:CFG.co,tot:0,raw:0,prod:0,d30:0,cap:false,err:null,landed:location.href}};
try{
if(!location.hostname.includes('myworkdayjobs.com'))throw new Error('stale config: landed on '+location.href);
const base=`/wday/cxs/${CFG.sub}/${CFG.site}`;
const t0=Date.now();const CAP=240;const QS=CFG.queries||['Product Manager'];R.stat.per_query={};
const post=(q,o)=>P.J(base+'/jobs',{method:'POST',headers:{'content-type':'application/json',accept:'application/json'},body:JSON.stringify({appliedFacets:{},limit:20,offset:o,searchText:q})});
let pages=[];for(const q of QS){const first=await post(q,0);const tot=first.total||0;if(q==QS[0])R.stat.tot=tot;R.stat.per_query[q]=tot;const offs=[];for(let o=20;o<Math.min(tot,CAP);o+=20)offs.push(o);if(tot>CAP)R.stat.cap=true;pages.push(first,...(await P.pool(offs,8,o=>post(q,o))).filter(x=>x&&!x.err))}
const seen=new Set();
for(const pg of pages)for(const j of (pg.jobPostings||[])){if(seen.has(j.externalPath))continue;seen.add(j.externalPath);R.stat.raw++;if(!P.tf(j.title))continue;R.stat.prod++;const po=(j.postedOn||'').toLowerCase();if(po.includes('30+')){R.stat.d30++;continue}
R.rows.push({src:'workday',co:CFG.co,title:j.title,loc:j.locationsText||'',path:j.externalPath,posted_rel:j.postedOn||'',date_basis:'postedOn',url:`https://${CFG.sub}.${CFG.dc}.myworkdayjobs.com/${CFG.site}${j.externalPath}`})}
await P.pool(R.rows,10,async r=>{if(Date.now()-t0>38000){r.jd_err='time budget';return}try{const d=await P.J(base+r.path);const i=d.jobPostingInfo||{};r.jd=P.st(i.jobDescription);r.jd_src='detail';r.loc_detail=[i.location,...(i.additionalLocations||[])].filter(Boolean).join('; ')+((i.country||{}).descriptor?' ['+i.country.descriptor+']':'');if(i.startDate)r.start_date=i.startDate;if(i.postedOn)r.posted_rel=i.postedOn}catch(e){r.jd_err=e.message}});
}catch(e){R.stat.err=e.message}
await P.dump('wd_'+CFG.sub,{rows:R.rows,stat:R.stat,err:R.stat.err})
