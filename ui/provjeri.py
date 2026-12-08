"""Free public tool "Provjeri influencera" / "Check an influencer" (28.11.2026, poslovni plan: besplatni paket).

  GET  /hr/provjeri-influencera, /check-influencer      the form, handles to try (the indexed influencer profiles)
  POST the same paths                                     one check: what the account's clean calls returned after
                                                          cost (ui/kolstats via ui/javniapi.influencer_result), plain
                                                          words and the sample size
3.12. (SEO): under the tool: how to read a result, the measured influencer histogram, a period slider, a guess-the-
number quiz, five signs of a paid call, a video facade (thumbnail until play), FAQ + JSON-LD and links to profiles.
Without a login a visitor gets DAILY checks a UTC day: counted per visitor cookie (ms_vid, random, set on the first
check) and per hashed address (IP_DAILY, so clearing cookies does not reset it); both counters live in league.db
provjere_dan as salted hashes. A handle we do not track gets a friendly message and the sign-up link, and is counted
too (otherwise the tool would list who we track). Results only: no formula, weight or threshold in the text.
"""
import hashlib
import re
import secrets
import sqlite3
import statistics
import time

from ui.html import esc

DAILY = 3
IP_DAILY = 6
COOKIE = "ms_vid"
COST = 0.03
SUGGEST_N = 8
SCHEMA = """CREATE TABLE IF NOT EXISTS provjere_dan (day TEXT, vkey TEXT, n INTEGER DEFAULT 0, PRIMARY KEY (day, vkey));"""

T = {
    "hr": dict(
        title="Provjeri influencera: što su stvarno donijeli kripto pozivi",
        desc="Upiši X račun kripto influencera i besplatno vidi što su njegovi pozivi Solana tokena donijeli nakon "
             "troška, s brojem izmjerenih poziva. Tri provjere dnevno.",
        h1="Provjeri influencera",
        lead="Upiši X račun influencera kojeg pratimo i vidi što su njegovi pozivi Solana tokena stvarno donijeli, "
             "nakon troška od 3 %. Besplatno, tri provjere dnevno, bez prijave.",
        label="X račun", ph="npr. ansem", btn="Provjeri", try_="Probaj:", left="Danas ti je ostalo provjera: {n} od {d}.",
        limit="Danas si iskoristio sve tri besplatne provjere. Nove stižu sutra (ponoć po UTC-u). Za neograničene "
              "provjere i svježe podatke pogledaj paket Pro.",
        bad="Upiši X račun: slova, brojke i donja crta, do 30 znakova.",
        unknown="Račun @{h} još ne pratimo ili za njega nemamo izmjerenih poziva. Pratimo influencere koji redovito "
                "zovu Solana tokene; probaj jedan od ovih ili se prijavi na tjedni izvještaj.",
        signup="Prijavi se na tjedni izvještaj", pricing="Pogledaj paket Pro",
        res_h="@{h}: {n} izmjerenih poziva",
        since="Mjereno od {d} Brojimo samo čiste pozive starije od 24 sata.",   # {d} ends with a period (25. 11. 2026.)
        cards=("U plusu dan kasnije, nakon troška", "Tipičan ishod nakon 24 h, nakon troška", "Cijena viša sat nakon objave",
               "Završilo kao rug (pad 90 %+)"),
        few="Premalo izmjerenih poziva za presudu i postotke. Profil se osvježava kako se pozivi mjere.",
        better="Sat nakon objave cijena je kod ovog računa češće viša nego kod tipičnog praćenog računa.",
        worse="Sat nakon objave cijena je kod ovog računa rjeđe viša nego kod tipičnog praćenog računa.",
        same="Sat nakon objave ovaj račun prolazi otprilike kao tipičan praćeni račun.",
        profile="Cijeli profil @{h} →", note="Prošli rezultati, ne predviđanje i ne financijski savjet.",
        how="Kako mjerimo"),
    "en": dict(
        title="Check an influencer: what their crypto calls really returned",
        desc="Enter a crypto influencer's X handle and see for free what their Solana token calls returned after cost, "
             "with the number of calls measured. Three checks a day.",
        h1="Check an influencer",
        lead="Enter the X handle of an influencer we track and see what their Solana token calls really returned, after "
             "a 3% cost. Free, three checks a day, no sign-up.",
        label="X handle", ph="e.g. ansem", btn="Check", try_="Try:", left="Checks left today: {n} of {d}.",
        limit="You have used all three free checks for today. New ones arrive tomorrow (midnight UTC). For unlimited "
              "checks and fresh data, see the Pro plan.",
        bad="Enter an X handle: letters, digits and underscores, up to 30 characters.",
        unknown="We do not track @{h} yet, or have no measured calls for it. We track influencers who regularly call "
                "Solana tokens; try one of these or sign up for the weekly report.",
        signup="Sign up for the weekly report", pricing="See the Pro plan",
        res_h="@{h}: {n} measured calls",
        since="Measured since {d}. We count clean calls older than 24 hours only.",
        cards=("Up a day later, after cost", "Typical result after 24 h, after cost", "Price higher an hour after the post",
               "Ended as a rug (fell 90%+)"),
        few="Too few measured calls for a verdict or percentages. The profile is updated as calls are measured.",
        better="An hour after the post, the price was higher more often than for a typical tracked account.",
        worse="An hour after the post, the price was higher less often than for a typical tracked account.",
        same="An hour after the post, this account does about as well as a typical tracked account.",
        profile="Full profile of @{h} →", note="Past results, not a prediction and not financial advice.",
        how="How we measure"),
}

