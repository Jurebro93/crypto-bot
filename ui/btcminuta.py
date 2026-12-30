"""The card "Bitcoin in a minute" (23.12.2026.): first card of /pregled and near the top of the public macro page.

Reads one stored report (makrosit/btcminuta.load: numbers and the verdict's name) and puts it into words a 13-year-old
understands, both languages by hand. No network, no JavaScript, nothing computed from our limits is shown as a limit.
Older than LATE: the time is said; older than HIDE: no verdict. "What could be next" is a count of past cases with n,
never a forecast; under HIST_MIN cases no share is shown. Times and days: Zagreb in Croatian, UTC in English.
Top (28.12.): the answer to "did new bets with borrowed money come with this move?" (label_html): a badge with an icon and a word, and
a five-step picture from bets being closed to new ones with a marker (makrosit/btcminuta.scale); never by colour alone. Under it one line
says how far the reading reaches and that ordinary buying (spot) does not show from it. "spot or leverage" as a verdict is gone: what one
exchange offers for it named a side as often on calm days as in real moves (makrosit/btcminuta.py).
Open: the verdict, the price line, one line per sign and one line about the past; every explanation is one tap away.
"""
import datetime as dt
import math
import re
import time

from makrosit.tumac import num, pct, price
from ui.html import esc

LATE, HIDE = 3 * 3600, 12 * 3600
DOW = ("pon", "uto", "sri", "čet", "pet", "sub", "ned")
FLAT = 0.06            # the chart is at least this much of the price high
GLASS = "https://www.coinglass.com/"
ICON = {"g": "✓", "y": "!", "r": "✕", "n": "?"}

CSS = """
.bm{border:1px solid var(--line);border-radius:16px;background:var(--card,var(--bg,#fff));color:var(--fg);padding:16px;
margin:14px 0 18px;font-variant-numeric:tabular-nums;min-width:0;overflow-wrap:anywhere}
.bm .bm-k{display:flex;flex-wrap:wrap;justify-content:space-between;gap:2px 10px;font-size:13px;color:var(--mut);margin:0 0 6px}
.bm .bm-k h2{font-size:13px;line-height:inherit;letter-spacing:0;color:var(--fg);font-weight:650;margin:0;padding:0;border:0;scroll-margin-top:120px}
.bm .bm-v{font-size:20px;line-height:1.35;font-weight:700;letter-spacing:-.01em;margin:0 0 6px;text-wrap:pretty}
.bm p{margin:0 0 8px;font-size:15px;line-height:1.5;max-width:70ch}
.bm .bm-v2{font-size:16px;line-height:1.4;font-weight:600}
.bm .bm-m{font-size:13px;line-height:1.45;color:var(--mut)}
.bm .bm-late{border:1px dashed var(--line2,var(--line));border-radius:10px;padding:8px 10px;font-size:14px}
.bm h3{font-size:16px;line-height:1.35;font-weight:650;margin:14px 0 4px;color:var(--fg)}
.bm-c{position:relative;height:118px;margin:14px 0 4px}
.bm-c svg{position:absolute;inset:0;width:100%;height:100%;overflow:visible}
.bm-c .z{fill:var(--acc);fill-opacity:.09}.bm-c .l{fill:none;stroke:var(--acc);stroke-width:2;stroke-linejoin:round;stroke-linecap:round}
.bm-c .h{fill:transparent}
.bm-c i{position:absolute;width:9px;height:9px;margin:-4.5px 0 0 -4.5px;border-radius:50%;background:var(--acc);
box-shadow:0 0 0 2px var(--card,var(--bg,#fff));pointer-events:none}
.bm-c span{--p:var(--card,var(--bg,#fff));position:absolute;font-size:12px;line-height:1.2;white-space:nowrap;color:var(--fg);pointer-events:none;
text-shadow:0 0 2px var(--p),0 0 2px var(--p),0 0 3px var(--p),0 0 4px var(--p),0 0 4px var(--p)}
.bm-c span small{display:block;font-size:11px;color:var(--mut)}
.bm-x{display:flex;justify-content:space-between;font-size:11px;color:var(--mut);border-top:1px solid var(--line);padding-top:4px}
.bm-q{display:grid;grid-template-columns:minmax(0,1fr);gap:12px 30px;border:1px solid var(--line);border-radius:14px;padding:12px 14px 12px;margin:0 0 14px;
background:color-mix(in srgb,var(--mut) 5%,transparent)}
.bm .bm-q p{margin:0}.bm .bm-q .bd{margin:8px 0 0}.bm-q .q{font-size:13px;color:var(--mut)}
.bm-q .bd{display:flex;align-items:center;gap:10px;margin:8px 0 0;font-size:22px;line-height:1.2;font-weight:750;letter-spacing:-.01em}
.bm-q .bd svg{flex:none;width:40px;height:40px;padding:8px;border-radius:12px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;
stroke-linejoin:round;color:var(--k);background:color-mix(in srgb,var(--k) 15%,transparent);box-shadow:inset 0 0 0 1.5px var(--k)}
.bm-q .bd small{display:block;font-size:14px;line-height:1.35;font-weight:500;letter-spacing:0;color:var(--mut);margin-top:2px;text-wrap:balance}
.bm-q.k-s{--k:var(--acc2,#0fb5a0)}.bm-q.k-l{--k:var(--warn,#d97706)}.bm-q.k-b{--k:var(--acc)}.bm-q.k-n{--k:var(--mut)}
.bm-sc{align-self:center;padding-top:16px}.bm-sc .st{display:grid;grid-template-columns:repeat(5,1fr);gap:4px}
.bm-sc .st i{position:relative;height:12px;border-radius:4px;background:color-mix(in srgb,var(--mut) 24%,transparent)}
.bm-sc .st i.on{background:var(--k)}
.bm-sc .st i.on::before{content:"";position:absolute;left:50%;top:-13px;margin-left:-8px;border:8px solid transparent;border-bottom:0;border-top:10px solid var(--fg)}
.bm-sc .en{display:flex;justify-content:space-between;gap:12px;margin-top:6px;font-size:14px;line-height:1.3}
.bm-sc .en b{display:block;font-weight:700}.bm-sc .en span{color:var(--mut);font-size:13px}.bm-sc .en span+span{text-align:right}
.bm-sc .en b{color:var(--fg);font-size:14px}
.bm .bm-q .bm-o{grid-column:1/-1;font-size:13px;line-height:1.45;color:var(--mut)}
@media(min-width:700px){.bm-q{grid-template-columns:minmax(0,1fr) minmax(0,1fr);padding:14px 18px}.bm-q .bd{font-size:24px}}
.bm ul.bm-d{list-style:none;margin:4px 0 6px;padding:0;max-width:560px}
.bm-d li{display:grid;grid-template-columns:104px 66px minmax(0,1fr);gap:0 10px;align-items:baseline;margin:0;padding:7px 0;border-top:1px solid var(--line);font-size:14.5px;line-height:1.35}
.bm-d .d{color:var(--mut);white-space:nowrap}.bm-d b{text-align:right;font-weight:700;white-space:nowrap}.bm-d .up{color:var(--good-t,#15803d)}.bm-d .dn{color:var(--bad,#dc2626)}.bm-d .ca{color:var(--mut)}
.bm-d .w{position:relative;margin:0;padding:0 0 0 16px;max-width:none}.bm-d .w::before{content:"";position:absolute;left:0;top:.38em;width:9px;height:9px;border-radius:3px;background:var(--k)}
@media(max-width:430px){.bm-d li{grid-template-columns:90px 60px minmax(0,1fr);gap:0 8px}.bm-d .w{padding-left:14px}}
.bm-d .k-s{--k:var(--acc2,#0fb5a0)}.bm-d .k-l{--k:var(--warn,#d97706)}.bm-d .k-b{--k:var(--acc)}.bm-d .k-n{--k:color-mix(in srgb,var(--mut) 45%,transparent)}
.bm ul.bm-s{list-style:none;margin:10px 0 0;padding:0}
.bm-s li{margin:0;padding:0;border-top:1px solid var(--line)}
.bm .bm-s details{margin:0;padding:0;border:0}
.bm .bm-s summary{display:grid;grid-template-columns:22px minmax(0,1fr) 10px;gap:0 10px;align-items:center;padding:7px 0;
font-size:14px;font-weight:400;list-style:none}
.bm-s summary::-webkit-details-marker{display:none}
.bm-s summary::after{content:"";width:6px;height:6px;border:solid var(--mut);border-width:0 1.5px 1.5px 0;transform:rotate(45deg);margin-top:-4px}
.bm-s details[open] summary::after{content:"";transform:rotate(225deg);margin-top:4px}
.bm-s .i{width:22px;height:22px;border-radius:50%;display:grid;place-items:center;font-size:13px;font-weight:800;line-height:1;
color:var(--c);background:color-mix(in srgb,var(--c) 16%,transparent);box-shadow:inset 0 0 0 1.5px var(--c)}
.bm-s .g{--c:var(--good,#16a34a)}.bm-s .y{--c:var(--warn,#d97706)}.bm-s .r{--c:var(--bad,#dc2626)}.bm-s .n{--c:var(--mut)}
.bm-s .t{display:flex;flex-wrap:wrap;justify-content:space-between;gap:0 10px;color:var(--mut)}
.bm-s .t b{color:var(--fg);font-weight:650;white-space:nowrap}
.bm .bm-s details p{font-size:14.5px;line-height:1.45;margin:0 0 10px 32px}
.bm .bm-key{font-size:12px;margin:6px 0 0}
.bm-b{margin:10px 0 12px}.bm-b .t{display:flex;justify-content:space-between;gap:10px;font-size:14.5px;margin:0 0 5px}
.bm-b .t b{white-space:nowrap}
.bm-b .bm-tr{position:relative;height:10px;border-radius:4px;background:color-mix(in srgb,var(--mut) 18%,transparent)}
.bm-b .bm-tr>i{position:absolute;left:0;top:0;bottom:0;border-radius:4px;background:var(--acc)}
.bm-b .bm-tr>u{position:absolute;top:-4px;bottom:-4px;width:2px;margin-left:-1px;background:var(--fg)}
.bm details{margin:0;border:0;border-top:1px solid var(--line);padding:6px 0;background:none}
.bm details .bm-b{margin:8px 0 12px}
.bm>p:last-child{margin:0}
.bm-f{display:flex;flex-wrap:wrap;gap:0 14px;border-top:1px solid var(--line);margin-bottom:4px}
.bm .bm-f details{border:0;max-width:100%}.bm .bm-f details[open]{flex:1 0 100%}.bm .bm-f summary{font-size:14px}
.bm summary{cursor:pointer;font-weight:650;font-size:15px;padding:4px 0}
.bm details p{margin:8px 0}
@media(min-width:900px){.bm{padding:20px 22px}.bm .bm-w{display:grid;grid-template-columns:minmax(0,1.15fr) minmax(0,1fr);gap:0 34px;
align-items:start}.bm-c{height:190px}.bm .bm-w h3:first-child{margin-top:14px}}
"""
APP_CSS = (".bm-en{display:none}html[lang=en] .bm-en{display:block}html[lang=en] .bm-hr{display:none}"
           ".bm .bm-vise{margin:8px 0 4px}.bm .bm-vise>summary{padding:8px 0;color:var(--acc)}")
