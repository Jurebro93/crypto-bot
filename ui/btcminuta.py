"""The card "Bitcoin in a minute" (23.12.2026.): first card of /pregled and near the top of the public macro page.

Reads one stored report (makrosit/btcminuta.load: numbers and the verdict's name) and puts it into words a 13-year-old
understands, both languages by hand. No network, no JavaScript, nothing computed from our limits is shown as a limit.
Older than LATE: the time is said; older than HIDE: no verdict. "What could be next" is a count of past cases with n,
never a forecast; under HIST_MIN cases no share is shown. Times: Zagreb in Croatian, UTC in English.
"""
import datetime as dt
import math
import time

from makrosit.tumac import num, pct, price, usd
from ui.html import esc

LATE, HIDE = 3 * 3600, 12 * 3600
GLASS = "https://www.coinglass.com/"
ICON = {"g": "✓", "y": "!", "r": "✕", "n": "?"}

CSS = """
.bm{border:1px solid var(--line);border-radius:16px;background:var(--card,var(--bg,#fff));color:var(--fg);padding:16px;
margin:14px 0 18px;font-variant-numeric:tabular-nums;min-width:0;overflow-wrap:anywhere}
.bm .bm-k{display:flex;flex-wrap:wrap;justify-content:space-between;gap:2px 10px;font-size:13px;color:var(--mut);margin:0 0 6px}
.bm .bm-k b{color:var(--fg);font-weight:650}
.bm .bm-v{font-size:20px;line-height:1.35;font-weight:700;letter-spacing:-.01em;margin:0 0 6px;text-wrap:pretty}
.bm p{margin:0 0 8px;font-size:15px;line-height:1.5;max-width:70ch}
.bm .bm-m{font-size:13px;line-height:1.45;color:var(--mut)}
.bm .bm-late{border:1px dashed var(--line2,var(--line));border-radius:10px;padding:8px 10px;font-size:14px}
.bm h4{font-size:16px;font-weight:650;margin:18px 0 6px;color:var(--fg)}
.bm-c{position:relative;height:150px;margin:12px 0 4px}
.bm-c svg{position:absolute;inset:0;width:100%;height:100%;overflow:visible}
.bm-c .z{fill:var(--acc);fill-opacity:.09}.bm-c .l{fill:none;stroke:var(--acc);stroke-width:2;stroke-linejoin:round;stroke-linecap:round}
.bm-c .h{fill:transparent}
.bm-c i{position:absolute;width:9px;height:9px;margin:-4.5px 0 0 -4.5px;border-radius:50%;background:var(--acc);
box-shadow:0 0 0 2px var(--card,var(--bg,#fff));pointer-events:none}
.bm-c span{position:absolute;font-size:12px;line-height:1.2;white-space:nowrap;color:var(--fg);pointer-events:none}
.bm-c span small{display:block;font-size:11px;color:var(--mut)}
.bm-x{display:flex;justify-content:space-between;font-size:11px;color:var(--mut);border-top:1px solid var(--line);padding-top:4px}
.bm ul.bm-s{list-style:none;margin:14px 0 0;padding:0}
.bm-s li{display:grid;grid-template-columns:24px minmax(0,1fr);gap:0 10px;padding:9px 0;margin:0;border-top:1px solid var(--line)}
.bm-s .i{width:22px;height:22px;border-radius:50%;display:grid;place-items:center;font-size:13px;font-weight:800;line-height:1;
color:var(--c);background:color-mix(in srgb,var(--c) 16%,transparent);box-shadow:inset 0 0 0 1.5px var(--c)}
.bm-s .g{--c:var(--good,#16a34a)}.bm-s .y{--c:var(--warn,#d97706)}.bm-s .r{--c:var(--bad,#dc2626)}.bm-s .n{--c:var(--mut)}
.bm-s .t{display:flex;flex-wrap:wrap;justify-content:space-between;gap:0 10px;font-size:14px;color:var(--mut)}
.bm-s .t b{color:var(--fg);font-weight:650;white-space:nowrap}
.bm-s .d{font-size:14.5px;line-height:1.45;margin-top:1px}
.bm-b{margin:10px 0 12px}.bm-b .t{display:flex;justify-content:space-between;gap:10px;font-size:14.5px;margin:0 0 5px}
.bm-b .t b{white-space:nowrap}
.bm-b .bm-tr{position:relative;height:10px;border-radius:4px;background:color-mix(in srgb,var(--mut) 18%,transparent)}
.bm-b .bm-tr>i{position:absolute;left:0;top:0;bottom:0;border-radius:4px;background:var(--acc)}
.bm-b .bm-tr>u{position:absolute;top:-4px;bottom:-4px;width:2px;margin-left:-1px;background:var(--fg)}
.bm-b .sp{display:flex;gap:2px;height:14px}.bm-b .sp i{border-radius:3px;min-width:3px}
.bm-b .a{background:var(--acc)}.bm-b .o{background:var(--acc2,#0fb5a0)}.bm-b .e{background:var(--mut);opacity:.45}
.bm-b .lg{display:flex;flex-wrap:wrap;gap:2px 14px;font-size:13.5px;margin:6px 0 0}
.bm-b .lg i{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:6px}
.bm details{margin:12px 0 6px;border:0;border-top:1px solid var(--line);padding:10px 0 0;background:none}
.bm summary{cursor:pointer;font-weight:650;font-size:15px;padding:4px 0}
.bm details p{margin:8px 0}
@media(min-width:900px){.bm{padding:20px 22px}.bm .bm-w{display:grid;grid-template-columns:minmax(0,1.15fr) minmax(0,1fr);gap:0 34px;
align-items:start}.bm-c{height:190px}.bm .bm-w h4:first-child{margin-top:14px}}
"""
APP_CSS = (".bm-en{display:none}html[lang=en] .bm-en{display:block}html[lang=en] .bm-hr{display:none}")