# 3.12. (SEO): the blocks under the tool. Numbers only from naslovnica.proof() (counted in the background); a block
# without its numbers is left out. The video is a facade: a thumbnail until the visitor presses play.
VIDEO = {"id": "ryEQhaRQ6V4", "title": "How Much Does It Cost To Promote a Crypto Scam?", "channel": "Coffeezilla"}

X = {
    "hr": dict(
        read_h="Kako čitati rezultat",
        read=[("U plusu dan kasnije, nakon troška", "Koliko je poziva 24 sata nakon objave vrijedilo više nego pri "
               "kupnji, kad od rezultata oduzmemo 3 % za kupnju i prodaju. Ovo je najpoštenija brojka: ono što bi ti "
               "stvarno ostalo."),
              ("Tipičan ishod nakon 24 h", "Medijan: polovica poziva prošla je bolje, polovica lošije. Jedan token koji "
               "naraste 50 puta ne može ga napuhati, za razliku od prosjeka."),
              ("Cijena viša sat nakon objave", "Brzi test: je li objava uopće pomaknula cijenu prema gore. Dobar "
               "influencer ovdje je iznad tipičnog praćenog računa."),
              ("Završilo kao rug", "Udio tokena koji su dan nakon poziva pali 90 % ili više. Ako je ta brojka visoka, "
               "influencer redovito zove tokene koji se raspadnu.")],
        acc_h="Koliko influencera nadmaši prosjek",
        acc_p="Svaki stupac je skupina influencera prema tome koliki je udio njihovih poziva bio u plusu dan kasnije, "
              "nakon troška. Isprekidana crta je prosjek svih poziva zajedno.",
        acc_t="Influenceri prema udjelu poziva u plusu dan kasnije",
        acc_avg="prosjek {p}",
        acc_meta="{a} influencera s barem 10 čistih poziva · n = {n} poziva · zadnjih 90 dana, do {d}",
        acc_sum="Prosjek nadmašuje {b} od {a} influencera ({s}). Tipičan influencer ima {m} poziva u plusu.",
        acc_x="% poziva u plusu dan kasnije",
        win_h="Kako se brojke mijenjaju s razdobljem",
        win_p="Pomakni klizač i usporedi zadnjih 7, 30, 90 ili 180 dana. Kratko razdoblje pokazuje trenutno raspoloženje "
              "tržišta, dugo razdoblje je mirnije i pouzdanije.",
        win_l="Razdoblje", win_days="Zadnjih {d} dana",
        win_cols=("Razdoblje", "U plusu dan kasnije", "Pad 90 %+", "Viša nakon 1 h", "Poziva"), win_row="{d} dana",
        quiz_h="Pogodi brojke prije nego što ih vidiš",
        quiz_p="Većina ljudi precijeni pozive influencera. Pomakni klizač na svoju procjenu i otkrij izmjerenu brojku.",
        quiz=("Koliko je poziva influencera u zadnjih 30 dana bilo u plusu dan kasnije, nakon troška?",
              "Koliko je pozvanih tokena dan kasnije palo 90 % ili više?",
              "Koliko influencera nadmaši prosjek svih poziva?"),
        q_btn="Otkrij", q_ans="Izmjereno: {p}", q_close="Blizu: promašaj od {d} postotnih bodova.",
        q_far="Promašaj od {d} postotnih bodova.", q_your="Tvoja procjena",
        sig_h="Pet znakova plaćenog ili praznog poziva",
        sig=[("Poziv stiže nakon skoka", "Ako je cijena već udvostručena prije objave, ti kupuješ od onih koji su ušli "
              "ranije. Takve zakašnjele pozive ne brojimo u rezultat."),
             ("Isti token u isto vrijeme kod više računa", "Kad desetak računa objavi isti mali token u nekoliko minuta, "
              "to je češće dogovorena kampanja nego slučajnost."),
             ("Bez razloga, samo hitnost", "„100x”, „zadnja prilika”, „uđi odmah” bez ijedne rečenice o projektu znak je "
              "da se prodaje uzbuđenje, a ne token."),
             ("Brisanje objava nakon pada", "Račun koji briše promašaje izgleda bolje nego što jest. Mi mjerimo poziv u "
              "trenutku objave, pa obrisana objava ostaje u rezultatu."),
             ("Nema oznake oglasa", "Plaćena objava bez oznake oglasa skriva da je netko platio. Ako račun često zove "
              "nepoznate tokene koji nestanu, provjeri ga ovdje prije kupnje.")],
        vid_h="Zašto provjeravati prije nego što kupiš",
        vid_p="Novinar Coffeezilla istražio je koliko poznati kripto influenceri naplaćuju objavu o projektu. Plaćena "
              "objava izgleda isto kao iskren poziv; razliku pokažu tek brojke nakon poziva.",
        vid_play="Pokreni video", vid_credit="Video: {t} · {c} (YouTube, na engleskom)",
        prof_h="Profili koje često provjeravaju",
        faq_h="Pitanja o provjeri influencera",
        faq=[("Koje influencere mogu provjeriti?", "Račune koje pratimo: influencere koji redovito zovu Solana tokene "
              "na X-u. Ako račun ne pratimo, dobit ćeš poruku i nekoliko računa koje možeš probati."),
             ("Što je „čist” poziv?", "Objava koja imenuje token, starija od 24 sata i s izmjerenim ishodom. Ne brojimo "
              "botove, zakašnjele pozive (cijena se udvostručila u dva sata prije objave) ni pozive pronađene "
              "pretragom tokena koji su već narasli."),
             ("Zašto samo tri provjere dnevno?", "Toliko daje besplatni paket. Brojač se vraća u ponoć po UTC-u, a paket "
              "Pro nema ograničenja i daje svježe podatke bez kašnjenja od 24 sata."),
             ("Znači li dobar rezultat da će i sljedeći poziv uspjeti?", "Ne. Ovo su prošli rezultati. Zato uz brojke "
              "pišemo broj izmjerenih poziva i usporedbu s tipičnim računom; s malo poziva brojke su samo orijentacija."),
             ("Kako prepoznati plaćenu promociju?", "Pazi na poziv nakon što je cijena već skočila, isti token kod više "
              "računa u istim minutama, hitnost bez razloga i nedostatak oznake oglasa. Brojke nakon poziva to potvrde "
              "ili opovrgnu."),
             ("Spremate li račun koji upišem?", "Ne. Brojimo samo koliko si provjera danas iskoristio, i to kao "
              "šifrirani zapis, nikad tvoju adresu ili kolačić u čitljivom obliku.")]),
    "en": dict(
        read_h="How to read a result",
        read=[("Up a day later, after cost", "How many calls were worth more 24 hours after the post than at the buy, "
               "once we take 3% off for the buy and the sell. This is the most honest number: what you would really "
               "have kept."),
              ("Typical result after 24 h", "The median: half of the calls did better, half did worse. One token that "
               "goes up 50 times cannot inflate it, unlike an average."),
              ("Price higher an hour after the post", "A quick test of whether the post moved the price up at all. A "
               "good influencer is above the typical tracked account here."),
              ("Ended as a rug", "The share of tokens that fell 90% or more a day after the call. If it is high, the "
               "influencer keeps calling tokens that fall apart.")],
        acc_h="How many influencers beat the average",
        acc_p="Each column is a group of influencers by the share of their calls that were up a day later, after cost. "
              "The dashed line is the average of all calls together.",
        acc_t="Influencers by the share of their calls up a day later",
        acc_avg="average {p}",
        acc_meta="{a} influencers with at least 10 clean calls · n = {n} calls · last 90 days, up to {d}",
        acc_sum="{b} of {a} influencers beat the average ({s}). The typical influencer has {m} of calls up.",
        acc_x="% of calls up a day later",
        win_h="How the numbers change with the period",
        win_p="Move the slider to compare the last 7, 30, 90 or 180 days. A short period shows the market's current "
              "mood, a long one is calmer and more reliable.",
        win_l="Period", win_days="Last {d} days",
        win_cols=("Period", "Up a day later", "Fell 90%+", "Higher after 1 h", "Calls"), win_row="{d} days",
        quiz_h="Guess the numbers before you see them",
        quiz_p="Most people overrate influencer calls. Move the slider to your guess and reveal the measured number.",
        quiz=("How many influencer calls in the last 30 days were up a day later, after cost?",
              "How many called tokens fell 90% or more a day later?",
              "How many influencers beat the average of all calls?"),
        q_btn="Reveal", q_ans="Measured: {p}", q_close="Close: off by {d} percentage points.",
        q_far="Off by {d} percentage points.", q_your="Your guess",
        sig_h="Five signs of a paid or empty call",
        sig=[("The call comes after the jump", "If the price had already doubled before the post, you are buying from "
              "the people who got in earlier. We leave such late calls out of the result."),
             ("The same token from many accounts at once", "When a dozen accounts post the same small token within a "
              "few minutes, it is more often a paid campaign than a coincidence."),
             ("No reason, only urgency", "“100x”, “last chance”, “get in now” without a single sentence about the "
              "project means the excitement is for sale, not the token."),
             ("Deleting posts after a drop", "An account that deletes its misses looks better than it is. We measure a "
              "call when it is posted, so a deleted post stays in the result."),
             ("No ad label", "A paid post without an ad label hides that someone paid. If an account often calls "
              "unknown tokens that vanish, check it here before you buy.")],
        vid_h="Why check before you buy",
        vid_p="Journalist Coffeezilla looked into what well-known crypto influencers charge to post about a project. A "
              "paid post looks just like an honest call; only the numbers after the call show the difference.",
        vid_play="Play the video", vid_credit="Video: {t} · {c} (YouTube)",
        prof_h="Profiles people often check",
        faq_h="Questions about the influencer check",
        faq=[("Which influencers can be checked?", "The accounts we track: influencers who regularly call Solana tokens on "
              "X. If we do not track an account, you get a message and a few accounts to try."),
             ("What is a “clean” call?", "A post that names a token, is older than 24 hours and has a measured result. "
              "We leave out bots, late calls (the price doubled in the two hours before the post) and calls found by "
              "searching for tokens that already rose."),
             ("Why only three checks a day?", "That is what the free plan gives. The counter resets at midnight UTC; "
              "the Pro plan has no limit and fresh data without the 24-hour delay."),
             ("Does a good result mean the next call will work?", "No. These are past results. That is why we show the "
              "number of measured calls and a comparison with the typical account; with few calls the numbers are only "
              "a rough guide."),
             ("How do you spot a paid promotion?", "Watch for a call after the price already jumped, the same token from "
              "several accounts in the same minutes, urgency without a reason and no ad label. The numbers after the "
              "call confirm it or prove it wrong."),
             ("Do you store the handles people enter?", "No. We only count how many checks you used today, as a hashed "
              "record, never your address or cookie in readable form.")]),
}

