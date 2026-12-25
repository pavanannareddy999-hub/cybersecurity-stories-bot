"""Build the static archive website into docs/ (serve it with GitHub Pages: branch main, folder /docs).
Usage: python -m bot.site   (SITE_MODE=live by default)"""
import json
from datetime import datetime, timedelta

from . import archive
from .config import IST, ROOT, env

MAX_ITEMS = 600

PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Cyber Security Stories - archive</title>
<meta name="description" content="Plain-English explanations of cybersecurity incidents, how they happened and how they were handled.">
<style>
:root{--bg:#0b1020;--card:#141c33;--line:#243056;--txt:#e2e8f0;--mut:#94a3b8;--acc:#3b82f6}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--txt);font:16px/1.5 system-ui,Segoe UI,Roboto,sans-serif}
.wrap{max-width:880px;margin:0 auto;padding:20px 16px 60px}
h1{margin:8px 0 4px;font-size:28px}.sub{color:var(--mut);margin:0 0 16px}
.btn{display:inline-block;background:var(--acc);color:#fff;text-decoration:none;padding:8px 16px;border-radius:999px;font-weight:600}
input{width:100%;padding:12px 14px;border-radius:10px;border:1px solid var(--line);background:var(--card);color:var(--txt);font-size:16px;margin:16px 0 10px}
.chips{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:14px}
.chip{border:1px solid var(--line);background:var(--card);color:var(--txt);padding:6px 12px;border-radius:999px;cursor:pointer;font-size:14px}
.chip.on{background:var(--acc);border-color:var(--acc)}
.stats{display:flex;gap:10px;flex-wrap:wrap;margin:14px 0}.stat{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:10px 14px}
.stat b{display:block;font-size:22px}.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px;margin:12px 0}
.meta{color:var(--mut);font-size:13px;margin-bottom:6px}.card h2{margin:0 0 8px;font-size:19px}
.lbl{color:var(--acc);font-weight:600}.tag{display:inline-block;font-size:12px;border:1px solid var(--line);border-radius:999px;padding:2px 9px;margin-right:6px;color:var(--mut)}
a{color:#93c5fd}.foot{color:var(--mut);font-size:13px;margin-top:30px}
</style></head><body><div class="wrap">
<h1>Cyber Security Stories</h1>
<p class="sub">What happened, how it happened, how it was handled. In plain English.</p>
<a class="btn" href="https://t.me/cybersecuritystories">Join on Telegram</a>
<a class="btn" href="https://whatsapp.com/channel/0029Vb9Zf0eJENy7RM9gWN1O">Follow on WhatsApp</a>
<div class="stats" id="stats"></div>
<input id="q" type="search" placeholder="Search stories (e.g. ransomware, UPI, Chrome)">
<div class="chips" id="chips"></div>
<div id="list"></div>
<p class="foot">Educational awareness only. Every story links to its original source.</p>
<p class="foot">More from us: <a href="https://pavanannareddy999-hub.github.io/ai-pulse-daily-bot/">🤖 AI Drop</a> · <a href="https://pavanannareddy999-hub.github.io/wartech-daily-bot/">🛡 WarTech Daily</a></p>
</div>
<script id="data" type="application/json">__DATA__</script>
<script>
const DATA=JSON.parse(document.getElementById('data').textContent);
const items=DATA.items, list=document.getElementById('list'), q=document.getElementById('q'), chips=document.getElementById('chips');
let cat='All';
function el(t,c,x){const e=document.createElement(t);if(c)e.className=c;if(x!==undefined)e.textContent=x;return e}
function safe(u){return /^https?:\/\//i.test(u)?u:'#'}
const cats=['All',...Array.from(new Set(items.map(i=>i.category))).sort()];
cats.forEach(c=>{const b=el('button','chip'+(c==='All'?' on':''),c);b.onclick=()=>{cat=c;[...chips.children].forEach(x=>x.classList.toggle('on',x===b));render()};chips.appendChild(b)});
const st=document.getElementById('stats');
[['Stories',DATA.total],['Last 30 days',DATA.last30],['Top category',DATA.top_category||'-']].forEach(([k,v])=>{const s=el('div','stat');s.appendChild(el('b','',String(v)));s.appendChild(el('span','',k));st.appendChild(s)});
function render(){
  const term=q.value.trim().toLowerCase();list.replaceChildren();
  const shown=items.filter(i=>(cat==='All'||i.category===cat)&&(!term||(i.headline+' '+i.simple).toLowerCase().includes(term)));
  if(!shown.length){list.appendChild(el('p','sub',items.length?'No stories match.':'Stories will appear here soon.'));return}
  shown.forEach(i=>{
    const c=el('div','card'),m=el('div','meta');
    m.appendChild(el('span','tag',i.category));if(i.type==='history')m.appendChild(el('span','tag','Hack history'+(i.when?' · '+i.when:'')));if(i.type==='case')m.appendChild(el('span','tag','Case file'));if(i.type==='alert')m.appendChild(el('span','tag','Update now'));
    m.appendChild(el('span','tag','Status: '+(i.status_label||(i.status==='Unknown'?'Developing':i.status))));
    m.appendChild(document.createTextNode(i.date.slice(0,10)+' · '+i.source));
    c.appendChild(m);c.appendChild(el('h2','',i.emoji+' '+i.headline));c.appendChild(el('p','',i.simple));
    if(i.sections)i.sections.forEach(([t,x])=>{c.appendChild(el('p','lbl',t));if(x.length>1){const u=el('ul');x.forEach(y=>u.appendChild(el('li','',y)));c.appendChild(u)}else c.appendChild(el('p','',x[0]))});
    else{if(i.how){const p=el('p');p.appendChild(el('span','lbl','How it happened: '));p.appendChild(document.createTextNode(i.how));c.appendChild(p)}
    const r=el('p');r.appendChild(el('span','lbl','How it was handled: '));r.appendChild(document.createTextNode(i.resolution||'Not disclosed yet.'));c.appendChild(r)}
    const a=el('a','','Read the source');a.href=safe(i.url);a.target='_blank';a.rel='noopener noreferrer';c.appendChild(a);list.appendChild(c)});
}
q.addEventListener('input',render);render();
</script></body></html>
"""


def build(mode: str | None = None) -> int:
    mode = mode or env("SITE_MODE", "live")
    items = sorted(archive.load(mode), key=lambda i: i["date"], reverse=True)[:MAX_ITEMS]
    cutoff = datetime.now(IST) - timedelta(days=30)
    last30 = [i for i in items if datetime.fromisoformat(i["date"]) >= cutoff]
    counts: dict = {}
    for i in last30:
        counts[i["category"]] = counts.get(i["category"], 0) + 1
    top = max(counts, key=counts.get) if counts else ""
    slim = [{k: i.get(k) for k in ("type", "date", "headline", "simple", "how", "resolution", "status",
                                    "status_label", "category", "emoji", "url", "source", "when", "sections")} for i in items]
    data = json.dumps({"items": slim, "total": len(items), "last30": len(last30), "top_category": top},
                      ensure_ascii=False).replace("</", "<\\/")
    out = ROOT / "docs"
    out.mkdir(exist_ok=True)
    (out / "index.html").write_text(PAGE.replace("__DATA__", data), encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    return len(items)


if __name__ == "__main__":
    print(f"site built with {build()} stories")