T = {
 "hr": {
  "name": "Bitcoin u minuti", "asof": "podaci od {t}",
  "late": "Podaci kasne: zadnji su od {t}.",
  "hide": "Podaci kasne više od 12 sati (zadnji su od {t}), pa ocjenu ne prikazujemo. Vratit će se sama kad stignu novi.",
  "head": {
   "spot": ("Bitcoin je skočio jer su ga ljudi stvarno kupovali.", "Bitcoin je pao jer su ga ljudi stvarno prodavali."),
   "leverage": ("Bitcoin su podigle uglavnom oklade s posuđenim novcem, ne stvarna kupnja.",
                "Bitcoin su spustile uglavnom oklade s posuđenim novcem, ne stvarna prodaja."),
   "squeeze": ("Bitcoin je skočio najviše zato što su neki igrači bili prisiljeni kupovati.",
               "Bitcoin je pao najviše zato što su neki igrači bili prisiljeni prodavati."),
   "mixed_sq": ("Bitcoin je skočio: ljudi su ga stvarno kupovali, a prisilne kupnje su skok pojačale.",
                "Bitcoin je pao: ljudi su ga stvarno prodavali, a prisilne prodaje su pad pojačale."),
   "mixed_lev": ("Bitcoin je skočio: ljudi su ga stvarno kupovali, a oklade s posuđenim novcem su skok pojačale.",
                 "Bitcoin je pao: ljudi su ga stvarno prodavali, a oklade s posuđenim novcem su pad pojačale."),
   "unclear": ("Bitcoin je skočio, ali nijedan razlog se ne ističe.", "Bitcoin je pao, ali nijedan razlog se ne ističe."),
   "nodata": ("Bitcoin je skočio, ali nemamo dovoljno podataka da kažemo zašto.",
              "Bitcoin je pao, ali nemamo dovoljno podataka da kažemo zašto."),
   "calm": "Miran dan: Bitcoin nije napravio veliki pokret."},
  "part": "Dio podataka nedostaje, pa ovo vrijedi samo za ono što vidimo.",
  "move": ("Od {a} do {b} cijena je narasla s {p0} na {p1} ({x}). Sada je {p}: ", "Od {a} do {b} cijena je pala s {p0} na {p1} ({x}). Sada je {p}: "),
  "kept": ("ostalo je oko {k} skoka.", "još je tu oko {k} pada."),
  "kept_all": ("skok je gotovo cijeli ostao.", "pad je gotovo cijeli ostao."),
  "kept_no": ("skok je već nestao.", "pad je već nadoknađen."),
  "calm": "Sada je {p}. U zadnja 24 sata nema ničeg naglog.",
  "start": "početak", "top": "vrh", "bottom": "dno", "now": "sada", "chart": "Cijena Bitcoina u zadnjih 36 sati",
  "zone": "Obojeni dio je sam skok.", "zone_d": "Obojeni dio je sam pad.",
  "miss": "Nema podatka", "miss_d": "Ovaj podatak sada nemamo, pa ga ne pogađamo.",
  "spot": ("Prava kupnja", "Prava prodaja", "Kupnja i prodaja"),
  "spot_up": {"strong": ("g", "Jaka", "Ljudi su svojim novcem kupili oko {b} BTC više nego što su prodali{c}."),
              "weak": ("y", "Slaba", "Ljudi su svojim novcem kupili samo malo više nego što su prodali{c}."),
              "none": ("r", "Nema je", "Ljudi svojim novcem nisu kupovali više nego što su prodavali, pa skok nema čvrst temelj{c}.")},
  "spot_dn": {"strong": ("r", "Jaka", "Ljudi su prodali oko {b} BTC više nego što su kupili{c}."),
              "weak": ("y", "Slaba", "Ljudi su prodali samo malo više nego što su kupili{c}."),
              "none": ("g", "Nema je", "Ljudi nisu prodavali više nego što su kupovali{c}.")},
  "spot_calm": {"up": ("g", "Više kupuju", "U zadnja 24 sata ljudi su kupili više nego što su prodali."),
                "dn": ("y", "Više prodaju", "U zadnja 24 sata ljudi su prodali više nego što su kupili."),
                "none": ("g", "Podjednako", "U zadnja 24 sata kupnje i prodaje su podjednake.")},
  "prem": {"up": "; na američkoj burzi Coinbase cijena je bila jača nego inače",
           "down": "; na američkoj burzi Coinbase cijena je bila slabija nego inače",
           "same": "; na američkoj burzi Coinbase nije bilo ništa neobično"},
  "debt": "Oklade s posuđenim novcem",
  "debt_w": {"hot": ("r", "Puno novih"), "up": ("y", "Rastu"), "flat": ("g", "Mirno"), "down": ("g", "Manje ih je"),
             "cost": ("r", "Skupe")},
  "debt_t": "Sada ih je {x} nego {w}, a naknada za njih je {f}.",
  "debt_same": "Sada ih je otprilike jednako kao {w}, a naknada za njih je {f}.",
  "debt_nofund": "Sada ih je {x} nego {w}.", "debt_same_nofund": "Sada ih je otprilike jednako kao {w}.",
  "more": "{x} više", "less": "{x} manje",
  "when": ("prije skoka", "prije pada", "jučer u ovo vrijeme"),
  "fund": {"hot": "visoka", "ok": "obična", "neg": "obrnuta: plaćaju je oni koji se klade na pad"},
  "liq": ("Prisilne kupnje", "Prisilne prodaje", "Prisilna zatvaranja"),
  "liq_much": ("Puno", "Tko se kladio na pad, morao je kupiti natrag (barem {u}), i to je guralo cijenu gore.",
               "Tko se posuđenim novcem kladio na rast, morao je prodati (barem {u}), i to je guralo cijenu dolje."),
  "liq_few": ("Malo", "Malo je igrača bilo prisiljeno kupovati, pa to nije glavni razlog skoka.",
              "Malo je igrača bilo prisiljeno prodavati, pa to nije glavni razlog pada."),
  "liq_calm": {True: ("y", "Puno", "Burze su silom zatvorile neobično mnogo oklada (barem {u})."),
               False: ("g", "Malo", "Burze nisu silom zatvarale neobično mnogo oklada.")},
  "kept_l": ("Je li kupnja ostala?", "Je li prodaja ostala?"),
  "kept_t": {"more": ("Još rastu", "Nakon vrha ljudi su nastavili kupovati više nego što prodaju.",
                      "Nakon dna ljudi su nastavili prodavati više nego što kupuju."),
             "all": ("Ostala je", "Gotovo sva ta kupnja još je tu.", "Gotovo sva ta prodaja još je tu."),
             "ok": ("Ostala je", "Od te kupnje ostalo je oko {k}; samo mali dio je već prodan.",
                    "Od te prodaje ostalo je oko {k}; samo mali dio je otkupljen."),
             "mid": ("Dijelom", "Od te kupnje ostalo je oko {k}, ostatak je već prodan.",
                     "Od te prodaje ostalo je oko {k}, ostatak je otkupljen."),
             "low": ("Nestala je", "Gotovo sva ta kupnja već je prodana.", "Gotovo sva ta prodaja već je otkupljena."),
             "soon": ("Prerano", "Vrh je bio u zadnjih sat vremena, pa se još ne vidi.",
                      "Dno je bilo u zadnjih sat vremena, pa se još ne vidi.")},
  "trend": "Dugi smjer",
  "tr_up": ("Prema gore", "Cijena je iznad prosjeka zadnjih 200 dana ({m})."),
  "tr_dn": ("Prema dolje", "Cijena je ispod prosjeka zadnjih 200 dana ({m}), pa dugi smjer još nije dobar."),
  "next": "Što bi moglo biti sljedeće",
  "next_p": ("Ne znamo budućnost. Možemo samo prebrojiti što je bilo prije. Od {y}. do danas Bitcoin je imao {n} sličnih naglih skokova.",
             "Ne znamo budućnost. Možemo samo prebrojiti što je bilo prije. Od {y}. do danas Bitcoin je imao {n} sličnih naglih padova."),
  "b24": "Cijena viša nakon 24 sata", "b7": "Cijena viša nakon 7 dana",
  "of": "{p} (n = {n})", "usual": "Crta pokazuje obično: {a} nakon 24 sata i {b} nakon 7 dana.",
  "toss": "Razlika od običnog dana je premala da bi nešto značila: gotovo kao bacanje novčića.",
  "diff_up": "Cijena je kasnije bila viša nešto češće nego inače, ali to nije sigurnost.",
  "diff_dn": "Cijena je kasnije bila viša rjeđe nego inače, ali to nije sigurnost.",
  "first": ("Kad je cijena stajala kao sada ({w}), što je u 7 dana došlo prvo?",) * 2,
  "third": (("blizu početka skoka", "na sredini skoka", "blizu vrha"), ("blizu početka pada", "na sredini pada", "blizu dna")),
  "f_ext": ("opet vrh", "opet dno"), "f_start": "opet početak", "f_none": "ništa jasno",
  "f_toss": "Nijedno nije bilo jasno češće: gotovo kao bacanje novčića.",
  "f_near": ("To je i očekivano: vrh je bio bliže nego početak.", "To je i očekivano: dno je bilo bliže nego početak."),
  "few": "Premalo slučajeva za postotak (n = {n}).",
  "gone": ("Skok je već nestao, pa ne uspoređujemo vrh i početak.", "Pad je već nadoknađen, pa ne uspoređujemo dno i početak."),
  "nohist": "Ovaj pokret nije bio dovoljno nagao da ga pošteno usporedimo s prošlima.",
  "range": "Za običan dan smjer ne znamo. U zadnjih {n} dana razlika između najniže i najviše cijene u danu najčešće je bila oko {x}, to je sada oko {u}.",
  "range2": "Običan dan: razlika između najniže i najviše cijene je oko {x} (zadnjih {n} dana), to je sada oko {u}.",
  "how": "Kako se ovo čita",
  "how_t": (("Prava kupnja (spot)", "Ljudi svojim novcem kupe Bitcoin i zadrže ga. Kao kad u razredu više djece želi istu sličicu: cijena raste jer je stvarno žele."),
            ("Oklade s posuđenim novcem (leverage)", "Netko s 10 $ posudi još 90 $ i kladi se. Cijena može brzo narasti, ali i brzo pasti, jer već mali pad pojede njegovih 10 $."),
            ("Prisilna kupnja (short squeeze)", "Tko se kladio na pad, a cijena raste, mora kupiti natrag. To gura cijenu još više, ali prestane kad takvih ponestane.")),
  "how_r": "Najčvršći je skok s pravom kupnjom koja ostane. Najkrhkiji je onaj u kojem rastu samo oklade.",
  "look": ("Želiš sam pogledati? Na stranici ", " otvori „Spot CVD” (prava kupnja), „Open Interest” i „Funding” (oklade i njihova cijena) te „Liquidations” (prisilna zatvaranja)."),
  "src": "Izvori: Binance (cijena, prava kupnja, oklade), Bybit i OKX (prisilna zatvaranja), Coinbase. Kupnju mjerimo samo na Binanceu, a prisilna zatvaranja su najmanji broj koji vidimo.",
  "nfa": "Nije financijski savjet."},
 "en": {
  "name": "Bitcoin in a minute", "asof": "data from {t}",
  "late": "The data is late: the newest is from {t}.",
  "hide": "The data is more than 12 hours late (the newest is from {t}), so we show no verdict. It comes back by itself with new data.",
  "head": {
   "spot": ("Bitcoin jumped because people really bought it.", "Bitcoin fell because people really sold it."),
   "leverage": ("Bitcoin was lifted mostly by bets with borrowed money, not by real buying.",
                "Bitcoin was pushed down mostly by bets with borrowed money, not by real selling."),
   "squeeze": ("Bitcoin jumped mostly because some traders were forced to buy.",
               "Bitcoin fell mostly because some traders were forced to sell."),
   "mixed_sq": ("Bitcoin jumped: people really bought it, and forced buying made the jump bigger.",
                "Bitcoin fell: people really sold it, and forced selling made the fall bigger."),
   "mixed_lev": ("Bitcoin jumped: people really bought it, and bets with borrowed money made the jump bigger.",
                 "Bitcoin fell: people really sold it, and bets with borrowed money made the fall bigger."),
   "unclear": ("Bitcoin jumped, but no single reason stands out.", "Bitcoin fell, but no single reason stands out."),
   "nodata": ("Bitcoin jumped, but we do not have enough data to say why.",
              "Bitcoin fell, but we do not have enough data to say why."),
   "calm": "A calm day: Bitcoin made no big move."},
  "part": "Some of the data is missing, so this holds only for what we can see.",
  "move": ("From {a} to {b} the price rose from {p0} to {p1} ({x}). It is {p} now: ", "From {a} to {b} the price fell from {p0} to {p1} ({x}). It is {p} now: "),
  "kept": ("about {k} of the jump is still there.", "about {k} of the fall is still there."),
  "kept_all": ("almost all of the jump is still there.", "almost all of the fall is still there."),
  "kept_no": ("the jump is already gone.", "the fall is already made up."),
  "calm": "It is {p} now. Nothing sudden in the last 24 hours.",
  "start": "start", "top": "top", "bottom": "bottom", "now": "now", "chart": "Bitcoin's price over the last 36 hours",
  "zone": "The shaded part is the jump itself.", "zone_d": "The shaded part is the fall itself.",
  "miss": "No data", "miss_d": "We do not have this reading right now, so we do not guess it.",
  "spot": ("Real buying", "Real selling", "Buying and selling"),
  "spot_up": {"strong": ("g", "Strong", "With their own money, people bought about {b} BTC more than they sold{c}."),
              "weak": ("y", "Weak", "With their own money, people bought only a little more than they sold{c}."),
              "none": ("r", "Not seen", "People did not buy more with their own money than they sold, so the jump has no firm ground{c}.")},
  "spot_dn": {"strong": ("r", "Strong", "People sold about {b} BTC more than they bought{c}."),
              "weak": ("y", "Weak", "People sold only a little more than they bought{c}."),
              "none": ("g", "Not seen", "People did not sell more than they bought{c}.")},
  "spot_calm": {"up": ("g", "More buying", "In the last 24 hours people bought more than they sold."),
                "dn": ("y", "More selling", "In the last 24 hours people sold more than they bought."),
                "none": ("g", "About even", "In the last 24 hours buying and selling were about even.")},
  "prem": {"up": "; on the US exchange Coinbase the price was stronger than usual",
           "down": "; on the US exchange Coinbase the price was weaker than usual",
           "same": "; on the US exchange Coinbase nothing was unusual"},
  "debt": "Bets with borrowed money",
  "debt_w": {"hot": ("r", "Many new ones"), "up": ("y", "Growing"), "flat": ("g", "Calm"), "down": ("g", "Fewer"),
             "cost": ("r", "Expensive")},
  "debt_t": "There are {x} now than {w}, and the fee for holding them is {f}.",
  "debt_same": "There are about as many now as {w}, and the fee for holding them is {f}.",
  "debt_nofund": "There are {x} now than {w}.", "debt_same_nofund": "There are about as many now as {w}.",
  "more": "{x} more", "less": "{x} fewer",
  "when": ("before the jump", "before the fall", "at this time yesterday"),
  "fund": {"hot": "high", "ok": "normal", "neg": "reversed: those betting on a fall pay it"},
  "liq": ("Forced buying", "Forced selling", "Forced closings"),
  "liq_much": ("A lot", "Those who had bet on a fall had to buy back (at least {u}), and that pushed the price up.",
               "Those who had bet on a rise with borrowed money had to sell (at least {u}), and that pushed the price down."),
  "liq_few": ("Little", "Few traders were forced to buy, so this is not the main reason for the jump.",
              "Few traders were forced to sell, so this is not the main reason for the fall."),
  "liq_calm": {True: ("y", "A lot", "Exchanges closed unusually many bets by force (at least {u})."),
               False: ("g", "Little", "Exchanges did not close unusually many bets by force.")},
  "kept_l": ("Did the buying stay?", "Did the selling stay?"),
  "kept_t": {"more": ("Still growing", "After the top people kept buying more than they sold.",
                      "After the bottom people kept selling more than they bought."),
             "all": ("It stayed", "Almost all of that buying is still there.", "Almost all of that selling is still there."),
             "ok": ("It stayed", "About {k} of that buying is still there; only a small part has been sold.",
                    "About {k} of that selling is still there; only a small part has been bought back."),
             "mid": ("Partly", "About {k} of that buying is still there, the rest has been sold.",
                     "About {k} of that selling is still there, the rest has been bought back."),
             "low": ("It is gone", "Almost all of that buying has been sold already.",
                     "Almost all of that selling has been bought back already."),
             "soon": ("Too early", "The top was within the last hour, so it does not show yet.",
                      "The bottom was within the last hour, so it does not show yet.")},
  "trend": "Long direction",
  "tr_up": ("Upwards", "The price is above its average of the last 200 days ({m})."),
  "tr_dn": ("Downwards", "The price is below its average of the last 200 days ({m}), so the long direction is not good yet."),
  "next": "What could be next",
  "next_p": ("We do not know the future. We can only count what happened before: since {y} Bitcoin had {n} similar sudden jumps.",
             "We do not know the future. We can only count what happened before: since {y} Bitcoin had {n} similar sudden falls."),
  "b24": "Price higher after 24 hours", "b7": "Price higher after 7 days",
  "of": "{p} (n = {n})", "usual": "The mark shows the usual: {a} after 24 hours and {b} after 7 days.",
  "toss": "The difference from an ordinary day is too small to mean anything: almost a coin toss.",
  "diff_up": "The price was higher later somewhat more often than usual, but that is no certainty.",
  "diff_dn": "The price was higher later less often than usual, but that is no certainty.",
  "first": ("When the price stood where it is now ({w}), what came first within 7 days?",) * 2,
  "third": (("near the start of the jump", "in the middle of the jump", "near the top"),
            ("near the start of the fall", "in the middle of the fall", "near the bottom")),
  "f_ext": ("the top again", "the bottom again"), "f_start": "the start again", "f_none": "nothing clear",
  "f_toss": "Neither was clearly more common: almost a coin toss.",
  "f_near": ("That is to be expected: the top was closer than the start.", "That is to be expected: the bottom was closer than the start."),
  "few": "Too few cases for a share (n = {n}).",
  "gone": ("The jump is already gone, so we do not compare the top and the start.",
           "The fall is already made up, so we do not compare the bottom and the start."),
  "nohist": "This move was not sudden enough to compare it fairly with past ones.",
  "range": "On an ordinary day we do not know the direction. Over the last {n} days the gap between a day's lowest and highest price was typically about {x}, which is about {u} now.",
  "range2": "An ordinary day: the gap between the lowest and the highest price is about {x} (last {n} days), which is about {u} now.",
  "how": "How to read this",
  "how_t": (("Real buying (spot)", "People buy Bitcoin with their own money and keep it. Like a sticker that more kids in class want: the price rises because they really want it."),
            ("Bets with borrowed money (leverage)", "Someone with $10 borrows another $90 and bets. The price can rise fast but also fall fast, because even a small drop eats their $10."),
            ("Forced buying (short squeeze)", "Those who bet on a fall must buy back when the price rises. That pushes it even higher, but it stops once they run out.")),
  "how_r": "The firmest jump has real buying that stays. The most fragile one has only growing bets.",
  "look": ("Want to look yourself? On ", " open “Spot CVD” (real buying), “Open Interest” and “Funding” (the bets and their fee) and “Liquidations” (forced closings)."),
  "src": "Sources: Binance (price, real buying, bets), Bybit and OKX (forced closings), Coinbase. We measure buying on Binance only, and the forced closings are the smallest number we can see.",
  "nfa": "Not financial advice."},
}