EXTRA_CSS = """
.pv-read{display:grid;grid-template-columns:repeat(2,1fr);gap:12px;max-width:820px;margin:0 0 20px}
.pv-read div{border:1px solid var(--line);border-radius:16px;padding:14px 16px;background:#fff}
.pv-read b{display:block;margin-bottom:4px}.pv-read span{color:var(--mut);font-size:14.5px}
.pv-win{border:1px solid var(--line);border-radius:20px;background:var(--soft);padding:18px;max-width:820px;margin:0 0 18px}
.pv-win input[type=range],.pv-q input[type=range]{width:100%;accent-color:var(--acc);margin:6px 0}
.pv-win output{display:block;font-weight:700;font-size:17px;margin:4px 0 10px}
.pv-win table{width:100%;border-collapse:collapse;font-size:14px;background:#fff;border-radius:12px}
.pv-win th,.pv-win td{padding:8px 5px;border-bottom:1px solid var(--line);text-align:right;hyphens:auto;vertical-align:bottom}
.pv-win th:first-child,.pv-win td:first-child{text-align:left}.pv-win thead th{color:var(--mut);font-weight:600;font-size:12.5px;
white-space:normal!important;min-width:0}.pv-win output{font-size:15.5px}
.pv-win tr.on td{background:#eef2ff;font-weight:700}
.pv-quiz{display:grid;gap:12px;max-width:820px;margin:0 0 20px}
.pv-q{border:1px solid var(--line);border-radius:18px;padding:16px;background:#fff}.pv-q p{margin:0 0 6px}
.pv-q .row{display:flex;gap:10px;align-items:center;flex-wrap:wrap}.pv-q .row label{flex:1;min-width:160px;font-size:13px;
color:var(--mut)}.pv-q output{font-weight:700;min-width:48px}.pv-q .ans{margin:10px 0 0;font-weight:650}
.pv-q .ans b{color:var(--acc);font-size:20px}
.pv-sig{list-style:none;padding:0;margin:0 0 20px;display:grid;gap:10px;max-width:820px;counter-reset:s}
.pv-sig li{border-left:3px solid #f59e0b;padding:4px 0 4px 14px}.pv-sig b{display:block}.pv-sig span{color:var(--mut);font-size:15px}
.pv-vid{max-width:640px;margin:0 0 8px}.pv-yt{position:relative;display:block;width:100%;aspect-ratio:16/9;border:0;padding:0;
border-radius:16px;overflow:hidden;cursor:pointer;background:#0b1220}.pv-yt img{width:100%;height:100%;object-fit:cover;display:block}
.pv-yt .pl{position:absolute;left:50%;top:50%;width:68px;height:48px;margin:-24px 0 0 -34px;background:#e11d48;border-radius:14px}
.pv-yt .pl:after{content:"";position:absolute;left:27px;top:14px;border-style:solid;border-width:10px 0 10px 18px;
border-color:transparent transparent transparent #fff}.pv-vid iframe{width:100%;aspect-ratio:16/9;border:0;border-radius:16px;display:block}
.pv-credit{color:var(--mut);font-size:13px;margin:0 0 20px}
.pv-prof{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 20px}.pv-prof a{border:1px solid var(--line);border-radius:999px;
padding:6px 12px;background:#fff;font-size:14.5px;color:var(--acc);text-decoration:none}
@media(max-width:700px){.pv-read{grid-template-columns:1fr}.pv-win table{font-size:12.5px}.pv-win thead th{font-size:11px}
.pv-win th,.pv-win td{padding:7px 3px}.pv-win{padding:14px 10px}}
"""

