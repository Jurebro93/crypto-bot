"""Richer public pages (3.12.2026., SEO: Google crawled /influencer/<h> and /coin/<slug> but did not index many of them).

Shared, data-only building blocks for the influencer profile (ui/public.profile) and both coin page templates
(ui/public.coin_page for the top 100, ui/tokenstranica.page for midcaps), EN + HR:
    chart(...)        inline SVG price / market cap history with metric and range toggles and tap tooltips
    scatter(...)      inline SVG of calls: date vs 24 h result, green up / red down, tap tooltips
    simulator(...)    "if you had followed every call": buy size, exit rule, cost (never under 3 %), in inline JS from
                      the measured outcomes embedded as a JSON data island; the default result is rendered on the server
    compare(...)      this account vs the median account, bar pairs
    rug_card(...)     checks passed (ring), every check with its measured value, an optional holder breakdown bar
    profile_summary / coin_summary   one generated plain-language paragraph from the page's own numbers
    faq(...)          visible questions + FAQPage JSON-LD
    updated(...), next_links(...), chips(...)
Rules: no number is invented; an element without its data is not rendered at all (no dashes, no zeros); nothing reads
the network or a database here (the callers pass what they already loaded); no external script; one small inline
script and style per page (assets()).
"""
import json
import math
import statistics
import time

from ui.html import esc

COST = 0.03            # our cost assumption per trade (fees, slippage, priority fee); never under 3 %
DAY = 86400
SIM_MAX = 400          # calls embedded in the simulator (the newest ones)
RULES = ("1h", "6h", "24h", "tp15", "tp50", "tp100")
_IDX = {"1h": "r1h", "6h": "r6h", "24h": "r24h"}

T = {
    "en": dict(
        px="Price", mc="Market cap", all="All", rng="{n}D", hi="high", lo="low",
        ch_h="{sym} price and market cap history", ch_note="Daily closes from our own data. Tap the chart for a day's value.",
        ch_cap="{d0} → {d1}: {v0} → {v1}",
        sc_h="Every measured call on a timeline", sc_note="Each dot is one clean call: when it was posted and where the "
             "price was 24 hours later. Tap a dot for the token and the result.",
        sc_up="higher after 24 h ({n})", sc_dn="lower after 24 h ({n})", sc_24="24 h", sc_1h="1 h",
        sim_h="If you had followed every call", sim_note="Built from the measured outcomes of the {n} clean calls on "
              "this page. Every trade pays the cost you pick (we never assume less than 3 %). Take-profit rules are the "
              "optimistic case: they assume you sold the moment the 24 h peak touched the target.",
        sim_size="Buy size per call ($)", sim_rule="Exit rule", sim_cost="Cost per trade",
        rules={"1h": "Sell 1 hour after the post", "6h": "Sell 6 hours after the post",
               "24h": "Sell 24 hours after the post", "tp15": "Take profit at +15 %, else sell at 24 h",
               "tp50": "Take profit at +50 %, else sell at 24 h", "tp100": "Take profit at +100 %, else sell at 24 h"},
        sim_out=("Calls followed", "Invested", "Back", "Profit / loss", "Winning trades", "Best trade", "Worst trade"),
        sim_skip="{k} calls without this measurement are left out.", sim_eq="Running profit / loss, oldest call first",
        cmp_h="@{h} against the median influencer", cmp_me="@{h}", cmp_base="Median",
        cmp_rows=("Higher 1 hour after the post", "Reached +15 % within 24 h", "Median 24 h result"),
        cmp_note="Median of {a} accounts with enough clean measured calls.",
        rug_h="Rug check at a glance", rug_pass="{ok} of {n} checks pass", rug_flag="Flagged as a rug by our filter on {d}.",
        rug_note="Measured on-chain data from our last check ({d}), not an accusation or a guarantee.",
        rug_note_nd="Measured on-chain data, not an accusation or a guarantee.",
        auth_conf="sources disagree",
        lp="Liquidity locked", lp_t="at least 90 %", hold_h="Who holds the supply (top 20 holders, by class)",
        top_h="Supply held by the top holders", top_rest="Everyone else", top_top="Top holders",
        coins_h="Coins @{h} called", coins_note="Tokens with a MemeSonar page, newest call first, with the 24 h result "
                                               "of the first call.", coin_chip="{sym} · {med}", coin_chip1="{sym}",
        inf_h="Influencers who called {sym}", inf_chip="@{h} · {k}×",
        next_h="Check more", next=(("/check-influencer", "Check any influencer"), ("/rug-check", "Rug check a token"),
                                   ("/influencers", "Influencer leaderboard"), ("/pricing", "Live calls and alerts (pricing)")),
        rug_coin="Rug check of {sym}",
        upd="Updated {d}", faq_h="Questions about @{h}",
        sum_h="In short",
    ),
    "hr": dict(
        px="Cijena", mc="Tržišna vrijednost", all="Sve", rng="{n} d", hi="vrh", lo="dno",
        ch_h="{sym}: povijest cijene i tržišne vrijednosti", ch_note="Dnevna zatvaranja iz naših podataka. Dodirni graf "
                                                                    "za vrijednost pojedinog dana.",
        ch_cap="{d0} → {d1}: {v0} → {v1}",
        sc_h="Svaki izmjereni poziv na vremenskoj crti", sc_note="Svaka točka je jedan čisti poziv: kad je objavljen i "
             "gdje je cijena bila 24 sata kasnije. Dodirni točku za token i rezultat.",
        sc_up="viša nakon 24 h ({n})", sc_dn="niža nakon 24 h ({n})", sc_24="24 h", sc_1h="1 h",
        sim_h="Da si pratio svaki poziv", sim_note="Izračun iz izmjerenih ishoda čistih poziva s ove stranice (ukupno {n}). Svaki "
              "trade plaća trošak koji odabereš (nikad ne računamo manje od 3 %). Pravila uzimanja dobiti su optimističan "
              "slučaj: pretpostavljaju da si prodao čim je vrh u 24 sata dotaknuo cilj.",
        sim_size="Iznos kupnje po pozivu ($)", sim_rule="Pravilo izlaza", sim_cost="Trošak po tradeu",
        rules={"1h": "Prodaj sat nakon objave", "6h": "Prodaj 6 sati nakon objave", "24h": "Prodaj 24 sata nakon objave",
               "tp15": "Uzmi dobit na +15 %, inače prodaj nakon 24 h", "tp50": "Uzmi dobit na +50 %, inače prodaj nakon 24 h",
               "tp100": "Uzmi dobit na +100 %, inače prodaj nakon 24 h"},
        sim_out=("Praćenih poziva", "Uloženo", "Vraćeno", "Dobit / gubitak", "Dobitnih tradeova", "Najbolji trade",
                 "Najgori trade"),
        sim_skip="Izostavljeno je {k} poziva bez tog mjerenja.", sim_eq="Zbirna dobit / gubitak, od najstarijeg poziva",
        cmp_h="@{h} u odnosu na medijan influencera", cmp_me="@{h}", cmp_base="Medijan",
        cmp_rows=("Viša sat nakon objave", "Doseglo +15 % unutar 24 h", "Medijan nakon 24 h"),
        cmp_note="Medijan {a} računa s dovoljno čistih izmjerenih poziva.",
        rug_h="Provjera ruga na prvi pogled", rug_pass="Prolazi {ok} od {n} provjera",
        rug_flag="Naš filtar označio ga je kao rug {d}.",
        rug_note="Izmjereni podaci s blockchaina iz zadnje provjere ({d}), a ne optužba ni jamstvo.",
        rug_note_nd="Izmjereni podaci s blockchaina, a ne optužba ni jamstvo.",
        auth_conf="izvori se ne slažu",
        lp="Zaključana likvidnost", lp_t="barem 90 %", hold_h="Tko drži ponudu (top 20 holdera po klasi)",
        top_h="Udio ponude kod najvećih holdera", top_rest="Svi ostali", top_top="Najveći holderi",
        coins_h="Coini koje je @{h} zvao", coins_note="Tokeni koji imaju stranicu na MemeSonaru, prvo najnoviji poziv, "
                                                     "s rezultatom prvog poziva nakon 24 h.",
        coin_chip="{sym} · {med}", coin_chip1="{sym}",
        inf_h="Influenceri koji su zvali {sym}", inf_chip="@{h} · {k}×",
        next_h="Provjeri još", next=(("/hr/provjeri-influencera", "Provjeri bilo kojeg influencera"),
                                     ("/hr/provjera", "Provjera ruga za token"), ("/hr/influenceri", "Ljestvica influencera"),
                                     ("/hr/cijene", "Pozivi uživo i obavijesti (cijene)")),
        rug_coin="Provjera ruga za {sym}",
        upd="Osvježeno {d}", faq_h="Pitanja o @{h}",
        sum_h="Ukratko",
    ),
}

