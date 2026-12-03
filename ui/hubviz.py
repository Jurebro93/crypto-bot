"""Shared pieces for the public hub pages (3.12., SEO: /solana-meme-coins, /rug-check, /meme-coin-season-index and
their /hr twins): server-side SVG charts from our own stored data, a client-side row filter for tables, the "check any
token" box and a lightweight YouTube facade. Plain inline JS, no outside library, nothing loads before a tap.
A chart or box with no data returns "" (the caller simply leaves it out): never a dash or a 0 placeholder."""
import json
import re
import statistics

from ui.html import esc

UP, DOWN, ACC, MUTED = "#16a34a", "#dc2626", "#4f46e5", "#c3c7d0"
PALETTE = ("#4f46e5", "#0fb5a0", "#2a78d6", "#eb6834", "#eda100", "#8b5cf6", "#db2777", "#0891b2", "#65a30d", "#b45309")

CSS = """
.hzv{border:1px solid var(--line);border-radius:18px;background:#fff;padding:16px 16px 12px;margin:0 0 18px;min-width:0}
.hzv h3{margin:0 0 4px;font-size:17px}.hzv .ms{color:var(--mut);font-size:14px;margin:0 0 12px}
.hzg{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin:0 0 8px}@media(max-width:760px){.hzg{grid-template-columns:1fr}}
.hzcols{display:flex;align-items:flex-end;gap:4px;height:150px}
.hzcols>div{flex:1;min-width:0;display:flex;flex-direction:column;justify-content:flex-end;height:100%;text-align:center}
.hzcols b{font-size:12px;font-weight:650;line-height:1.2;margin-bottom:3px}.hzcols svg{display:block;width:100%}
.hzlab{display:flex;gap:4px;margin-top:5px}.hzlab span{flex:1;min-width:0;text-align:center;font-size:11px;color:var(--mut);
line-height:1.25;overflow-wrap:anywhere}
.hzst svg{display:block;width:100%;height:34px;border-radius:10px}
.hzleg{display:flex;flex-wrap:wrap;gap:4px 14px;margin-top:10px;font-size:13px;color:var(--mut)}
.hzleg span{display:inline-flex;align-items:center;gap:6px;min-width:0}.hzleg i{width:10px;height:10px;border-radius:3px;flex:none}
.hzleg a{color:var(--fg)}
.hztoday{border-left:4px solid var(--acc);background:var(--soft);border-radius:0 14px 14px 0;padding:14px 16px;margin:0 0 22px}
.hztoday h2{font-size:18px;margin:0 0 6px}.hztoday p{margin:0;max-width:780px}.hztoday .mut{font-size:13px;margin-top:6px}
.hzf{display:flex;flex-direction:column;gap:10px;margin:0 0 12px}
.hzf input{font:inherit;font-size:16px;width:100%;border:1px solid var(--line);border-radius:12px;padding:10px 12px;background:#fff;color:var(--fg)}
.hzc{display:flex;flex-wrap:wrap;gap:6px;align-items:center}.hzc>span{font-size:13px;color:var(--mut);margin-right:2px}
.hzc button{font:inherit;font-size:13.5px;border:1px solid var(--line);border-radius:999px;padding:5px 12px;background:#fff;
color:var(--fg);cursor:pointer}.hzc button[aria-pressed=true]{background:var(--fg);border-color:var(--fg);color:#fff}
.hzn{font-size:13px;color:var(--mut)}.hzempty{display:none;padding:14px;color:var(--mut)}
.hzq{border:1px solid var(--line);border-radius:18px;background:#fff;padding:16px;margin:0 0 22px}
.hzq label{display:block;font-weight:650;margin-bottom:8px}.hzq form{display:flex;gap:8px}
.hzq input{flex:1;min-width:0;font:inherit;font-size:16px;border:1px solid var(--line);border-radius:12px;padding:10px 12px;background:#fff;color:var(--fg)}
.hzq ul{list-style:none;padding:0;margin:10px 0 0;display:flex;flex-wrap:wrap;gap:6px}
.hzq li a{display:inline-block;border:1px solid var(--line);border-radius:999px;padding:5px 12px;font-size:14px;color:var(--acc);font-weight:600}
.hzq .hzm{margin:10px 0 0;font-size:14px;color:var(--mut)}.hzq .hzm a{color:var(--acc);font-weight:600}
.hzx details{border:1px solid var(--line);border-radius:14px;background:#fff;padding:0;margin:0 0 8px}
.hzx summary{cursor:pointer;padding:12px 14px;display:flex;gap:10px;align-items:center;justify-content:space-between;font-weight:650}
.hzx summary::-webkit-details-marker{display:none}.hzx summary small{font-weight:500;color:var(--mut);font-size:13px;white-space:nowrap}
.hzx details[open] summary{border-bottom:1px solid var(--line)}.hzx .hxb{padding:10px 14px 14px;font-size:15px}
.hzx .hxb p{margin:0 0 8px}.hzx .hxr{display:flex;height:12px;border-radius:8px;overflow:hidden;margin:6px 0}
.hzx .hxr i{display:block;height:100%}
.yt{position:relative;display:block;width:100%;max-width:720px;aspect-ratio:16/9;border-radius:16px;overflow:hidden;
background:#0b1220;border:0;padding:0;cursor:pointer}
.yt img{width:100%;height:100%;object-fit:cover;display:block;opacity:.88}.yt iframe{width:100%;height:100%;border:0;display:block}
.yt span{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);width:68px;height:48px;border-radius:14px;background:#dc2626}
.yt span::after{content:'';position:absolute;left:27px;top:14px;border-style:solid;border-width:10px 0 10px 17px;border-color:transparent transparent transparent #fff}
.ytc{font-size:13px;color:var(--mut);margin:8px 0 0}
.mrg{display:inline-flex;gap:4px;margin:0 0 10px;flex-wrap:wrap}.mrg button{font:inherit;font-size:13px;border:1px solid var(--line);
border-radius:999px;padding:4px 12px;background:#fff;color:var(--fg);cursor:pointer}.mrg button[aria-pressed=true]{background:var(--fg);color:#fff;border-color:var(--fg)}
"""