def when(ts, lang, day=True):
    """"22.12. u 21 h" in Zagreb / "Dec 22, 20:00 UTC"."""
    d = dt.datetime.fromtimestamp(ts, dt.timezone.utc)
    if lang == "hr":
        try:
            from zoneinfo import ZoneInfo
            d = d.astimezone(ZoneInfo("Europe/Zagreb"))
        except Exception:  # noqa: BLE001 - no zone data on the machine: winter time is closer than nothing
            d = d + dt.timedelta(hours=1)
        return (f"{d.day}.{d.month}. u " if day else "") + f"{d:%H:%M}"
    return (f"{d:%b} {d.day}, " if day else "") + f"{d:%H:%M} UTC"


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


def chart(d, t, lang):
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
    marks.append((pts[-1][0], pts[-1][1], t["now"], not mv or mv["sign"] > 0))
    a, b = pts[0][0], pts[-1][0]
    lo, hi = min(p for _t, p in pts), max(p for _t, p in pts)
    pad = (hi - lo) or hi * .01

    def x(v):
        return 100 * (v - a) / ((b - a) or 1)

    def y(v):   # room for the labels above and below the line
        return 24 + 48 * (hi - v) / pad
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
    cap = t["chart"] + ("" if not mv else ". " + t["zone" if mv["sign"] > 0 else "zone_d"])
    return (f"<div class=bm-c role=img aria-label='{esc(cap)}'><svg viewBox='0 0 100 100' preserveAspectRatio=none>{zone}"
            f"<polyline class=l points='{line}' vector-effect=non-scaling-stroke />{hit}</svg>{lab}</div>"
            f"<div class=bm-x><span>{esc(when(a, lang))}</span><span>{esc(when(b, lang))}</span></div>"
            f"<p class=bm-m style='margin-top:4px'>{esc(cap)}{'' if cap.endswith('.') else '.'}</p>")