CSS = """
.rq{border:1px solid var(--line);border-radius:18px;padding:16px;background:var(--card,#fff);margin:0 0 18px;min-width:0}
.rq h3{margin:0 0 4px;font-size:17px}.rq .mut{font-size:13.5px}
.rq-tg{display:flex;flex-wrap:wrap;gap:6px;margin:10px 0}.rq-tg+.rq-tg{margin-top:-4px}
.rq-tg button{border:1px solid var(--line);background:var(--card,#fff);color:var(--fg);border-radius:999px;padding:6px 12px;
font:inherit;font-size:13px;line-height:1.2;cursor:pointer;min-height:32px}.rq-tg button.on{background:var(--fg);color:var(--bg,#fff);border-color:var(--fg)}
.rq-plot{position:relative;touch-action:pan-y;-webkit-user-select:none;user-select:none}.rq-plot svg{display:block;width:100%;overflow:visible}
.rq-tip{position:absolute;top:0;left:0;pointer-events:none;background:var(--fg);color:var(--bg,#fff);font-size:12.5px;line-height:1.35;
padding:6px 9px;border-radius:8px;white-space:nowrap;z-index:3;box-shadow:0 4px 14px rgba(0,0,0,.18)}
.rq-dot{position:absolute;width:11px;height:11px;margin:-5.5px 0 0 -5.5px;border-radius:50%;background:var(--card,#fff);
border:2px solid var(--acc);pointer-events:none;z-index:2}
.rq-hi,.rq-lo{position:absolute;right:2px;font-size:11.5px;color:var(--mut);background:var(--card,#fff);padding:0 4px;border-radius:4px;opacity:.92}
.rq-hi{top:0}.rq-lo{bottom:0}.rq-cap{font-size:13.5px;color:var(--mut);margin-top:8px;overflow-wrap:anywhere}
.rq-yl{position:absolute;left:0;font-size:11px;color:var(--mut);transform:translateY(-50%);background:var(--card,#fff);padding:0 3px;border-radius:3px}
.rq-lg{display:flex;flex-wrap:wrap;gap:6px 14px;font-size:13px;color:var(--mut);margin-top:8px}
.rq-lg i{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:6px;vertical-align:-1px}
.rq-f{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin:12px 0 4px}
.rq-f label{display:flex;flex-direction:column;gap:4px;font-size:13px;color:var(--mut);min-width:0}
.rq-f input,.rq-f select{font:inherit;font-size:15px;padding:8px 10px;border:1px solid var(--line);border-radius:10px;
background:var(--card,#fff);color:var(--fg);width:100%;min-width:0;max-width:100%}
.rq-out{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin:14px 0 8px}
.rq-o{border:1px solid var(--line);border-radius:14px;padding:10px 12px;min-width:0}.rq-o b{display:block;font-size:19px;
letter-spacing:-.01em;overflow-wrap:anywhere}.rq-o>span{color:var(--mut);font-size:12.5px;display:block}
.rq-cr{margin:12px 0}.rq-cr>span{display:block;font-size:14px;font-weight:600;margin-bottom:4px}
.rq-b{display:grid;grid-template-columns:minmax(0,120px) 1fr 56px;gap:8px;align-items:center;font-size:13px;margin:3px 0}
.rq-b span{overflow-wrap:anywhere;line-height:1.2;color:var(--mut)}.rq-b b{text-align:right}
.rq-b i{height:10px;background:var(--soft);border-radius:6px;overflow:hidden;display:block}.rq-b em{display:block;height:100%;border-radius:6px}
.rq-rug{display:grid;grid-template-columns:118px minmax(0,1fr);gap:18px;align-items:center}
.rq-ring{position:relative;width:118px;height:118px}.rq-ring svg{width:118px;height:118px;transform:rotate(-90deg)}
.rq-ring b{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;font-size:24px}
.rq-chk{list-style:none;padding:0;margin:0;display:grid;gap:6px;font-size:14px}.rq-chk li{display:flex;gap:8px;align-items:baseline;min-width:0}
.rq-chk li span{min-width:0;overflow-wrap:anywhere}.rq-chk em{font-style:normal;font-weight:700;width:16px;flex:none;text-align:center}
.rq-chk .rq-ok em{color:#16a34a}.rq-chk .rq-warn em{color:#d97706}.rq-chk .rq-bad em{color:#dc2626}
.rq-stk{display:flex;height:16px;border-radius:8px;overflow:hidden;background:var(--soft);margin:10px 0 6px}
.rq-stk i{display:block;height:100%}.rq-flag{border:1px solid #fecaca;background:#fef2f2;border-radius:12px;padding:10px 14px;margin:0 0 12px;color:#991b1b}
.rq-sum{font-size:17px;line-height:1.6;margin:0 0 18px}.rq-upd{font-size:13px;color:var(--mut);margin:6px 0 0}
.rq-faq details{padding:14px 0}
@media(max-width:600px){.rq{padding:14px 12px}.rq-f{grid-template-columns:1fr}.rq-out{grid-template-columns:repeat(2,minmax(0,1fr))}
.rq-rug{grid-template-columns:1fr;justify-items:start}.rq-b{grid-template-columns:minmax(0,92px) 1fr 52px}}
"""