JS = r"""<script>(function(){
document.querySelectorAll('[data-hzf]').forEach(function(f){var tb=document.getElementById(f.getAttribute('data-hzf'));if(!tb)return;
var q=f.querySelector('input'),n=f.querySelector('.hzn'),em=document.getElementById(f.getAttribute('data-hzf')+'-e'),rows=[].slice.call(tb.tBodies[0].rows);
function ok(r,v){if(!v)return true;var p=v.split(':'),x=parseFloat(r.getAttribute('data-'+p[0]));if(isNaN(x))return false;
return(p[1]===''||x>=+p[1])&&(p[2]===''||x<+p[2])}
function run(){var s=(q&&q.value||'').trim().toLowerCase(),act=[].map.call(f.querySelectorAll('.hzc button[aria-pressed=true]'),function(b){return b.getAttribute('data-v')}),k=0;
rows.forEach(function(r){var on=(!s||(r.getAttribute('data-q')||'').indexOf(s)>=0)&&act.every(function(v){return ok(r,v)});
r.style.display=on?'':'none';if(on)k++});if(n)n.textContent=n.getAttribute('data-t').replace('{n}',k).replace('{t}',rows.length);
if(em)em.style.display=k?'none':'block'}
f.querySelectorAll('.hzc').forEach(function(g){g.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;
g.querySelectorAll('button').forEach(function(x){x.setAttribute('aria-pressed',x===b?'true':'false')});run();
if(q)q.dispatchEvent(new Event('input',{bubbles:true}))})});
if(q)q.addEventListener('input',run);run()});
document.querySelectorAll('.hzq').forEach(function(box){var L=JSON.parse(box.getAttribute('data-l')),u=box.getAttribute('data-u'),
inp=box.querySelector('input'),ul=box.querySelector('ul'),m=box.querySelector('.hzm');
function esc(s){return String(s).replace(/[&<>"]/g,function(c){return{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]})}
function find(s){s=s.trim().toLowerCase();if(!s)return[];var ex=L.filter(function(x){return x[3].toLowerCase()===s||x[1].toLowerCase()===s||
x[1].toLowerCase()==='$'+s||x[0]===s});if(ex.length)return ex;return L.filter(function(x){return x[1].toLowerCase().indexOf(s)>=0||
x[2].toLowerCase().indexOf(s)>=0||(s.length>5&&x[3].toLowerCase().indexOf(s)===0)})}
function show(s){var r=find(s).slice(0,8);ul.innerHTML=r.map(function(x){return'<li><a href="'+u.replace('{s}',x[0])+'">'+esc(x[1])+
' <span class=mut>'+esc(x[2])+'</span></a></li>'}).join('');m.style.display=(s.trim()&&!r.length)?'block':'none';return r}
inp.addEventListener('input',function(){show(inp.value)});
box.querySelector('form').addEventListener('submit',function(e){e.preventDefault();var r=show(inp.value);if(r.length===1)location.href=u.replace('{s}',r[0][0])})});
document.querySelectorAll('button.yt').forEach(function(b){b.addEventListener('click',function(){var f=document.createElement('iframe');
f.src='https://www.youtube-nocookie.com/embed/'+b.getAttribute('data-id')+'?autoplay=1';f.title=b.getAttribute('aria-label');
f.allow='autoplay; encrypted-media; picture-in-picture';f.allowFullscreen=true;var d=document.createElement('div');d.className='yt';
d.appendChild(f);b.replaceWith(d)})});
})();</script>"""


def ld(obj):
    """A JSON-LD block; "<" is escaped so a name from the data can never close the script tag."""
    return '<script type="application/ld+json">' + json.dumps(obj).replace("<", "\\u003c") + "</script>"


def faq_ld(qa):
    """FAQPage JSON-LD for [(question, answer html)], or "" without questions."""
    if not qa:
        return ""
    return ld({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": re.sub(r"<[^>]+>", "", a)}}
        for q, a in qa]})


def median(xs):
    xs = [x for x in xs if x is not None]
    return statistics.median(xs) if xs else None