JS = """
(function(){document.querySelectorAll('.pv-yt').forEach(function(b){b.addEventListener('click',function(){var f=document.createElement(
'iframe');f.src='https://www.youtube-nocookie.com/embed/'+b.dataset.id+'?autoplay=1';f.title=b.dataset.t;f.allow=
'autoplay; encrypted-media; picture-in-picture';f.allowFullscreen=true;b.replaceWith(f)})});
var w=document.getElementById('pvwin');if(w){var r=w.querySelector('input'),o=w.querySelector('output'),rows=w.querySelectorAll(
'tbody tr');function sw(){rows.forEach(function(x,i){x.classList.toggle('on',i==+r.value)});var x=rows[+r.value];if(x)o.textContent=
x.dataset.s}r.addEventListener('input',sw);sw()}
document.querySelectorAll('.pv-q').forEach(function(q){var r=q.querySelector('input'),o=q.querySelector('output'),a=q.querySelector('.ans'),
m=q.querySelector('.msg'),u=q.dataset.u;function sh(){o.textContent=r.value+u}r.addEventListener('input',sh);sh();
q.querySelector('button').addEventListener('click',function(){a.hidden=false;var d=Math.abs(+r.value-(+q.dataset.a));
m.textContent=(d<=5?q.dataset.c:q.dataset.x).replace('{d}',d)})})})();
"""