JS = r"""(()=>{const hr=document.documentElement.lang==='hr';
const loc=s=>hr?s.replace(/,/g,'\u0001').replace(/\./g,',').replace(/\u0001/g,'.'):s;
const e=s=>String(s).replace(/[&<>"']/g,c=>'&#'+c.charCodeAt(0)+';');
const usd=x=>{if(x==null)return'–';const a=Math.abs(x),g=x<0?'-':'';for(const[d,s]of[[1e9,'B'],[1e6,'M'],[1e3,'k']])
 if(a>=d)return loc(g+'$'+(a/d).toFixed(1)+s);return loc(g+'$'+a.toFixed(0))};
const price=p=>{if(!p)return'–';if(p>=1)return loc('$'+p.toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2}));
 if(p>=.01)return loc('$'+p.toFixed(4));return loc('$'+p.toFixed(Math.min(14,3-Math.floor(Math.log10(p)))))};
const int=x=>loc(Math.round(x).toLocaleString('en-US'));
const money=x=>loc((x<0?'-':'')+'$'+Math.round(Math.abs(x)).toLocaleString('en-US'));
const pct=x=>x==null?'–':((x>=0?'+':'')+(x*100).toFixed(0)+'%');
const share=x=>(x*100).toFixed(0)+'%';
const day=t=>new Date(t*1000).toISOString().slice(0,10);
const F={price,usd,int};
const place=(box,tip,x,y)=>{tip.hidden=false;const w=box.clientWidth,tw=tip.offsetWidth,th=tip.offsetHeight;
 let l=Math.min(Math.max(0,x-tw/2),Math.max(0,w-tw)),t=y-th-12;if(t<0)t=y+14;tip.style.left=l+'px';tip.style.top=t+'px'};
const geo=(P,W,H,pd)=>{const t0=P[0][0],t1=P[P.length-1][0];let lo=Infinity,hi=-Infinity;P.forEach(p=>{lo=Math.min(lo,p[1]);hi=Math.max(hi,p[1])});
 if(hi===lo){hi=hi*1.01+1e-12;lo=lo*.99}const X=t=>(t-t0)/((t1-t0)||1)*W,Y=v=>pd+(1-(v-lo)/(hi-lo))*(H-2*pd);
 const d=P.map((p,i)=>(i?'L':'M')+X(p[0]).toFixed(1)+','+Y(p[1]).toFixed(1)).join(' ');return{X,Y,d,lo,hi}};
document.querySelectorAll('.rq-ch').forEach(box=>{let D;try{D=JSON.parse(document.getElementById(box.dataset.d).textContent)}catch(x){return}
 const svg=box.querySelector('svg'),ln=svg.querySelector('.ln'),ar=svg.querySelector('.ar'),vl=svg.querySelector('.vl'),
 plot=box.querySelector('.rq-plot'),tip=box.querySelector('.rq-tip'),dot=box.querySelector('.rq-dot'),hi=box.querySelector('.rq-hi'),
 lo=box.querySelector('.rq-lo'),cap=box.querySelector('.rq-cap');const W=640,H=+svg.dataset.h,pd=12;let m=box.dataset.m,r=+box.dataset.r,P=[],G=null;
 const draw=()=>{const all=D.s[m]||[];const last=all.length?all[all.length-1][0]:0;P=r?all.filter(p=>p[0]>=last-r*86400):all;
  if(P.length<2)return;G=geo(P,W,H,pd);const f=F[D.f[m]];ln.setAttribute('d',G.d);ar.setAttribute('d',G.d+' L'+W+','+H+' L0,'+H+' Z');
  const up=P[P.length-1][1]>=P[0][1],col=m==='px'?(up?'#16a34a':'#dc2626'):'#4f46e5';ln.setAttribute('stroke',col);
  svg.querySelectorAll('stop').forEach(s=>s.setAttribute('stop-color',col));dot.style.borderColor=col;
  hi.textContent=D.l.hi+' '+f(G.hi);lo.textContent=D.l.lo+' '+f(G.lo);const c=P[P.length-1][1]/P[0][1]-1;
  cap.innerHTML=e(D.l.cap.replace('{d0}',day(P[0][0])).replace('{d1}',day(P[P.length-1][0])).replace('{v0}',f(P[0][1])).replace('{v1}',f(P[P.length-1][1])))
   +' (<span class='+(c>0?'pos':c<0?'neg':'mut')+'>'+pct(c)+'</span>)';hide()};
 const hide=()=>{tip.hidden=true;dot.hidden=true;vl.setAttribute('opacity',0)};
 const show=ev=>{if(!G)return;const rc=svg.getBoundingClientRect(),fx=(ev.clientX-rc.left)/rc.width;const tt=P[0][0]+fx*(P[P.length-1][0]-P[0][0]);
  let b=0;P.forEach((p,i)=>{if(Math.abs(p[0]-tt)<Math.abs(P[b][0]-tt))b=i});const p=P[b],x=G.X(p[0])/W*rc.width,y=G.Y(p[1])/H*rc.height;
  vl.setAttribute('x1',G.X(p[0]));vl.setAttribute('x2',G.X(p[0]));vl.setAttribute('opacity',1);dot.hidden=false;dot.style.left=x+'px';dot.style.top=y+'px';
  tip.innerHTML=e(day(p[0]))+' · <b>'+e(F[D.f[m]](p[1]))+'</b>';place(plot,tip,x,y)};
 svg.addEventListener('pointermove',show);svg.addEventListener('pointerdown',show);
 svg.addEventListener('pointerleave',ev=>{if(ev.pointerType==='mouse')hide()});
 document.addEventListener('pointerdown',ev=>{if(!plot.contains(ev.target))hide()});
 box.querySelectorAll('button[data-m],button[data-r]').forEach(b=>b.addEventListener('click',()=>{
  if(b.dataset.m){m=b.dataset.m;box.querySelectorAll('button[data-m]').forEach(x=>x.classList.toggle('on',x===b))}
  else{r=+b.dataset.r;box.querySelectorAll('button[data-r]').forEach(x=>x.classList.toggle('on',x===b))}draw()}));draw()});
document.querySelectorAll('.rq-sc').forEach(box=>{let D;try{D=JSON.parse(document.getElementById(box.dataset.d).textContent)}catch(x){return}
 const svg=box.querySelector('svg'),plot=box.querySelector('.rq-plot'),tip=box.querySelector('.rq-tip'),cs=[...svg.querySelectorAll('circle[data-i]')];let on=null;
 const show=ev=>{const rc=svg.getBoundingClientRect(),k=rc.width/640;let best=null,bd=1e9;cs.forEach(c=>{
  const dx=rc.left+c.cx.baseVal.value*k-ev.clientX,dy=rc.top+c.cy.baseVal.value*k-ev.clientY,dd=dx*dx+dy*dy;if(dd<bd){bd=dd;best=c}});
  if(on)on.setAttribute('r',on.dataset.r0);if(!best||bd>34*34){tip.hidden=true;on=null;return}on=best;best.setAttribute('r',+best.dataset.r0+3);
  const p=D.p[+best.dataset.i];tip.innerHTML=e(day(p[0]))+' · <b>'+e(p[3])+'</b><br>'+e(D.l.r24)+': <b>'+pct(p[1])+'</b>'+(p[2]==null?'':' · '+e(D.l.r1)+': '+pct(p[2]))+(p[4]&&D.l.del?'<br>'+e((box.querySelector('.rq-del')||{}).title||D.l.del):'');
  place(plot,tip,best.cx.baseVal.value*k,best.cy.baseVal.value*k)};
 svg.addEventListener('pointerdown',show);svg.addEventListener('pointermove',ev=>{if(ev.pointerType==='mouse')show(ev)});
 const off=()=>{tip.hidden=true;if(on)on.setAttribute('r',on.dataset.r0);on=null};
 svg.addEventListener('pointerleave',ev=>{if(ev.pointerType==='mouse')off()});
 document.addEventListener('pointerdown',ev=>{if(!plot.contains(ev.target))off()})});
document.querySelectorAll('.rq-sim').forEach(box=>{let D;try{D=JSON.parse(document.getElementById(box.dataset.d).textContent)}catch(x){return}
 const f=box.querySelector('form'),o=k=>box.querySelector('[data-o='+k+']'),eq=box.querySelector('.eq'),z=box.querySelector('.z');
 const run=()=>{const size=Math.max(1,Math.min(1e7,+f.size.value||100)),rule=f.rule.value,cost=Math.max(.03,(+f.cost.value||3)/100);
  let n=0,inv=0,back=0,win=0,best=null,worst=null,cum=0,skip=0;const pts=[];
  D.c.forEach(c=>{let R=null;if(rule==='1h')R=c[1];else if(rule==='6h')R=c[2];else if(rule==='24h')R=c[3];
   else{const tp=+rule.slice(2)/100;R=(c[4]==null||c[3]==null)?null:(c[4]>=tp?tp:c[3])}
   if(R==null){skip++;return}const net=Math.max(-1,(1+R)*(1-cost)-1);n++;inv+=size;back+=size*(1+net);cum+=size*net;pts.push(cum);
   if(net>0)win++;if(!best||net>best[0])best=[net,c[5]];if(!worst||net<worst[0])worst=[net,c[5]]});
  if(!n){o('n').textContent='0';return}const pl=back-inv;o('n').textContent=n;o('inv').textContent=money(inv);o('back').textContent=money(back);
  o('pl').innerHTML='<span class='+(pl>0?'pos':pl<0?'neg':'mut')+'>'+e(money(pl))+' ('+pct(pl/inv)+')</span>';
  o('win').textContent=win+' / '+n+' ('+share(win/n)+')';o('best').textContent=best[1]+' '+pct(best[0]);o('worst').textContent=worst[1]+' '+pct(worst[0]);
  const sk=box.querySelector('.rq-skip');sk.hidden=!skip;sk.textContent=D.l.skip.replace('{k}',skip);
  const W=640,H=120,lo=Math.min(0,...pts),hi=Math.max(0,...pts),sp=(hi-lo)||1,Y=v=>6+(1-(v-lo)/sp)*(H-12),X=i=>pts.length<2?W:i/(pts.length-1)*W;
  eq.setAttribute('d',(pts.length<2?'M0,'+Y(0).toFixed(1)+' ':'')+pts.map((v,i)=>(i||pts.length<2?'L':'M')+X(i).toFixed(1)+','+Y(v).toFixed(1)).join(' '));
  eq.setAttribute('stroke',pl>=0?'#16a34a':'#dc2626');z.setAttribute('y1',Y(0).toFixed(1));z.setAttribute('y2',Y(0).toFixed(1))};
 f.addEventListener('input',run);f.addEventListener('change',run);f.addEventListener('submit',ev=>{ev.preventDefault();run()})})})()"""


def assets():
    """The one style + script block the rich elements need (append once per page that uses them)."""
    return f"<style>{CSS}</style><script>{JS}</script>"