def signs(d, t, lang):
    """[(tone, label, word, sentence)], tone g / y / r / n (no data)."""
    mv = d.get("mv")
    sg = mv["sign"] if mv else 0
    i = 0 if sg > 0 else 1 if sg < 0 else 2
    out = []
    s = d["spot"]
    if sg:
        size = s["size"] if s["btc"] * sg > 0 else "none"
        tone, word, txt = t["spot_up" if sg > 0 else "spot_dn"][size]
        b = abs(s["btc"])
        txt = txt.format(b=num(round(b, -1), lang), c=t["prem"].get(d.get("prem"), ""))
    else:
        tone, word, txt = t["spot_calm"]["none" if s["size"] == "none" else "up" if s["btc"] > 0 else "dn"]
    out.append((tone, t["spot"][i], word, txt))

    from makrosit import btcminuta as B
    oi, fu = d.get("oi"), d.get("fund")
    if oi:
        v = oi["now"]
        f = None if fu is None else "hot" if fu >= B.FUND_HOT else "neg" if fu <= B.FUND_NEG else "ok"
        k = ("hot" if v >= B.OI_HOT else "cost" if f == "hot" else "up" if v >= B.OI_UP else "down" if v <= -B.OI_UP
             else "flat")
        same = abs(v) < 0.005
        txt = t[("debt_same" if same else "debt_t") if f else ("debt_same_nofund" if same else "debt_nofund")].format(
            x=t["more" if v > 0 else "less"].format(x=pct(abs(v), lang, 1, signed=False)), w=t["when"][i],
            f=t["fund"].get(f, ""))
        out.append((*t["debt_w"][k], txt))
        out[-1] = (out[-1][0], t["debt"], out[-1][1], txt)
    else:
        out.append(("n", t["debt"], t["miss"], t["miss_d"]))

    q = d.get("liq")
    if not q:
        out.append(("n", t["liq"][i], t["miss"], t["miss_d"]))
    elif sg:
        x = t["liq_much" if q["forced"] else "liq_few"]
        out.append(("y" if q["forced"] else "g", t["liq"][i], x[0],
                    x[1 + i].format(u=_usd(q["short"] if sg > 0 else q["long"], lang))))
    else:
        tone, word, txt = t["liq_calm"][bool(q["forced"])]
        out.append((tone, t["liq"][2], word, txt.format(u=_usd(q["long"] + q["short"], lang))))

    if sg and s["btc"] * sg > 0 and s["size"] != "none":
        k = d.get("kept")
        c = ("soon" if k is None else "more" if k > 1.05 else "all" if k >= .97 else "ok" if k >= B.KEPT_OK else "mid" if k >= B.KEPT_LOW else "low")
        tone = {"soon": "n", "mid": "y", "low": "r" if sg > 0 else "g"}.get(c, "g" if sg > 0 else "r")
        x = t["kept_t"][c]
        out.append((tone, t["kept_l"][i], x[0], x[1 + i].format(k=share(min(k or 0, 1), lang))))
    m = d.get("ma200")
    if m:
        up = d["price"] >= m
        x = t["tr_up" if up else "tr_dn"]
        out.append(("g" if up else "r", t["trend"], x[0], x[1].format(m=price(m, lang))))
    else:
        out.append(("n", t["trend"], t["miss"], t["miss_d"]))
    return out