VISE = {"hr": "Više", "en": "More"}

T = {
 "hr": {
  "name": "Bitcoin u minuti", "asof": "podaci od {t}",
  "late": "Podaci kasne: zadnji su od {t}.",
  "hide": "Podaci kasne više od 12 sati (zadnji su od {t}), pa ocjenu ne prikazujemo. Vratit će se sama kad stignu novi.",
  "head": {
   "leverage": ("{w} je Bitcoin skočio, a s njim su rasle i oklade s posuđenim novcem.", "{w} je Bitcoin pao, a oklada s posuđenim novcem bilo je sve više."),
   "closing": ("{w} je Bitcoin skočio, a oklade s posuđenim novcem su se zatvarale.", "{w} je Bitcoin pao, a oklade s posuđenim novcem su se zatvarale."),
   "flat": ("{w} je Bitcoin skočio, a oklade s posuđenim novcem jedva su se promijenile.", "{w} je Bitcoin pao, a oklade s posuđenim novcem jedva su se promijenile."),
   "usual": ("{w} je Bitcoin skočio, a oklade s posuđenim novcem mijenjale su se kao i inače.", "{w} je Bitcoin pao, a oklade s posuđenim novcem mijenjale su se kao i inače."),
   "nodata": ("{w} je Bitcoin skočio.", "{w} je Bitcoin pao."),
   "gone": ("Bitcoin je skočio, pa sve vratio.", "Bitcoin je pao, pa sve nadoknadio."),
   "nearly": ("Bitcoin je skočio, pa gotovo sve vratio.", "Bitcoin je pao, pa gotovo sve nadoknadio."),
   "calm": "Miran dan: Bitcoin se u zadnja 24 sata jedva pomaknuo{x}."},
  "dhead": {
   "leverage": ("U zadnja 24 sata Bitcoin je porastao {x}, a s njim i oklade s posuđenim novcem.", "U zadnja 24 sata Bitcoin je pao {x}, a oklada s posuđenim novcem bilo je sve više."),
   "closing": ("U zadnja 24 sata Bitcoin je porastao {x}, a oklade s posuđenim novcem su se zatvarale.", "U zadnja 24 sata Bitcoin je pao {x}, a oklade s posuđenim novcem su se zatvarale."),
   "flat": ("U zadnja 24 sata Bitcoin je porastao {x}, a oklade s posuđenim novcem jedva su se promijenile.",
            "U zadnja 24 sata Bitcoin je pao {x}, a oklade s posuđenim novcem jedva su se promijenile."),
   "usual": ("U zadnja 24 sata Bitcoin je porastao {x}, a oklade s posuđenim novcem mijenjale su se kao i inače.",
             "U zadnja 24 sata Bitcoin je pao {x}, a oklade s posuđenim novcem mijenjale su se kao i inače."),
   "nodata": ("U zadnja 24 sata Bitcoin je porastao {x}.", "U zadnja 24 sata Bitcoin je pao {x}.")},
  "dline": "{n} {p}, a 24 sata prije toga bio je {p0}.",
  "chg24": "U zadnja 24 sata ukupno: {x}.",
  "days": "Dan po dan", "today": "Danas dosad",
  "days_n": "Dan počinje u {h}, kao na burzama. Mirno znači promjena manja od 1 %.",
  "dw": {"leverage": ("nove oklade",) * 2, "closing": ("oklade se zatvarale",) * 2, "flat": ("oklade gotovo iste",) * 2, "usual": ("oklade kao i inače",) * 2,
         "nodata": ("oklade: ne znamo",) * 2,
         "calm": ("mirno", "skočio pa se vratio", "pao pa se vratio")},
  "day": (("Danas rano ujutro", "Jutros", "Danas popodne", "Večeras"),
          ("Jučer rano ujutro", "Jučer ujutro", "Jučer popodne", "Jučer navečer"),
          ("Prekjučer rano ujutro", "Prekjučer ujutro", "Prekjučer popodne", "Prekjučer navečer")),
  "move": ("Od {a} do {b} cijena je narasla s {p0} na {p1} ({x}). {n} {p}: ", "Od {a} do {b} cijena je pala s {p0} na {p1} ({x}). {n} {p}: "),
  "kept": ("ostalo je oko {k} skoka.", "još je tu oko {k} pada."),
  "kept_all": ("skok je gotovo cijeli ostao.", "pad je gotovo cijeli ostao."),
  "kept_no": ("skok je već nestao.", "pad je već nadoknađen."),
  "now_p": ("Sada je", "U {t} bio je"), "now_w": ("Sada ih je", "Tada ih je bilo"),
  "calm": ("Sada je {p}. U zadnja 24 sata nema ničeg naglog.", "U {t} bio je {p}. U 24 sata prije toga nema ničeg naglog."),
  "start": "početak", "top": "vrh", "bottom": "dno", "now": "sada", "chart": "Cijena Bitcoina u zadnja 24 sata",
  "key": "Kako ljudi to obično gledaju: ✓ dobro, ! oprez, ✕ loše. To nije dokazan znak za dalje.",
  "miss": "Nema podatka", "miss_d": "Ovaj podatak nemamo, pa ga ne pogađamo.",
  "debt": "Oklade s posuđenim novcem",
  "debt_w": {"hot": ("r", "Puno novih"), "leverage": ("y", "Nove stižu"), "closing": ("g", "Zatvaraju se"), "flat": ("g", "Mirno"), "usual": ("g", "Kao i inače"), "cost": ("r", "Skupe"),
             "gone": ("g", "Stizale, pa se zatvarale"), "back": ("y", "Zatvarale se, pa stizale"), "nodata": ("n", "Još brojimo")},
  "debt_t": "{n} {x} nego {w}.", "debt_same": "{n} otprilike jednako kao {w}.",
  "debt_move": ("Za vrijeme skoka promjena je bila {m}. ", "Za vrijeme pada promjena je bila {m}. "),
  "debt_fee": {"one": " Naknada za njih je {f}.", "all": " Naknada za njih na jednoj velikoj burzi je {f}."},
  "who": "Tko pokreće trgovanje",
  "who_w": {1: "Više kupci", -1: "Više prodavači", 0: "Podjednako"},
  "who_t": "Na jednoj velikoj burzi kupci su u to vrijeme pokrenuli {x} trgovanja s okladama, a prodavači {y}. Pokreće ga onaj tko ne želi čekati.",
  "more": "{x} više", "less": "{x} manje",
  "when": ("prije skoka", "prije pada", "dan prije"),
  "fund": {"hot": "visoka", "ok": "obična", "neg": "obrnuta: plaćaju je oni koji se klade na pad"},
  "trend": "Zadnjih 200 dana",
  "tr_up": ("Iznad prosjeka", "Cijena je viša od prosjeka zadnjih 200 dana ({m})."),
  "tr_dn": ("Ispod prosjeka", "Cijena je niža od prosjeka zadnjih 200 dana ({m})."),
  "q": ("Jesu li s ovim skokom stigle nove oklade s posuđenim novcem?", "Jesu li s ovim padom stigle nove oklade s posuđenim novcem?",
        "Jesu li u zadnja 24 sata stigle nove oklade s posuđenim novcem?"),
  "ends": (("Zatvarale se", "manje posuđenog novca"), ("Stizale nove", "više posuđenog novca")),
  "scale": "Slika od zatvaranja do otvaranja oklada u 5 koraka: {x}.", "at": "oznaka je na {n}. koraku", "at0": "bez oznake, nema podatka",
  "bd": {"leverage": ("Da, stizale su nove", "{x} oklada nego {w}"), "closing": ("Ne, oklade su se zatvarale", "{x} oklada nego {w}"),
         "flat": ("Ne, jedva se promijenilo", "promjena je {m}"), "usual": ("Ništa neobično", "{x} oklada nego {w}"), "nodata": ("Ne znamo", "nema podatka o okladama"),
         "wait": ("Još ne znamo", "zasad ih je {x} nego {w}"), "wait0": ("Još ne znamo", "zasad ih je otprilike jednako kao {w}")},
  "bd_then": ("{x} oklada za vrijeme skoka", "{x} oklada za vrijeme pada"),
  "scope": {"one": "Gledamo oklade na jednoj velikoj burzi, ne na cijelom tržištu.", "all": "Gledamo oklade na svim velikim burzama zajedno."},
  "spot_no": "Je li cijenu gurala obična kupnja ili prodaja (spot), iz toga se ne vidi.",
  "mkt": ("Cijelo tržište: u {k} od {n} {w} od {y}. veliki coini rasli su zajedno s Bitcoinom.",
          "Cijelo tržište: u {k} od {n} {w} od {y}. veliki coini pali su zajedno s Bitcoinom.",
          "Cijelo tržište: kad Bitcoin naglo skoči ili padne, veliki coini gotovo uvijek idu s njim ({k} od {n} puta od {y}.)."),
  "mkt_w": (("naglog skoka", "nagla skoka", "naglih skokova"), ("naglog pada", "nagla pada", "naglih padova")),
  "same": "Govore li nove oklade išta o onome što dolazi poslije, još ne znamo. Brojimo ih od {d}",
  "next": "Što bi moglo biti sljedeće",
  "past": {"toss": "Iz prijašnjih {j} ne vidi se kamo dalje: nakon {n} {w} cijena je 7 dana kasnije bila viša u {p} slučajeva, a inače je u {u}.",
           "diff_up": "Nakon sličnih {j} cijena je 7 dana kasnije bila viša nešto češće nego inače, ali to nije sigurno: u {p} od {n} {c}, a inače je u {u}.",
           "diff_dn": "Nakon sličnih {j} cijena je 7 dana kasnije bila viša rjeđe nego inače, ali to nije sigurno: u {p} od {n} {c}, a inače je u {u}."},
  "many": ("skokova", "padova"),
  "like": (("sličnog skoka", "slična skoka", "sličnih skokova"), ("sličnog pada", "slična pada", "sličnih padova")),
  "toss": "gotovo kao bacanje novčića.", "diff_up": "nešto češće nego inače, ali nije sigurno.",
  "diff_dn": "rjeđe nego inače, ali nije sigurno.",
  "more_p": "Što je bilo prije",
  "next_p": ("Budućnost ne znamo, samo smo prebrojili skokove Bitcoina od 3 % ili više unutar pola dana, od {y}. godine.",
             "Budućnost ne znamo, samo smo prebrojili padove Bitcoina od 3 % ili više unutar pola dana, od {y}. godine."),
  "b24": "Viša nakon 24 sata", "b7": "Viša nakon 7 dana",
  "of": "{p} (od {n} {c})", "cases": ("slučaja", "slučaja", "slučajeva"),
  "usual": "Crta pokazuje obično: {a} nakon 24 sata i {b} nakon 7 dana.",
  "few": "Premalo sličnih slučajeva za postotak (samo {n}).", "none": "Usporedba s prijašnjima nije dostupna.",
  "why": {"forming": ("Ovaj skok još ne uspoređujemo s prijašnjima: čekamo da se vidi hoće li se zadržati.",
                      "Ovaj pad još ne uspoređujemo s prijašnjima: čekamo da se vidi hoće li se zadržati."),
          "soon": ("Ovaj skok ne uspoređujemo s prijašnjima: nije prvi u zadnjih nekoliko dana, a brojili smo samo prve.",
                   "Ovaj pad ne uspoređujemo s prijašnjima: nije prvi u zadnjih nekoliko dana, a brojili smo samo prve."),
          "small": ("Ovaj skok ne uspoređujemo s prijašnjima. Njih smo brojili samo kad je cijena na kraju bila barem 3 % viša nego pola dana prije, a ovaj po tome nije među njima.",
                    "Ovaj pad ne uspoređujemo s prijašnjima. Njih smo brojili samo kad je cijena na kraju bila barem 3 % niža nego pola dana prije, a ovaj po tome nije među njima.")},
  "range": "Smjer za običan dan ne znamo. U zadnjih {n} dana cijena se u jednom danu najčešće kretala unutar {x}, to je oko {u}.",
  "range2": "Običan dan: cijena se kreće unutar oko {x}, to je oko {u}.",
  "how": "Kako se ovo čita",
  "how_t": (("Oklade s posuđenim novcem (leverage)", "Netko s 10 $ posudi još 90 $ i kladi se. Već kad se cijena pomakne oko 10 % na krivu stranu, njegovih 10 $ nestane i burza mu zatvori okladu. Brojimo koliko je Bitcoina u svim otvorenim okladama zajedno, ne koliko se ljudi kladi."),
            ("Što znači kad ih je sve više", "U kretanju cijene tada sudjeluje i posuđeni novac. Kad se oklade zatvaraju, tog novca je sve manje. Netko okladu zatvori sam, a nekoga na to prisili burza."),
            ("Obična kupnja (spot)", "Ljudi svojim novcem kupe Bitcoin i zadrže ga. Koliko je toga bilo u jednom skoku, iz oklada se ne vidi."),
            ("Tko pokreće trgovanje", "Svaka trgovina ima kupca i prodavača. Pokrenuo ju je onaj koji nije htio čekati, nego je odmah prihvatio tuđu cijenu. Gledamo samo trgovanje s okladama.")),
  "how_r": "Često se čuje da je skok bez novih oklada čvršći. To još nismo mogli provjeriti.",
  "look": ("Želiš sam pogledati? Na stranici ", " otvori „Open Interest” i „Funding” (oklade i naknada za njih), „Liquidations” (prisilna zatvaranja) i „Spot CVD” (obična kupnja i prodaja)."),
  "src": {"one": "Izvor: Hyperliquid (cijena, oklade i tko trguje).", "all": "Izvori: Hyperliquid (cijena, naknada i tko trguje) i CoinGecko (oklade na svim burzama)."},
  "nfa": "Nije financijski savjet."},
 "en": {
  "name": "Bitcoin in a minute", "asof": "data: {t}",
  "late": "The data is late: the newest is from {t}.",
  "hide": "The data is more than 12 hours late (the newest is from {t}), so we show no verdict. It comes back by itself with new data.",
  "head": {
   "leverage": ("{w} Bitcoin jumped, and bets with borrowed money grew with it.", "{w} Bitcoin fell, while there were more and more bets with borrowed money."),
   "closing": ("{w} Bitcoin jumped, while bets with borrowed money were being closed.", "{w} Bitcoin fell, while bets with borrowed money were being closed."),
   "flat": ("{w} Bitcoin jumped, while bets with borrowed money hardly changed.", "{w} Bitcoin fell, while bets with borrowed money hardly changed."),
   "usual": ("{w} Bitcoin jumped, while bets with borrowed money changed as they usually do.", "{w} Bitcoin fell, while bets with borrowed money changed as they usually do."),
   "nodata": ("{w} Bitcoin jumped.", "{w} Bitcoin fell."),
   "gone": ("Bitcoin jumped, then gave it all back.", "Bitcoin fell, then made it all back."),
   "nearly": ("Bitcoin jumped, then gave almost all of it back.", "Bitcoin fell, then made almost all of it back."),
   "calm": "A calm day: Bitcoin hardly moved in the last 24 hours{x}."},
  "dhead": {
   "leverage": ("In the last 24 hours Bitcoin rose {x}, and bets with borrowed money grew with it.", "In the last 24 hours Bitcoin fell {x}, while there were more and more bets with borrowed money."),
   "closing": ("In the last 24 hours Bitcoin rose {x}, while bets with borrowed money were being closed.", "In the last 24 hours Bitcoin fell {x}, while bets with borrowed money were being closed."),
   "flat": ("In the last 24 hours Bitcoin rose {x}, while bets with borrowed money hardly changed.",
            "In the last 24 hours Bitcoin fell {x}, while bets with borrowed money hardly changed."),
   "usual": ("In the last 24 hours Bitcoin rose {x}, while bets with borrowed money changed as they usually do.",
             "In the last 24 hours Bitcoin fell {x}, while bets with borrowed money changed as they usually do."),
   "nodata": ("In the last 24 hours Bitcoin rose {x}.", "In the last 24 hours Bitcoin fell {x}.")},
  "dline": "{n} {p}, and 24 hours earlier it was {p0}.",
  "chg24": "Over the last 24 hours in all: {x}.",
  "days": "Day by day", "today": "Today so far",
  "days_n": "A day starts at {h}, as on the exchanges. Calm means a change of less than 1%.",
  "dw": {"leverage": ("new bets",) * 2, "closing": ("bets being closed",) * 2, "flat": ("bets as before",) * 2, "usual": ("bets as usual",) * 2,
         "nodata": ("bets: not known",) * 2,
         "calm": ("calm", "jumped and came back", "fell and came back")},
  "day": (("Early this morning", "This morning", "This afternoon", "This evening"),
          ("Early yesterday", "Yesterday morning", "Yesterday afternoon", "Yesterday evening"),
          ("Early two days ago", "Two days ago, in the morning,", "Two days ago, in the afternoon,", "Two days ago, in the evening,")),
  "move": ("From {a} to {b} the price rose from {p0} to {p1} ({x}). {n} {p}: ", "From {a} to {b} the price fell from {p0} to {p1} ({x}). {n} {p}: "),
  "kept": ("about {k} of the jump is still there.", "about {k} of the fall is still there."),
  "kept_all": ("almost all of the jump is still there.", "almost all of the fall is still there."),
  "kept_no": ("the jump is already gone.", "the fall is already made up."),
  "now_p": ("Now it is", "At {t} it was"), "now_w": ("Now there are", "At that time there were"),
  "calm": ("Now it is {p}. Nothing sudden in the last 24 hours.", "At {t} it was {p}. Nothing sudden in the 24 hours before that."),
  "start": "start", "top": "top", "bottom": "bottom", "now": "now", "chart": "Bitcoin's price over the last 24 hours",
  "key": "How people usually see it: ✓ good, ! careful, ✕ bad. Not a proven signal for what comes next.",
  "miss": "No data", "miss_d": "We do not have this reading, so we do not guess it.",
  "debt": "Bets with borrowed money",
  "debt_w": {"hot": ("r", "Many new"), "leverage": ("y", "New ones come"), "closing": ("g", "Being closed"), "flat": ("g", "Calm"), "usual": ("g", "As usual"), "cost": ("r", "Expensive"),
             "gone": ("g", "Came, then were closed"), "back": ("y", "Closed, then new ones came"), "nodata": ("n", "Still counting")},
  "debt_t": "{n} {x} than {w}.", "debt_same": "{n} about as many as {w}.",
  "debt_move": ("During the jump the change was {m}. ", "During the fall the change was {m}. "),
  "debt_fee": {"one": " The fee for holding them is {f}.", "all": " On one large exchange the fee for holding them is {f}."},
  "who": "Who starts the trading",
  "who_w": {1: "More buyers", -1: "More sellers", 0: "About even"},
  "who_t": "On one large exchange buyers started {x} of the trading in these bets in that time, and sellers {y}. The one who does not want to wait starts it.",
  "more": "{x} more", "less": "{x} fewer",
  "when": ("before the jump", "before the fall", "a day earlier"),
  "fund": {"hot": "high", "ok": "normal", "neg": "reversed: those betting on a fall pay it"},
  "trend": "Last 200 days",
  "tr_up": ("Above average", "The price is higher than its average of the last 200 days ({m})."),
  "tr_dn": ("Below average", "The price is lower than its average of the last 200 days ({m})."),
  "q": ("Did new bets with borrowed money come with this jump?", "Did new bets with borrowed money come with this fall?",
        "Did new bets with borrowed money come in the last 24 hours?"),
  "ends": (("Being closed", "less borrowed money"), ("New ones came", "more borrowed money")),
  "scale": "A picture from bets being closed to new bets in 5 steps: {x}.", "at": "the marker is on step {n}", "at0": "no marker, there is no data",
  "bd": {"leverage": ("Yes, new ones came", "{x} bets than {w}"), "closing": ("No, bets were being closed", "{x} bets than {w}"),
         "flat": ("No, they hardly changed", "a change of {m}"), "usual": ("Nothing unusual", "{x} bets than {w}"), "nodata": ("We do not know", "there is no data on the bets"),
         "wait": ("We do not know yet", "so far {x} than {w}"), "wait0": ("We do not know yet", "so far about as many as {w}")},
  "bd_then": ("{x} bets during the jump", "{x} bets during the fall"),
  "scope": {"one": "We look at the bets on one large exchange, not on the whole market.", "all": "We look at the bets on all the large exchanges together."},
  "spot_no": "Whether ordinary buying or selling (spot) pushed the price does not show from this.",
  "mkt": ("The whole market: in {k} of {n} {w} since {y} the big coins rose together with Bitcoin.",
          "The whole market: in {k} of {n} {w} since {y} the big coins fell together with Bitcoin.",
          "The whole market: when Bitcoin suddenly jumps or falls, the big coins almost always go with it ({k} of {n} times since {y})."),
  "mkt_w": (("sudden jump", "sudden jumps", "sudden jumps"), ("sudden fall", "sudden falls", "sudden falls")),
  "same": "Whether new bets tell anything about what comes next, we do not know yet. We have counted them since {d}.",
  "next": "What could be next",
  "past": {"toss": "Past {j} do not show where it goes next: after {n} {w} the price was higher 7 days later in {p} of cases, and usually it is in {u}.",
           "diff_up": "After similar {j} the price was higher 7 days later somewhat more often than usual, but that is not certain: in {p} of {n} {c}, and usually in {u}.",
           "diff_dn": "After similar {j} the price was higher 7 days later less often than usual, but that is not certain: in {p} of {n} {c}, and usually in {u}."},
  "many": ("jumps", "falls"),
  "like": (("similar jump", "similar jumps", "similar jumps"), ("similar fall", "similar falls", "similar falls")),
  "toss": "almost a coin toss.", "diff_up": "somewhat more often than usual, but not certain.",
  "diff_dn": "less often than usual, but not certain.",
  "more_p": "Past cases",
  "next_p": ("We do not know the future, we only counted Bitcoin's jumps of 3% or more within half a day since {y}.",
             "We do not know the future, we only counted Bitcoin's falls of 3% or more within half a day since {y}."),
  "b24": "Higher after 24 hours", "b7": "Higher after 7 days",
  "of": "{p} (of {n} {c})", "cases": ("case", "cases", "cases"),
  "usual": "The mark shows the usual: {a} after 24 hours and {b} after 7 days.",
  "few": "Too few similar cases for a share (only {n}).", "none": "A comparison with past ones is not available.",
  "why": {"forming": ("We do not compare this jump with past ones yet: we wait to see whether it holds.",
                      "We do not compare this fall with past ones yet: we wait to see whether it holds."),
          "soon": ("We do not compare this jump with past ones: it is not the first in the last few days, and we counted only first ones.",
                   "We do not compare this fall with past ones: it is not the first in the last few days, and we counted only first ones."),
          "small": ("We do not compare this jump with past ones. We counted those only when the price ended at least 3% higher than half a day before, and by that measure this one is not among them.",
                    "We do not compare this fall with past ones. We counted those only when the price ended at least 3% lower than half a day before, and by that measure this one is not among them.")},
  "range": "On an ordinary day we do not know the direction. Over the last {n} days the price typically moved within {x} in a day, which is about {u}.",
  "range2": "An ordinary day: the price moves within about {x}, which is about {u}.",
  "how": "How to read this",
  "how_t": (("Bets with borrowed money (leverage)", "Someone with $10 borrows another $90 and bets. Once the price goes about 10% the wrong way, their $10 is gone and the exchange closes the bet. We count how much Bitcoin is in all the open bets together, not how many people bet."),
            ("What it means when there are more of them", "Borrowed money then takes part in the move of the price. When bets are closed there is less of that money. Some people close a bet themselves, others are forced to by the exchange."),
            ("Ordinary buying (spot)", "People buy Bitcoin with their own money and keep it. How much of that there was in one jump does not show from the bets."),
            ("Who starts the trading", "Every trade has a buyer and a seller. The one who did not want to wait and took the other's price at once started it. We look only at the trading in bets.")),
  "how_r": "People often say that a jump without new bets is firmer. We have not been able to check that yet.",
  "look": ("Want to look yourself? On ", " open “Open Interest” and “Funding” (the bets and their fee), “Liquidations” (forced closings) and “Spot CVD” (ordinary buying and selling)."),
  "src": {"one": "Source: Hyperliquid (price, bets and who trades).", "all": "Sources: Hyperliquid (price, fee and who trades) and CoinGecko (bets on all exchanges)."},
  "nfa": "Not financial advice."},
}