# ---------- formatting (same output as ui/public's helpers, imported lazily to avoid a cycle) --------------------------

def _P():
    from ui import public
    return public


def _pct(x, signed=False):
    return _P()._pct(x, signed)


def _loc(s, lang):
    return _P()._loc(s, lang)


def _money(x, lang):
    return _loc(("-" if x < 0 else "") + f"${abs(x):,.0f}", lang)


def hr_n(n, one, few, many):
    """Croatian noun / adjective form after a number: 1 (21, 31...) one, 2-4 (22-24...) few, else many."""
    n = abs(int(n))
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def _day(ts):
    return time.strftime("%Y-%m-%d", time.gmtime(ts))


def _date(ts, lang):
    g = time.gmtime(ts)
    if lang == "hr":
        return f"{g.tm_mday}. {g.tm_mon}. {g.tm_year}."
    return time.strftime("%-d %b %Y", g)


def _iso(ts):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))


def _island(did, obj):
    return (f"<script type=application/json id={did}>"
            + json.dumps(obj, separators=(",", ":"), ensure_ascii=False).replace("</", "<\\/") + "</script>")


def _ld(obj):
    return ('<script type="application/ld+json">' + json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")
            + "</script>")


def _clsv(x):
    return "pos" if x > 0 else "neg" if x < 0 else "mut"


def _sym(sym, token=""):
    return _P()._sym(sym, token)


# ---------- price / market cap chart ----------------------------------------------------------------------------------

def _geo(pts, w, h, pad):
    t0, t1 = pts[0][0], pts[-1][0]
    lo, hi = min(v for _, v in pts), max(v for _, v in pts)
    if hi == lo:
        hi, lo = hi * 1.01 + 1e-12, lo * 0.99

    def X(t):
        return (t - t0) / ((t1 - t0) or 1) * w

    def Y(v):
        return pad + (1 - (v - lo) / (hi - lo)) * (h - 2 * pad)
    d = " ".join(f"{'L' if i else 'M'}{X(t):.1f},{Y(v):.1f}" for i, (t, v) in enumerate(pts))
    return d, lo, hi


def _fmt(kind, lang):
    P = _P()
    return {"price": lambda v: P._price(v, lang), "usd": lambda v: P._usd(v, lang),
            "int": lambda v: P._int(round(v), lang)}[kind]


def chart(cid, sym, series, lang):
    """series: {"px": [(day ts, price)], "mc": [(day ts, market cap)]} oldest first (either may be missing). "" when no
    metric has 2+ points. Metric buttons only for metrics with data; range buttons only for ranges that are a real
    subset of the history (with 2+ points in them)."""
    t = T[lang]
    kinds = {"px": "price", "mc": "usd"}
    s = {k: [(int(a), float(b)) for a, b in (series.get(k) or []) if b is not None and b > 0] for k in kinds}
    s = {k: v for k, v in s.items() if len(v) >= 2}
    if not s:
        return ""
    m = "px" if "px" in s else "mc"
    pts = s[m]
    span = (pts[-1][0] - pts[0][0]) / DAY
    ranges = [n for n in (7, 30, 90, 180) if span > n + 1 and sum(1 for p in pts if p[0] >= pts[-1][0] - n * DAY) >= 2]
    W, H = 640, 220
    d, lo, hi = _geo(pts, W, H, 12)
    f = _fmt(kinds[m], lang)
    up = pts[-1][1] >= pts[0][1]
    col = ("#16a34a" if up else "#dc2626") if m == "px" else "#4f46e5"
    c = pts[-1][1] / pts[0][1] - 1
    did = f"rqd-{cid}"
    btn_m = ("<div class=rq-tg role=group>" + "".join(
        f"<button type=button data-m={k}{' class=on' if k == m else ''}>{t[k]}</button>" for k in kinds if k in s)
             + "</div>") if len(s) > 1 else ""
    btn_r = ("<div class=rq-tg role=group>" + "".join(f"<button type=button data-r={n}>{t['rng'].format(n=n)}</button>"
                                                       for n in ranges)
             + f"<button type=button data-r=0 class=on>{t['all']}</button></div>") if ranges else ""
    cap = t["ch_cap"].format(d0=_day(pts[0][0]), d1=_day(pts[-1][0]), v0=f(pts[0][1]), v1=f(pts[-1][1]))
    data = {"s": {k: [[a, b] for a, b in v] for k, v in s.items()}, "f": {k: kinds[k] for k in s},
            "l": {"hi": t["hi"], "lo": t["lo"], "cap": t["ch_cap"]}}
    svg = (f"<svg viewBox='0 0 {W} {H}' data-h={H} preserveAspectRatio=none style='height:{H}px' role=img "
           f"aria-label=\"{esc(t['ch_h'].format(sym=sym))}\"><defs><linearGradient id=g{did} x1=0 y1=0 x2=0 y2=1>"
           f"<stop offset=0 stop-color='{col}' stop-opacity=.2 /><stop offset=1 stop-color='{col}' stop-opacity=0 />"
           f"</linearGradient></defs><path class=ar d='{d} L{W},{H} L0,{H} Z' fill='url(#g{did})'/>"
           f"<path class=ln d='{d}' fill=none stroke='{col}' stroke-width=2.2 stroke-linejoin=round "
           f"vector-effect=non-scaling-stroke /><line class=vl x1=0 x2=0 y1=0 y2={H} stroke='var(--mut)' "
           f"stroke-dasharray=3,3 vector-effect=non-scaling-stroke opacity=0 /></svg>")
    return (f"<div class='rq rq-ch' data-d={did} data-m={m} data-r=0><h3>{esc(t['ch_h'].format(sym=sym))}</h3>"
            f"<p class=mut>{t['ch_note']}</p>{btn_m}{btn_r}<div class=rq-plot>{svg}"
            f"<span class=rq-hi>{t['hi']} {f(hi)}</span><span class=rq-lo>{t['lo']} {f(lo)}</span>"
            f"<div class=rq-dot hidden></div><div class=rq-tip hidden></div></div>"
            f"<div class=rq-cap>{esc(cap)} (<span class={_clsv(c)}>{_pct(c, True)}</span>)</div>{_island(did, data)}</div>")


# ---------- calls scatter ---------------------------------------------------------------------------------------------

_YT = (-0.9, -0.5, 0.0, 1.0, 4.0, 9.0)


