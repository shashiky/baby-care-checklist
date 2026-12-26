from playwright.sync_api import sync_playwright
MOCK='''(()=>{const m=new Map(JSON.parse(sessionStorage.m||'[]')),L=[];const sv=()=>{sessionStorage.m=JSON.stringify([...m])};
const mg=(a,b)=>{const o={...a};for(const k in b)o[k]=b[k]&&typeof b[k]=='object'?mg(o[k]||{},b[k]):b[k];return o};
const ds=p=>({id:p.split('/').pop(),exists:m.has(p),data:()=>m.get(p),metadata:{fromCache:false}});
const qs=c=>{const d=[...m.keys()].filter(k=>k.startsWith(c+'/')&&k.split('/').length==c.split('/').length+1).map(ds);return{docs:d,size:d.length,metadata:{fromCache:false}}};
const fire=()=>L.forEach(f=>setTimeout(f,5));
const doc=p=>{if(p.split('/').length%2)throw TypeError(p);return{get:async()=>ds(p),set:async d=>{m.set(p,d);sv();fire()},update:async d=>{if(!m.has(p))throw{code:'invalid_argument'};m.set(p,mg(m.get(p),d));sv();fire()},delete:async()=>{m.delete(p);sv();fire()},onSnapshot:f=>{const g=()=>f(ds(p));L.push(g);setTimeout(g,20);return()=>L.splice(L.indexOf(g),1)}}};
const collection=c=>{if(c.split('/').length%2==0)throw TypeError(c);return{get:async()=>qs(c),onSnapshot:f=>{const g=()=>f(qs(c));L.push(g);setTimeout(g,20);return()=>L.splice(L.indexOf(g),1)}}};
window.M=m;window.claude={use:async n=>n=='db'?{doc,collection}:n=='downloads'?{save:async f=>{window.F=f}}:null}})()'''
with sync_playwright() as p:
  b=p.chromium.launch()
  def pg(w,h,mock=True,dark=False):
    c=b.new_context(viewport={'width':w,'height':h},color_scheme='dark' if dark else 'light');q=c.new_page();q.set_default_timeout(4000)
    q.on('pageerror',lambda e:print('ERR',e));
    if mock:q.add_init_script(MOCK)
    q.goto('http://localhost:8123/index.html');q.wait_for_timeout(500);return q
  q=pg(390,844);q.screenshot(path='shot-a.png')
  q.fill('#kn','Mia <b>');q.fill('#kd','2026-10-02');q.click('text=Save and start');q.wait_for_timeout(300)
  print(q.inner_text('#title'),q.inner_text('#say'))
  for _ in range(3):q.click('#k-feed0')if q.query_selector('#k-feed0') else print('nofeed')
  q.wait_for_timeout(200);q.click('#add');q.fill('#tn','Oil massage with grandma');q.select_option('#tf','weekly');q.select_option('#tw','5');q.click('#f-task .b >> nth=0');q.wait_for_timeout(200)
  print('custom',q.locator('aside >> text=Oil massage with grandma').count())
  q.click('#t-health');q.wait_for_timeout(100);print(q.inner_text('main')[:1500])
  q.click('#bulk');q.wait_for_timeout(200);q.click('#ics');q.wait_for_timeout(100);print(q.evaluate('F.data.slice(0,700)'))
  q.click('#t-milestones');q.click('#k-m-2-s0');q.wait_for_timeout(200);q.reload();q.wait_for_timeout(500)
  print('persist',q.inner_text('#title'),q.locator('#k-m-2-s0.y').count(),q.evaluate('JSON.stringify([...M]).slice(0,900)'))
  q.click('#t-tasks');q.fill('#q','bath');q.wait_for_timeout(50);print(q.inner_text('#tl')[:300])
  for t in['today','milestones','health','tasks']:
    q.click('#t-'+t);q.wait_for_timeout(50);print(t,q.evaluate('document.documentElement.scrollWidth'))
  # ages sweep
  import datetime as dt
  for mth in(-40,0,20,200,400,700,1000,1500,1900,2300):
    q.click('#ac');q.fill('#kn','K%s'%mth);q.fill('#kd',str(dt.date.today()-dt.timedelta(mth)));q.click('#f-kid .b >> nth=0');q.wait_for_timeout(120)
    print(q.inner_text('#title'),'|',q.locator('main .row').count(),end=' ')
    for t in['milestones','health','tasks','today']:q.click('#t-'+t)
    print(q.inner_text('aside')[-60:].replace('\n',' '))
  q.click('#ed');q.click('text=Delete child');q.click('text=Delete everything');q.wait_for_timeout(200);print(q.inner_text('#title'))
  q=pg(390,844,False);q.click('#ex');q.wait_for_timeout(100);q.screenshot(path='shot-b.png',full_page=True)
  q=pg(1100,900,False);q.click('#ex');q.wait_for_timeout(100);q.screenshot(path='shot-c.png')
  q.click('#t-milestones');q.wait_for_timeout(50);q.screenshot(path='shot-d.png')
  q=pg(720,900,False,True);q.click('#ex');q.wait_for_timeout(100);q.screenshot(path='shot-e.png');q.click('#t-health');q.click('#x-c-4');q.wait_for_timeout(100);q.screenshot(path='f.png')