def _blocks(lang, data):
    """The data blocks: the influencer histogram, the period slider, the quiz ('' parts without numbers)."""
    from ui import cijene as C
    from ui import naslovnica as N
    x = X[lang]
    data = data or {}
    out = []
    ac = data.get("accounts")
    if ac and ac.get("accounts"):
        a = ac["accounts"]
        labels = [f"{i * 10}–{i * 10 + 10}" for i in range(10)]
        cols = ["#4f46e5" if (i + 0.5) / 10 > ac["avg"] else "#b8c0cc" for i in range(10)]
        summary = x["acc_sum"].format(b=ac["beat"], a=a, s=C.spct(ac["beat"] / a, lang), m=C.spct(ac["median"], lang))
        svg = C.columns_svg([b / a for b in ac["bins"]], labels, cols, x["acc_t"], summary,
                            marker=(ac["avg"], x["acc_avg"].format(p=C.spct(ac["avg"], lang))),
                            vlabels=[str(b) if b else "" for b in ac["bins"]], sid="infl")
        out.append(f"<h2 id=prosjek style='margin-top:48px'>{esc(x['acc_h'])}</h2><p class=lead>{esc(x['acc_p'])}</p>"
                   f"<figure class=cj-viz><h3>{esc(x['acc_t'])}</h3><p class=m>"
                   f"{esc(x['acc_meta'].format(a=N.num(a, lang), n=N.num(ac['n'], lang), d=N.day_text(ac['day'], lang)))}"
                   f"</p>{svg}<p class=m style='text-align:center;margin:2px 0 0'>{esc(x['acc_x'])}</p>"
                   f"<figcaption>{esc(summary)}</figcaption></figure>")
    ws = data.get("windows") or []
    if len(ws) >= 2:
        pc = lambda v: C.spct(v, lang) if v is not None else ""  # noqa: E731
        start = next((i for i, w in enumerate(ws) if w["days"] == 30), 0)
        trs = "".join(
            f"<tr data-s=\"{esc(x['win_days'].format(d=w['days']))}: {pc(w['up'])} {esc(x['win_cols'][1].lower())} · "
            f"{pc(w['loss'])} {esc(x['win_cols'][2].lower())} · n = "
            f"{N.num(w['n'], lang)}\"{' class=on' if i == start else ''}><td>{esc(x['win_row'].format(d=w['days']))}</td>"
            f"<td>{pc(w['up'])}</td><td>{pc(w['loss'])}</td><td>{pc(w.get('up1h'))}</td><td>{N.num(w['n'], lang)}</td></tr>"
            for i, w in enumerate(ws))
        head = "".join(f"<th scope=col>{esc(c)}</th>" for c in x["win_cols"])
        out.append(f"<h2 id=razdoblje style='margin-top:48px'>{esc(x['win_h'])}</h2><p class=lead>{esc(x['win_p'])}</p>"
                   f"<div class=pv-win id=pvwin><label for=pvwr style='font-size:13.5px;color:var(--mut);font-weight:600'>"
                   f"{esc(x['win_l'])}</label><input id=pvwr type=range min=0 max={len(ws) - 1} step=1 value={start}>"
                   f"<output for=pvwr aria-live=polite></output><table class=nomob><thead><tr>{head}</tr></thead><tbody>{trs}</tbody>"
                   "</table></div>")
    w30 = next((w for w in ws if w["days"] == 30), None)
    dist = data.get("dist")
    answers = [(w30 or {}).get("up") if w30 else (dist or {}).get("up"),
               (w30 or {}).get("loss") if w30 else (dist or {}).get("loss"),
               (ac["beat"] / ac["accounts"]) if ac and ac.get("accounts") else None]
    unit = "%" if lang == "en" else " %"
    qs = []
    for i, (q, v) in enumerate(zip(x["quiz"], answers)):
        if v is None:
            continue
        p = round(v * 100)
        qs.append(f"<div class=pv-q data-a={p} data-u=\"{unit}\" data-c=\"{esc(x['q_close'])}\" data-x=\"{esc(x['q_far'])}\">"
                  f"<p><b>{len(qs) + 1}.</b> {esc(q)}</p><div class=row><label for=pvq{i}>{esc(x['q_your'])}"
                  f"<input id=pvq{i} type=range min=0 max=100 step=1 value=50></label><output for=pvq{i}>50{unit}</output>"
                  f"<button type=button class='btn g sm'>{esc(x['q_btn'])}</button></div>"
                  f"<p class=ans hidden>{esc(x['q_ans']).replace('{p}', f'<b>{C.spct(v, lang)}</b>')} <span class=msg></span></p></div>")
    if qs:
        out.append(f"<h2 id=kviz style='margin-top:48px'>{esc(x['quiz_h'])}</h2><p class=lead>{esc(x['quiz_p'])}</p>"
                   f"<div class=pv-quiz>{''.join(qs)}</div>")
    return "".join(out)