def scatter(cid, points, lang, min_n=3, title=None, note=None, gone=None):
    """points: [{ts, r24h, r1h, sym}] (any order). Date vs 24 h result on a log scale of (1 + result), -95 % .. +900 %
    (a dot outside is drawn at the edge; the tooltip has the true number). "" with fewer than min_n points.
    8.12. (influencer profile, the chart of first calls): a point with "deleted" set is drawn hollow (its post later
    disappeared from X); gone = (legend text with {n}, tooltip words) names them; title / note replace the default
    heading and note. Without deleted points and these arguments the output is what it was."""
    t = T[lang]
    pts = sorted(({"ts": int(p["ts"]), "r": float(p["r24h"]), "r1": p.get("r1h"), "s": str(p.get("sym") or ""),
                   "d": bool(p.get("deleted"))}
                  for p in points if p.get("r24h") is not None and p.get("ts")), key=lambda p: p["ts"])
    if len(pts) < min_n:
        return ""
    W, H, pad = 640, 280, 16

    def ly(r):
        return math.log10(1 + min(9.0, max(-0.95, r)))
    lo = min(min(ly(p["r"]) for p in pts), math.log10(0.5))
    hi = max(max(ly(p["r"]) for p in pts), math.log10(2.0))
    t0, t1 = pts[0]["ts"], pts[-1]["ts"]
    X0 = 44   # room for the y labels

    def X(ts):
        return X0 + (ts - t0) / ((t1 - t0) or 1) * (W - X0 - 10) if t1 > t0 else (W + X0) / 2

    def Y(r):
        return pad + (1 - (ly(r) - lo) / (hi - lo)) * (H - 2 * pad)
    grid, labels = [], []
    for v in _YT:
        if lo - 1e-9 <= math.log10(1 + v) <= hi + 1e-9:
            y = Y(v)
            grid.append(f"<line x1={X0} x2={W} y1={y:.1f} y2={y:.1f} stroke='var(--line)' "
                        f"{'stroke-width=1.6' if v == 0 else 'stroke-dasharray=3,4'} />")
            labels.append(f"<span class=rq-yl style='top:{y / H * 100:.2f}%'>{'0%' if v == 0 else _pct(v, True)}</span>")
    gone_w = f" · {esc(gone[1])}" if gone else ""

    def dot(i, p):
        col = "#16a34a" if p["r"] > 0 else "#dc2626"
        look = (f"data-del=1 fill='none' stroke='{col}' stroke-width=2.4" if p["d"] else
                f"fill='{col}' fill-opacity=.72 stroke='var(--card,#fff)' stroke-width=1.2")
        return (f"<circle data-i={i} data-r0=7 cx={X(p['ts']):.1f} cy={Y(p['r']):.1f} r=7 {look}>"
                f"<title>{_day(p['ts'])} {esc(p['s'])}: {_pct(p['r'], True)}{gone_w if p['d'] else ''}</title></circle>")
    dots = "".join(dot(i, p) for i, p in enumerate(pts))
    did = f"rqs-{cid}"
    up = sum(1 for p in pts if p["r"] > 0)
    n_gone = sum(1 for p in pts if p["d"])
    data = {"p": [[p["ts"], round(p["r"], 4), None if p["r1"] is None else round(float(p["r1"]), 4), p["s"]]
                  + ([1] if p["d"] else []) for p in pts],
            "l": {"r24": t["sc_24"], "r1": t["sc_1h"]}}
    legend = ""
    if n_gone and gone:
        data["l"]["del"] = gone[1]
        legend = (f"<span class=rq-del title=\"{esc(gone[1])}\"><i style='background:none;border:2px solid var(--mut);box-sizing:border-box'></i>"
                  f"{esc(gone[0].format(n=n_gone))}</span>")
    head = title or t["sc_h"]
    return (f"<div class='rq rq-sc' data-d={did}><h3>{head}</h3><p class=mut>{note or t['sc_note']}</p>"
            f"<div class=rq-plot><svg viewBox='0 0 {W} {H}' role=img aria-label=\"{esc(head)}\">{''.join(grid)}{dots}</svg>"
            f"{''.join(labels)}<div class=rq-tip hidden></div></div>"
            f"<div class=rq-lg><span>{_day(t0)} → {_day(t1)}</span><span><i style='background:#16a34a'></i>"
            f"{t['sc_up'].format(n=up)}</span><span><i style='background:#dc2626'></i>{t['sc_dn'].format(n=len(pts) - up)}"
            f"</span>{legend}</div>{_island(did, data)}</div>")


# ---------- follow-every-call simulator -------------------------------------------------------------------------------

def _ret(c, rule):
    if rule in _IDX:
        return c.get(_IDX[rule])
    tp = int(rule[2:]) / 100
    if c.get("max24") is None or c.get("r24h") is None:
        return None
    return tp if c["max24"] >= tp else c["r24h"]


def simulate(calls, size=100.0, rule="24h", cost=COST):
    """The same arithmetic as the page's script: every call (oldest first) bought for `size`, sold by `rule`, `cost`
    (at least 3 %) taken off each trade: value = size * (1 + R) * (1 - cost). None when no call has the measurement."""
    cost = max(COST, cost)
    n = inv = back = win = skip = 0
    best = worst = None
    cum, eq = 0.0, []
    for c in sorted(calls, key=lambda c: c["ts"]):
        r = _ret(c, rule)
        if r is None:
            skip += 1
            continue
        net = max(-1.0, (1 + r) * (1 - cost) - 1)
        n += 1
        inv += size
        back += size * (1 + net)
        cum += size * net
        eq.append(cum)
        win += net > 0
        if best is None or net > best[0]:
            best = (net, c)
        if worst is None or net < worst[0]:
            worst = (net, c)
    if not n:
        return None
    return {"n": n, "inv": inv, "back": back, "pl": back - inv, "win": win, "best": best, "worst": worst, "eq": eq,
            "skip": skip}


def _eq_path(eq, W=640, H=120):
    lo, hi = min(0.0, *eq), max(0.0, *eq)
    sp = (hi - lo) or 1

    def Y(v):
        return 6 + (1 - (v - lo) / sp) * (H - 12)
    if len(eq) < 2:
        return f"M0,{Y(0):.1f} L{W},{Y(eq[0]):.1f}", Y(0)
    return " ".join(f"{'L' if i else 'M'}{i / (len(eq) - 1) * W:.1f},{Y(v):.1f}" for i, v in enumerate(eq)), Y(0)


def simulator(cid, calls, lang, min_n=3):
    """calls: the clean calls [{ts, symbol, token, r1h, r6h, r24h, max24}]. "" with fewer than min_n measured 24 h
    results. The default (100 $, sell at 24 h, 3 %) is computed here so the page says it without the script."""
    t = T[lang]
    cs = sorted(calls, key=lambda c: -c["ts"])[:SIM_MAX]
    if sum(1 for c in cs if c.get("r24h") is not None) < min_n:
        return ""
    sim = simulate(cs)
    if not sim:
        return ""
    rows = [[c["ts"], *(None if c.get(k) is None else round(float(c[k]), 4) for k in ("r1h", "r6h", "r24h", "max24")),
             _sym(c.get("symbol"), c.get("token"))] for c in sorted(cs, key=lambda c: c["ts"])]
    rules = [r for r in RULES if any(_ret(c, r) is not None for c in cs)]
    did = f"rqm-{cid}"
    opts = "".join(f"<option value={r}{' selected' if r == '24h' else ''}>{t['rules'][r]}</option>" for r in rules)
    cost = "".join(f"<option value={v}{' selected' if v == 3 else ''}>{v} %</option>" for v in (3, 5, 10))
    o = t["sim_out"]
    pl = sim["pl"]
    best, worst = sim["best"], sim["worst"]
    vals = (("n", str(sim["n"])), ("inv", _money(sim["inv"], lang)), ("back", _money(sim["back"], lang)),
            ("pl", f"<span class={_clsv(pl)}>{_money(pl, lang)} ({_pct(pl / sim['inv'], True)})</span>"),
            ("win", f"{sim['win']} / {sim['n']} ({_pct(sim['win'] / sim['n'])})"),
            ("best", f"{esc(_sym(best[1].get('symbol'), best[1].get('token')))} {_pct(best[0], True)}"),
            ("worst", f"{esc(_sym(worst[1].get('symbol'), worst[1].get('token')))} {_pct(worst[0], True)}"))
    out = "".join(f"<div class=rq-o><b data-o={k}>{v}</b><span>{lab}</span></div>" for (k, v), lab in zip(vals, o))
    d, z = _eq_path(sim["eq"])
    data = {"c": rows, "l": {"skip": t["sim_skip"]}}
    skip = t["sim_skip"].format(k=sim["skip"])
    return (f"<div class='rq rq-sim' id=simulator data-d={did}><h3>{t['sim_h']}</h3>"
            f"<p class=mut>{t['sim_note'].format(n=len(cs))}</p><form class=rq-f>"
            f"<label>{t['sim_size']}<input name=size type=number inputmode=decimal min=1 step=1 value=100></label>"
            f"<label>{t['sim_rule']}<select name=rule>{opts}</select></label>"
            f"<label>{t['sim_cost']}<select name=cost>{cost}</select></label></form>"
            f"<div class=rq-out>{out}</div><p class='mut rq-skip'{'' if sim['skip'] else ' hidden'}>{skip}</p>"
            f"<p class=mut style='margin:10px 0 4px'>{t['sim_eq']}</p><svg viewBox='0 0 640 120' preserveAspectRatio=none "
            f"style='display:block;width:100%;height:120px' role=img aria-label=\"{esc(t['sim_eq'])}\">"
            f"<line class=z x1=0 x2=640 y1={z:.1f} y2={z:.1f} stroke='var(--line)' stroke-width=1.5 "
            f"vector-effect=non-scaling-stroke /><path class=eq d='{d}' fill=none stroke='{'#16a34a' if pl >= 0 else '#dc2626'}' "
            f"stroke-width=2 vector-effect=non-scaling-stroke /></svg>{_island(did, data)}</div>")


# ---------- this account vs the median account ------------------------------------------------------------------------