# 29.12.: in the new look (ui/ekran.py) this card stands under the sentence of the day, which tells of yesterday or of the last 24 hours. The two can speak of opposite moves,
# so here the card says which one it means, and what the 24 hours were when they went the other way
NOVI = {
 "hr": {"q": ("Od {a} do {b} Bitcoin je skočio {x}. Jesu li s tim skokom stigle nove oklade s posuđenim novcem?", "Od {a} do {b} Bitcoin je pao {x}. Jesu li s tim padom stigle nove oklade s posuđenim novcem?"),
        "gone": ("{w} je Bitcoin skočio, pa sve vratio.", "{w} je Bitcoin pao, pa sve nadoknadio."),
        "nearly": ("{w} je Bitcoin skočio, pa gotovo sve vratio.", "{w} je Bitcoin pao, pa gotovo sve nadoknadio."),
        "ipak": (" U zadnja 24 sata pao je {x}.", " U zadnja 24 sata porastao je {x}.")},
 "en": {"q": ("From {a} to {b} Bitcoin jumped {x}. Did new bets with borrowed money come with that jump?", "From {a} to {b} Bitcoin fell {x}. Did new bets with borrowed money come with that fall?"),
        "gone": ("{w} Bitcoin jumped, then gave it all back.", "{w} Bitcoin fell, then made it all back."),
        "nearly": ("{w} Bitcoin jumped, then gave almost all of it back.", "{w} Bitcoin fell, then made almost all of it back."),
        "ipak": (" Over the last 24 hours it fell {x}.", " Over the last 24 hours it rose {x}.")}}


