"""Hrvatske verzije pet postova iz SEO plana 7. 11. 2026. (ui/blogposts_seo.py), dodane 9. 11. 2026.

Brojke su MemeSonarova mjerenja iz kopije baze od 8. 11. 2026. i tekst to kaže. Nijedan račun ni kanal se ne
imenuje kao profitabilan: 8. 11. nijedan nije prošao testove opisane u tekstovima; žive stranice nose aktualne brojke.
"""
from ui import blogsources as S
from ui.blog import video_facade
from ui.blogposts_hr import post
from ui.blogviz import bars, stats


def B(*a, **k):
    return bars(*a, lang="hr", **k)


# 1 ────────────────────────────────────────────────────────────────────────
post(
    "best-crypto-telegram-channels", "najbolji-kripto-telegram-kanali", "Telegram",
    "Najbolji kripto Telegram kanali 2026.: rangirani po tome što su im pozivi napravili, ne po broju članova",
    "Najbolji kripto Telegram kanali 2026. po pogotku",
    "Mjerili smo pozive tokena u 1.900 kripto Telegram kanala: cijena sat i 24 h kasnije, rugovi. Što su podaci "
    "pokazali, zašto popisi 'najboljih kanala' griješe i checklista za ocjenu kanala.", 11,
    "Kripto Telegram kanal vrijedi onoliko koliko je cijena napravila nakon njegovih poziva. Mjerili smo svaku objavu "
    "s adresom ugovora u 1.916 call kanala kao i objavu influencera na X-u: sat kasnije, 24 sata kasnije i je li token "
    "završio kao rug. Od 19. studenoga 2026. Telegram pozive više ne mjerimo; ovaj tekst čuva metodu, što su podaci "
    "pokazali do tada i checklistu od jedne minute kojom sam ocijeniš bilo koji kanal.",
    f"""
<h2>Zašto su broj članova i screenshotovi beskorisni</h2>
<p>Svaki popis "najboljih kripto Telegram kanala" rangira po članovima ili po adminovim screenshotovima dobitnika.
Nijedno ne govori što se dogodilo ljudima koji su kupili na poziv. Kanal s 80.000 članova i screenshotom od 1.000 %
može gubiti na devet od deset poziva; screenshot je onaj deseti.</p>
<p>Mi radimo dosadnu stvar. Bot čita javne t.me stranice call kanala, vadi svaku objavu sa Solana
<a href=/hr/rjecnik/ca>adresom ugovora</a> i mjeri cijenu tokena sat i 24 sata nakon objave, plus je li
pala 90 % ili više (<a href=/hr/rjecnik/rug>rug</a>). Isto mjerenje koje radimo svakom
<a href=/hr/rjecnik/kol>KOL-u</a> na X-u.</p>
<p class=tldr><b>Novo, 26. prosinca 2026.</b>Od 19. studenoga 2026. Telegram pozive više ne mjerimo, a
<a href=/hr/telegram-kanali>stranica Telegram kanala</a> navodi kanale sa zadnjim brojem pratitelja i
time kako su prošli pozivi u zadnjih 30 mjerenih dana, gdje je izmjerenih poziva dovoljno; više se ne osvježava i ne rangira nijedan kanal.
Račune na X-u i dalje mjerimo svaki dan na <a href=/hr/influenceri>ljestvici influencera</a>,
a bilo koji račun na X-u možeš besplatno provjeriti alatom <a href=/hr/provjeri-influencera>Provjeri influencera</a>.
Brojke niže su konačne brojke naših Telegram mjerenja.</p>

<h2>Što kažu prvi tjedni podataka</h2>
{B("Telegram objave s adresom ugovora u našoj bazi (8. 11. 2026.)", [
    ("Sve objave s adresom ugovora", 80658, "iz 1.916 kanala"),
    ("Pozivi koje je napisala osoba", 40772, "jedine objave po kojima se kanal može ocijeniti"),
    ("Objave alert botova (predlošci)", 36600, "isti tekst za svaki novi token, izbačene iz svake ocjene"),
    ("Reposti / proslijeđeno", 3286, "proslijeđeno iz drugog kanala"),
    ("Pozivi s izmjerenim ishodom", 2194, "od 40.772 poziva koje je napisala osoba; mjerenje su do 8. 11. gušili drugi poslovi"),
], sub="broj", fmt="num", hl=(4,), source="MemeSonar mjerenja poziva, stanje 8. 11. 2026.")}
<p>Dvije stvari upadaju u oči. Prvo, <a href=/hr/rjecnik/bot-racun>alert botovi</a> objavljuju gotovo koliko i
ljudi: 36.600 objava po predlošku prema 40.772 poziva koje je napisala osoba. Predlošci su skenerske poruke koje se
pale na svaki novi token. To nisu pozivi i izbacujemo ih prije nego što se ijedan kanal ocijeni. Drugo, samo 5 %
poziva koje je napisala osoba (2.194 od 40.772) imalo je 8. studenoga izmjeren ishod, jer je besplatni API povijesti cijena bio dijeljen s drugim poslovima i Telegram pozivi su
stalno gubili red. Red smo popravili, a 19. studenoga prestali smo mjeriti Telegram pozive.</p>
<p>Zato 8. studenoga nismo mogli pošteno imenovati nijedan "najbolji" kanal. Kanal je presudu dobivao tek nakon 10
čistih izmjerenih poziva, a popis je pokazivao na koliko poziva svaka presuda stoji.</p>

<h3>Telegram prema X-u, na konačnim brojkama</h3>
<p>Graf niže preračunava se svake noći iz spremljenih mjerenja (za Telegram ništa novo ne stiže). Stavlja čiste
pozive Telegram kanala uz čiste pozive računa na X-u, s istim filtrom: bez botova, bez kasnih poziva i bez poziva
pronađenih traženjem tokena koji su već narasli.</p>
<!--w:tg_outcome-->
<p>Ako dvije skupine izgledaju slično, to je i poanta: mjesto objave ne čini poziv dobrim. Važno je tko je odabrao
token i kada.</p>

<h2>Kako čitati stranicu kanala</h2>
<ul>
<li><b>Čisti pozivi</b>: prave objave poziva s izmjerenim ishodom, bez <a href=/hr/rjecnik/kasni-pozivi>kasnih
poziva</a> (cijena se već udvostručila u 2 sata prije) i bez poziva nađenih pretragom koja kreće od tokena koji su
narasli, jer bi takva pretraga svaki kanal učinila dobrim.</li>
<li><b>Viša nakon sat vremena</b>: udio poziva kod kojih je cijena sat kasnije bila iznad cijene u trenutku objave.
Najjednostavnija stvar koju je pratitelj mogao odraditi. Na svim čistim X i Telegram pozivima u našim podacima taj je
udio 29 %.</li>
<li><b>Doseglo +15 % u 24 h</b> i <b>medijan nakon 24 h</b>: brzi skok nije rezultat; medijan kaže što je tipičan
poziv napravio dan kasnije. Za sve čiste pozive zajedno bio je −55 %.</li>
<li><b>Poziva po danu</b>: kanal koji objavi 30 adresa dnevno je feed, a ne signal. Dvanaest objava dnevno s 30 %
<a href=/hr/rjecnik/pogodak>pogotka</a> je šum koji bi dala i nasumična lista tokena.</li>
</ul>

<h2>Kako bi izgledao dobar kanal</h2>
<p>Viša nakon sat vremena puno iznad 29 %, medijan nakon 24 h oko nule ili pozitivan, udio rugova ispod 10 % i najviše
nekoliko poziva dnevno, i to kroz dva odvojena mjeseca. Takav nismo vidjeli prije nego što smo 19. studenoga prestali
mjeriti Telegram. Ista ljestvica i dalje vrijedi za račune na X-u, koje mjerimo i dalje.</p>

<h2>Ocijeni kanal sam u jednoj minuti</h2>
<p>Za većinu kanala ne trebaju ti naši podaci da ih odbaciš. Otvori kanal, skrolaj dan unatrag i označi što vrijedi.
Jedna crvena zastavica nadjačava sve dobre znakove, jer je svaka znak pump grupe ili bota.</p>
<!--w:tg_check-->

<h2>Pump grupe prerušene u signal kanale</h2>
<p>Neki "signal" kanali su pump-and-dump grupe: admini kupe prvi, najave coin članovima i prodaju u njihovu kupnju.
Američki CFTC upozorava da se te grupe organiziraju u chat sobama s tisućama članova, a istraživanja Telegram pump
grupa navedena u izvorima niže našla su isti obrazac: zadano vrijeme, coin otkriven u zadnji tren i cijena koja se
vrati u roku od nekoliko minuta. Kratki video niže objašnjava kako takav pump teče i kako ga prepoznati.</p>
{video_facade("CakdQBB5QnQ", "Crypto Pump and Dump EXPLAINED: How to Spot and Avoid It", "CoinGecko", "hr")}

<h2>Korak po korak: testiraj kanal na papiru 30 dana</h2>
<ol>
<li><b>Zapiši svaki poziv, ne samo one koji ti se sviđaju.</b> Vrijeme objave, token i cijenu u toj minuti. Dovoljna
je tablica.</li>
<li><b>Zabilježi cijenu sat i 24 sata kasnije.</b> Koristi graf tokena na DexScreeneru. Fitilj svijeće nije
rezultat; uzmi zatvaranje svijeće.</li>
<li><b>Označi kasne pozive.</b> Ako se cijena u dva sata prije objave već udvostručila, stavi poziv u poseban stupac.
To su pozivi koji pratitelje najviše koštaju.</li>
<li><b>Označi rugove.</b> Poziv koji je u danu pao 90 % ili više. Svaki novi poziv provjeri
<a href=/hr/provjera>provjerom ruga</a> prije nego što bi kupio; prebroji koliko bi ih zaustavila.</li>
<li><b>Usporedi s osnovicom.</b> Nakon 30 poziva izračunaj udio viših nakon sat vremena i medijan rezultata nakon 24
h. Na svim čistim pozivima koje smo izmjerili 29 % je bilo više nakon sat vremena, a medijan nakon dana bio je −55 %.
Kanal mora jasno nadmašiti oboje da bi vrijedio novca.</li>
<li><b>Tek onda mali iznos.</b> I nastavi brojati: kanal koji je radio mjesec dana može prestati raditi kad naraste i
botovi počnu kupovati njegove pozive prije tebe.</li>
</ol>

<h2>Koliko pratitelja ti kanali imaju</h2>
<p>Pratitelji su broj po kojem rangira većina popisa. Graf pokazuje kako su kanali s našeg popisa
raspoređeni po veličini; po zadnjem brojanju s javne stranice svakog kanala, a ne govori ništa o kvaliteti
poziva.</p>
<!--w:tg_follow-->

<h2>Česte greške</h2>
<ul>
<li><b>Birati po broju članova.</b> Članovi se mogu kupiti, a velika publika znači više botova koji kupe poziv prije
tebe.</li>
<li><b>Vjerovati screenshotovima.</b> Screenshot pokazuje vrh najboljeg poziva. Traži cijeli popis poziva s
vremenima ili ga vodi sam.</li>
<li><b>Kupiti poziv minutu kasnije.</b> Na malom tokenu prvi kupci pomaknu cijenu. Naš
<a href=/hr/blog/zasto-je-tesko-trgovati-pozive-velikih-influencera>kalkulator reda iza botova</a> pokazuje koliko
skuplje plaćaš iza njih.</li>
<li><b>Plaćati VIP.</b> Plaćena razina obično je mjesto gdje pump grupa prodaje vlastitim članovima.</li>
<li><b>Pratiti tokene jednog kanala bez provjere ruga.</b> Mnogi pozivi su tokeni s uključenom mint authority ili s
nekoliko novčanika koji drže većinu količine.</li>
</ul>
<p>Radije izmjereni računi na X-u nego Telegram kanali? Pogledaj <a href=/hr/influenceri>ljestvicu influencera</a>.
Članovi dobivaju izmjerene pozive s X-a i novčanike koji kupuju rano, uz provjeru ruga za svaki token
(<a href=/hr/cijene>cijene</a>). Ili kreni od <a href=/hr/solana-meme-coini>top 100 Solana meme coina</a>, svaki sa
sigurnosnom provjerom.</p>
""", faq=[
        ("Koji su najbolji kripto Telegram kanali?",
         "Nijedan kanal nije prošao naše testove poštenja dok smo mjerili Telegram pozive (do 19. studenoga 2026.): "
         "nijedan nije imao jasno veći udio poziva viših nakon sat vremena od prosječnih 29 %, uz medijan nakon 24 h "
         "blizu nule i malo rugova. Kanal procjenjuj po cijelom popisu poziva, ne po članovima ni screenshotovima."),
        ("Vrijede li kripto signal kanali na Telegramu?",
         "Većina ne. Na svim čistim pozivima koje smo izmjerili na X-u i Telegramu cijena je sat kasnije bila viša u "
         "29 % slučajeva, a medijan rezultata nakon dana bio je −55 %. Kanal vrijedi novca samo ako to jasno nadmaši "
         "kroz dva odvojena mjeseca."),
        ("Kako prepoznati prevarantski kripto Telegram kanal?",
         "Crvene zastavice: plaćena VIP razina, zajamčen prinos, zadano vrijeme kupnje, isti predložak za svaki token i "
         "admini koji ti se prvi javljaju. Bilo koja od njih dovoljna je da odeš."),
        ("Rangirate li još Telegram kanale?",
         "Ne. Od 19. studenoga 2026. Telegram pozive više ne mjerimo. Stranica Telegram kanala navodi kanale "
         "sa zadnjim brojem pratitelja i prošlim pozivima; više se ne osvježava. Računi na X-u i dalje se mjere na ljestvici influencera."),
        ("Koliko poziva treba da bih ocijenio kanal?",
         "Najmanje 10 čistih poziva za prvi pogled i 30 za pošten sud, raspoređenih kroz više od mjesec dana. Manje od "
         "toga je sreća, dobra ili loša."),
    ])