def compare(handle, s, base, lang):
    """Bar pairs for up1h, hit15, med24 against the median account. "" without the median or without enough calls."""
    t = T[lang]
    if not s.get("enough") or not base or not base.get("accounts"):
        return ""
    rows = []
    for lab, k, signed in zip(t["cmp_rows"], ("up1h", "hit15", "med24"), (False, False, True)):
        a, b = s.get(k), base.get(k)
        if a is None or b is None:
            continue
        top = max(abs(a), abs(b), 0.01)

        def bar(name, v, col):
            w = max(2, min(100, abs(v) / top * 100))
            c = ("#16a34a" if v > 0 else "#dc2626") if signed else col
            return (f"<div class=rq-b><span>{esc(name)}</span><i><em style='width:{w:.0f}%;background:{c}'></em></i>"
                    f"<b class={_clsv(v) if signed else ''}>{_pct(v, signed)}</b></div>")
        rows.append(f"<div class=rq-cr><span>{lab}</span>{bar(t['cmp_me'].format(h=handle), a, '#4f46e5')}"
                    f"{bar(t['cmp_base'], b, '#94a3b8')}</div>")
    if not rows:
        return ""
    return (f"<div class=rq><h3>{esc(t['cmp_h'].format(h=handle))}</h3>{''.join(rows)}"
            f"<p class=mut style='margin:8px 0 0'>{t['cmp_note'].format(a=base['accounts'])}</p></div>")


# ---------- plain-language summaries ----------------------------------------------------------------------------------

def profile_summary(handle, s, calls, base, lang, sess_names=None):
    """One paragraph unique to the account, from its clean calls only. "" without enough calls (no claims then)."""
    if not s.get("enough") or not calls:
        return ""
    r24 = [c["r24h"] for c in calls if c.get("r24h") is not None]
    up24 = (sum(1 for x in r24 if x > 0) / len(r24)) if r24 else None
    since = _date(s["since"], lang) if s.get("since") else None
    en = lang == "en"
    out = []
    if en:
        first = f"Out of {s['n']} clean measured calls @{esc(handle)} posted" + (f" since {since}" if since else "")
        bits = []
        if up24 is not None:
            bits.append(f"{_pct(up24)} were higher 24 hours after the post")
        if s.get("hit15") is not None:
            bits.append(f"{_pct(s['hit15'])} reached +15 % at some point within the day")
        if bits:
            out.append(first + ", " + " and ".join(bits) + ".")
        if s.get("med24") is not None:
            out.append(f"The median call ended the day at {_pct(s['med24'], True)}.")
    else:
        first = (f"Od {s['n']} {hr_n(s['n'], 'čistog izmjerenog poziva', 'čista izmjerena poziva', 'čistih izmjerenih poziva')} "
                 f"koje je @{esc(handle)} objavio" + (f" od {since}" if since else ""))
        bits = []
        if up24 is not None:
            bits.append(f"{_pct(up24)} ih je 24 sata nakon objave bilo u plusu")
        if s.get("hit15") is not None:
            bits.append(f"{_pct(s['hit15'])} ih je tijekom dana barem jednom doseglo +15 %")
        if bits:
            out.append(first + ", " + ", a ".join(bits) + ".")
        if s.get("med24") is not None:
            out.append(f"Medijan poziva završio je dan na {_pct(s['med24'], True)}.")
    b, w = s.get("best"), s.get("worst")
    if b and w and b is not w:
        bs, ws = esc(_sym(b["symbol"], b["token"])), esc(_sym(w["symbol"], w["token"]))
        out.append(f"The best call was {bs} on {_date(b['ts'], lang)} ({_pct(b['r24h'], True)} after 24 hours); the "
                   f"worst was {ws} ({_pct(w['r24h'], True)})." if en else
                   f"Najbolji poziv bio je {bs} ({_date(b['ts'], lang)}, {_pct(b['r24h'], True)} nakon 24 sata), a "
                   f"najgori {ws} ({_pct(w['r24h'], True)}).")
    if base and base.get("accounts") and s.get("up1h") is not None and base.get("up1h") is not None:
        from ui import kolstats as KS
        c = KS.compare(s, base)
        word = ({"better": "better", "worse": "worse", "same": "about the same"} if en else
                {"better": "bolje", "worse": "lošije", "same": "otprilike jednako"})[c]
        med = (f", and the median 24-hour result was {_pct(s['med24'], True)} versus {_pct(base['med24'], True)}" if en else
               f", a medijan nakon 24 sata bio je {_pct(s['med24'], True)} naspram {_pct(base['med24'], True)}") \
            if s.get("med24") is not None and base.get("med24") is not None else ""
        out.append(f"Against the median influencer we track ({base['accounts']} accounts) that is {word}: one hour after "
                   f"the post the price was higher {_pct(s['up1h'])} of the time versus {_pct(base['up1h'])}{med}." if en
                   else f"U usporedbi s medijanom influencera koje pratimo ({base['accounts']} računa) to je {word}: sat "
                        f"nakon objave cijena je bila viša u {_pct(s['up1h'])} slučajeva naspram {_pct(base['up1h'])}{med}.")
    sim = simulate(sorted(calls, key=lambda c: -c["ts"])[:SIM_MAX])
    if sim:
        out.append(f"Buying $100 of every call and selling after 24 hours, with 3 % for fees and slippage, would have "
                   f"turned {_money(sim['inv'], lang)} into {_money(sim['back'], lang)} ({_pct(sim['pl'] / sim['inv'], True)})."
                   if en else
                   f"Da si za $100 kupio svaki poziv i prodao nakon 24 sata, uz 3 % troška za naknade i slippage, od "
                   f"{_money(sim['inv'], lang)} bi ostalo {_money(sim['back'], lang)} ({_pct(sim['pl'] / sim['inv'], True)}).")
    months = [m for m in s.get("months") or [] if m["n"] >= 2]
    if len(months) >= 2:
        top = max(months, key=lambda m: (m["n"], m["month"]))
        out.append(f"The busiest month was {top['month']} with {top['n']} calls." if en else
                   f"Najviše poziva bilo je u mjesecu {top['month']}: {top['n']}.")
    ss = s.get("sessions") or {}
    if sess_names and ss:
        k, v = max(ss.items(), key=lambda kv: kv[1])
        if k in sess_names and v / max(1, sum(ss.values())) >= 0.4:
            out.append(f"Most calls were posted during the {sess_names[k]} session." if en else
                       f"Najviše poziva objavljeno je u terminu {sess_names[k]}.")
    return " ".join(out)


STALE_DAYS = 2   # 7.12.: a series whose last point is older than this says nothing about "the last 30 days"


def _window(pts, days=30, now=None):
    """The last `days` days FROM NOW of a daily series (the whole series when it is shorter); [] when its last point
    is older than STALE_DAYS (7.12.: the window was counted from the last candle, so an old series read as recent)."""
    if len(pts) < 2:
        return pts
    now = now or time.time()
    if now - pts[-1][0] > STALE_DAYS * DAY:
        return []
    cut = now - days * DAY
    w = [p for p in pts if p[0] >= cut]
    return w if len(w) >= 2 else pts