def video_html(lang):
    x = X[lang]
    v = VIDEO
    credit = x["vid_credit"].format(t=f"<span translate=no lang=en>„{esc(v['title'])}”</span>" if lang == "hr" else
                                    f"<span translate=no>“{esc(v['title'])}”</span>", c=esc(v["channel"]))
    return (f"<h2 id=video style='margin-top:48px'>{esc(x['vid_h'])}</h2><p class=lead>{esc(x['vid_p'])}</p>"
            f"<div class=pv-vid><button type=button class=pv-yt data-id={v['id']} data-t=\"{esc(v['title'])}\" "
            f"aria-label=\"{esc(x['vid_play'])}: {esc(v['title'])}\"><img src=https://i.ytimg.com/vi/{v['id']}/hqdefault.jpg "
            f"loading=lazy decoding=async width=480 height=360 alt=\"{esc(v['title'])} · {esc(v['channel'])}\">"
            "<span class=pl></span></button></div>"
            f"<p class=pv-credit>{credit}</p>")


CSS = """<style>
.pv-form{display:flex;gap:10px;max-width:560px;margin:0 0 12px}.pv-form label{flex:1;position:relative}
.pv-form input{width:100%;background:var(--soft);border:1px solid var(--line);border-radius:14px;padding:14px 16px 14px 34px;
font:inherit;font-size:17px}.pv-form label:before{content:"@";position:absolute;left:15px;top:13px;color:var(--mut);font-size:17px}
.pv-form .btn{flex:none}.pv-sr{position:absolute;left:-9999px}
.pv-chips{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:0 0 8px;color:var(--mut);font-size:14px}
.pv-chips button{border:1px solid var(--line);background:#fff;border-radius:999px;padding:6px 12px;font:inherit;font-size:14px;
cursor:pointer;color:var(--fg)}.pv-left{color:var(--mut);font-size:14px;margin:0 0 26px}
.pv-res{border:1px solid var(--line);border-radius:22px;padding:22px;background:#fff;max-width:820px;margin:0 0 26px}
.pv-res h2{margin:0 0 4px;font-size:24px}.pv-cards{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin:16px 0}
.pv-cards div{background:var(--soft);border-radius:14px;padding:14px}.pv-cards b{display:block;font-size:26px;font-weight:800}
.pv-cards span{color:var(--mut);font-size:13.5px;line-height:1.35;display:block}
.pv-msg{border-radius:16px;padding:16px;margin:0 0 20px;max-width:820px;background:#fff7ed;border:1px solid #fed7aa}
@media(max-width:700px){.pv-cards{grid-template-columns:1fr 1fr}.pv-form{flex-direction:column}}
</style>"""


def path(lang):
    return "/check-influencer" if lang == "en" else "/hr/provjeri-influencera"


def _con():
    from ui import cijene
    con = cijene.connect()
    con.executescript(SCHEMA)
    return con


def _day(now):
    return time.strftime("%Y-%m-%d", time.gmtime(now))


def keys(con, cookie_id, ip):
    """(cookie key or None, address key): salted hashes, never the cookie or the address itself."""
    from ui import cijene
    salt = cijene._salt(con)
    ck = ("c:" + hashlib.sha256(f"{salt}|vid|{cookie_id}".encode()).hexdigest()[:24]) if cookie_id else None
    return ck, "i:" + cijene.ip_hash(con, ip)


def used(cookie_id, ip, now=None):
    """Checks this visitor used today (the larger of the cookie count and the address count scaled to DAILY)."""
    now = now or time.time()
    try:
        con = _con()
        try:
            return _used(con, *keys(con, cookie_id, ip), _day(now))
        finally:
            con.close()
    except sqlite3.Error:
        return 0