def columns(title, sub, bars, aria=None):
    """Column chart: bars = [(label, count, color)]. SVG bars (scale with the box), HTML labels (stay readable at
    phone width). "" without a bar above zero."""
    bars = list(bars)
    mx = max((v for _l, v, _c in bars), default=0)
    if not bars or mx <= 0:
        return ""
    cols = []
    for lab, v, col in bars:
        h = 0 if not v else max(2.0, 100 * v / mx)
        cols.append(f"<div><b>{v}</b><svg viewBox='0 0 10 100' preserveAspectRatio=none style='height:{h:.1f}%' "
                    f"aria-hidden=true><rect width=10 height=100 rx=1.2 fill='{col}'><title>{esc(lab)}: {v}</title></rect>"
                    f"</svg></div>")
    labs = "".join(f"<span>{esc(lab)}</span>" for lab, _v, _c in bars)
    alt = aria or title + ": " + ", ".join(f"{lab} {v}" for lab, v, _c in bars)
    return (f"<figure class=hzv role=img aria-label=\"{esc(alt)}\" style='margin-left:0;margin-right:0'><h3>{esc(title)}</h3>"
            + (f"<p class=ms>{sub}</p>" if sub else "")
            + f"<div class=hzcols>{''.join(cols)}</div><div class=hzlab>{labs}</div></figure>")


def stack(title, sub, parts):
    """Horizontal 100 % bar: parts = [(label html, share 0..1, color, title text)]. "" without parts."""
    parts = [p for p in parts if p[1] and p[1] > 0]
    tot = sum(p[1] for p in parts)
    if not parts or tot <= 0:
        return ""
    x, rects, leg = 0.0, [], []
    for lab, sh, col, tip in parts:
        w = 1000 * sh / tot
        rects.append(f"<rect x={x:.2f} width={w:.2f} height=34 fill='{col}'><title>{esc(tip)}</title></rect>")
        leg.append(f"<span><i style='background:{col}'></i>{lab}</span>")
        x += w
    return (f"<figure class='hzv hzst' style='margin-left:0;margin-right:0'><h3>{esc(title)}</h3>"
            + (f"<p class=ms>{sub}</p>" if sub else "")
            + f"<svg viewBox='0 0 1000 34' preserveAspectRatio=none role=img aria-label=\"{esc(title)}\">{''.join(rects)}</svg>"
            f"<div class=hzleg>{''.join(leg)}</div></figure>")


def chips(label, group):
    """One chip row: group = [(text, filter 'attr:lo:hi' or '')]; the first chip starts pressed."""
    b = "".join(f"<button type=button data-v='{esc(v)}' aria-pressed={'true' if i == 0 else 'false'}>{esc(t)}</button>"
                for i, (t, v) in enumerate(group))
    return f"<div class=hzc role=group aria-label=\"{esc(label)}\"><span>{esc(label)}</span>{b}</div>"


def filter_bar(table_id, search_ph, groups, count_t):
    """Search box + chip rows that filter the rows of <table id=table_id> (its search box carries data-f, so the
    "see more" pager of ui/secnav re-counts after every change) (rows carry data-q and data-<attr>)."""
    return (f"<div class=hzf data-hzf={table_id}><input type=search placeholder=\"{esc(search_ph)}\" "
            f"aria-label=\"{esc(search_ph)}\" data-f={table_id} autocomplete=off>{''.join(chips(lab, g) for lab, g in groups)}"
            f"<span class=hzn data-t=\"{esc(count_t)}\" aria-live=polite></span></div>")


def check_box(rows, url_t, label, placeholder, button, none_html):
    """"Check any token" box: rows = [(slug, symbol, name, mint)]; url_t has {s} for the slug. "" without rows."""
    rows = [[r[0], r[1] or r[0], r[2] or "", r[3] or ""] for r in rows if r and r[0]]
    if not rows:
        return ""
    data = esc(json.dumps(rows, separators=(",", ":"), ensure_ascii=False))
    return (f"<div class=hzq data-l='{data}' data-u='{esc(url_t)}'><label for=hzq-in>{esc(label)}</label>"
            f"<form role=search><input id=hzq-in type=search placeholder=\"{esc(placeholder)}\" "
            f"aria-label=\"{esc(label)}\" autocomplete=off><button class='btn p sm' type=submit>{esc(button)}</button></form>"
            f"<ul></ul><p class=hzm style='display:none'>{none_html}</p></div>")


def video(vid, title, channel, lang):
    """Lazy YouTube facade: a thumbnail and a play button; the player (youtube-nocookie) loads only on a tap."""
    play = "Play video" if lang == "en" else "Pokreni video"
    return (f"<button type=button class=yt data-id='{esc(vid)}' aria-label=\"{esc(play)}: {esc(title)}\">"
            f"<img src='https://i.ytimg.com/vi/{esc(vid)}/hqdefault.jpg' alt=\"{esc(title)}\" loading=lazy width=480 height=360>"
            f"<span></span></button><p class=ytc>Video: <i>{esc(title)}</i> · {esc(channel)} (YouTube)</p>")