def coin_summary(sym, px, holders, calls, rug, lang):
    """One paragraph from the coin's own numbers: the price over the last 30 days (or the whole history), the holder
    trend, the measured calls, the rug check. Every sentence only with its data; "" when nothing is known."""
    en = lang == "en"
    P = _P()
    out = []
    px = [(int(a), float(b)) for a, b in px or [] if b]
    w = _window(px) if len(px) >= 3 else []
    if len(w) >= 2:
        d = round((w[-1][0] - w[0][0]) / DAY)
        hi = max(w, key=lambda p: p[1])
        c = w[-1][1] / w[0][1] - 1
        dd = 1 - w[-1][1] / hi[1]
        f = lambda v: P._price(v, lang)  # noqa: E731
        if en:
            s = (f"Over the last {d} days {sym} went from {f(w[0][1])} to {f(w[-1][1])} ({_pct(c, True)}); the highest daily "
                 f"close in that time was {f(hi[1])} on {_date(hi[0], lang)}")
            s += ", which is where it closed on the last day." if dd < 0.005 else f", and the last close is {_pct(dd)} under it."
        else:
            s = (f"U zadnjih {d} dana {sym} je s {f(w[0][1])} došao na {f(w[-1][1])} ({_pct(c, True)}); najviše dnevno "
                 f"zatvaranje u tom razdoblju bilo je {f(hi[1])} ({_date(hi[0], lang)})")
            s += ", a na toj je razini zatvorio i zadnji dan." if dd < 0.005 else f", a zadnje zatvaranje je {_pct(dd)} ispod njega."
        out.append(s)
    hs = [(int(a), float(b)) for a, b in holders or [] if b]
    w = _window(hs) if len(hs) >= 3 and hs[-1][0] - hs[0][0] >= 2 * DAY else []
    if len(w) >= 2:
        d = round((w[-1][0] - w[0][0]) / DAY)
        c = w[-1][1] / w[0][1] - 1
        a0, a1 = P._int(round(w[0][1]), lang), P._int(round(w[-1][1]), lang)
        out.append(f"The holder count moved from {a0} to {a1} ({_pct(c, True)}) over {d} days." if en else
                   f"Broj holdera promijenio se s {a0} na {a1} ({_pct(c, True)}) u {d} dana.")
    cs = calls or {}
    if cs.get("n"):
        n, k = cs["n"], cs.get("callers") or 0
        parts = []
        if cs.get("up1h") is not None:
            parts.append(f"one hour after a call the price was higher {_pct(cs['up1h'])} of the time" if en else
                         f"sat nakon poziva cijena je bila viša u {_pct(cs['up1h'])} slučajeva")
        if cs.get("med24") is not None:
            parts.append(f"the median result after 24 hours was {_pct(cs['med24'], True)}" if en else
                         f"medijan nakon 24 sata bio je {_pct(cs['med24'], True)}")
        who = (f" by {k} account{'s' if k != 1 else ''}" if k else "") if en else (f" (od {k} računa)" if k else "")
        head = (f"We measured {n} clean influencer call{'s' if n != 1 else ''} of {sym}{who}" if en else
                f"Broj izmjerenih čistih poziva influencera za {sym}: {n}{who}")
        out.append(head + ((": " if en else ": ") + (" and " if en else ", a ").join(parts) if parts else "") + ".")
    if rug and rug.get("checks"):
        ok, n = sum(1 for x in rug["checks"] if x[2] == "ok"), len(rug["checks"])
        bad = [x[0] for x in rug["checks"] if x[2] == "bad"]
        s = (f"Our safety check passes {ok} of {n} points" if en else f"Naša sigurnosna provjera prolazi {ok} od {n} točaka")
        if bad:
            s += (f"; it fails on: {', '.join(bad).lower()}" if en else f"; pada na: {', '.join(bad).lower()}")
        out.append(s + ".")
    if rug and rug.get("flag"):
        out.append(T[lang]["rug_flag"].format(d=_date(rug["flag"], lang)))
    return " ".join(out)


# ---------- rug check card --------------------------------------------------------------------------------------------

def rug_checks(r, lang, extra=(), auth=None, skip=()):
    """[(label, value text, 'ok'|'warn'|'bad')] from ui/coinseo.checks (same thresholds as /rug-check/<slug>) plus
    `extra` rows. r: {"a": Jupiter-style audit dict, liq, mcap, holders, created, organic}.
    auth (7.12. audit coin-7): the page's one answer per authority, {"mint" | "freeze": "off" | "on" | "conflict" |
    None} (tokenstranice/podaci.authority); it replaces the flags in r["a"], and an authority the sources disagree on
    is a warning that says so, never a pass. skip: check keys this page must not judge (coin-1: "ratio" when the
    liquidity is one pool of possibly many)."""
    from ui import coinseo
    t = coinseo.T[lang]
    a = dict(r.get("a") or {})
    conf = {}
    for k, key in (("mint", "mintAuthorityDisabled"), ("freeze", "freezeAuthorityDisabled")):
        v = (auth or {}).get(k)
        if v == "conflict":
            a[key] = False                    # keeps the row in its place; its text and status are replaced below
            conf[k] = (t["chk"][k][0], T[lang]["auth_conf"], "warn")
        elif v in ("on", "off"):
            a[key] = v == "off"
    return [conf.get(k) or (t["chk"][k][0], v, st) for k, v, st in coinseo.checks(dict(r, a=a), lang)
            if k not in skip] + list(extra)


def lp_check(lp, lang):
    """A check row for locked liquidity (percent), or None."""
    if lp is None:
        return None
    t = T[lang]
    return (t["lp"], _loc(f"{lp:.0f}%", lang), "ok" if lp >= 90 else "warn" if lp >= 50 else "bad")


def rug_card(checks, lang, segments=(), seg_title="", flag_ts=None, checked_ts=None):
    """Ring with checks passed, every check with its value, an optional 100 % bar of who holds the supply. "" without
    any check, segment or flag."""
    t = T[lang]
    checks = [c for c in checks if c]
    segs = [(lab, float(v), col) for lab, v, col in segments if v and v > 0]
    if not checks and not segs and not flag_ts:
        return ""
    out = [f"<div class=rq><h3>{t['rug_h']}</h3>"]
    if flag_ts:
        out.append(f"<div class=rq-flag>{t['rug_flag'].format(d=_date(flag_ts, lang))}</div>")
    if checks:
        ok, n = sum(1 for c in checks if c[2] == "ok"), len(checks)
        R = 46
        L = 2 * math.pi * R
        col = "#16a34a" if ok == n else "#d97706" if ok >= n * 0.6 else "#dc2626"
        ring = (f"<div class=rq-ring role=img aria-label=\"{esc(t['rug_pass'].format(ok=ok, n=n))}\"><svg viewBox='0 0 118 118'>"
                f"<circle cx=59 cy=59 r={R} fill=none stroke='var(--soft)' stroke-width=12 />"
                f"<circle cx=59 cy=59 r={R} fill=none stroke='{col}' stroke-width=12 stroke-linecap=round "
                f"stroke-dasharray='{L * ok / n:.1f} {L:.1f}' /></svg><b>{ok}/{n}</b></div>")
        sign = {"ok": "✓", "warn": "!", "bad": "✗"}
        lis = "".join(f"<li class=rq-{st}><em>{sign[st]}</em><span>{esc(lab)}: <b>{v}</b></span></li>" for lab, v, st in checks)
        out.append(f"<div class=rq-rug>{ring}<div><b>{t['rug_pass'].format(ok=ok, n=n)}</b><ul class=rq-chk "
                   f"style='margin-top:8px'>{lis}</ul></div></div>")
    if segs:
        tot = sum(v for _, v, _ in segs)
        scale = 100 / tot if tot > 100 else 1
        bar = "".join(f"<i style='width:{v * scale:.2f}%;background:{col}' title=\"{esc(lab)}\"></i>" for lab, v, col in segs)
        lg = "".join(f"<span><i style='background:{col};border-radius:3px'></i>{esc(lab)} {_loc(f'{v:.1f}', lang)}%</span>"
                     for lab, v, col in segs)
        out.append(f"<p style='margin:16px 0 0;font-weight:600;font-size:14px'>{seg_title}</p><div class=rq-stk>{bar}</div>"
                   f"<div class=rq-lg style='margin-top:4px'>{lg}</div>")
    out.append(f"<p class=mut style='margin:12px 0 0'>"
               f"{t['rug_note'].format(d=_date(checked_ts, lang)) if checked_ts else t['rug_note_nd']}</p></div>")
    return "".join(out)


# ---------- FAQ, links, dates -----------------------------------------------------------------------------------------

def faq(qa, title):
    """(visible html, FAQPage JSON-LD) for [(question, answer html)]; ("", "") when empty."""
    qa = [(q, a) for q, a in qa if q and a]
    if not qa:
        return "", ""
    html = (f"<h2 class=s>{title}</h2><div class='faq rq-faq' style='margin:0'>"
            + "".join(f"<details><summary>{q}</summary><p>{a}</p></details>" for q, a in qa) + "</div>")
    import re
    ld = _ld({"@context": "https://schema.org", "@type": "FAQPage",
              "mainEntity": [{"@type": "Question", "name": re.sub(r"<[^>]+>", "", q),
                              "acceptedAnswer": {"@type": "Answer", "text": re.sub(r"<[^>]+>", "", a)}} for q, a in qa]})
    return html, ld


