"""The card "Bitcoin in a minute" (23.12.2026.): first card of /pregled and near the top of the public macro page.

Reads one stored report (makrosit/btcminuta.load: numbers and the verdict's name) and puts it into words a 13-year-old
understands, both languages by hand. No network, no JavaScript, nothing computed from our limits is shown as a limit.
Older than LATE: the time is said; older than HIDE: no verdict. "What could be next" is a count of past cases with n,
never a forecast; under HIST_MIN cases no share is shown. Times and days: Zagreb in Croatian, UTC in English.
Top: the answer to "spot or leverage?" (label_html): a badge with an icon and a word, and a five-step picture between the
two with a marker (makrosit/btcminuta.scale); never by colour alone. By kind the past did not differ (makrosit/btcvrste.py),
and the card says so.
Open: the verdict, the price line, one line per sign and one line about the past; every explanation is one tap away.
"""
import datetime as dt
import math
import time

from makrosit.tumac import num, pct, price, usd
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
.bm-c{position:relative;height:118px;margin:6px 0 4px}
.bm-c svg{position:absolute;inset:0;width:100%;height:100%;overflow:visible}
.bm-c .z{fill:var(--acc);fill-opacity:.09}.bm-c .l{fill:none;stroke:var(--acc);stroke-width:2;stroke-linejoin:round;stroke-linecap:round}
.bm-c .h{fill:transparent}
.bm-c i{position:absolute;width:9px;height:9px;margin:-4.5px 0 0 -4.5px;border-radius:50%;background:var(--acc);
box-shadow:0 0 0 2px var(--card,var(--bg,#fff));pointer-events:none}
.bm-c span{position:absolute;font-size:12px;line-height:1.2;white-space:nowrap;color:var(--fg);pointer-events:none}
.bm-c span small{display:block;font-size:11px;color:var(--mut)}
.bm-x{display:flex;justify-content:space-between;font-size:11px;color:var(--mut);border-top:1px solid var(--line);padding-top:4px}
.bm-q{display:grid;grid-template-columns:minmax(0,1fr);gap:12px 30px;border:1px solid var(--line);border-radius:14px;padding:12px 14px 12px;margin:0 0 14px;
background:color-mix(in srgb,var(--mut) 5%,transparent)}
.bm .bm-q p{margin:0}.bm .bm-q .bd{margin:8px 0 0}.bm-q .q{font-size:13px;color:var(--mut)}
.bm-q .bd{display:flex;align-items:center;gap:10px;margin:8px 0 0;font-size:22px;line-height:1.2;font-weight:750;letter-spacing:-.01em}
.bm-q .bd svg{flex:none;width:40px;height:40px;padding:8px;border-radius:12px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;
stroke-linejoin:round;color:var(--k);background:color-mix(in srgb,var(--k) 15%,transparent);box-shadow:inset 0 0 0 1.5px var(--k)}
.bm-q .bd small{display:block;font-size:14px;line-height:1.35;font-weight:500;letter-spacing:0;color:var(--mut);margin-top:2px}
.bm-q.k-s{--k:var(--acc2,#0fb5a0)}.bm-q.k-l{--k:var(--warn,#d97706)}.bm-q.k-b{--k:var(--acc)}.bm-q.k-n{--k:var(--mut)}
.bm-sc{align-self:center;padding-top:16px}.bm-sc .st{display:grid;grid-template-columns:repeat(5,1fr);gap:4px}
.bm-sc .st i{position:relative;height:12px;border-radius:4px;background:color-mix(in srgb,var(--mut) 24%,transparent)}
.bm-sc .st i.on{background:var(--k)}
.bm-sc .st i.on::before{content:"";position:absolute;left:50%;top:-13px;margin-left:-8px;border:8px solid transparent;border-bottom:0;border-top:10px solid var(--fg)}
.bm-sc .en{display:flex;justify-content:space-between;gap:12px;margin-top:6px;font-size:14px;line-height:1.3}
.bm-sc .en b{display:block;font-weight:700}.bm-sc .en span{color:var(--mut);font-size:13px}.bm-sc .en span+span{text-align:right}
.bm-sc .en b{color:var(--fg);font-size:14px}
@media(min-width:700px){.bm-q{grid-template-columns:minmax(0,1fr) minmax(0,1fr);padding:14px 18px}.bm-q .bd{font-size:24px}}
.bm ul.bm-d{list-style:none;margin:4px 0 6px;padding:0;max-width:560px}
.bm-d li{display:grid;grid-template-columns:104px 66px minmax(0,1fr);gap:0 10px;align-items:baseline;margin:0;padding:7px 0;border-top:1px solid var(--line);font-size:14.5px;line-height:1.35}
.bm-d .d{color:var(--mut)}.bm-d b{text-align:right;font-weight:700}.bm-d .up{color:var(--good-t,#15803d)}.bm-d .dn{color:var(--bad,#dc2626)}.bm-d .ca{color:var(--mut)}
.bm-d .w{position:relative;padding-left:16px}.bm-d .w::before{content:"";position:absolute;left:0;top:.38em;width:9px;height:9px;border-radius:3px;background:var(--k)}
.bm-d .k-s{--k:var(--acc2,#0fb5a0)}.bm-d .k-l{--k:var(--warn,#d97706)}.bm-d .k-b{--k:var(--acc)}.bm-d .k-n{--k:color-mix(in srgb,var(--mut) 45%,transparent)}
.bm ul.bm-s{list-style:none;margin:10px 0 0;padding:0}
.bm-s li{margin:0;padding:0;border-top:1px solid var(--line)}
.bm .bm-s details{margin:0;padding:0;border:0}
.bm .bm-s summary{display:grid;grid-template-columns:22px minmax(0,1fr) 10px;gap:0 10px;align-items:center;padding:7px 0;
font-size:14px;font-weight:400;list-style:none}
.bm-s summary::-webkit-details-marker{display:none}
.bm-s summary::after{content:"";width:6px;height:6px;border:solid var(--mut);border-width:0 1.5px 1.5px 0;transform:rotate(45deg);margin-top:-4px}
.bm-s details[open] summary::after{transform:rotate(225deg);margin-top:4px}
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
.bm-b .sp{display:flex;gap:2px;height:14px}.bm-b .sp i{border-radius:3px;min-width:3px}
.bm-b .a{background:var(--acc)}.bm-b .o{background:var(--acc2,#0fb5a0)}.bm-b .e{background:var(--mut);opacity:.45}
.bm-b .lg{display:flex;flex-wrap:wrap;gap:2px 14px;font-size:13.5px;margin:6px 0 0}
.bm-b .lg i{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:6px}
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
   "spot": ("{w} je Bitcoin skočio jer su ga ljudi stvarno kupovali.", "{w} je Bitcoin pao jer su ga ljudi stvarno prodavali."),
   "leverage": ("{w} su Bitcoin podigle uglavnom oklade s posuđenim novcem, ne stvarna kupnja.",
                "{w} su Bitcoin spustile uglavnom oklade s posuđenim novcem, ne stvarna prodaja."),
   "squeeze": ("{w} je Bitcoin skočio najviše zato što su oni koji su se kladili na pad morali kupiti natrag.",
               "{w} je Bitcoin pao najviše zato što su oni koji su se kladili na rast morali prodati."),
   "mixed_sq": ("{w} je Bitcoin skočio jer su ga ljudi stvarno kupovali. Još su ga pogurali oni koji su se kladili na pad, pa su morali kupiti natrag.",
                "{w} je Bitcoin pao jer su ga ljudi stvarno prodavali. Još su ga gurnuli oni koji su se kladili na rast, pa su morali prodati."),
   "mixed_lev": ("{w} je Bitcoin skočio jer su ga ljudi stvarno kupovali. Još su ga pogurale oklade s posuđenim novcem.",
                 "{w} je Bitcoin pao jer su ga ljudi stvarno prodavali. Još su ga gurnule oklade s posuđenim novcem."),
   "unclear": ("{w} je Bitcoin skočio, ali nijedan razlog se ne ističe.", "{w} je Bitcoin pao, ali nijedan razlog se ne ističe."),
   "nodata": ("{w} je Bitcoin skočio, ali još nemamo dovoljno podataka da kažemo zašto.",
              "{w} je Bitcoin pao, ali još nemamo dovoljno podataka da kažemo zašto."),
   "gone": ("Bitcoin je skočio, pa sve vratio.", "Bitcoin je pao, pa sve nadoknadio."),
   "nearly": ("Bitcoin je skočio, pa gotovo sve vratio.", "Bitcoin je pao, pa gotovo sve nadoknadio."),
   "calm": "Miran dan: Bitcoin se u zadnja 24 sata jedva pomaknuo{x}."},
  "dhead": {
   "spot": ("U zadnja 24 sata Bitcoin je porastao {x} jer su ga ljudi stvarno kupovali.", "U zadnja 24 sata Bitcoin je pao {x} jer su ga ljudi stvarno prodavali."),
   "leverage": ("U zadnja 24 sata Bitcoin je porastao {x}, uglavnom zbog novih oklada s posuđenim novcem.",
                "U zadnja 24 sata Bitcoin je pao {x}, uglavnom zbog novih oklada s posuđenim novcem."),
   "squeeze": ("U zadnja 24 sata Bitcoin je porastao {x}, najviše zato što su oni koji su se kladili na pad morali kupiti natrag.",
               "U zadnja 24 sata Bitcoin je pao {x}, najviše zato što su oni koji su se kladili na rast morali prodati."),
   "closing": ("U zadnja 24 sata Bitcoin je porastao {x} dok su se oklade s posuđenim novcem zatvarale.",
               "U zadnja 24 sata Bitcoin je pao {x} dok su se oklade s posuđenim novcem zatvarale."),
   "mixed_sq": ("U zadnja 24 sata Bitcoin je porastao {x} jer su ga ljudi stvarno kupovali. Pogurali su ga i oni koji su se kladili na pad, pa su morali kupiti natrag.",
                "U zadnja 24 sata Bitcoin je pao {x} jer su ga ljudi stvarno prodavali. Gurnuli su ga i oni koji su se kladili na rast, pa su morali prodati."),
   "mixed_lev": ("U zadnja 24 sata Bitcoin je porastao {x} jer su ga ljudi stvarno kupovali. Pogurale su ga i nove oklade s posuđenim novcem.",
                 "U zadnja 24 sata Bitcoin je pao {x} jer su ga ljudi stvarno prodavali. Gurnule su ga i nove oklade s posuđenim novcem."),
   "unclear": ("U zadnja 24 sata Bitcoin je porastao {x}, ali nijedan razlog se ne ističe.", "U zadnja 24 sata Bitcoin je pao {x}, ali nijedan razlog se ne ističe."),
   "nodata": ("U zadnja 24 sata Bitcoin je porastao {x}, ali nemamo dovoljno podataka da kažemo zašto.",
              "U zadnja 24 sata Bitcoin je pao {x}, ali nemamo dovoljno podataka da kažemo zašto.")},
  "dline": "{n} {p}, a 24 sata prije toga bio je {p0}.",
  "chg24": "U zadnja 24 sata ukupno: {x}.",
  "days": "Dan po dan", "today": "Danas dosad",
  "days_n": "Dan počinje u {h}, kao na burzama. Mirno znači promjena manja od 1 %.",
  "dw": {"spot": ("prava kupnja (spot)", "prava prodaja (spot)"), "leverage": ("nove oklade (leverage)",) * 2,
         "squeeze": ("prisilna kupnja (leverage)", "prisilna prodaja (leverage)"), "closing": ("zatvaranje oklada (leverage)",) * 2,
         "mixed": ("kupnja i leverage", "prodaja i leverage"), "unclear": ("razlog nije jasan",) * 2, "nodata": ("nema dovoljno podataka",) * 2,
         "calm": ("mirno", "skočio pa se vratio", "pao pa se vratio")},
  "day": (("Danas rano ujutro", "Jutros", "Danas popodne", "Večeras"),
          ("Jučer rano ujutro", "Jučer ujutro", "Jučer popodne", "Jučer navečer"),
          ("Prekjučer rano ujutro", "Prekjučer ujutro", "Prekjučer popodne", "Prekjučer navečer")),
  "part": "Dio podataka nedostaje, pa ovo vrijedi samo za ono što vidimo.",
  "move": ("Od {a} do {b} cijena je narasla s {p0} na {p1} ({x}). {n} {p}: ", "Od {a} do {b} cijena je pala s {p0} na {p1} ({x}). {n} {p}: "),
  "kept": ("ostalo je oko {k} skoka.", "još je tu oko {k} pada."),
  "kept_all": ("skok je gotovo cijeli ostao.", "pad je gotovo cijeli ostao."),
  "kept_no": ("skok je već nestao.", "pad je već nadoknađen."),
  "now_p": ("Sada je", "U {t} bio je"), "now_w": ("Sada", "Tada"),
  "calm": ("Sada je {p}. U zadnja 24 sata nema ničeg naglog.", "U {t} bio je {p}. U 24 sata prije toga nema ničeg naglog."),
  "start": "početak", "top": "vrh", "bottom": "dno", "now": "sada", "chart": "Cijena Bitcoina u zadnja 24 sata",
  "key": "Kako ljudi to obično gledaju: ✓ dobro, ! oprez, ✕ loše. To nije dokazan znak za dalje.",
  "miss": "Nema podatka", "miss_d": "Ovaj podatak nemamo, pa ga ne pogađamo.",
  "spot": ("Prava kupnja", "Prava prodaja", "Kupnja i prodaja"),
  "spot_up": {"strong": ("g", "Jaka", "Ljudi su svojim novcem kupili oko {b} BTC više nego što su prodali{c}."),
              "weak": ("y", "Slaba", "Ljudi su svojim novcem kupili samo malo više nego što su prodali{c}."),
              "none": ("r", "Podjednako", "Kupnje i prodaje bile su podjednake, pa skok nije došao od kupaca{c}."),
              "anti": ("r", "Nema je", "Ljudi su za vrijeme skoka više prodavali nego kupovali, pa skok nije došao od kupaca{c}.")},
  "spot_dn": {"strong": ("r", "Jaka", "Ljudi su prodali oko {b} BTC više nego što su kupili{c}."),
              "weak": ("y", "Slaba", "Ljudi su prodali samo malo više nego što su kupili{c}."),
              "none": ("g", "Podjednako", "Kupnje i prodaje bile su podjednake{c}."),
              "anti": ("g", "Nema je", "Ljudi su za vrijeme pada više kupovali nego prodavali{c}.")},
  "spot_calm": {"up": ("g", "Više kupuju", "U ta 24 sata ljudi su kupili više nego što su prodali."),
                "dn": ("y", "Više prodaju", "U ta 24 sata ljudi su prodali više nego što su kupili."),
                "none": ("g", "Podjednako", "U ta 24 sata kupnje i prodaje bile su podjednake.")},
  "prem": {"up": "; na američkoj burzi Coinbase cijena je bila jača nego inače",
           "down": "; na američkoj burzi Coinbase cijena je bila slabija nego inače"},
  "debt": "Oklade s tuđim novcem",
  "debt_w": {"hot": ("r", "Puno novih"), "up": ("y", "Rastu"), "flat": ("g", "Mirno"), "down": ("g", "Manje ih je"),
             "cost": ("r", "Skupe"), "back": ("y", "Narasle pa pale"), "after": ("y", "Narasle poslije")},
  "debt_t": "{n} ih je {x} nego {w}.", "debt_same": "{n} ih je otprilike jednako kao {w}.",
  "debt_back": ("Za vrijeme skoka narasle su {m}. ", "Za vrijeme pada narasle su {m}. "),
  "debt_after": ("Nisu one pokrenule skok, većina je došla nakon njega. ", "Nisu one pokrenule pad, većina je došla nakon njega. "),
  "debt_fee": " Naknada za njih je {f}.",
  "more": "{x} više", "less": "{x} manje",
  "when": ("prije skoka", "prije pada", "dan prije"),
  "fund": {"hot": "visoka", "ok": "obična", "neg": "obrnuta: plaćaju je oni koji se klade na pad"},
  "liq": ("Prisilne kupnje", "Prisilne prodaje", "Prisilna zatvaranja"),
  "liq_much": ("Puno", "Tko se kladio na pad, morao je kupiti natrag (barem {u}), i to je guralo cijenu gore.",
               "Tko se posuđenim novcem kladio na rast, morao je prodati (barem {u}), i to je guralo cijenu dolje."),
  "liq_both": ("Puno, na obje strane", "Burze su silom zatvorile puno oklada na pad (barem {u}), ali i puno oklada na rast (barem {v}), pa to nije jasno guralo cijenu gore.",
               "Burze su silom zatvorile puno oklada na rast (barem {u}), ali i puno oklada na pad (barem {v}), pa to nije jasno guralo cijenu dolje."),
  "liq_some": ("Srednje", "Neki koji su se kladili na pad morali su kupiti natrag (barem {u}), ali premalo da to bude glavni razlog skoka.",
               "Neki koji su se kladili na rast morali su prodati (barem {u}), ali premalo da to bude glavni razlog pada."),
  "liq_few": ("Malo", "Malo je igrača bilo prisiljeno kupovati, pa to nije glavni razlog skoka.",
              "Malo je igrača bilo prisiljeno prodavati, pa to nije glavni razlog pada."),
  "liq_calm": {"much": ("y", "Puno", "Burze su silom zatvorile neobično mnogo oklada (barem {u})."),
               "some": ("g", "Srednje", "Burze su silom zatvorile dio oklada (barem {u}), ne neobično mnogo."),
               "few": ("g", "Malo", "Burze su silom zatvorile malo oklada.")},
  "kept_l": ("Je li kupnja ostala?", "Je li prodano otkupljeno?"),
  "kept_t": {"more": (("Još raste", "Nakon skoka ljudi su nastavili kupovati više nego što prodaju."),
                      ("Prodaja traje", "Nakon pada ljudi su nastavili prodavati više nego što kupuju.")),
             "all": (("Ostala je", "Gotovo ništa od te kupnje nije prodano natrag."), ("Još nije", "Prodano još nije otkupljeno.")),
             "ok": (("Ostala je", "Od te kupnje ostalo je oko {k}, samo mali dio je već prodan."),
                    ("Još nije", "Oko {k} prodanog još nije otkupljeno.")),
             "mid": (("Dijelom", "Od te kupnje ostalo je oko {k}, ostatak je već prodan."),
                     ("Dijelom", "Oko {k} prodanog još nije otkupljeno, ostatak jest.")),
             "low": (("Nestala je", "Velika većina te kupnje već je prodana."), ("Jest", "Velika većina prodanog već je otkupljena.")),
             "soon": (("Prerano", "Vrh je bio tek dosegnut, pa se još ne vidi."), ("Prerano", "Dno je bilo tek dosegnuto, pa se još ne vidi."))},
  "trend": "Zadnjih 200 dana",
  "tr_up": ("Iznad prosjeka", "Cijena je viša od prosjeka zadnjih 200 dana ({m})."),
  "tr_dn": ("Ispod prosjeka", "Cijena je niža od prosjeka zadnjih 200 dana ({m})."),
  "q": ("Spot ili leverage: što je nosilo ovaj skok?", "Spot ili leverage: što je nosilo ovaj pad?", "Spot ili leverage: što je nosilo zadnja 24 sata?"),
  "ends": (("Leverage", "posuđeni novac"), ("Spot", "vlastiti novac")),
  "scale": "Slika od leveragea do spota u 5 koraka: {x}.", "at": "oznaka je na {n}. koraku", "at0": "bez oznake, ne može se reći",
  "bd": {"spot": (("Spot: prava kupnja", "ljudi su kupovali svojim novcem"), ("Spot: prava prodaja", "ljudi su stvarno prodavali")),
         "leverage": (("Leverage: posuđeni novac", "uglavnom oklade, ne prava kupnja"), ("Leverage: posuđeni novac", "uglavnom oklade, ne prava prodaja")),
         "mixed_lev": (("Oboje: spot i leverage", "prava kupnja i oklade s posuđenim novcem"), ("Oboje: spot i leverage", "prava prodaja i oklade s posuđenim novcem")),
         "mixed_sq": (("Oboje: spot i leverage", "prava kupnja i prisilna kupnja"), ("Oboje: spot i leverage", "prava prodaja i prisilna prodaja")),
         "squeeze": (("Leverage: prisilna kupnja", "oklade na pad morale su kupiti natrag"), ("Leverage: prisilna prodaja", "oklade na rast morale su prodati")),
         "closing": (("Leverage: zatvaranje oklada", "oklade s posuđenim novcem su se zatvarale"),) * 2,
         "unclear": (("Nije jasno", "ni spot ni leverage se ne ističe"),) * 2,
         "nodata": (("Nije jasno", "još nemamo dovoljno podataka"),) * 2},
  "bd_calm": ("Miran dan", {"spot_up": "malo više prave kupnje (spot)", "spot_dn": "malo više prave prodaje (spot)",
                            "spot_up_big": "više prave kupnje (spot)", "spot_dn_big": "više prave prodaje (spot)", "lev": "više novih oklada (leverage)",
                            "both": "i spot i leverage", "none": "ni spot ni leverage se ne ističe"}),
  "mkt": ("Cijelo tržište: u {k} od {n} {w} od {y}. veliki coini rasli su zajedno s Bitcoinom.",
          "Cijelo tržište: u {k} od {n} {w} od {y}. veliki coini pali su zajedno s Bitcoinom.",
          "Cijelo tržište: kad Bitcoin naglo skoči ili padne, veliki coini gotovo uvijek idu s njim ({k} od {n} puta od {y})."),
  "mkt_w": (("naglog skoka", "nagla skoka", "naglih skokova"), ("naglog pada", "nagla pada", "naglih padova")),
  "same": ("Dosad se nije pokazalo da je važno je li skok nosila prava kupnja ili posuđeni novac: ono što je došlo poslije nije se jasno razlikovalo.",
           "Dosad se nije pokazalo da je važno je li pad nosila prava prodaja ili posuđeni novac: ono što je došlo poslije nije se jasno razlikovalo."),
  "diff": "Dosad je ono što je došlo poslije ovisilo o tome što je nosilo pokret, ali to nije pravilo.",
  "by": {"spot": ("Skokovi s pravom kupnjom (spot)", "Padovi s pravom prodajom (spot)"), "leverage": ("Skokovi s posuđenim novcem (leverage)", "Padovi s posuđenim novcem (leverage)"),
         "mixed": ("Skokovi sa spotom i leverageom", "Padovi sa spotom i leverageom"),
         "closing": ("Skokovi u kojima su se oklade zatvarale", "Padovi u kojima su se oklade zatvarale"),
         "unclear": ("Skokovi bez jasnog razloga", "Padovi bez jasnog razloga"), "all": ("Svi nagli skokovi", "Svi nagli padovi")},
  "by_t": "{h} od {y}.: cijena je bila viša nakon 24 sata u {a} od {n}, a nakon 7 dana u {b} od {n}. Veliki coini bili su viši nakon 24 sata u {c} od {n}.",
  "by_when": "Vrstu prošlih pokreta odredili smo istim pravilima, iz podataka poznatih odmah nakon pokreta.",
  "by_wide": "Ovdje brojimo i manje skokove i padove, da ih bude dovoljno.",
  "by_few": ("Takvih skokova bilo je premalo ({n}) za poštenu usporedbu, zato gledamo sve nagle skokove.",
             "Takvih padova bilo je premalo ({n}) za poštenu usporedbu, zato gledamo sve nagle padove."),
  "by_sq": "Je li netko tada bio prisiljen zatvoriti, za prošlost ne znamo.",
  "next": "Što bi moglo biti sljedeće",
  "past": "Nakon {n} {w} cijena je za 7 dana bila viša u {p} slučajeva, obično {u}: {s}",
  "like": (("sličnog skoka", "slična skoka", "sličnih skokova"), ("sličnog pada", "slična pada", "sličnih padova")),
  "toss": "gotovo kao bacanje novčića.", "diff_up": "nešto češće nego inače, ali nije sigurno.",
  "diff_dn": "rjeđe nego inače, ali nije sigurno.",
  "more_p": "Što je bilo prije",
  "next_p": ("Budućnost ne znamo, samo smo prebrojili nagle skokove Bitcoina od {y}. godine.",
             "Budućnost ne znamo, samo smo prebrojili nagle padove Bitcoina od {y}. godine."),
  "b24": "Viša nakon 24 sata", "b7": "Viša nakon 7 dana",
  "of": "{p} (od {n} {c})", "cases": ("slučaja", "slučaja", "slučajeva"),
  "usual": "Crta pokazuje obično: {a} nakon 24 sata i {b} nakon 7 dana.",
  "first": ("U {n} {c} cijena je, kao ovaj put, bila {w}. Zatim je u 7 dana prvo:",) * 2,
  "alike": ("sličnom slučaju", "slična slučaja", "sličnih slučajeva"),
  "third": (("blizu početka skoka", "na sredini skoka", "blizu vrha"), ("blizu početka pada", "na sredini pada", "blizu dna")),
  "f_ext": ("opet došla do vrha", "opet pala do dna"), "f_start": ("pala natrag na početak", "vratila se na početak"),
  "f_none": "ni jedno ni drugo",
  "f_near": ("To je i očekivano: vrh je bio bliže nego početak.", "To je i očekivano: dno je bilo bliže nego početak."),
  "few": "Premalo sličnih slučajeva za postotak (samo {n}).",
  "gone": ("Skok je već nestao, pa ne uspoređujemo vrh i početak.", "Pad je već nadoknađen, pa ne uspoređujemo dno i početak."),
  "why": {"forming": "Pokret još traje, usporedba s prošlima stiže za sat vremena.",
          "soon": "Ovo je drugi nagli pokret u kratkom vremenu, pa ga ne uspoređujemo s prošlima.",
          "slow": "Ovaj pokret nije bio dovoljno nagao da ga pošteno usporedimo s prošlima.",
          "none": "Usporedbu s prošlim pokretima nemamo."},
  "range": "Smjer za običan dan ne znamo. U zadnjih {n} dana cijena se u jednom danu najčešće kretala unutar {x}, to je oko {u}.",
  "range2": "Običan dan: cijena se kreće unutar oko {x}, to je oko {u}.",
  "how": "Kako se ovo čita",
  "how_t": (("Prava kupnja (spot)", "Ljudi svojim novcem kupe Bitcoin i zadrže ga. Kao kad u razredu više djece želi istu sličicu: cijena raste jer je stvarno žele."),
            ("Oklade s posuđenim novcem (leverage)", "Netko s 10 $ posudi još 90 $ i kladi se. Cijena može brzo narasti, ali i brzo pasti, jer već mali pad pojede njegovih 10 $."),
            ("Prisilna kupnja (short squeeze)", "Tko se kladio na pad, a cijena raste, mora kupiti natrag. To gura cijenu još više, ali prestane kad takvih ponestane.")),
  "how_r": "Često se čuje da je skok s pravom kupnjom čvršći. U skokovima i padovima koje smo prebrojili to se dosad nije jasno vidjelo.",
  "look": ("Želiš sam pogledati? Na stranici ", " otvori „Spot CVD” (prava kupnja), „Open Interest” i „Funding” (oklade i njihova cijena) te „Liquidations” (prisilna zatvaranja)."),
  "src": "Izvori: Binance (cijena, prava kupnja, oklade), Bybit i OKX (prisilna zatvaranja), Coinbase. Kupnju mjerimo samo na Binanceu, a prisilna zatvaranja su najmanji broj koji vidimo.",
  "src_app": "Kupnju mjerimo samo na Binanceu, a prisilna zatvaranja su najmanji broj koji vidimo.",
  "nfa": "Nije financijski savjet."},
 "en": {
  "name": "Bitcoin in a minute", "asof": "data: {t}",
  "late": "The data is late: the newest is from {t}.",
  "hide": "The data is more than 12 hours late (the newest is from {t}), so we show no verdict. It comes back by itself with new data.",
  "head": {
   "spot": ("{w} Bitcoin jumped because people really bought it.", "{w} Bitcoin fell because people really sold it."),
   "leverage": ("{w} Bitcoin was lifted mostly by bets with borrowed money, not by real buying.",
                "{w} Bitcoin was pushed down mostly by bets with borrowed money, not by real selling."),
   "squeeze": ("{w} Bitcoin jumped mostly because those who had bet on a fall had to buy back.",
               "{w} Bitcoin fell mostly because those who had bet on a rise had to sell."),
   "mixed_sq": ("{w} Bitcoin jumped because people really bought it. Those who had bet on a fall had to buy back, and that pushed it higher.",
                "{w} Bitcoin fell because people really sold it. Those who had bet on a rise had to sell, and that pushed it lower."),
   "mixed_lev": ("{w} Bitcoin jumped because people really bought it. Bets with borrowed money pushed it higher.",
                 "{w} Bitcoin fell because people really sold it. Bets with borrowed money pushed it lower."),
   "unclear": ("{w} Bitcoin jumped, but no single reason stands out.", "{w} Bitcoin fell, but no single reason stands out."),
   "nodata": ("{w} Bitcoin jumped, but we do not have enough data yet to say why.",
              "{w} Bitcoin fell, but we do not have enough data yet to say why."),
   "gone": ("Bitcoin jumped, then gave it all back.", "Bitcoin fell, then made it all back."),
   "nearly": ("Bitcoin jumped, then gave almost all of it back.", "Bitcoin fell, then made almost all of it back."),
   "calm": "A calm day: Bitcoin hardly moved in the last 24 hours{x}."},
  "dhead": {
   "spot": ("In the last 24 hours Bitcoin rose {x} because people really bought it.", "In the last 24 hours Bitcoin fell {x} because people really sold it."),
   "leverage": ("In the last 24 hours Bitcoin rose {x}, mostly on new bets with borrowed money.",
                "In the last 24 hours Bitcoin fell {x}, mostly on new bets with borrowed money."),
   "squeeze": ("In the last 24 hours Bitcoin rose {x}, mostly because those who had bet on a fall had to buy back.",
               "In the last 24 hours Bitcoin fell {x}, mostly because those who had bet on a rise had to sell."),
   "closing": ("In the last 24 hours Bitcoin rose {x} while bets with borrowed money were being closed.",
               "In the last 24 hours Bitcoin fell {x} while bets with borrowed money were being closed."),
   "mixed_sq": ("In the last 24 hours Bitcoin rose {x} because people really bought it. Those who had bet on a fall had to buy back and pushed it too.",
                "In the last 24 hours Bitcoin fell {x} because people really sold it. Those who had bet on a rise had to sell and pushed it too."),
   "mixed_lev": ("In the last 24 hours Bitcoin rose {x} because people really bought it. New bets with borrowed money pushed it too.",
                 "In the last 24 hours Bitcoin fell {x} because people really sold it. New bets with borrowed money pushed it too."),
   "unclear": ("In the last 24 hours Bitcoin rose {x}, but no reason stands out.", "In the last 24 hours Bitcoin fell {x}, but no reason stands out."),
   "nodata": ("In the last 24 hours Bitcoin rose {x}, but we do not have enough data to say why.",
              "In the last 24 hours Bitcoin fell {x}, but we do not have enough data to say why.")},
  "dline": "{n} {p}, and 24 hours earlier it was {p0}.",
  "chg24": "Over the last 24 hours in all: {x}.",
  "days": "Day by day", "today": "Today so far",
  "days_n": "A day starts at {h}, as on the exchanges. Calm means a change of less than 1%.",
  "dw": {"spot": ("real buying (spot)", "real selling (spot)"), "leverage": ("new bets (leverage)",) * 2,
         "squeeze": ("forced buying (leverage)", "forced selling (leverage)"), "closing": ("bets being closed (leverage)",) * 2,
         "mixed": ("buying and leverage", "selling and leverage"), "unclear": ("no clear reason",) * 2, "nodata": ("not enough data",) * 2,
         "calm": ("calm", "jumped and came back", "fell and came back")},
  "day": (("Early this morning", "This morning", "This afternoon", "This evening"),
          ("Early yesterday", "Yesterday morning", "Yesterday afternoon", "Yesterday evening"),
          ("Early two days ago", "Two days ago, in the morning,", "Two days ago, in the afternoon,", "Two days ago, in the evening,")),
  "part": "Some of the data is missing, so this holds only for what we can see.",
  "move": ("From {a} to {b} the price rose from {p0} to {p1} ({x}). {n} {p}: ", "From {a} to {b} the price fell from {p0} to {p1} ({x}). {n} {p}: "),
  "kept": ("about {k} of the jump is still there.", "about {k} of the fall is still there."),
  "kept_all": ("almost all of the jump is still there.", "almost all of the fall is still there."),
  "kept_no": ("the jump is already gone.", "the fall is already made up."),
  "now_p": ("Now it is", "At {t} it was"), "now_w": ("Now there are", "At that time there were"),
  "calm": ("Now it is {p}. Nothing sudden in the last 24 hours.", "At {t} it was {p}. Nothing sudden in the 24 hours before that."),
  "start": "start", "top": "top", "bottom": "bottom", "now": "now", "chart": "Bitcoin's price over the last 24 hours",
  "key": "How people usually see it: ✓ good, ! careful, ✕ bad. Not a proven signal for what comes next.",
  "miss": "No data", "miss_d": "We do not have this reading, so we do not guess it.",
  "spot": ("Real buying", "Real selling", "Buying and selling"),
  "spot_up": {"strong": ("g", "Strong", "With their own money, people bought about {b} BTC more than they sold{c}."),
              "weak": ("y", "Weak", "With their own money, people bought only a little more than they sold{c}."),
              "none": ("r", "About even", "Buying and selling were about even, so the jump did not come from buyers{c}."),
              "anti": ("r", "Not seen", "During the jump people sold more than they bought, so the jump did not come from buyers{c}.")},
  "spot_dn": {"strong": ("r", "Strong", "People sold about {b} BTC more than they bought{c}."),
              "weak": ("y", "Weak", "People sold only a little more than they bought{c}."),
              "none": ("g", "About even", "Buying and selling were about even{c}."),
              "anti": ("g", "Not seen", "During the fall people bought more than they sold{c}.")},
  "spot_calm": {"up": ("g", "More buying", "In those 24 hours people bought more than they sold."),
                "dn": ("y", "More selling", "In those 24 hours people sold more than they bought."),
                "none": ("g", "About even", "In those 24 hours buying and selling were about even.")},
  "prem": {"up": "; on the US exchange Coinbase the price was stronger than usual",
           "down": "; on the US exchange Coinbase the price was weaker than usual"},
  "debt": "Bets on borrowed money",
  "debt_w": {"hot": ("r", "Many new"), "up": ("y", "Growing"), "flat": ("g", "Calm"), "down": ("g", "Fewer"),
             "cost": ("r", "Expensive"), "back": ("y", "Rose, then fell"), "after": ("y", "Grew later")},
  "debt_t": "{n} {x} than {w}.", "debt_same": "{n} about as many as {w}.",
  "debt_back": ("During the jump they grew {m}. ", "During the fall they grew {m}. "),
  "debt_after": ("They did not start the jump, most came after it. ", "They did not start the fall, most came after it. "),
  "debt_fee": " The fee for holding them is {f}.",
  "more": "{x} more", "less": "{x} fewer",
  "when": ("before the jump", "before the fall", "a day earlier"),
  "fund": {"hot": "high", "ok": "normal", "neg": "reversed: those betting on a fall pay it"},
  "liq": ("Forced buying", "Forced selling", "Forced closings"),
  "liq_much": ("A lot", "Those who had bet on a fall had to buy back (at least {u}), and that pushed the price up.",
               "Those who had bet on a rise with borrowed money had to sell (at least {u}), and that pushed the price down."),
  "liq_both": ("A lot, on both sides", "Exchanges closed many bets on a fall by force (at least {u}), but also many bets on a rise (at least {v}), so this did not clearly push the price up.",
               "Exchanges closed many bets on a rise by force (at least {u}), but also many bets on a fall (at least {v}), so this did not clearly push the price down."),
  "liq_some": ("Some", "Some who had bet on a fall had to buy back (at least {u}), but too few to be the main reason for the jump.",
               "Some who had bet on a rise had to sell (at least {u}), but too few to be the main reason for the fall."),
  "liq_few": ("Little", "Few traders were forced to buy, so this is not the main reason for the jump.",
              "Few traders were forced to sell, so this is not the main reason for the fall."),
  "liq_calm": {"much": ("y", "A lot", "Exchanges closed unusually many bets by force (at least {u})."),
               "some": ("g", "Some", "Exchanges closed some bets by force (at least {u}), not unusually many."),
               "few": ("g", "Little", "Exchanges closed few bets by force.")},
  "kept_l": ("Did the buying stay?", "Bought back yet?"),
  "kept_t": {"more": (("Still growing", "After the jump people kept buying more than they sold."),
                      ("Still selling", "After the fall people kept selling more than they bought.")),
             "all": (("It stayed", "Almost none of that buying has been sold again."), ("Not yet", "What was sold has not been bought back yet.")),
             "ok": (("It stayed", "About {k} of that buying is still there, only a small part has been sold."),
                    ("Not yet", "About {k} of what was sold has not been bought back yet.")),
             "mid": (("Partly", "About {k} of that buying is still there, the rest has been sold."),
                     ("Partly", "About {k} of what was sold has not been bought back yet, the rest has.")),
             "low": (("It is gone", "Most of that buying has already been sold."), ("Yes", "Most of what was sold has already been bought back.")),
             "soon": (("Too early", "The top had only just been reached, so it does not show yet."),
                      ("Too early", "The bottom had only just been reached, so it does not show yet."))},
  "trend": "Last 200 days",
  "tr_up": ("Above average", "The price is higher than its average of the last 200 days ({m})."),
  "tr_dn": ("Below average", "The price is lower than its average of the last 200 days ({m})."),
  "q": ("Spot or leverage: what carried this jump?", "Spot or leverage: what carried this fall?", "Spot or leverage: what carried the last 24 hours?"),
  "ends": (("Leverage", "borrowed money"), ("Spot", "own money")),
  "scale": "A picture from leverage to spot in 5 steps: {x}.", "at": "the marker is on step {n}", "at0": "no marker, it cannot be told",
  "bd": {"spot": (("Spot: real buying", "people bought with their own money"), ("Spot: real selling", "people really sold")),
         "leverage": (("Leverage: borrowed money", "mostly bets, not real buying"), ("Leverage: borrowed money", "mostly bets, not real selling")),
         "mixed_lev": (("Both: spot and leverage", "real buying and bets with borrowed money"), ("Both: spot and leverage", "real selling and bets with borrowed money")),
         "mixed_sq": (("Both: spot and leverage", "real buying and forced buying"), ("Both: spot and leverage", "real selling and forced selling")),
         "squeeze": (("Leverage: forced buying", "bets on a fall had to buy back"), ("Leverage: forced selling", "bets on a rise had to sell")),
         "closing": (("Leverage: bets being closed", "bets with borrowed money were being closed"),) * 2,
         "unclear": (("Not clear", "neither spot nor leverage stands out"),) * 2,
         "nodata": (("Not clear", "we do not have enough data yet"),) * 2},
  "bd_calm": ("A calm day", {"spot_up": "a little more real buying (spot)", "spot_dn": "a little more real selling (spot)",
                             "spot_up_big": "more real buying (spot)", "spot_dn_big": "more real selling (spot)", "lev": "more new bets (leverage)",
                             "both": "both spot and leverage", "none": "neither spot nor leverage stands out"}),
  "mkt": ("The whole market: in {k} of {n} {w} since {y} the big coins rose together with Bitcoin.",
          "The whole market: in {k} of {n} {w} since {y} the big coins fell together with Bitcoin.",
          "The whole market: when Bitcoin suddenly jumps or falls, the big coins almost always go with it ({k} of {n} times since {y})."),
  "mkt_w": (("sudden jump", "sudden jumps", "sudden jumps"), ("sudden fall", "sudden falls", "sudden falls")),
  "same": ("So far it has not been shown to matter whether real buying or borrowed money carried the jump: what came next did not clearly differ.",
           "So far it has not been shown to matter whether real selling or borrowed money carried the fall: what came next did not clearly differ."),
  "diff": "So far what came next has depended on what carried the move, but that is not a rule.",
  "by": {"spot": ("Jumps with real buying (spot)", "Falls with real selling (spot)"), "leverage": ("Jumps with borrowed money (leverage)", "Falls with borrowed money (leverage)"),
         "mixed": ("Jumps with spot and leverage", "Falls with spot and leverage"),
         "closing": ("Jumps in which bets were being closed", "Falls in which bets were being closed"),
         "unclear": ("Jumps with no clear reason", "Falls with no clear reason"), "all": ("All sudden jumps", "All sudden falls")},
  "by_t": "{h} since {y}: the price was higher after 24 hours in {a} of {n}, and after 7 days in {b} of {n}. The big coins were higher after 24 hours in {c} of {n}.",
  "by_when": "We sorted past moves by the same rules, from what was known right after each move.",
  "by_wide": "Here we also count smaller jumps and falls, so that there are enough of them.",
  "by_few": ("There were too few such jumps ({n}) for a fair comparison, so we look at all sudden jumps.",
             "There were too few such falls ({n}) for a fair comparison, so we look at all sudden falls."),
  "by_sq": "Whether anyone was forced to close back then, we do not know.",
  "next": "What could be next",
  "past": "After {n} {w} the price was higher 7 days later in {p} of cases, usually {u}: {s}",
  "like": (("similar jump", "similar jumps", "similar jumps"), ("similar fall", "similar falls", "similar falls")),
  "toss": "almost a coin toss.", "diff_up": "somewhat more often than usual, but not certain.",
  "diff_dn": "less often than usual, but not certain.",
  "more_p": "Past cases",
  "next_p": ("We do not know the future, we only counted Bitcoin's sudden jumps since {y}.",
             "We do not know the future, we only counted Bitcoin's sudden falls since {y}."),
  "b24": "Higher after 24 hours", "b7": "Higher after 7 days",
  "of": "{p} (of {n} {c})", "cases": ("case", "cases", "cases"),
  "usual": "The mark shows the usual: {a} after 24 hours and {b} after 7 days.",
  "first": ("In {n} {c} the price was, like this time, {w}. Then within 7 days it first:",) * 2,
  "alike": ("similar case", "similar cases", "similar cases"),
  "third": (("near the start of the jump", "in the middle of the jump", "near the top"),
            ("near the start of the fall", "in the middle of the fall", "near the bottom")),
  "f_ext": ("reached the top again", "fell to the bottom again"), "f_start": ("fell back to the start", "came back to the start"),
  "f_none": "did neither",
  "f_near": ("That is to be expected: the top was closer than the start.", "That is to be expected: the bottom was closer than the start."),
  "few": "Too few similar cases for a share (only {n}).",
  "gone": ("The jump is already gone, so we do not compare the top and the start.",
           "The fall is already made up, so we do not compare the bottom and the start."),
  "why": {"forming": "The move is still going on, the comparison with past ones comes within an hour.",
          "soon": "This is the second sudden move in a short time, so we do not compare it with past ones.",
          "slow": "This move was not sudden enough to compare it fairly with past ones.",
          "none": "We do not have the comparison with past moves."},
  "range": "On an ordinary day we do not know the direction. Over the last {n} days the price typically moved within {x} in a day, which is about {u}.",
  "range2": "An ordinary day: the price moves within about {x}, which is about {u}.",
  "how": "How to read this",
  "how_t": (("Real buying (spot)", "People buy Bitcoin with their own money and keep it. Like a sticker that more kids in class want: the price rises because they really want it."),
            ("Bets with borrowed money (leverage)", "Someone with $10 borrows another $90 and bets. The price can rise fast but also fall fast, because even a small drop eats their $10."),
            ("Forced buying (short squeeze)", "Those who bet on a fall must buy back when the price rises. That pushes it even higher, but it stops once they run out.")),
  "how_r": "People often say that a jump with real buying is firmer. In the jumps and falls we counted, that has not clearly shown so far.",
  "look": ("Want to look yourself? On ", " open “Spot CVD” (real buying), “Open Interest” and “Funding” (the bets and their fee) and “Liquidations” (forced closings)."),
  "src": "Sources: Binance (price, real buying, bets), Bybit and OKX (forced closings), Coinbase. We measure buying on Binance only, and the forced closings are the smallest number we can see.",
  "src_app": "We measure buying on Binance only, and the forced closings are the smallest number we can see.",
  "nfa": "Not financial advice."},
}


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


def _usd(x, lang):
    """usd() in whole millions: "165 mil. $"."""
    return (f"{num(x / 1e6, lang)} mil. $" if lang == "hr" else f"${num(x / 1e6, lang)}M") if 1e7 <= x < 1e9 else usd(x, lang)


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
        x1 = min(mv["t1"] + 1800, ts)
        pts[mv["t0"]], pts[x1] = mv["p0"], mv["p1"]
        marks = [(mv["t0"], mv["p0"], t["start"], mv["sign"] > 0), (x1, mv["p1"], t["top" if mv["sign"] > 0 else "bottom"],
                                                                     mv["sign"] < 0)]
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
        if w == t["start"] and px >= 25:     # the start's label stays left of the move, clear of the line and "now"
            side = f"right:{100 - px:.1f}%;text-align:right"
        vert = f"top:calc({y(p):.1f}% + 9px)" if under else f"bottom:calc({100 - y(p):.1f}% + 9px)"
        lab += (f"<i style='left:{px:.1f}%;top:{y(p):.1f}%'></i><span style='{side};{vert}'>"
                f"<small>{esc(w)}</small>{esc(price(p, lang))}</span>")
    return (f"<div class=bm-c role=img aria-label='{esc(t['chart'])}'><svg viewBox='0 0 100 100' preserveAspectRatio=none>{zone}"
            f"<polyline class=l points='{line}' vector-effect=non-scaling-stroke />{hit}</svg>{lab}</div>"
            f"<div class=bm-x><span>{esc(when(a, lang))}</span><span>{esc(when(b, lang))}</span></div>")


def _debt(oi, fu, t, lang, i, late):
    """The row of the open bets: what happened during the move and since. Never calm green when they carried the move."""
    from makrosit import btcminuta as B
    v, m = oi["now"], oi["move"] if i < 2 else None
    f = None if fu is None else "hot" if fu >= B.FUND_HOT else "neg" if fu <= B.FUND_NEG else "ok"
    say = t["debt_same" if abs(v) < 0.005 else "debt_t"].format(
        n=t["now_w"][late], x=t["more" if v > 0 else "less"].format(x=pct(abs(v), lang, 1, signed=False)), w=t["when"][i])
    if m is not None and m >= B.OI_UP and v < B.OI_UP and v >= m / 2:
        k = "up"
    elif m is not None and m >= B.OI_UP and v < B.OI_UP:
        k, say = "back", t["debt_back"][i].format(m=pct(m, lang, 1, signed=False)) + say
    elif m is not None and m < B.OI_UP <= v and m < v / 2:
        k, say = "hot" if v >= B.OI_HOT else "after", t["debt_after"][i] + say
    else:
        k = ("hot" if v >= B.OI_HOT else "cost" if f == "hot" else "up" if v >= B.OI_UP else "down" if v <= -B.OI_UP else "flat")
    tone, word = t["debt_w"][k]
    return tone, t["debt"], word, say + (t["debt_fee"].format(f=t["fund"][f]) if f else "")


def signs(d, t, lang, late=False):
    """[(tone, label, word, sentence)], tone g / y / r / n (no data)."""
    from makrosit import btcminuta as B
    mv = d.get("mv")
    sg = mv["sign"] if mv else 0
    i = 0 if sg > 0 else 1 if sg < 0 else 2
    out = []
    s = d["spot"]
    if sg:
        size = s["size"] if s["size"] == "none" or s["btc"] * sg > 0 else "anti"
        tone, word, txt = t["spot_up" if sg > 0 else "spot_dn"][size]
        txt = txt.format(b=num(round(abs(s["btc"]), -1), lang), c=t["prem"].get(d.get("prem"), ""))
    else:
        tone, word, txt = t["spot_calm"]["none" if s["size"] == "none" else "up" if s["btc"] > 0 else "dn"]
    out.append((tone, t["spot"][i], word, txt))
    out.append(_debt(d["oi"], d.get("fund"), t, lang, i, late) if d.get("oi") else ("n", t["debt"], t["miss"], t["miss_d"]))

    q = d.get("liq")
    if not q:
        out.append(("n", t["liq"][i], t["miss"], t["miss_d"]))
    elif sg:
        k = "liq_much" if q["forced"] else {"much": "liq_both"}.get(q["size"], "liq_" + q["size"])
        a, b = (q["short"], q["long"]) if sg > 0 else (q["long"], q["short"])
        x = t[k]
        out.append(("g" if k == "liq_few" else "y", t["liq"][i], x[0], x[1 + i].format(u=_usd(a, lang), v=_usd(b, lang))))
    elif (d.get("day") or {}).get("forced"):
        a, k = (q["short"], 1) if d["day"]["sign"] > 0 else (q["long"], 2)
        out.append(("y", t["liq"][k - 1], t["liq_much"][0], t["liq_much"][k].format(u=_usd(a, lang))))
    else:
        tone, word, txt = t["liq_calm"][q["size"]]
        out.append((tone, t["liq"][2], word, txt.format(u=_usd(q["long"] + q["short"], lang))))

    if sg and s["btc"] * sg > 0 and s["size"] != "none":
        k = d.get("kept")
        c = ("soon" if k is None else "more" if k > 1.05 else "all" if k >= .97 else "ok" if k >= B.KEPT_OK
             else "mid" if k >= B.KEPT_LOW else "low")
        tone = {"soon": "n", "mid": "y", "low": "r" if sg > 0 else "g"}.get(c, "g" if sg > 0 else "r")
        word, txt = t["kept_t"][c][i]
        out.append((tone, t["kept_l"][i], word, txt.format(k=share(min(k or 0, 1), lang))))
    m = d.get("ma200")
    if m:
        up = d["price"] >= m
        x = t["tr_up" if up else "tr_dn"]
        out.append(("g" if up else "r", t["trend"], x[0], x[1].format(m=price(m, lang))))
    else:
        out.append(("n", t["trend"], t["miss"], t["miss_d"]))
    return out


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


def label_html(d, t):
    """The big answer to "spot or leverage?": the badge (icon + word) and the five steps with the marker."""
    from makrosit import btcminuta as B
    mv = d.get("mv")
    g, forced = B.sign_of(d), (d.get("liq") or {}).get("forced") if mv else (d.get("day") or {}).get("forced")
    i = 0 if g > 0 else 1
    step, word = B.scale(d)
    if not g:
        head, sub, icon = t["bd_calm"][0], t["bd_calm"][1][word], "c"
    else:
        k = ("mixed_sq" if forced else "mixed_lev") if word == "mixed" else word
        (head, sub), icon = t["bd"][k][i], {"spot": "s", "leverage": "l", "mixed": "b", "squeeze": "f", "closing": "f"}.get(word, "n")
    tone = "n" if step is None else "l" if step < 3 else "b" if step == 3 else "s"
    alt = t["scale"].format(x=t["at"].format(n=step) if step else t["at0"])
    (a, a2), (b, b2) = t["ends"]
    return (f"<div class='bm-q k-{tone}'><div><p class=q>{esc(t['q'][i if mv else 2])}</p><p class=bd><svg viewBox='0 0 24 24' aria-hidden=true>{_SVG[icon]}</svg>"
            f"<span>{esc(head)}<small>{esc(sub)}</small></span></p></div>"
            f"<div class=bm-sc role=img aria-label='{esc(alt)}'><div class=st>" + "".join(f"<i{' class=on' if n == step else ''}></i>" for n in range(1, 6))
            + f"</div><div class=en><span><b>{esc(a)}</b>{esc(a2)}</span><span><b>{esc(b)}</b>{esc(b2)}</span></div></div></div>")


def market_line(d, t, lang):
    """How the big coins moved together with Bitcoin in such moves."""
    from makrosit import btcminuta as B
    v, mv = B.vrste(), d.get("mv")
    if not v:
        return ""
    w = [v["up"]["with"], v["down"]["with"]]
    i = 2 if not mv else 0 if mv["sign"] > 0 else 1
    k, n = w[i] if mv else (w[0][0] + w[1][0], w[0][1] + w[1][1])
    head, _c, rest = t["mkt"][i].format(k=k, n=n, y=v["from"][:4], w=plural(n, t["mkt_w"][i % 2], lang)).partition(":")
    return f"<p class=bm-mk><b>{esc(head)}:</b>{esc(rest)}</p>"


def kind_html(d, t):
    """(the open sentence: does the kind matter; the folded counts of moves of the same kind)."""
    p, mv = d.get("past"), d.get("mv")
    if not p or not mv:
        return "", ""
    i = 0 if mv["sign"] > 0 else 1
    say = t["diff"] if p["differs"] else t["same"][i]
    txt = t["by_t"].format(h=t["by"]["all" if p["base"] == "all" else p["kind"]][i], y=p["from"], n=p["n"], a=p["up24"], b=p["up7"], c=p["alt24"])
    pre = t["by_few"][i].format(n=p["few"]) + " " if p["few"] is not None else ""
    post = (" " + t["by_wide"] if p["base"] == "wide" else "") + (" " + t["by_when"] if p["kind"] else "")
    if p["kind"] == "closing" and d["kind"] == "squeeze" and p["base"] != "all":
        post += " " + t["by_sq"]
    return f"<p>{esc(say)}</p>", f"<p>{esc(pre + txt + post)}</p>"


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
    say, by = kind_html(d, t)
    alone = f"<details><summary>{esc(t['more_p'])}</summary>{by}</details>" if by else ""
    if not x or not x.get("usual"):
        return out + f"<p>{esc(t['why'][d.get('why') or 'none'])} {esc(t['range2'].format(**rng))}</p>{say}", alone
    n, us = x["n"], x["usual"]
    if n < HIST_MIN:
        return out + f"<p>{esc(t['few'].format(n=n))}</p>{say}", alone
    s7, s24 = _than_usual(x["up7"], n, us["up7"]), _than_usual(x["up24"], n, us["up24"])
    out += f"<p>{esc(t['past'].format(n=n, w=plural(n, t['like'][i], lang), p=share(x['up7'] / n, lang), u=share(us['up7'], lang), s=t[s7]))}</p>{say}"
    head, out = out, (f"<details><summary>{esc(t['more_p'])}</summary><p>{esc(t['next_p'][i].format(y=x['from']))}</p>"
            + _bar(t["b24"], x["up24"], n, us["up24"], t, lang) + _bar(t["b7"], x["up7"], n, us["up7"], t, lang)
            + f"<p class=bm-m>{esc(t['usual'].format(a=share(us['up24'], lang), b=share(us['up7'], lang)))}</p>"
            + (f"<p>{esc(t['b24'])}: {esc(t[s24])}</p>" if s24 != s7 else "") + by)
    f = x.get("first")
    if x["third"] is None:
        return head, out + f"<p>{esc(t['gone'][i])}</p></details>"
    if f["n"] < HIST_MIN:
        return head, out + f"<p>{esc(t['few'].format(n=f['n']))}</p></details>"
    out += (f"<div class=bm-b><div class=t><span>"
            f"{esc(t['first'][i].format(n=f['n'], c=plural(f['n'], t['alike'], lang), w=t['third'][i][x['third']]))}</span></div>")
    rest = f["n"] - f["ext"] - f["start"]
    parts = [p for p in (("a", t["f_ext"][i], f["ext"]), ("o", t["f_start"][i], f["start"]), ("e", t["f_none"], rest)) if p[2]]
    out += ("<div class=sp aria-hidden=true>" + "".join(f"<i class={c} style='flex:{k} 0 0'></i>" for c, _l, k in parts)
            + "</div><div class=lg>" + "".join(f"<span><i class={c}></i>{esc(lb)} <b>{share(k / f['n'], lang)}</b></span>"
                                               for c, lb, k in parts) + "</div></div>")
    dec = f["ext"] + f["start"]
    if x["third"] == 2 and dec and wilson(f["ext"], dec)[0] > .5:
        out += f"<p>{esc(t['f_near'][i])}</p>"
    return head, out + "</details>"


def days_html(d, t, lang, now):
    """The last week day by day: the change and what carried it. "" for a report from before 24.12."""
    from makrosit import btcminuta as B
    if not d.get("days"):
        return ""
    li = ""
    for r in d["days"]:
        c = r["chg"]
        w = t["dw"][r["kind"]][r["turn"] if r["kind"] == "calm" else 0 if r["sign"] > 0 else 1]
        st = B.STEP.get(r["kind"])
        tone = "n" if st is None else "l" if st < 3 else "b" if st == 3 else "s"
        day = _utc_day(r["t"], lang)
        li += (f"<li class=k-{tone}><span class=d>{esc(t['today'] if r['part'] and now // 86400 == r['t'] // 86400 else day)}</span>"
               f"<b class={'up' if r['sign'] > 0 else 'dn' if r['sign'] < 0 else 'ca'}>{esc(pct(c, lang, 1))}</b><span class=w>{esc(w)}</span></li>")
    note = t["days_n"].format(h=when(d["days"][0]["t"], lang, day=False))
    return f"<h3>{t['days']}</h3><ul class=bm-d>{li}</ul><p class=bm-m>{esc(note)}</p>"


def _utc_day(ts, lang):
    x = dt.datetime.fromtimestamp(ts, dt.timezone.utc)
    return f"{DOW[x.weekday()]} {x.day}.{x.month}." if lang == "hr" else f"{x:%a, %b} {x.day}"


def how_html(t, app=False):
    """app: the card of the application, which never names where the numbers come from (26.12.)."""
    a, b = t["look"]
    return (f"<details><summary>{t['how']}</summary>"
            + "".join(f"<p><b>{esc(h)}.</b> {esc(x)}</p>" for h, x in t["how_t"]) + f"<p>{esc(t['how_r'])}</p>"
            f"<p>{esc(a)}<a href='{GLASS}' target=_blank rel='noopener nofollow'>Coinglass</a>{esc(b)}</p>"
            f"<p class=bm-m>{esc(t['src_app' if app else 'src'])}</p></details>")


def head_text(d, t, lang, now):
    from makrosit import btcminuta as B
    mv, kind = d.get("mv"), d["kind"]
    if not mv:
        g, w = B.sign_of(d), kind
        if not g:
            dy = d.get("day")
            return t["head"]["calm"].format(x=f" ({pct(dy['chg'], lang, 1)})" if dy else "")
        w = ("mixed_sq" if d["day"]["forced"] else "mixed_lev") if w == "mixed" else w
        return t["dhead"][w][0 if g > 0 else 1].format(x=pct(abs(d["day"]["chg"]), lang, 1, signed=False))
    i = 0 if mv["sign"] > 0 else 1
    if mv["kept"] <= B.GONE:           # the present first: the move is no longer there
        return t["head"]["gone" if mv["kept"] <= .02 else "nearly"][i]
    if kind == "mixed":
        kind = "mixed_sq" if (d.get("liq") or {}).get("forced") else "mixed_lev"
    return t["head"][kind][i].format(w=daypart(mv["t0"], now, t, lang))


def card(lang, d, now=None, hid="", after="", kratko=False):
    """The card in one language, "" without a report. hid: attributes of its heading (id on the public page); after: ready
    HTML under the answer to "spot or leverage?" (the app's conclusion), left out with the verdict when the data is too old.
    kratko (25.12., /pregled): open are the answer, the conclusion, one sentence and the chart; all the rest of the same card
    is folded behind "Više". The public page keeps the whole card open."""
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
        if d["kind"] != "nodata" and (d.get("oi") is None or d.get("liq") is None or d["liq"]["partial"]):
            line += " " + t["part"]
    else:
        dy = d.get("day")
        line = (t["dline"].format(n=t["now_p"][late].format(t=clock), p=p, p0=price(dy["p0"], lang)) if dy else
                t["calm"][late].format(p=p, t=clock))
    rows = "".join(f"<li><details><summary><span class='i {c}' aria-hidden=true>{ICON[c]}</span><span class=t><span>{esc(lb)}</span>"
                   f"<b>{esc(w)}</b></span></summary><p>{esc(x)}</p></details></li>" for c, lb, w, x in signs(d, t, lang, late))
    v, dot, v2 = head_text(d, t, lang, now).partition(". ")      # the reason big, what helped it smaller
    v += dot.strip()
    past, fold = next_html(d, t, lang)
    if kratko:
        return (top + (f"<p class=bm-late>{esc(t['late'].format(t=at))}</p>" if late else "") + label_html(d, t) + after
                + f"<p class=bm-v>{esc(v)}</p>{chart(d, t, lang, late)}<details class=bm-vise><summary>{esc(VISE[lang])}</summary>"
                + (f"<p class=bm-v2>{esc(v2)}</p>" if v2 else "") + f"<p>{esc(line)}</p>{days_html(d, t, lang, now)}{market_line(d, t, lang)}"
                  f"<div class=bm-w><div><ul class=bm-s>{rows}</ul><p class='bm-m bm-key'>{esc(t['key'])}</p></div>"
                  f"<div>{past}<div class=bm-f>{fold}{how_html(t, True)}</div></div></div></details><p class=bm-m>{t['nfa']}</p>"
                ).replace(" %", "\u00a0%").replace(" $", "\u00a0$")
    return (top + (f"<p class=bm-late>{esc(t['late'].format(t=at))}</p>" if late else "")
            + label_html(d, t) + after
            + f"<p class=bm-v>{esc(v)}</p>{f'<p class=bm-v2>{esc(v2)}</p>' if v2 else ''}<p>{esc(line)}</p>{days_html(d, t, lang, now)}{market_line(d, t, lang)}<div class=bm-w><div>{chart(d, t, lang, late)}"
              f"<ul class=bm-s>{rows}</ul><p class='bm-m bm-key'>{esc(t['key'])}</p></div>"
              f"<div>{past}<div class=bm-f>{fold}{how_html(t)}</div></div></div><p class=bm-m>{t['nfa']}</p>"
            ).replace(" %", "\u00a0%").replace(" $", "\u00a0$")


def spot_html(lang, d, now=None):
    """Only the answer to "spot or leverage?" (/trziste); "" without a report or once it is too old for a verdict."""
    now = now or time.time()
    if not d or not d.get("ts") or now - d["ts"] > HIDE:
        return ""
    t = T[lang]
    late = f"<p class=bm-late>{esc(t['late'].format(t=when(d['ts'], lang)))}</p>" if now - d["ts"] > LATE else ""
    return (late + label_html(d, t)).replace(" %", "\u00a0%").replace(" $", "\u00a0$")


def public_html(lang, d=None, now=None):
    """The block of the public macro page (one language). Its h2 gives the page's row of section chips (ui/secnav) one."""
    from makrosit import btcminuta as B
    c = card(lang, B.load() if d is None else d, now, hid=" id=g-btc")
    return f"<section class=bm>{c}</section><style>{CSS}</style>" if c else ""


def app_html(d=None, now=None, after=None):
    """The first card of /pregled: both languages, the page's language shows one (as ui/makrosit.app_block). after:
    {lang: HTML} for card()."""
    from makrosit import btcminuta as B
    d = B.load() if d is None else d
    cs = {lang: card(lang, d, now, " class=nosec", (after or {}).get(lang, ""), kratko=True) for lang in ("hr", "en")}
    if not cs["hr"]:
        return ""
    return "".join(f'<section class="bm bm-{lang}" lang={lang} translate=no>{c}</section>' for lang, c in cs.items()) \
        + f"<style>{CSS}{APP_CSS}</style>"