def _bar(label, k, n, usual, t, lang):
    return (f"<div class=bm-b><div class=t><span>{esc(label)}</span><b>{esc(t['of'].format(p=share(k / n, lang), n=n))}</b></div>"
            f"<div class=bm-tr><i style='width:{100 * k / n:.1f}%'></i>"
            f"<u style='left:{100 * usual:.1f}%'></u></div></div>")


def next_html(d, t, lang):
    from makrosit.btcminuta import HIST_MIN
    out = [f"<h4>{t['next']}</h4>"]
    rng = dict(n=d["range_n"], x=pct(d["range"], lang, 1, signed=False), u=price(round(d["range"] * d["price"], -2), lang))
    x, mv = d.get("hist"), d.get("mv")
    if not mv:
        return "".join(out) + f"<p>{esc(t['range'].format(**rng))}</p>"
    i = 0 if mv["sign"] > 0 else 1
    if not x or not x.get("usual"):
        return "".join(out) + f"<p>{esc(t['nohist'])}</p><p>{esc(t['range2'].format(**rng))}</p>"
    out.append(f"<p>{esc(t['next_p'][i].format(y=x['from'], n=x['n']))}</p>")
    n, us = x["n"], x["usual"]
    if n < HIST_MIN:
        out.append(f"<p>{esc(t['few'].format(n=n))}</p>")
    else:
        out.append(_bar(t["b24"], x["up24"], n, us["up24"], t, lang) + _bar(t["b7"], x["up7"], n, us["up7"], t, lang))
        off = []
        for k in ("up24", "up7"):
            lo, hi = wilson(x[k], n)
            off.append(1 if lo > us[k] else -1 if hi < us[k] else 0)
        say = "toss" if not any(off) or sum(off) == 0 else "diff_up" if sum(off) > 0 else "diff_dn"
        out.append(f"<p class=bm-m>{esc(t['usual'].format(a=share(us['up24'], lang), b=share(us['up7'], lang)))}</p>"
                   f"<p><b>{esc(t[say])}</b></p>")
    f = x.get("first")
    if x["third"] is None:
        out.append(f"<p>{esc(t['gone'][i])}</p>")
        return "".join(out)
    out.append(f"<div class=bm-b><div class=t><span>{esc(t['first'][i].format(w=t['third'][i][x['third']]))}</span></div>")
    if f["n"] < HIST_MIN:
        return "".join(out) + f"<p>{esc(t['few'].format(n=f['n']))}</p></div>"
    rest = f["n"] - f["ext"] - f["start"]
    parts = [("a", t["f_ext"][i], f["ext"]), ("o", t["f_start"], f["start"]), ("e", t["f_none"], rest)]
    parts = [p for p in parts if p[2]]
    out.append("<div class=sp aria-hidden=true>" + "".join(f"<i class={c} style='flex:{k} 0 0'></i>" for c, _l, k in parts)
               + "</div><div class=lg>" + "".join(f"<span><i class={c}></i>{esc(lb)} <b>{share(k / f['n'], lang)}</b></span>"
                                                  for c, lb, k in parts) + f"<span class=bm-m>n = {f['n']}</span></div></div>")
    dec = f["ext"] + f["start"]
    lo, hi = wilson(f["ext"], dec) if dec else (0, 1)
    if lo <= .5 <= hi:
        out.append(f"<p>{esc(t['f_toss'])}</p>")
    elif x["third"] == 2 and lo > .5:
        out.append(f"<p>{esc(t['f_near'][i])}</p>")
    return "".join(out)