# 2 ────────────────────────────────────────────────────────────────────────
post(
    "top-crypto-twitter-accounts-by-call-accuracy", "najbolji-kripto-x-racuni-po-tocnosti-poziva", "Influenceri",
    "Najbolji kripto Twitter (X) računi 2026.: po točnosti poziva, ne po pratiteljima",
    "Najbolji kripto Twitter računi 2026. po točnosti",
    "Izmjerili smo 5.092 čista poziva tokena s kripto X računa: cijena viša sat kasnije u 29 % slučajeva, medijan "
    "nakon 24 h −55 %. Što 'točnost' mora značiti prije nego ikoga zapratiš.", 8,
    "Broj pratitelja ne govori ništa o tome zarađuju li pozivi nekog računa. Izmjerili smo 5.092 čista poziva Solana "
    "tokena s X računa: sat nakon objave cijena je bila viša samo u 29 % slučajeva, a medijan rezultata nakon 24 sata "
    "bio je −55 %. Od 39 računa s 20+ čistih poziva dva su bila pozitivna u obje polovice svoje povijesti, a nasumično "
    "miješanje ishoda ionako proizvede jedan takav račun. Živa ljestvica pokazuje tko danas vodi, s brojem poziva iza "
    "svake brojke.",
    f"""
<h2>Test koji većina popisa pada</h2>
<p>Uzmi bilo koji popis "najboljih kripto influencera". Rangira po pratiteljima, po reakcijama ili po par slavnih
pogodaka. Mi smo postavili drugo pitanje: da si kupio svaki token koji je račun pozvao, u trenutku objave, i prodao
sat kasnije, bi li ti ostalo novca? To je najjednostavniji <a href=/hr/rjecnik/poziv>poziv</a> koji se stvarno može
odraditi; sve složenije (ljestvice, prateći stopovi) gradi se na tome.</p>

<h2>Brojke (8. 11. 2026.)</h2>
{stats([("5.092", "čistih izmjerenih poziva"), ("29 %", "cijena viša sat nakon objave"), ("−55 %", "medijan rezultata nakon 24 h"), ("2 od 39", "računa pozitivna u obje polovice")])}
<p>"Čisti" je bitno. Izbacujemo <a href=/hr/rjecnik/bot-racun>bot račune</a>, pozive objavljene nakon što se cijena
već udvostručila (<a href=/hr/rjecnik/kasni-pozivi>kasne pozive</a>, 10 do 30 % onoga što računi objavljuju) i
pozive koje smo našli pretragom koja kreće od tokena koji su već pumpali: od njih svaki račun izgleda genijalno po
konstrukciji. Ostaje ono što je pratitelj stvarno mogao trgovati.</p>
{B("Cijena viša sat nakon poziva, po tržišnoj vrijednosti u trenutku poziva", [
    ("Ispod 50k $", 25, "medijan nakon 1 h −19 %"),
    ("50k – 200k $", 30, "−18 %"),
    ("200k – 1M $", 38, "−6 %"),
    ("Iznad 1M $", 26, "−4 %"),
], sub="udio čistih poziva, %", fmt="pct", hl=(2,), source="MemeSonar mjerenja poziva, 3.929 čistih poziva s cijenom nakon 1 h")}
<p>Najmanje loše mjesto za praćenje poziva je token koji već vrijedi 200k do 1M $: dovoljno
<a href=/hr/rjecnik/likvidnost>likvidnosti</a> da ga pratitelji callera ne pomaknu, a ne tako velik da se ništa ne
dogodi. Ispod 50k $ poziv je uglavnom sniperov izlaz.</p>

<h2>Zašto računi sa "100 % pogodaka" gube novac</h2>
<p>Mnogi trackeri (i naš, do ovog tjedna) brojali su poziv kao pogodak kad je cijena <i>dotakla</i> +50 % u bilo kojem
trenutku u 24 sata. Po toj mjeri neki računi imaju 85 do 100 %. Njihov medijan rezultata 24 sata nakon poziva bio je
−84 % do −99 %. Skok je trenutak kad caller i botovi prodaju; fitilj nije trade koji je itko drugi napravio. Na našim
profilima <a href=/hr/rjecnik/pogodak>pogodak</a> koji vrijedi gledati je "viša nakon 1 h", uz "doseglo +15 %" i
medijan nakon 24 h, uvijek s brojem poziva.</p>

<h2>Vještina ili sreća: test miješanja</h2>
<p>Od 39 računa s 20 ili više čistih poziva, dva su imala pozitivan prosječni rezultat nakon sat vremena i u prvoj i
u drugoj polovici svoje povijesti. Zatim smo sve ishode 100 puta nasumično izmiješali među istim računima: medijan
takvog miješanja dao je jedan takav račun, 95. percentil tri. Dva nisu dokaz vještine. Mogu postati dokaz s više
poziva, zato svaki profil pokazuje povijest mjesec po mjesec.</p>

<h2>Kako koristiti ljestvicu</h2>
<ol>
<li>Otvori <a href=/hr/influenceri>ljestvicu influencera</a> i zanemari pratitelje.</li>
<li>Otvori profil i pročitaj "viša nakon 1 h", "medijan 24 h" i broj čistih poziva. Ispod 10 poziva nema presude i
stranica to kaže.</li>
<li>Pogledaj tablicu po mjesecima: dobar prvi mjesec pa loš drugi uobičajen je oblik sreće.</li>
<li>Usporedi s medijanom računa na stranici. "Bolje od medijana" i dalje znači da većina poziva gubi.</li>
<li>Članovi vide pozive računa uživo i naše pravilo ulaza po računu; ova javna stranica kasni 24 sata.</li>
</ol>
<p>Nije financijski savjet. Meme coini su izuzetno rizični i većina završi na nuli.</p>
""")