def _used(con, ck, ik, day):
    get = (lambda k: (con.execute("SELECT n FROM provjere_dan WHERE day=? AND vkey=?", (day, k)).fetchone() or (0,))[0]
           if k else 0)
    c, i = get(ck), get(ik)
    return DAILY if i >= IP_DAILY else min(DAILY, c)


def take(cookie_id, ip, now=None):
    """One check: True and counted when the visitor has one left today, else False. Fails closed on a database error."""
    now = now or time.time()
    day = _day(now)
    try:
        con = _con()
        try:
            ck, ik = keys(con, cookie_id, ip)
            if _used(con, ck, ik, day) >= DAILY:
                return False
            for k in (ck, ik):
                if k:
                    con.execute("INSERT INTO provjere_dan (day, vkey, n) VALUES (?,?,1) ON CONFLICT(day, vkey) "
                                "DO UPDATE SET n = n + 1", (day, k))
            con.execute("DELETE FROM provjere_dan WHERE day < ?", (_day(now - 3 * 86400),))
            con.commit()
            return True
        finally:
            con.close()
    except sqlite3.Error as e:
        print(f"provjeri: brojač nedostupan: {type(e).__name__}"[:200], flush=True)
        return False


def new_cookie_id():
    return secrets.token_hex(16)


def suggestions(lang):
    """Handles of the indexed influencer profiles (ui/seoindex core, by clean measured calls)."""
    try:
        from ui import seoindex
        return [p.rsplit("/", 1)[1] for p in seoindex.section_paths("influencer", lang)][:SUGGEST_N]
    except Exception:  # noqa: BLE001
        return []


def result(handle):
    """(code, data): javniapi.influencer_result plus the after-cost numbers of the same clean calls."""
    from ui import javniapi
    code, d = javniapi.influencer_result(handle)
    if code != 200:
        return code, d
    from ui import kolstats as KS
    from ui import public
    con = public._con()
    if con is None:
        return 404, {"error": "account not known to us"}
    try:
        calls = KS.clean_calls(con, d["handle"])
    finally:
        con.close()
    net = [(1 + c["r24h"]) * (1 - COST) - 1 for c in calls if c["r24h"] is not None]
    d["plus_after_cost_share"] = (sum(1 for x in net if x > 0) / len(net)) if net else None
    d["median_24h_after_cost"] = statistics.median(net) if net else None
    if not d["measured_calls"]:
        return 404, {"error": "account not known to us"}
    return 200, d


def _pct(x, lang, signed=False):
    if x is None:
        return "–"
    s = f"{x * 100:+.0f}" if signed else f"{x * 100:.0f}"
    return s + ("%" if lang == "en" else " %")


def _day_txt(ts, lang):
    if not ts:
        return "–"
    g = time.gmtime(ts)
    from ui import naslovnica as N
    return N.day_text(f"{g.tm_year}-{g.tm_mon:02d}-{g.tm_mday:02d}", lang)


def result_html(lang, d):
    t = T[lang]
    h = esc(d["handle"])
    n = d["measured_calls"]
    vals = (_pct(d.get("plus_after_cost_share"), lang), _pct(d.get("median_24h_after_cost"), lang, True),
            _pct(d.get("price_up_after_1h_share"), lang), _pct(d.get("fell_90pct_share"), lang))
    if not d.get("enough_data"):   # 8.12. (review, audit influenceri-4): no shares below the minimum sample
        vals = ("–",) * len(vals)
    cards = "".join(f"<div><b>{v}</b><span>{esc(lab)}</span></div>" for v, lab in zip(vals, t["cards"]))
    if not d.get("enough_data"):
        verdict = t["few"]
    else:
        verdict = {"better": t["better"], "worse": t["worse"], "same": t["same"]}.get(d.get("vs_median_account"), "")
    prof = (f"/influencer/{h}" if lang == "en" else f"/hr/influencer/{h}")
    from ui import public
    link = f"<p><a class=lk href={prof}>{t['profile'].format(h=h)}</a></p>" if n >= public.MIN_MEASURED else ""
    return (f"<div class=pv-res id=rezultat><h2>{t['res_h'].format(h=h, n=n)}</h2>"
            f"<p class=small style='margin:0'>{t['since'].format(d=_day_txt(d.get('measured_since'), lang))}</p>"
            f"<div class=pv-cards>{cards}</div><p style='margin:0 0 6px'>{esc(verdict)}</p>{link}"
            f"<p class=small style='margin:6px 0 0'>{t['note']}</p></div>")