def how_html(t):
    a, b = t["look"]
    return (f"<details><summary>{t['how']}</summary>"
            + "".join(f"<p><b>{esc(h)}.</b> {esc(x)}</p>" for h, x in t["how_t"]) + f"<p>{esc(t['how_r'])}</p>"
            f"<p>{esc(a)}<a href='{GLASS}' target=_blank rel='noopener nofollow'>Coinglass</a>{esc(b)}</p>"
            f"<p class=bm-m>{esc(t['src'])}</p></details>")


def head_text(d, t):
    mv, kind = d.get("mv"), d["kind"]
    if not mv:
        return t["head"]["calm"]
    if kind == "mixed":
        kind = "mixed_sq" if (d.get("liq") or {}).get("forced") else "mixed_lev"
    return t["head"][kind][0 if mv["sign"] > 0 else 1]


def card(lang, d, now=None):
    """The card in one language, "" without a report."""
    if not d or not d.get("ts"):
        return ""
    now = now or time.time()
    t = T[lang]
    at, age = when(d["ts"], lang), now - d["ts"]
    top = f"<div class=bm-k><b>{t['name']}</b><span>{esc(t['asof'].format(t=at))}</span></div>"
    if age > HIDE:
        return f"{top}<p class=bm-late>{esc(t['hide'].format(t=at))}</p>{how_html(t)}<p class=bm-m>{t['nfa']}</p>"
    mv = d.get("mv")
    if mv:
        i = 0 if mv["sign"] > 0 else 1
        k = mv["kept"]
        same = when(mv["t0"], "hr")[:6] == when(mv["t1"], "hr")[:6]
        line = t["move"][i].format(a=when(mv["t0"], lang), b=when(mv["t1"] + 3600, lang, day=not same), p0=price(mv["p0"], lang),
                                   p1=price(mv["p1"], lang), x=pct(mv["pct"], lang), p=price(d["price"], lang))
        line += t["kept_no" if k <= .02 else "kept_all" if k >= .97 else "kept"][i].format(k=share(k, lang))
        if d["kind"] != "nodata" and (d.get("oi") is None or d.get("liq") is None):
            line += " " + t["part"]
    else:
        line = t["calm"].format(p=price(d["price"], lang))
    rows = "".join(f"<li><span class='i {c}' aria-hidden=true>{ICON[c]}</span><div><div class=t><span>{esc(lb)}</span><b>{esc(w)}</b>"
                   f"</div><div class=d>{esc(x)}</div></div></li>" for c, lb, w, x in signs(d, t, lang))
    return (top + (f"<p class=bm-late>{esc(t['late'].format(t=at))}</p>" if age > LATE else "")
            + f"<p class=bm-v>{esc(head_text(d, t))}</p><p>{esc(line)}</p><div class=bm-w><div>{chart(d, t, lang)}"
              f"<ul class=bm-s>{rows}</ul></div><div>{next_html(d, t, lang)}{how_html(t)}</div></div><p class=bm-m>{t['nfa']}</p>")


def public_html(lang, d=None, now=None):
    """The block of the public macro page (one language)."""
    from makrosit import btcminuta as B
    c = card(lang, B.load() if d is None else d, now)
    return f"<section class=bm>{c}</section><style>{CSS}</style>" if c else ""


def app_html(d=None, now=None):
    """The first card of /pregled: both languages, the page's language shows one (as ui/makrosit.app_block)."""
    from makrosit import btcminuta as B
    d = B.load() if d is None else d
    cs = {lang: card(lang, d, now) for lang in ("hr", "en")}
    if not cs["hr"]:
        return ""
    return "".join(f'<section class="bm bm-{lang}" lang={lang} translate=no>{c}</section>' for lang, c in cs.items()) \
        + f"<style>{CSS}{APP_CSS}</style>"