# 3 ────────────────────────────────────────────────────────────────────────
post(
    "memecoin-telegram-groups-explained", "memecoin-telegram-grupe-signal-whale-sniper", "Telegram",
    "Memecoin Telegram grupe: signal, whale i sniper kanali objašnjeni, s brojkama",
    "Memecoin Telegram grupe: signal, whale i sniper kanali",
    "Tri vrste memecoin Telegram grupa, kako ih razlikovati u pet minuta i što naše mjerenje 40.772 objave poziva kaže "
    "o svakoj.", 10,
    "Memecoin Telegram grupe dolaze u tri vrste: signal kanali (osoba objavi token s razlogom), whale ili wallet kanali "
    "(bot objavi što su praćeni novčanici kupili) i sniper ili alert kanali (bot objavi svaki novi token). Čitaju se "
    "potpuno različito. U našim podacima alert botovi objavili su 36.600 predložaka prema 40.772 poziva koje je napisala "
    "osoba, 47 % jednih i drugih zajedno, a predložak kao poziv ne vrijedi ništa; whale kanali vrijede koliko i novčanici iza njih; signal kanali su jedini na koje se pogodak uopće odnosi. "
    "Pump grupe su četvrta vrsta: iz njih izađi.",
    f"""
<h2>Tri vrste kanala</h2>
<p><b>Signal kanali</b>: osoba (ili mali tim) objavi token, obično s razlogom: tema, graf, poznati dev. To su kanali za
koje <a href=/hr/rjecnik/pogodak>pogodak</a> ima smisla, jer je netko birao token. Objave najviše nekoliko poziva
dnevno.</p>
<p><b>Whale ili wallet kanali</b>: bot objavi "novčanik X kupio token Y za 40 SOL". Kvaliteta je kvaliteta liste
novčanika iza toga, koju ne vidiš. U našim podacima 1.504 od 6.792 bodovana novčanika bilo je profitabilno, a 582 od
njih su botovi ili sniperi koji token drže u medijanu 3 minute; kanal koji prenosi njihove kupnje pokazuje ti tradeove
koji su već gotovi.</p>
<p><b>Sniper ili alert kanali</b>: bot objavi svako novo lansiranje, svaku <a href=/hr/rjecnik/pump-fun>pump.fun</a>
<a href=/hr/rjecnik/graduacija>graduaciju</a>, svaki "paid DEX update". Objavljuju desetke do stotine puta dnevno. To
je feed, a njihovi "pozivi" imaju pogodak nasumičnog tokena.</p>

<h2>Što kažu podaci</h2>
{B("Telegram objave s adresom ugovora, po vrsti (8. 11. 2026.)", [
    ("Predlošci alert botova", 36600, "skenerski botovi, isti tekst za svaki token"),
    ("Pozivi koje je napisala osoba", 40772, "jedine objave po kojima se kanal može ocijeniti"),
    ("Reposti / proslijeđeno", 3286, "proslijeđeno iz drugog kanala"),
], sub="broj objava, ukupno 80.658", fmt="num", hl=(0,), source="MemeSonar mjerenja poziva, 1.916 kanala")}
<p>Kad se proslijeđeno ostavi po strani, 47 % ostatka je predložak: 36.600 objava botova prema 40.772 poziva koje je
napisala osoba. Prepoznajemo ih po obliku: isti tekst s drugom adresom, "AI
signal", "migration spotted", blokovi "Liq / Holders / Top10", deseci različitih tokena dnevno. Te su objave izbačene
iz svake ocjene na našim stranicama.</p>
<p>Graf niže je ista podjela, prebrojana svake noći iz svega što smo spremili, s pozivima kanala koje smo označili kao
botove odvojeno od poziva koje su napisali ljudi. Telegram objave prestali smo prikupljati 19. studenoga 2026., pa
ukupni brojevi više ne rastu.</p>
<!--w:tg_mix-->

<h2>Kako klasificirati kanal u pet minuta</h2>
<ol>
<li>Skrolaj dan unatrag. Prebroji objave s adresama. Više od 20 dnevno: feed, tretiraj ga kao listu tokena, ne kao
savjet.</li>
<li>Pročitaj tri objave. Ako svaka ima isti raspored i nijedan razlog, bot je. Ako ima razlog, pisala je osoba.</li>
<li>Pogledaj vrijeme. Whale kanal objavi "kupio" nakon što je novčanik kupio; dok ti to pročitaš, novčanik je par
minuta od prodaje (medijan držanja profitabilnih botova u našim podacima: 3 minute).</li>
<li>Provjeri što admin ne pokazuje: pozive koji su otišli na nulu. Naš <a href=/hr/telegram-kanali>popis
kanala</a> pokazuje koliko je poziva bilo u plusu dan kasnije, u zadnjih 30 dana mjerenja, gdje je izmjerenih poziva dovoljno.</li>
<li>Provjeri <a href=/hr/rjecnik/kasni-pozivi>kasne pozive</a>: poziv nakon što se cijena već udvostručila je signal
za prodaju odjeven u kupnju.</li>
</ol>
<p>Ili odgovori na tri pitanja i neka ti stranica kaže:</p>
<!--w:tg_kind-->

<h2>Zašto whale obavijest obično kasni: primjer</h2>
<p>Profitabilni botovi u našim podacima o novčanicima držali su token u medijanu 3 minute. Prati jednu obavijest:</p>
<ol>
<li>Novčanik kupi u 12:00:00.</li>
<li>Bot kanala vidi transakciju i objavi je otprilike pola minute kasnije.</li>
<li>Primijetiš obavijest, otvoriš graf i odlučiš: minuta ili dvije, u najboljem slučaju.</li>
<li>Tvoja kupnja prolazi oko 12:02, iza svih ostalih pratitelja iste obavijesti, a svaki od njih diže cijenu.</li>
<li>Uz medijan držanja, novčanik prodaje oko 12:03, u tvoju kupnju.</li>
</ol>
<p>Vremena u koracima 2 do 4 su ilustracija; medijan držanja od 3 minute je izmjeren. Poanta ne ovisi o točnim
sekundama: kanal koji prenosi brze tradere pokazuje ti tradeove čija se dobit već uzima. Naš
<a href=/hr/blog/zasto-je-tesko-trgovati-pozive-velikih-influencera>kalkulator reda iza botova</a> pokazuje koliko te
red ispred tebe košta.</p>

<h2>Četvrta vrsta: pump grupe</h2>
<p>Pump-and-dump grupe najave vrijeme, u toj minuti otkriju coin i traže od članova da kupe i drže. Organizatori su
kupili prije otkrivanja i prodaju članovima. Američki CFTC upozorava upravo na to, a istraživanja Telegram pump grupa
(u izvorima) opisuju isti scenarij.</p>

<h2>Česte greške</h2>
<ul>
<li><b>Čitati alert feed kao savjet.</b> Bot koji objavi svaku graduaciju nije ništa odabrao. Njegov popis vrijedi
koliko i nasumičan token.</li>
<li><b>Pratiti whale kanal bez znanja o novčanicima.</b> Ako ne vidiš koje novčanike prati i koliko dugo drže, ne
možeš znati stigneš li ih pratiti.</li>
<li><b>Brojati samo pobjede.</b> Svaka grupa prikvači svoj najbolji poziv. Skrolaj cijeli dan unatrag i prebroji
gubitnike.</li>
<li><b>Preskočiti provjeru tokena.</b> Kakav god kanal bio, provjeri token prije kupnje:
<a href=/hr/provjera>provjera ruga</a> hvata mint authority, koncentrirane holdere i otključanu likvidnost.</li>
<li><b>Ući u grupu "pump u 18:00" da budeš rani.</b> Nisi rani. Admini jesu.</li>
</ul>

<h2>Pošteno očekivanje</h2>
<p>Na svim čistim pozivima koje smo izmjerili na X-u i Telegramu zajedno, cijena je sat kasnije bila viša u 29 %
slučajeva, a medijan rezultata nakon dana bio je −55 %. Memecoin grupa koja to dosljedno tuče je rijetka; ona koja to
tuče s malo poziva dnevno i niskim udjelom <a href=/hr/rjecnik/rug>rugova</a> jedina je vrsta vrijedna tvog novca.
Telegram pozive mjerili smo do 19. studenoga 2026.; od tada <a href=/hr/telegram-kanali>stranica Telegram kanala</a>
je popis kanala i njihovih prošlih poziva. Za provjeru pozivatelja na X-u koristi <a href=/hr/provjeri-influencera>Provjeri
influencera</a> (besplatno) ili pogledaj <a href=/hr/solana-meme-coini>top 100 Solana meme coina</a> sa sigurnosnom
provjerom svakoga. Članovi dobivaju izmjerene pozive s X-a i rane novčanike uživo (<a href=/hr/cijene>cijene</a>).</p>
""", faq=[
        ("Što su memecoin Telegram grupe?",
         "Telegram kanali koji objavljuju adrese ugovora Solana i drugih meme coina. Postoje tri vrste: signal kanali u "
         "kojima tokene bira čovjek, whale kanali u kojima bot prenosi kupnje praćenih novčanika i alert kanali u kojima "
         "bot objavi svaki novi token. Pump-and-dump grupe su četvrta, štetna vrsta."),
        ("Isplati li se pratiti memecoin whale kanale?",
         "Rijetko. Profitabilni botovi u našim podacima o novčanicima držali su token u medijanu 3 minute, pa dok "
         "obavijest stigne do tebe, novčanik često već prodaje."),
        ("Koliko je memecoin Telegrama botova?",
         "U našim podacima alert botovi objavili su 36.600 predložaka prema 40.772 poziva koje je napisala osoba: 47 % "
         "jednih i drugih zajedno, bez proslijeđenih objava. Predlošci nisu pozivi i izostavili smo ih iz svake ocjene."),
        ("Kako razlikovati signal kanal od bot feeda?",
         "Prebroji objave s adresom ugovora u jednom danu i pročitaj tri. Nekoliko objava dnevno, svaka s razlogom, "
         "piše čovjek. Deseci dnevno u istom rasporedu su bot feed."),
        ("Trebam li ući u memecoin pump grupu?",
         "Ne. Organizatori kupuju prije najavljenog vremena i prodaju članovima koji kupe u to vrijeme. Regulatori poput "
         "američkog CFTC-a upozoravaju na takve sheme."),
    ])

