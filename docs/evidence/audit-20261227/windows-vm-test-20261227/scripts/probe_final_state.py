import json
from cdp_lib import CDP
c=CDP()
JS="""(async()=>{const j=async u=>await (await fetch(u)).json(); const [s,m,k,d]=await Promise.all([j('/api/settings/status'),j('/api/nebula/meta'),j('/api/kpages?limit=5'),j('/api/doc_inventory?page_size=10')]); return JSON.stringify({inv:s.inventory,meta:m,kp:{total:k.total,pages:k.pages.map(p=>({id:p.id,title:p.title,source:p.source,quality:p.quality}))},docs:d.list.map(x=>({name:x.name,status:x.status,status_note:x.status_note,compiled:x.compiled,ingested:x.ingested,kpage:x.kpage,progress:x.progress}))},null,1)})()"""
print(c.ev(JS))
c.ws.close()