def page(lang, left=DAILY, handle="", outcome=None, data=None):
    """The tool page. outcome: None (no check yet), ("limit",), ("bad",), ("unknown", h), ("ok", data).
    data: naslovnica.proof() numbers for the blocks under the tool (default: the ones counted in the background)."""
    from ui import naslovnica as N
    from ui import public as P
    lang = "en" if lang == "en" else "hr"
    t = T[lang]
    sug = suggestions(lang)
    act = path(lang)
    chips = ("<div class=pv-chips>" + esc(t["try_"]) + "".join(
        f"<button type=submit name=h value=\"{esc(s)}\">@{esc(s)}</button>" for s in sug) + "</div>") if sug else ""
    msg = ""
    if outcome:
        kind = outcome[0]
        pricing, home = N.href("pricing", lang), N.href("home", lang)
        if kind == "limit":
            msg = (f"<div class=pv-msg role=alert>{esc(t['limit'])}<p style='margin:10px 0 0'><a class='btn p sm' "
                   f"href={pricing}>{t['pricing']}</a></p></div>")
        elif kind == "bad":
            msg = f"<div class=pv-msg role=alert>{esc(t['bad'])}</div>"
        elif kind == "unknown":
            msg = (f"<div class=pv-msg role=status>{esc(t['unknown'].format(h=outcome[1]))}<p style='margin:10px 0 0'>"
                   f"<a class='btn p sm' href={home}#pristup>{t['signup']}</a></p></div>")
        elif kind == "ok":
            msg = result_html(lang, outcome[1])
    form = (f"<form method=post action={act} id=provjera><div class=pv-form><label><span class=pv-sr>{t['label']}</span>"
            f"<input name=h required maxlength=31 pattern=\"@?[A-Za-z0-9_]{{1,30}}\" autocomplete=off autocapitalize=off "
            f"spellcheck=false placeholder=\"{esc(t['ph'])}\" value=\"{esc(handle)}\" aria-label=\"{esc(t['label'])}\">"
            f"</label><button class='btn p' type=submit>{t['btn']}</button></div>{chips}</form>")
    from ui import cijene as C
    x = X[lang]
    data = C.proof_data() if data is None else data
    try:
        blocks = _blocks(lang, data)
    except Exception as e:  # noqa: BLE001 - one block never costs the page
        print(f"provjeri: blokovi s podacima: {type(e).__name__}: {e}"[:200], flush=True)
        blocks = ""
    read = "".join(f"<div><b>{esc(h)}</b><span>{esc(d)}</span></div>" for h, d in x["read"])
    sig = "".join(f"<li><b>{esc(h)}</b><span>{esc(d)}</span></li>" for h, d in x["sig"])
    pre = "/influencer/" if lang == "en" else "/hr/influencer/"
    prof = (f"<h2 style='margin-top:48px'>{esc(x['prof_h'])}</h2><div class=pv-prof>" + "".join(
        f"<a href={pre}{esc(s)} translate=no>@{esc(s)}</a>" for s in sug) + "</div>") if sug else ""
    faq = "".join(f"<details><summary>{esc(q)}</summary><p>{esc(a)}</p></details>" for q, a in x["faq"])
    en, hr = N.PATHS["check"]
    body = (f"{CSS}<style>{C.VIZ_CSS}{EXTRA_CSS}</style><section class=ph1><h1>{t['h1']}</h1><p class=lead>{t['lead']}</p>"
            f"</section>{C.updated_line(lang)}{msg}{form}"
            f"<p class=pv-left>{t['left'].format(n=max(0, left), d=DAILY)} · <a href={N.href('method', lang)}#"
            f"{'influencers' if lang == 'en' else 'influenceri'}>{t['how']}</a></p>"
            f"<h2 id=citanje style='margin-top:40px'>{esc(x['read_h'])}</h2><div class=pv-read>{read}</div>"
            f"{blocks}<h2 id=znakovi style='margin-top:48px'>{esc(x['sig_h'])}</h2><ul class=pv-sig>{sig}</ul>"
            f"{video_html(lang)}{prof}"
            f"<h2 style='margin-top:48px'>{esc(x['faq_h'])}</h2><div class=faq style='margin:0'>{faq}</div>"
            f"{C.links_block(lang)}<script>{JS}</script>")
    return P._shell(lang, t["title"], t["desc"], en, hr, body,
                    jsonld=C.jsonld(lang, en if lang == "en" else hr, t["title"], t["desc"], x["faq"]))


HANDLE = re.compile(r"@?([A-Za-z0-9_]{1,30})")


def check(lang, form, cookie_id, ip, now=None):
    """POST: (html, handle) after one check (counted only for a well-formed handle)."""
    raw = (form.get("h") or "").strip()
    m = HANDLE.fullmatch(raw)
    if not m:
        return page(lang, DAILY - used(cookie_id, ip, now), raw[:31], ("bad",))
    h = m.group(1)
    if not take(cookie_id, ip, now):
        return page(lang, 0, h, ("limit",))
    left = DAILY - used(cookie_id, ip, now)
    try:
        code, d = result(h)
    except Exception as e:  # noqa: BLE001 - the visitor gets the friendly message, the log the reason
        print(f"provjeri: {type(e).__name__}: {e}"[:200], flush=True)
        code, d = 404, {}
    if code != 200:
        return page(lang, left, h, ("unknown", h))
    return page(lang, left, d["handle"], ("ok", d))