# 4 ────────────────────────────────────────────────────────────────────────
post(
    "how-to-spot-a-pump-fun-runner", "kako-prepoznati-pump-fun-runnera-u-10-minuta", "Vodiči",
    "Kako prepoznati pump.fun runnera u prvih 10 minuta: što pokazuje 129 lansiranja",
    "Kako prepoznati pump.fun runnera u prvih 10 minuta (129 izmjerenih lansiranja) | MemeSonar",
    "Viralna objava na X-u tvrdi da runner na pump.funu u 10. minuti ima 40k $ mcapa i 13k $ volumena. Provjerili smo "
    "129 svježih lansiranja: nijedno, a dva koja su kasnije došla do 100k $ u 10. minuti izgledala su obično.", 7,
    "Testirali smo popularno pravilo 'runner u 10. minuti ima 40k $ mcapa i 13k $ volumena' na 129 svježih pump.fun "
    "lansiranja. Nula ih je odgovaralo pravilu. Dva od 129 kasnije su dosegla 100k $ mcapa i oba su u 10. minuti bila "
    "mala. Kopiranje 'runner' novčanika iz objave nije bolje: u našim podacima taj stil pobjeđuje u 22 do 24 % slučajeva. "
    "Pomaže čekanje graduacije i 30k+ $ mcapa, pa ocjena tokena kao i svakog drugog.",
    f"""
<h2>Tvrdnja</h2>
<p>Široko dijeljena objava na X-u daje recept: <a href=/hr/rjecnik/pump-fun>pump.fun</a> token koji deset minuta nakon
lansiranja ima 40k $ mcapa i 13k $ volumena je "runner", a par imenovanih novčanika hvata ih svaki put. Pravilo zvuči
točno jer su runneri kojih se sjećaš rano doista izgledali živo. Pitanje je koliko je živih tokena otišlo nikamo.</p>

<h2>Test</h2>
<p>Uzeli smo 129 svježih lansiranja iz živog toka tijekom jedne večeri, zabilježili mcap i volumen u 10. minuti i
pratili svako 24 sata.</p>
{stats([("129", "praćenih svježih lansiranja"), ("0", "ispunilo pravilo 40k + 13k u 10. minuti"), ("2", "doseglo 100k $ unutar 24 h"), ("−9,7 %", "medijan 5 min nakon graduacije, 117 tokena")])}
<p>Nijedan od 129 nije odgovarao pravilu, pa bi ti pravilo reklo da ne kupiš ništa, što je barem jeftino. Dva tokena
koja su došla do 100k $ imala su mali mcap u 10. minuti i ništa u njihovih prvih deset minuta nije ih razlikovalo od
ostalih 127. Rani volumen nije predvidio ništa u ovom uzorku; ovo je jedna večer i 129 tokena, a ne zakon.</p>

<h2>Novčanici iz objave</h2>
<p>Objava imenuje par novčanika kao lovce na runnere. Mi novčanike bodujemo po njihovoj on-chain povijesti. Stil koji
objava opisuje, kupnja u prvoj minuti i prodaja u prvih deset, pobjeđuje u 22 do 24 % slučajeva u našim podacima, s
ocjenom za kopiranje 2 i 12 od 100. Novčanik koji trguje nekoliko stotina puta dnevno i drži tri minute ne može
kopirati čovjek dvije minute iza njega; dok tvoja kupnja sjedne, on ti prodaje. Više u našem
<a href=/hr/blog/sto-je-pracenje-novcanika>vodiču o praćenju novčanika</a>.</p>
<p>Novo, 23. studenoga 2026.: veći test pokazuje isto. Kopiranje novčanika koji kupuju prije pumpe, odabranih samo iz
prošlosti i kopiranih 2 sekunde nakon njih uz 1 % slippagea, u prosjeku je −7,6 % po kopiji (1.202 kopije); na 60
sekundi prosjek je bio pozitivan, ali nije dokazan. Neovisno istraživanje 200.443 pump.fun lansiranja pokazalo je da
praćenje prvog signala grupe {S.a("arxiv_earlybuyers", "gubi novac izvan uzorka u sve 32 postavke")}. Detalji:
<a href=/hr/blog/isplati-li-se-kopirati-pametne-novcanike>isplati li se kopirati pametne novčanike?</a></p>

<h2>Što podaci podržavaju</h2>
{B("Gdje je kupnja tokena nakon poziva prošla najmanje loše (čisti pozivi, sat kasnije)", [
    ("Ispod 50k $ mcapa", 25, "uglavnom sniperov izlaz"),
    ("50k – 200k $", 30, ""),
    ("200k – 1M $", 38, "najbolji razred u našim podacima"),
    ("Iznad 1M $", 26, ""),
], sub="udio poziva s višom cijenom sat kasnije, %", fmt="pct", hl=(2,), source="MemeSonar mjerenja poziva, 3.929 poziva, 8. 11. 2026.")}
<ol>
<li>Preskoči bonding curve. Tokene ispod 30k $ naš alat uopće ne analizira; prve minute pripadaju
<a href=/hr/rjecnik/sniper>sniper botovima</a> i bundleovima.</li>
<li>Čekaj <a href=/hr/rjecnik/graduacija>graduaciju</a>, pa čekaj još: u naših 117 izmjerenih graduacija medijan cijene
pet minuta nakon otvaranja poola bio je −9,7 %. Bot strategija "kupi graduaciju" je izgubila.</li>
<li>Ocijeni token na 30k do 1M $ kao i svaki drugi: <a href=/hr/rjecnik/likvidnost>likvidnost</a> naspram mcapa,
raspodjela holdera, dev novčanik koji ne prodaje i tko ga zove. Naša <a href=/hr/solana-meme-coini>lista meme coina</a>
i rug provjera na svakoj stranici coina rade točno to.</li>
<li>Ako ipak želiš rane tokene, dimenzioniraj za gubitak od 90 %: većina završi na nuli.</li>
</ol>
<p>Članovi dobivaju živi tok graduacija s primijenjenim sigurnosnim provjerama; ovaj vodič je javna verzija. Nije
financijski savjet.</p>
""")