def _local(ts, lang):
    d = dt.datetime.fromtimestamp(ts, dt.timezone.utc)
    if lang != "hr":
        return d
    try:
        from zoneinfo import ZoneInfo
        return d.astimezone(ZoneInfo("Europe/Zagreb"))
    except Exception:  # noqa: BLE001 - no zone data on the machine: winter time is closer than nothing
        return d + dt.timedelta(hours=1)


def when(ts, lang, day=True):
    """"22.12. u 21:00" in Zagreb / "Dec 22, 20:00 UTC"."""
    d = _local(ts, lang)
    if lang == "hr":
        return (f"{d.day}.{d.month}. u " if day else "") + f"{d:%H:%M}"
    return (f"{d:%b} {d.day}, " if day else "") + f"{d:%H:%M} UTC"


def daypart(ts, now, t, lang):
    """"Jučer navečer" / "Yesterday evening"."""
    d = _local(ts, lang)
    back = (_local(now, lang).date() - d.date()).days
    return t["day"][min(max(back, 0), 2)][0 if d.hour < 5 else 1 if d.hour < 12 else 2 if d.hour < 18 else 3]


def plural(n, forms, lang):
    """1 / 2-4 / the rest in Croatian (21 as 1, 11-14 as the rest); in English 1 / the rest."""
    if lang != "hr":
        return forms[0 if n == 1 else 2]
    a, b = n % 10, n % 100
    return forms[0 if a == 1 and b != 11 else 1 if 2 <= a <= 4 and not 12 <= b <= 14 else 2]