def chips(title, items, note=""):
    """[(href, label)] as a chip row under a heading; "" when empty."""
    if not items:
        return ""
    return (f"<h2 class=s>{title}</h2>" + (f"<p class=mut>{note}</p>" if note else "")
            + "<div class=chips>" + "".join(f"<a href=\"{esc(h)}\">{lab}</a>" for h, lab in items) + "</div>")


def next_links(lang, rug=None):
    """Links to the tools: check an influencer, rug check (this coin's own when given), leaderboard, pricing."""
    t = T[lang]
    items = list(t["next"])
    if rug:
        items[1] = rug
    return chips(t["next_h"], items)


def updated(ts, lang):
    return f"<p class=rq-upd>{T[lang]['upd'].format(d=_date(ts, lang))}</p>" if ts else ""


def iso(ts):
    return _iso(ts)


def median(xs):
    xs = [x for x in xs if x is not None]
    return statistics.median(xs) if xs else None


# ---------- generated FAQ answers ---------------------------------------------------------------------------------------

QA = {
    "en": dict(
        rug_q="Is {sym} a rug pull?",
        rug_flag="By our measurement, yes: our rug filter flagged {sym} on {d} and we stopped tracking it then.",
        rug_ok="On our last check {sym} passed {ok} of {n} rug-check points{items}.",
        rug_bad=" It failed on: {items}.",
        rug_tail=" This is a measurement of on-chain data, not a guarantee; meme coins are very risky.",
        rug_tail_n=" This is a measurement of on-chain data, not a guarantee.",
        who_q="Who called {sym}?",
        who_a="{n} clean influencer and Telegram calls of {sym} were measured, by {who}; one hour after a call the price "
              "was higher {up} of the time.",
        who_a2="{n} clean influencer and Telegram calls of {sym} were measured, by {who}.",
        mv_q="How much did {sym} move in the last {d} days?",
        mv_a="From {v0} to {v1} ({c}), with a highest daily close of {hi} and a lowest of {lo}.",
        best_q="What was @{h}'s best call?",
        best_a="{sym} on {d}: {r} 24 hours after the post{mc}.", best_mc=" (market cap at the call {mc})",
        sim_q="How much would I have made following every @{h} call?",
        sim_a="Buying $100 of each of the {n} clean measured calls and selling 24 hours later, with 3 % for fees and "
              "slippage, would have turned {inv} into {back} ({pl}). Past calls, not a prediction.",
        coins_q="Which coins has @{h} called?",
        coins_a="Most recent: {items}.", coin_item="{sym} ({k} calls)", coin_item1="{sym}"),   # 8.12.: one call per token
    "hr": dict(
        rug_q="Je li {sym} rug pull?",
        rug_flag="Prema našem mjerenju da: naš filtar ruga označio je {sym} {d} i tada smo ga prestali pratiti.",
        rug_ok="Na zadnjoj provjeri {sym} je prošao {ok} od {n} točaka provjere ruga{items}.",
        rug_bad=" Pao je na: {items}.",
        rug_tail=" To je mjerenje podataka s blockchaina, a ne jamstvo; meme coini su vrlo rizični.",
        rug_tail_n=" To je mjerenje podataka s blockchaina, a ne jamstvo.",
        who_q="Tko je zvao {sym}?",
        who_a="Broj izmjerenih čistih poziva influencera i Telegram kanala za {sym}: {n}. Zvali su ga {who}; sat nakon "
              "poziva cijena je bila viša u {up} slučajeva.",
        who_a2="Broj izmjerenih čistih poziva influencera i Telegram kanala za {sym}: {n}. Zvali su ga {who}.",
        mv_q="Koliko se {sym} pomaknuo u zadnjih {d} dana?",
        mv_a="S {v0} na {v1} ({c}), uz najviše dnevno zatvaranje {hi} i najniže {lo}.",
        best_q="Koji je bio najbolji poziv od @{h}?",
        best_a="{sym}, {d}: {r} 24 sata nakon objave{mc}.", best_mc=" (tržišna vrijednost kod poziva {mc})",
        sim_q="Koliko bih zaradio da sam pratio svaki poziv od @{h}?",
        sim_a="Da si za $100 kupio svaki čisti izmjereni poziv (ukupno {n}) i prodao 24 sata kasnije, uz 3 % troška za "
              "naknade i slippage, od {inv} bi ostalo {back} ({pl}). Prošli pozivi, ne predviđanje.",
        coins_q="Koje je coine @{h} zvao?",
        coins_a="Najnoviji: {items}.", coin_item="{sym} ({k} {p})", coin_item1="{sym}"),
}


def rug_qa(sym, checks, lang, flag_ts=None, meme=True):
    """("Is X a rug pull?", answer from our measured checks) or None without any check. meme=False (8.12., coin-3):
    a token without evidence that it is a meme coin gets the same answer without the sentence about meme coins."""
    q = QA[lang]
    tail = q["rug_tail" if meme else "rug_tail_n"]
    if flag_ts:
        return q["rug_q"].format(sym=sym), q["rug_flag"].format(sym=sym, d=_date(flag_ts, lang)) + tail
    checks = [c for c in checks if c]
    if not checks:
        return None
    ok = [c for c in checks if c[2] == "ok"]
    bad = [c for c in checks if c[2] != "ok"]
    items = (" (" + ", ".join(f"{c[0].lower()} {c[1]}" for c in ok) + ")") if ok else ""
    a = q["rug_ok"].format(sym=sym, ok=len(ok), n=len(checks), items=items)
    if bad:
        a += q["rug_bad"].format(items=", ".join(f"{c[0].lower()} {c[1]}" for c in bad))
    return q["rug_q"].format(sym=sym), a + tail


def who_qa(sym, cs, names, lang):
    """("Who called X?", answer) from the clean calls' stats and the callers' names, or None without calls."""
    q = QA[lang]
    if not cs or not cs.get("n") or not names:
        return None
    who = ", ".join(names[:5]) + (f" (+{len(names) - 5})" if len(names) > 5 else "")
    if cs.get("up1h") is not None:
        a = q["who_a"].format(n=cs["n"], sym=sym, who=who, up=_pct(cs["up1h"]))
    else:
        a = q["who_a2"].format(n=cs["n"], sym=sym, who=who)
    return q["who_q"].format(sym=sym), a


def move_qa(sym, px, lang):
    """("How much did X move in the last N days?", answer) from the daily closes, or None."""
    q = QA[lang]
    px = [(int(a), float(b)) for a, b in px or [] if b]
    if len(px) < 3:
        return None
    w = _window(px)
    if len(w) < 2:
        return None
    d = round((w[-1][0] - w[0][0]) / DAY)
    f = _fmt("price", lang)
    vs = [v for _, v in w]
    return (q["mv_q"].format(sym=sym, d=d), q["mv_a"].format(v0=f(w[0][1]), v1=f(w[-1][1]),
                                                             c=_pct(w[-1][1] / w[0][1] - 1, True), hi=f(max(vs)), lo=f(min(vs))))


def profile_qa(handle, s, calls, coins, lang):
    """Extra profile questions from the clean calls: best call, follow-every-call result, coins called.
    coins: [(symbol, number of calls)] newest first (8.12.: one clean call per token, so the number is 1)."""
    q, P = QA[lang], _P()
    out = []
    if not s.get("enough"):
        return out
    b = s.get("best")
    if b:
        mc = q["best_mc"].format(mc=P._usd(b["mcap0"], lang)) if b.get("mcap0") else ""
        out.append((q["best_q"].format(h=handle), q["best_a"].format(sym=esc(_sym(b["symbol"], b["token"])),
                                                                      d=_date(b["ts"], lang), r=_pct(b["r24h"], True), mc=mc)))
    sim = simulate(sorted(calls, key=lambda c: -c["ts"])[:SIM_MAX])
    if sim:
        out.append((q["sim_q"].format(h=handle), q["sim_a"].format(n=sim["n"], inv=_money(sim["inv"], lang),
                                                                    back=_money(sim["back"], lang),
                                                                    pl=_pct(sim["pl"] / sim["inv"], True))))
    if coins:
        items = ", ".join((q["coin_item"] if k != 1 else q["coin_item1"]).format(sym=esc(sym), k=k, p=hr_n(k, "poziv", "poziva", "poziva"))
                          for sym, k in coins[:6])
        out.append((q["coins_q"].format(h=handle), q["coins_a"].format(items=items)))
    return out