# 5 ────────────────────────────────────────────────────────────────────────
post(
    "how-to-check-a-kol-track-record", "kako-provjeriti-rezultate-kol-a", "Influenceri",
    "KOL u kriptu: kako provjeriti rezultate KOL-a prije nego pratiš poziv",
    "Kako provjeriti rezultate kripto KOL-a prije praćenja poziva | MemeSonar",
    "Od 6.995 kripto računa koje pratimo, 5.192 nemaju nijedan izmjeren poziv. Provjera u pet koraka za svakog KOL-a, "
    "sa zamkama zbog kojih loši calleri izgledaju dobro: pogoci na fitilj, kasni pozivi i uzorci od pobjednika.", 7,
    "KOL (key opinion leader) je račun čiji pozivi tokena pomiču cijene. Prije nego ga zapratiš, provjeri pet stvari: "
    "koliko je njegovih poziva uopće izmjereno, broji li pogodak skokove ili stvarne rezultate, koliko je poziva došlo "
    "nakon pumpa, je li povijest sastavljena samo od pobjednika i sliči li prva polovica povijesti drugoj. Od 6.995 "
    "računa u našoj bazi 5.192 imaju nula izmjerenih poziva, pa je većina 'dokazanih KOL-ova' nedokazana.",
    f"""
<h2>Što je KOL</h2>
<p>U kriptu je <a href=/hr/rjecnik/kol>KOL</a> račun na X-u ili Telegramu čiji <a href=/hr/rjecnik/poziv>pozivi</a>
natjeraju druge da kupe. Riječ ne govori ništa o tome jesu li ti kupci zaradili. Naš raniji tekst
<a href=/hr/blog/sto-je-kol-u-kriptu>objašnjava pojam</a>; ovo je kontrolna lista.</p>

<h2>Korak 1: koliko je poziva izmjereno?</h2>
{B("Kripto računi u našoj bazi, po broju izmjerenih poziva (8. 11. 2026.)", [
    ("Nula izmjerenih poziva", 5192, "nema što ocijeniti"),
    ("1 do 9 izmjerenih", 1655, "stranica postoji, presude nema"),
    ("10 ili više čistih poziva", 148, "presuda moguća"),
], sub="računa", fmt="num", hl=(2,), source="MemeSonar mjerenja poziva, 6.995 računa")}
<p>Većini računa koje ljudi zovu KOL-ovima nitko nikad nije izmjerio nijedan poziv. Screenshot nije mjerenje. Nama
treba 10 čistih izmjerenih poziva prije nego stranica išta kaže, i stranica pokazuje taj broj.</p>

<h2>Korak 2: što znači "pogodak"?</h2>
<p>Ako tracker broji poziv kao pogodak kad je cijena dotakla +50 % u bilo kojem trenutku u 24 sata, broji fitilje.
Računi s 85 do 100 % takvih pogodaka imali su u našim podacima medijan rezultata nakon 24 sata −84 % do −99 %. Traži
"cijena viša sat kasnije" i "medijan nakon 24 h". To je ono što je pratitelj mogao imati. Vidi
<a href=/hr/rjecnik/pogodak>pogodak</a>.</p>

<h2>Korak 3: koliko je poziva došlo nakon pumpa?</h2>
<p><a href=/hr/rjecnik/kasni-pozivi>Kasni poziv</a> objavljen je nakon što se cijena već udvostručila u prethodna dva
sata. Ovisno o izvoru, 10 do 30 % izmjerenih poziva je kasno. To su izlazi, ne ulazi, a povijest koja ih uključuje je
povijest tuđih izlaza.</p>

<h2>Korak 4: kako je povijest sastavljena?</h2>
<p>Mnogi trackeri nalaze callere tako da krenu od tokena koji su pumpali i pitaju "tko je ovo prvi objavio?". Svaki
tako nađeni račun izgleda dobro: vidiš samo njegove pobjednike. Mi takve izvore označavamo i izostavljamo iz javnih
brojki; poštena povijest gradi se iz cijelog timelinea računa, uključujući gubitnike.</p>

<h2>Korak 5: sliči li prva polovica drugoj?</h2>
<p>Podijeli pozive u vremenu. Od 39 računa s 20+ čistih poziva u našim podacima, dva su bila pozitivna u obje
polovice, a nasumično miješanje istih ishoda ionako daje jedan takav račun. Dobar mjesec pa loš mjesec oblik je sreće.
Tablica po mjesecima na svakom <a href=/hr/influenceri>profilu</a> to pokazuje.</p>

<h2>Što s KOL-om koji prođe</h2>
<ul>
<li>Prati pozive na tokenima između 200k i 1M $ mcapa (jedini razred u kojem rezultat nakon sat vremena u našim
podacima nije bio izrazito negativan).</li>
<li>Nikad ne ulazi na kasni poziv; nikad ispod 30k $.</li>
<li>Isplaniraj izlaz prije ulaza; naši demo računi prodaju pola na +15 %, ostatak s pratećim stopom od 15 %.</li>
<li>Očekuj da većina poziva ipak gubi: najbolji računi tuku medijan, ne tuku gravitaciju.</li>
</ul>
<p>Članovi vide žive pozive svakog računa i naše pravilo ulaza po računu. Nije financijski savjet.</p>
""")