def share(x, lang):
    return pct(x, lang, 0, signed=False)


def wilson(k, n, z=1.96):
    p, a = k / n, z * z / n
    m = (p + a / 2) / (1 + a)
    w = z * math.sqrt(p * (1 - p) / n + a / (4 * n)) / (1 + a)
    return m - w, m + w


def chart(d, t, lang, late=False):
    """The 36 h price line with the move shaded and three labelled points (start, extreme, now)."""
    mv, ts = d.get("mv"), d["ts"]
    pts = {min(h + 3600, ts): c for h, c in d["pts"]}
    pts.setdefault(d["pts"][0][0], d["pts"][0][1])
    marks = []
    if mv:
        x1 = min(mv["t1"] + 1800, (mv["t1"] + ts) // 2, ts - 1)          # inside its hour; in the hour that still runs before "now"
        pts[mv["t0"]], pts[x1] = mv["p0"], mv["p1"]
        marks = [(mv["t0"], mv["p0"], t["start"], mv["sign"] > 0), (x1, mv["p1"], t["top" if mv["sign"] > 0 else "bottom"],
                                                                     mv["sign"] < 0)]
    pts[ts] = d["price"]          # "now" is the price the text says, whatever else fell on that minute
    pts = sorted(pts.items())
    marks.append((pts[-1][0], pts[-1][1], when(ts, lang, day=False) if late else t["now"], not mv or mv["sign"] > 0))
    a, b = pts[0][0], pts[-1][0]
    lo, hi = min(p for _t, p in pts), max(p for _t, p in pts)
    span = max(hi - lo, FLAT * hi)      # a calm day must look calm: a small range never fills the height
    top = (hi + lo + span) / 2

    def x(v):
        return 100 * (v - a) / ((b - a) or 1)

    def y(v):   # room for the labels above and below the line
        return 24 + 48 * (top - v) / span
    line = " ".join(f"{x(q):.2f},{y(p):.2f}" for q, p in pts)
    zone = (f"<rect class=z x='{x(mv['t0']):.2f}' y=0 width='{max(x(marks[1][0]) - x(mv['t0']), .8):.2f}' height=100 />" if mv else "")
    step = 100 / max(1, len(pts))
    hit = "".join(f"<rect class=h x='{max(0, x(q) - step / 2):.2f}' y=0 width='{step:.2f}' height=100>"
                  f"<title>{esc(when(q, lang))}: {esc(price(p, lang))}</title></rect>" for q, p in pts)
    lab = ""
    for q, p, w, under in marks:
        px = x(q)
        side = (f"right:{100 - px:.1f}%;text-align:right" if px > 80 else f"left:{px:.1f}%" if px < 12
                else f"left:{px:.1f}%;transform:translateX(-50%);text-align:center")
        if w == t["start"] and px >= 25:     # the start's label stays left of the move, clear of the line; a move of the last hours leaves the corner to "now", which stands as high
            side = f"right:{max(100 - px, 24 if abs(y(p) - y(marks[-1][1])) < 28 else 0):.1f}%;text-align:right"
        vert = f"top:calc({y(p):.1f}% + 9px)" if under else f"bottom:calc({100 - y(p):.1f}% + 9px)"
        lab += (f"<i style='left:{px:.1f}%;top:{y(p):.1f}%'></i><span style='{side};{vert}'>"
                f"<small>{esc(w)}</small>{esc(price(p, lang))}</span>")
    return (f"<div class=bm-c role=img aria-label='{esc(t['chart'])}'><svg viewBox='0 0 100 100' preserveAspectRatio=none>{zone}"
            f"<polyline class=l points='{line}' vector-effect=non-scaling-stroke />{hit}</svg>{lab}</div>"
            f"<div class=bm-x><span>{esc(when(a, lang))}</span><span>{esc(when(b, lang))}</span></div>")


SAME = 0.005           # a change smaller than this is "about the same" in every sentence


def _more(v, t, lang):
    """"3,0 % više" / "3.0% fewer"."""
    return t["more" if v > 0 else "less"].format(x=pct(abs(v), lang, 1, signed=False))


def _moved_on(b, i):
    """Have the open bets changed since the end of the move that is told? Then its number is no longer today's, and the text says which is which."""
    v, c = b["now"], b["chg"]
    return i < 2 and c is not None and (abs(v - c) >= .01 or abs(v) < SAME <= abs(c))


def _debt(b, fu, t, lang, i, late, scope="one"):
    """The row of the open bets: now against before the move, the change during it when the two differ, and the fee (always read on one exchange). The word follows the
    sentence: new bets that are gone again are not "many new"."""
    from makrosit import btcminuta as B
    v, c, k = b["now"], b["chg"], b["kind"]
    f = None if fu is None else "hot" if fu >= B.FUND_HOT else "neg" if fu <= B.FUND_NEG else "ok"
    say = t["debt_same" if abs(v) < SAME else "debt_t"].format(n=t["now_w"][late], x=_more(v, t, lang), w=t["when"][i])
    if _moved_on(b, i):
        say = t["debt_move"][i].format(m=pct(c, lang, 1)) + say
    if k == "leverage":
        k = "gone" if v < SAME else "hot" if c >= B.MUCH * b["lim"] else k
    elif k == "closing" and v > -SAME:
        k = "back"
    if k in ("flat", "usual", "closing", "gone") and f == "hot":
        k = "cost"
    tone, word = t["debt_w"][k]
    return tone, t["debt"], word, say + (t["debt_fee"][scope].format(f=t["fund"][f]) if f else "")


def signs(d, t, lang, late=False, novi=False):
    """[(tone, label, word, sentence)], tone g / y / r / n (no data); novi: only what there is."""
    mv = d.get("mv")
    i = 2 if not mv else 0 if mv["sign"] > 0 else 1
    out = [_debt(d["bets"], d.get("fund"), t, lang, i, late, d.get("scope") or "one") if d.get("bets") else ("n", t["debt"], t["miss"], t["miss_d"])]
    w = d.get("who")
    if w:              # the row begins when we have listened long enough; before that nothing is missing
        x = round(w["buyers"], 2)
        out.append(("y" if w["side"] < 0 else "g", t["who"], t["who_w"][w["side"]], t["who_t"].format(x=share(x, lang), y=share(1 - x, lang))))
    m = d.get("ma200")
    if m:
        up = d["price"] >= m
        x = t["tr_up" if up else "tr_dn"]
        out.append(("g" if up else "r", t["trend"], x[0], x[1].format(m=price(m, lang))))
    else:
        out.append(("n", t["trend"], t["miss"], t["miss_d"]))
    return [r for r in out if r[3] != t["miss_d"]] if novi else out


def _bar(label, k, n, usual, t, lang):
    return (f"<div class=bm-b><div class=t><span>{esc(label)}</span><b>{esc(t['of'].format(p=share(k / n, lang), n=n, c=plural(n, t['cases'], lang)))}</b></div>"
            f"<div class=bm-tr><i style='width:{100 * k / n:.1f}%'></i>"
            f"<u style='left:{100 * usual:.1f}%'></u></div></div>")


def _than_usual(k, n, us):
    lo, hi = wilson(k, n)
    return "diff_up" if lo > us else "diff_dn" if hi < us else "toss"


_SVG = {"s": "<circle cx=12 cy=12 r=9 /><path d='M12 7v10M9 9.5c0-3 6-3 6 0 0 2.5-6 2.5-6 5 0 3 6 3 6 0'/>",      # a coin
        "l": "<path d='M3 17 21 8M12 12.5 8.5 21h7z'/><path d='M2.500 11.500h5v3.500h-5z'/>",                        # a lever
        "b": "<circle cx=9 cy=12 r=6 /><circle cx=15 cy=12 r=6 />",
        "f": "<path d='M4 12a8 8 0 0 1 14-5l2 2M20 4v5h-5M20 12a8 8 0 0 1-14 5l-2-2M4 20v-5h5'/>",
        "c": "<path d='M2 9c3-3 5-3 8 0s5 3 8 0l4-2M2 16c3-3 5-3 8 0s5 3 8 0l4-2'/>",
        "n": "<path d='M8.500 9a3.500 3.500 0 1 1 5 3.200c-1 .5-1.500 1.200-1.500 2.300M12 18.500v.01'/>"}


TON = {"leverage": "l", "closing": "s", "flat": "b", "usual": "b"}
ZNAK = {"leverage": "l", "closing": "f", "flat": "c", "usual": "c"}


def _vrsta(r, d):
    """The word of one day. A report stored by the code before 28.12. (no "bets") meant something else by the same names."""
    return r["kind"] if r["kind"] == "calm" or r["kind"] in TON and "bets" in d else "nodata"


def _odjek(mv, d, lang):
    """The hours of a sudden move, as the card writes them: ("3.12. u 14:00", "18:00") / ("Dec 3, 13:00", "17:00 UTC"); the end has its date when that is another day."""
    end = min(mv["t1"] + 3600, d["ts"])
    return when(mv["t0"], lang).removesuffix(" UTC"), when(end, lang, day=_local(mv["t0"], lang).date() != _local(end, lang).date())


def label_html(d, t, lang, novi=False):
    """The answer to "did new bets with borrowed money come with it?": the badge (icon + word) and the five steps with the marker. novi: with the move it is about, and ""
    while nothing is known of the bets."""
    from makrosit import btcminuta as B
    g, mv, b = B.sign_of(d), d.get("mv"), d.get("bets") or {}
    i = 2 if not mv else 0 if g > 0 else 1
    step, word = B.scale(d)
    v = b["chg"] if step else b.get("now")
    if not step and v is not None:         # counted, but too early for a word
        word = "wait0" if abs(v) < SAME else "wait"
    head, sub = t["bd"][word]
    if word in ("leverage", "closing", "usual") and _moved_on(b, i):          # "more than before the jump" would be read as today's number
        sub = t["bd_then"][i]
    sub = sub.format(x=_more(v or 0, t, lang), m=pct(v or 0, lang, 1), w=t["when"][i])
    alt = t["scale"].format(x=t["at"].format(n=step) if step else t["at0"])
    (a, a2), (z, z2) = t["ends"]
    counted = word != "nodata"              # without a count there is nothing the line could speak about
    if novi and not counted:
        return ""
    q = t["q"][i]
    if novi and mv:
        a0, b0 = _odjek(mv, d, lang)
        q = NOVI[lang]["q"][i].format(a=a0, b=b0, x=pct(abs(mv["pct"]), lang, 1, signed=False))
    foot = " ".join(([t["scope"][d.get("scope") or "one"]] if counted else []) + ([t["spot_no"]] if counted and g else []))
    return (f"<div class='bm-q k-{TON.get(word, 'n')}'><div><p class=q>{esc(q)}</p><p class=bd><svg viewBox='0 0 24 24' aria-hidden=true>{_SVG[ZNAK.get(word, 'n')]}</svg>"
            f"<span>{esc(head)}<small>{esc(sub)}</small></span></p></div>"
            f"<div class=bm-sc role=img aria-label='{esc(alt)}'><div class=st>" + "".join(f"<i{' class=on' if n == step else ''}></i>" for n in range(1, 6))
            + f"</div><div class=en><span><b>{esc(a)}</b>{esc(a2)}</span><span><b>{esc(z)}</b>{esc(z2)}</span></div></div>"
            + (f"<p class=bm-o>{esc(foot)}</p>" if foot else "") + "</div>")


def market_line(d, t, lang):
    """How the big coins moved together with Bitcoin in such moves."""
    from makrosit import btcminuta as B
    v, mv = B.vrste(d.get("_mjesto")), d.get("mv")
    if not v:
        return ""
    w = [v["up"]["with"], v["down"]["with"]]
    i = 2 if not mv else 0 if mv["sign"] > 0 else 1
    k, n = w[i] if mv else (w[0][0] + w[1][0], w[0][1] + w[1][1])
    head, _c, rest = t["mkt"][i].format(k=k, n=n, y=v["from"][:4], w=plural(n, t["mkt_w"][i % 2], lang)).partition(":")
    return f"<p class=bm-mk><b>{esc(head)}:</b>{esc(rest)}</p>"


def next_html(d, t, lang):
    """(the open line about the past, the folded numbers behind it)."""
    from makrosit.btcminuta import HIST_MIN
    out = f"<h3>{t['next']}</h3>"
    u = num(round(d["range"] * d["price"], -2), lang)
    rng = dict(n=d["range_n"], x=pct(d["range"], lang, 1, signed=False), u=f"{u} $" if lang == "hr" else f"${u}")
    x, mv = d.get("hist"), d.get("mv")
    if not mv:
        return out + f"<p>{esc(t['range'].format(**rng))}</p>", ""
    i = 0 if mv["sign"] > 0 else 1
    say = f"<p>{esc(t['same'].format(d=when(d['since'], lang).split(' u ' if lang == 'hr' else ',')[0]))}</p>" if d.get("since") else ""
    if not x or x["n"] < HIST_MIN:
        w = t["why"][d["why"]][i] if d.get("why") in t["why"] else t["few"].format(n=x["n"]) if x else t["none"]
        return out + f"<p>{esc(w)} {esc(t['range2'].format(**rng))}</p>{say}", ""
    n, us = x["n"], x["usual"]
    s7, s24 = _than_usual(x["up7"], n, us["up7"]), _than_usual(x["up24"], n, us["up24"])
    out += (f"<p>{esc(t['past'][s7].format(n=n, w=plural(n, t['like'][i], lang), c=plural(n, t['cases'], lang), j=t['many'][i], p=share(x['up7'] / n, lang), u=share(us['up7'], lang)))}"
            f"</p>{say}")
    return out, (f"<details><summary>{esc(t['more_p'])}</summary><p>{esc(t['next_p'][i].format(y=x['from']))}</p>"
                 + _bar(t["b24"], x["up24"], n, us["up24"], t, lang) + _bar(t["b7"], x["up7"], n, us["up7"], t, lang)
                 + f"<p class=bm-m>{esc(t['usual'].format(a=share(us['up24'], lang), b=share(us['up7'], lang)))}</p>"
                 + (f"<p>{esc(t['b24'])}: {esc(t[s24])}</p>" if s24 != s7 else "") + "</details>")


def days_html(d, t, lang, now, novi=False):
    """The last week day by day: the change and what carried it (novi: nothing where that is not known). "" for a report from before 24.12."""
    if not d.get("days"):
        return ""
    li = ""
    for r in d["days"]:
        c = r["chg"]
        k = _vrsta(r, d)
        w = t["dw"][k][r["turn"] if k == "calm" else 0 if r["sign"] > 0 else 1]
        tone = TON.get(k, "n")
        day = _utc_day(r["t"], lang)
        li += (f"<li class=k-{tone}><span class=d>{esc(t['today'] if r['part'] and now // 86400 == r['t'] // 86400 else day)}</span>"
               f"<b class={'up' if r['sign'] > 0 else 'dn' if r['sign'] < 0 else 'ca'}>{esc(pct(c, lang, 1))}</b>"
               + ("" if novi and k == "nodata" else f"<span class=w>{esc(w)}</span>") + "</li>")
    note = t["days_n"].format(h=when(d["days"][0]["t"], lang, day=False))
    return f"<h3>{t['days']}</h3><ul class=bm-d>{li}</ul><p class=bm-m>{esc(note)}</p>"


def _utc_day(ts, lang):
    x = dt.datetime.fromtimestamp(ts, dt.timezone.utc)
    return f"{DOW[x.weekday()]} {x.day}.{x.month}." if lang == "hr" else f"{x:%a, %b} {x.day}"


def how_html(t, app=False, scope="one"):
    """app: the card of the application, which never names where the numbers come from (26.12.)."""
    a, b = t["look"]
    return (f"<details><summary>{t['how']}</summary>"
            + "".join(f"<p><b>{esc(h)}.</b> {esc(x)}</p>" for h, x in t["how_t"]) + f"<p>{esc(t['how_r'])}</p>"
            f"<p>{esc(a)}<a href='{GLASS}' target=_blank rel='noopener nofollow'>Coinglass</a>{esc(b)}</p>"
            + ("" if app else f"<p class=bm-m>{esc(t['src'][scope])}</p>") + "</details>")


def head_text(d, t, lang, now, novi=False):
    from makrosit import btcminuta as B
    mv, kind = d.get("mv"), B.scale(d)[1]          # the same reading as in the box above it
    if not mv:
        g, dy = B.sign_of(d), d.get("day")
        if not g:
            return t["head"]["calm"].format(x=f" ({pct(dy['chg'], lang, 1)})" if dy else "")
        return t["dhead"][kind][0 if g > 0 else 1].format(x=pct(abs(dy["chg"]), lang, 1, signed=False))
    i, w = 0 if mv["sign"] > 0 else 1, daypart(mv["t0"], now, t, lang)
    x = pct(abs(d.get("chg24") or 0), lang, 1, signed=False)
    ipak = NOVI[lang]["ipak"][i].format(x=x) if novi and (d.get("chg24") or 0) * mv["sign"] < 0 and x != pct(0, lang, 1, signed=False) else ""
    if mv["kept"] <= B.GONE:           # the present first: the move is no longer there
        k = "gone" if mv["kept"] <= .02 else "nearly"
        return (NOVI[lang][k][i].format(w=w) if novi else t["head"][k][i]) + ipak
    return t["head"][kind][i].format(w=w) + ipak


def card(lang, d, now=None, hid="", after="", kratko=False, novi=False):
    """The card in one language, "" without a report. hid: attributes of its heading (id on the public page); after: ready
    HTML under the answer to "spot or leverage?" (the app's conclusion), left out with the verdict when the data is too old.
    kratko (25.12., /pregled): open are the answer, the conclusion, one sentence and the chart; all the rest of the same card
    is folded behind "Više". The public page keeps the whole card open. novi: as novi_html() wants it."""
    if not d or not d.get("ts"):
        return ""
    now = now or time.time()
    t = T[lang]
    at, age = when(d["ts"], lang), now - d["ts"]
    late = age > LATE               # then nothing is called "now"
    top = f"<div class=bm-k><h2{hid}>{t['name']}</h2><span>{esc(t['asof'].format(t=at))}</span></div>"
    if age > HIDE:
        return f"{top}<p class=bm-late>{esc(t['hide'].format(t=at))}</p>{how_html(t, kratko)}<p class=bm-m>{t['nfa']}</p>"
    mv, clock, p = d.get("mv"), when(d["ts"], lang, day=False), price(d["price"], lang)
    if mv:
        i = 0 if mv["sign"] > 0 else 1
        k, end = mv["kept"], min(mv["t1"] + 3600, d["ts"])
        same = _local(mv["t0"], lang).date() == _local(end, lang).date()
        line = t["move"][i].format(a=when(mv["t0"], lang), b=when(end, lang, day=not same), p0=price(mv["p0"], lang),
                                   p1=price(mv["p1"], lang), x=pct(mv["pct"], lang), n=t["now_p"][late].format(t=clock), p=p)
        line += t["kept_no" if k <= .02 else "kept_all" if k >= .97 else "kept"][i].format(k=share(k, lang))
        if d.get("chg24") is not None:
            line += " " + t["chg24"].format(x=pct(d["chg24"], lang, 1))
    else:
        dy = d.get("day")
        line = (t["dline"].format(n=t["now_p"][late].format(t=clock), p=p, p0=price(dy["p0"], lang)) if dy else
                t["calm"][late].format(p=p, t=clock))
    rows = "".join(f"<li><details><summary><span class='i {c}' aria-hidden=true>{ICON[c]}</span><span class=t><span>{esc(lb)}</span>"
                   f"<b>{esc(w)}</b></span></summary><p>{esc(x)}</p></details></li>" for c, lb, w, x in signs(d, t, lang, late, novi))
    v, dot, v2 = head_text(d, t, lang, now, novi).partition(". ")      # the reason big, what helped it smaller
    v += dot.strip()
    past, fold = next_html(d, t, lang)
    if kratko:
        uz = f"<p class=bm-v2>{esc(v2)}</p>" if v2 else ""
        return (top + (f"<p class=bm-late>{esc(t['late'].format(t=at))}</p>" if late else "") + label_html(d, t, lang, novi) + after
                + f"<p class=bm-v>{esc(v)}</p>{uz if novi else ''}{chart(d, t, lang, late)}<details class=bm-vise><summary>{esc(VISE[lang])}</summary>"
                + ("" if novi else uz) + f"<p>{esc(line)}</p>{days_html(d, t, lang, now, novi)}{market_line(d, t, lang)}"
                  f"<div class=bm-w><div><ul class=bm-s>{rows}</ul><p class='bm-m bm-key'>{esc(t['key'])}</p></div>"
                  f"<div>{past}<div class=bm-f>{fold}{how_html(t, True)}</div></div></div></details><p class=bm-m>{t['nfa']}</p>"
                ).replace(" %", "\u00a0%").replace(" $", "\u00a0$")
    return (top + (f"<p class=bm-late>{esc(t['late'].format(t=at))}</p>" if late else "")
            + label_html(d, t, lang) + after
            + f"<p class=bm-v>{esc(v)}</p>{f'<p class=bm-v2>{esc(v2)}</p>' if v2 else ''}<p>{esc(line)}</p>{days_html(d, t, lang, now)}{market_line(d, t, lang)}<div class=bm-w><div>{chart(d, t, lang, late)}"
              f"<ul class=bm-s>{rows}</ul><p class='bm-m bm-key'>{esc(t['key'])}</p></div>"
              f"<div>{past}<div class=bm-f>{fold}{how_html(t, scope=d.get('scope') or 'one')}</div></div></div><p class=bm-m>{t['nfa']}</p>{_oznaka(d, lang)}"
            ).replace(" %", "\u00a0%").replace(" $", "\u00a0$")


def _oznaka(d, lang):
    """The licence credit, only while the bets are read on every exchange (makrosit/oklade.src_cg_perp)."""
    if (d or {}).get("scope") != "all":
        return ""
    from ui.makrosit import cg_credit
    return cg_credit(lang)


def spot_html(lang, d, now=None, novi=False):
    """Only the answer to "did new bets come with it?" (/trziste); "" without a report or once it is too old for a verdict."""
    now = now or time.time()
    if not d or not d.get("ts") or now - d["ts"] > HIDE:
        return ""
    t = T[lang]
    late = f"<p class=bm-late>{esc(t['late'].format(t=when(d['ts'], lang)))}</p>" if now - d["ts"] > LATE else ""
    # the credit stands here too: whether another block of the page brings one depends on the words of izvori.json, and ui/makrosit.bez_izvora leaves one of two
    odgovor = label_html(d, t, lang, novi)
    return (late + odgovor + _oznaka(d, lang)).replace(" %", "\u00a0%").replace(" $", "\u00a0$") if odgovor else ""


KARTICE = re.compile(r"""<section class=(?:"bm bm-(?:hr|en)"|'bm sd-s').*?</section>""", re.S)


def novi_html(html, lang, now=None):
    """29.12.: the finished page of a reader of the new look (ui/ekran.py) with this card drawn again for him, from the newest report, in the words of NOVI: on /pregled the
    whole card, on Sada the answer alone. A page without the card stays as it is."""
    m = KARTICE.search(html)
    if not m:
        return html
    from makrosit import btcminuta as B
    d, sada = B.load(mjesto="app"), m[0].startswith("<section class='")
    x = spot_html(lang, d, now, True) if sada else card(lang, d, now, " class=nosec", kratko=True, novi=True)
    if x and sada and (cg := _oznaka(d, lang)) and cg in KARTICE.sub("", html):       # another block of the page has the credit already, and it stands once
        x = x.replace(cg, "")
    nova = iter([(f"<section class='bm sd-s'>{x}</section>" if sada else f'<section class="bm bm-{lang}" lang={lang} translate=no>{x}</section>') if x else ""])
    return KARTICE.sub(lambda _m: next(nova, ""), html)                                # the copy of the other language goes


def public_html(lang, d=None, now=None):
    """The block of the public macro page (one language). Its h2 gives the page's row of section chips (ui/secnav) one."""
    from makrosit import btcminuta as B
    c = card(lang, B.load(mjesto="javno") if d is None else d, now, hid=" id=g-btc")
    return f"<section class=bm>{c}</section><style>{CSS}</style>" if c else ""


def app_html(d=None, now=None, after=None):
    """The first card of /pregled: both languages, the page's language shows one (as ui/makrosit.app_block). after:
    {lang: HTML} for card()."""
    from makrosit import btcminuta as B
    d = B.load(mjesto="app") if d is None else d
    cs = {lang: card(lang, d, now, " class=nosec", (after or {}).get(lang, ""), kratko=True) for lang in ("hr", "en")}
    if not cs["hr"]:
        return ""
    return "".join(f'<section class="bm bm-{lang}" lang={lang} translate=no>{c}</section>' for lang, c in cs.items()) \
        + _oznaka(d, "hr") + f"<style>{CSS}{APP_CSS}</style>"
