"""Hrvatska verzija vodiča o kvantno otpornim kriptovalutama (ui/blogposts_quantum.py), 5. 12. 2026.

Isti izvori i iste činjenice kao engleska verzija, napisano hrvatski, ne prevedeno riječ po riječ. Nesigurne tvrdnje
u tekstu su tako i označene.
"""
from ui import blogsources as S
from ui.blogposts_hr import post
from ui.blogviz import bars, stats

RISK = ("<p class=note><b>Nije financijski savjet.</b> Ništa ovdje nije preporuka za kupnju, prodaju ili držanje "
        "ijednog coina. Post-kvantni potpisi štite ključeve; od tokena ne rade dobru investiciju.</p>")

post(
    "quantum-resistant-crypto", "kvantno-otporne-kriptovalute", "Sigurnost",
    "Kvantno otporne kriptovalute 2026.: koji su coini već zaštićeni, koji tek prelaze i što to znači za tvoj "
    "novčanik",
    "Kvantno otporne kriptovalute 2026.: koji su lanci spremni",
    "Koji lanci već koriste post-kvantne potpise, koji tek prelaze (Bitcoin, Ethereum, Solana) i kako provjeriti je "
    "li javni ključ tvog novčanika izložen.", 20,
    "Nijedno kvantno računalo danas ne može provaliti kripto novčanik i nijedno nije ni blizu: najbolja procjena "
    "traži oko 1.200 qubita s ispravkom grešaka, a laboratoriji pokazuju nekoliko desetaka. No prijelaz traje godinama, "
    "pa se lanci miču sada. Tek nekoliko malih lanaca (QRL, Quantus, djelomično Algorand) na mainnetu potpisuje račune "
    "post-kvantnim shemama; Solana cilja 31. ožujka 2027., Ethereum oko 2029., Bitcoin ima nacrte i nema datum. Meme "
    "token koji se zove \"quantum\" na Solani ili Ethereumu izložen je točno kao i svaki drugi token tamo.",
    f"""
<nav class=toc aria-label="Sadržaj"><b>U ovom vodiču</b><ol>
<li><a href=#sto-se-promijenilo>Što se promijenilo ovaj tjedan</a></li>
<li><a href=#prijetnja>Prijetnja, jednostavno</a></li>
<li><a href=#koliko-daleko>Koliko je to daleko?</a></li>
<li><a href=#izlozenost>Kada je tvoj javni ključ vidljiv?</a></li>
<li><a href=#provjera>Provjeri svoj novčanik</a></li>
<li><a href=#sheme>Post-kvantni potpisi: ponuda</a></li>
<li><a href=#vec-otporni>Već kvantno otporni: tko stvarno jest</a></li>
<li><a href=#prelaze>Prelaze: Bitcoin, Ethereum, Solana i ostali</a></li>
<li><a href=#tablica>Cijela tablica</a></li>
<li><a href=#vremenska-crta>Vremenska crta</a></li>
<li><a href=#meme>Zašto "kvantni" meme coin nije kvantno siguran</a></li>
<li><a href=#sto-sada>Što napraviti sada</a></li>
<li><a href=#ne-zna-se>Što još nitko ne zna</a></li>
</ol></nav>

<h2 id=sto-se-promijenilo>Što se promijenilo ovaj tjedan</h2>
<p>Kvantni rizik za kripto bio je deset godina spora tema. Krajem studenoga i prvih dana prosinca 2026. postao je
brza. Anthropic je 1. prosinca objavio četiri teorijska rada o kriptografiji na rešetkama; vanjski kriptografi nisu
našli praktičan učinak na današnje standarde, ali naslovi su odradili svoje. Dan kasnije američki Ured nacionalnog
direktora za kibernetičku sigurnost, NSA i CISA pozvali su organizacije da ubrzaju prelazak na post-kvantnu
kriptografiju, uz napomenu da nedavni napredak nije neposredna i široka prijetnja. Bitcoin je 3. prosinca pao ispod
51.000 $, a u roku od dana Solana, Cardano, BNB Chain, Starknet, Zcash, Polygon i Avalanche objavili su planove ili
prijedloge. Ripple kaže da ubrzava. Bitcoin developeri, prema izvještajima, pripremaju prijedloge za siječanj.</p>
<p>Ništa od toga ne znači da je ijedan novčanik provaljen. Znači da je industrija rok pomaknula s "jednog dana" na
"planiraj sada", iz jednog dobrog razloga: promjena sheme potpisa na živom blockchainu traje godinama, a svatko mora
preseliti svoje coine. Ovaj vodič razvrstava tko je već zaštićen, tko što obećava i do kada, te što danas možeš
provjeriti za svoj novčanik. Popis događaja s datumima i izvorom za svaki je u
<a href=#vremenska-crta>vremenskoj crti</a> niže.</p>

<h2 id=prijetnja>Prijetnja, jednostavno</h2>
<p>Tvoj novčanik je par brojeva. Privatni ključ ostaje tajan; javni ključ smije vidjeti svatko, a svaka transakcija
nosi potpis koji dokazuje da imaš privatni ključ, a da ga ne otkriva. Bitcoin i Ethereum potpisuju s ECDSA ili
Schnorrom na krivulji secp256k1; Solana, Sui, Aptos, Cardano i mnogi drugi koriste Ed25519. Svi počivaju na istoj
pretpostavci: da nitko ne može iz javnog ključa izračunati privatni.</p>
<p>Dovoljno veliko kvantno računalo ruši tu pretpostavku. <b>Shorov algoritam</b> iz javnog ključa računa privatni.
Matematika je ista za svaki lanac na eliptičkim krivuljama i nije važno koliko je duga ili nasumična tvoja lozinka ili
seed: napad kreće od javnog ključa, ne od tvoje sigurnosne kopije.</p>
<p>S hashevima je druga priča. <b>Groverov algoritam</b> ubrzava pogađanje ulaza u hash, ali samo kvadratnim
korijenom: 256-bitni hash zadržava otprilike 128 bita sigurnosti, što je i dalje daleko izvan dosega. Zato su adrese
koje su samo hash javnog ključa sigurne dok se ključ ne pojavi, i zato su potpisi na hashu najkonzervativnija
post-kvantna opcija. Proof-of-work rudarenje je također hashiranje, pa se kvantna prijetnja tiče potpisa, ne
blokova.</p>
<p>Čut ćeš i "harvest now, decrypt later": snimi šifrirani promet danas, pročitaj ga kad kvantno računalo postoji.
Na blockchainu je to "skupi sada, krivotvori kasnije": svaki javni ključ koji je već na lancu već je skupljen. Onoga
dana kad stroj postoji, svaki coin iza vidljivog ključa može pomaknuti onaj tko stroj vrti. Coini za privatnost imaju
i klasičnu verziju: njihova šifrirana povijest mogla bi se kasnije pročitati.</p>

<h2 id=koliko-daleko>Koliko je to daleko?</h2>
{stats([("~1.200", "logičkih qubita prema Googleovoj procjeni za 256-bitnu krivulju (ožujak 2026.)"),
        ("< 500.000", "fizičkih qubita za to, na supravodljivom hardveru"),
        ("48", "logičkih qubita s ispravkom grešaka pokazanih na jednom stroju (Quantinuum, 2025.)"),
        ("0", "novčanika dosad provaljenih kvantnim računalom")])}
<p>U ožujku 2026. tim Google Quantum AI-ja s Danom Bonehom i Justinom Drakeom
{S.a("arxiv_ecdlp26", "objavio je najcitiraniju procjenu")}: Shorovom algoritmu protiv 256-bitne eliptičke krivulje
treba manje od 1.200 logičkih qubita i oko 90 milijuna Toffoli vrata, a mogao bi se izvršiti u nekoliko minuta na
manje od pola milijuna fizičkih qubita uz današnje stope grešaka. To je otprilike 20 puta manje od ranijih procjena, u
istom smjeru kao rezultat Craiga Gidneyja iz 2025. za RSA-2048 (ispod milijun šumnih qubita, umjesto 20 milijuna iz
2019.). Kasniji radovi navodno su broj logičkih qubita još malo spustili, a jedna tvrtka tvrdi da bi uz drugačiji
dizajn hardvera bilo dovoljno oko 30.000 fizičkih qubita. To su procjene i one i dalje padaju.</p>
<p>Strojevi su daleko iza. Najbolji javni rezultati su desetci logičkih qubita u kontroliranim eksperimentima, a
IBM-ov plan cilja 200 logičkih qubita i 100 milijuna vrata 2029. Graf pokazuje jaz na logaritamskoj skali; svaka
linija je deset puta više.</p>
<!--w:pq_qubits-->
<p>Dva poštena zaključka. Prvo, jaz je i dalje velik: više od 20 puta u logičkim qubitima i tisućama puta u
fizičkima. Drugo, jaz se zatvara s obje strane, procjene padaju dok hardver raste, i nitko ne može obećati da će
ostati velik pet do deset godina koliko traje prijelaz. Google je 2029. postavio kao rok za vlastiti prelazak na
post-kvantnu kriptografiju, a NIST planira kvantno ranjive algoritme izbaciti iz svojih standarda do 2035. Svaki
precizan datum "Q-Daya" s društvenih mreža shvati kao nagađanje.</p>

<h2 id=izlozenost>Kada je tvoj javni ključ vidljiv?</h2>
<p>Napadaču s kvantnim računalom treba tvoj javni ključ. Pokazuje li ga lanac i kada, najkorisnija je stvar koju
možeš znati o vlastitoj izloženosti.</p>
<!--w:pq_flow-->
<p><b>Bitcoin.</b> Većina adresa (počinju s 1, 3 ili bc1q) hash je javnog ključa. Ključ se pojavi kad potrošiš.
Ako ostatak ode na novu adresu za ostatak, što novčanici rade sami, otkriveni ključ više ništa ne čuva. Izloženi su
coini u vrlo starim pay-to-public-key izlazima iz 2009. i 2010. (uključujući coine koji se pripisuju Satoshiju), na
ponovno korištenim adresama i u Taproot izlazima (bc1p), čija adresa sadrži ključ. Procjene koliko bitcoina leži iza
vidljivog ključa kreću se od oko 1,7 milijuna BTC u starim P2PK izlazima do preko 7 milijuna BTC kad se broje
ponovno korištene adrese i Taproot; ovise o tome što se broji, mijenjaju se svaki dan i dolaze od analitičara i
trackera koje nismo neovisno provjerili.</p>
<p><b>Ethereum i EVM lanci.</b> I ovdje je adresa hash javnog ključa, ali račun se koristi uvijek iznova. Nakon prve
odlazne transakcije ključ je javan zauvijek, pa je gotovo svaki aktivni Ethereum račun izložen; adresa koja je samo
primala nije.</p>
<p><b>Solana.</b> Solana adresa je sam Ed25519 javni ključ. Svaki novčanik, svaki vlasnik token računa i svaki
imatelj meme coina vidljiv je od prvog trenutka. Odgovor Solane drukčiji je od Bitcoinova: novčanici napravljeni iz
seed fraze mogu dokazati vlasništvo dokazom bez otkrivanja znanja o seedu i nakon što je krivulja probijena, a lanac
planira post-kvantne ključeve za oporavak (više niže).</p>
<p>Postoje dvije vrste napada. Napad na <b>dugo izložen ključ</b> uzima ključ koji je javan mjesecima i probija ga
na miru; to prijeti P2PK-u, ponovno korištenim adresama, Taprootu i aktivnim Ethereum računima. Napad <b>tijekom
slanja</b> probija ključ u minutama između objave transakcije i bloka i utrkuje se s tvojom transakcijom. Googleov
rad kaže da bi to brz budući stroj mogao; Bitcoinovi blokovi od deset minuta čine ga težim problemom, a BIP-360 ga
izričito ne rješava.</p>

<h2 id=provjera>Provjeri svoj novčanik</h2>
<p>Odaberi gdje su ti coini i kako si koristio novčanik. Odgovor jednostavnim riječima objašnjava tvoju
izloženost. Adresa se ne traži i ništa se nikamo ne šalje.</p>
<!--w:pq_check-->

<h2 id=sheme>Post-kvantni potpisi: ponuda</h2>
<p>Post-kvantna kriptografija je obični softver na običnim računalima čija sigurnost ne ovisi o problemima koje
kvantno računalo rješava. NIST je u kolovozu 2024. {S.a("nist_pqc", "dovršio prve standarde")}:</p>
<ul>
<li><b>ML-DSA</b> (FIPS 204, nekad CRYSTALS-Dilithium): potpisi na rešetkama, opći zadani izbor.</li>
<li><b>SLH-DSA</b> (FIPS 205, nekad SPHINCS+): potpisi na hashu bez stanja. Sigurnost počiva samo na hash funkciji,
najkonzervativnijoj pretpostavci, uz cijenu velikih potpisa.</li>
<li><b>ML-KEM</b> (FIPS 203, nekad Kyber): razmjena ključeva za šifriranje, ne potpisi. HQC je druga razmjena
ključeva koja se standardizira kao rezerva.</li>
<li><b>FN-DSA</b> (Falcon): kompaktni potpisi na rešetkama, NIST ga je odabrao, ali u prosincu 2026. standard još
nije gotov. Solana, Algorand i drugi ga vole jer je potpis malen.</li>
<li><b>XMSS i LMS</b>: potpisi na hashu sa stanjem, standardizirani ranije. QRL koristi XMSS od 2018.; kvaka je da
novčanik nikad ne smije ponoviti jednokratni ključ, pa softver mora pamtiti stanje.</li>
</ul>
<p>Cijena post-kvantne sigurnosti je veličina. Blockchain zauvijek čuva svaki potpis, pa je to ovdje važnije nego
igdje drugdje:</p>
{bars("Veličina potpisa u bajtovima (manje je jeftinije za pohranu)", [
    ("Ed25519 / Schnorr (danas)", 64, "ono što Solana i Bitcoin Taproot koriste sada"),
    ("Falcon-512", 666, "rešetke, NIST nacrt FN-DSA"),
    ("Falcon-1024", 1280, "Algorandovi izvorni računi"),
    ("ML-DSA-44", 2420, "rešetke, FIPS 204"),
    ("XMSS (SHA2, visina 10)", 2500, "na hashu, sa stanjem, QRL"),
    ("ML-DSA-65", 3309, "Suijevi planirani računi"),
    ("SLH-DSA-128s", 7856, "na hashu, FIPS 205, mala i spora varijanta"),
    ("SLH-DSA-256f", 49856, "na hashu, najviša razina, brza varijanta"),
], sub="bajtova po potpisu", fmt="num", hl=(0, 1, 3, 6),
    source="tablice parametara FIPS 204 i 205, Solana Foundation, RFC 8391", lang="hr")}
<p>Drugi kompromis je povjerenje u matematiku. Sheme na rešetkama su kompaktne i brze i NIST očekuje da postanu glavni
alat. Anthropicovi radovi od 1. prosinca našli su teorijski kvantni algoritam za probleme strukturiranih
rešetki iza ML-KEM i ML-DSA; na stvarnim veličinama ključeva sporiji je od poznatih napada i recenzenti nisu našli
praktičan učinak, ali je struku gurnuo prema opreznosti. Zato više lanaca sada planira korisnicima dopustiti da
registriraju ključeve pod više shema, ili da kombiniraju klasični i post-kvantni potpis (hibrid), i zato se Ethereum
i Bitcoin istraživači dugoročno oslanjaju na potpise na hashu.</p>

<h2 id=vec-otporni>Već kvantno otporni: tko stvarno jest</h2>
<p>"Kvantno otporan" se koristi olako. Lanac štiti svoje korisnike tek kad su potpisi kojima se miču obični računi
post-kvantni na mainnetu. Po tom testu popis 5. prosinca 2026. je kratak:</p>
<ul>
<li><b>QRL</b> (Quantum Resistant Ledger): svaki račun potpisuje XMSS-om na hashu od pokretanja 2018. Sljedeća
verzija, QRL 2.0, prelazi na ML-DSA-87 s pametnim ugovorima i na javnom je testnetu, bez datuma za mainnet.</li>
<li><b>Quantus</b>: novi proof-of-work lanac pokrenut 9. rujna 2026. koji svaku transakciju potpisuje ML-DSA-om.
Mlad i malen, sa svim rizicima koji uz to idu.</li>
<li><b>Abelian (ABEL)</b>: za sebe kaže da od 2022. koristi kriptografiju na rešetkama za račune i privatnost. Nismo
našli neovisnu reviziju koju bismo mogli linkati, pa detalje shvati kao tvrdnju projekta.</li>
<li><b>Algorand</b>, djelomično: state proofove potpisuje Falconom od 2022., a izvorni Falcon-1024 računi rade od
kolovoza 2026., ali su po izboru. Zadani računi, VRF konsenzusa i ključevi sudjelovanja i dalje su na eliptičkim
krivuljama; Algorandov cilj za "široku kvantnu otpornost" je kraj 2027.</li>
</ul>
<p>I jedna opomena: <b>IOTA</b> je krenula s Winternitz jednokratnim potpisima na hashu, a zatim ih je 2021. u
nadogradnji Chrysalis zamijenila s Ed25519, zbog brzine i veličine. Projekt je tada sam rekao da je Ed25519 manje
kvantno otporan. To što je lanac nekad bio kvantno otporan ne jamči da je i sada; provjeri trenutnu shemu.</p>
<p>Post-kvantni potpis štiti ključeve. Ne štiti te od tanke knjige naloga, malog broja validatora, buga u mladom
kodu ni od cijene koja je već skočila na kvantnim naslovima. Mali "kvantni" coini na kvantnim vijestima obično se
jako miču u oba smjera; to nismo sami mjerili, pa to shvati kao upozorenje, ne kao statistiku.</p>

<h2 id=prelaze>Prelaze: Bitcoin, Ethereum, Solana i ostali</h2>
<h3>Bitcoin: nacrti, bez datuma</h3>
<p>Ništa nije aktivirano. {S.a("bip360", "BIP-360 (Pay-to-Merkle-Root, P2MR)")} uvršten je u repozitorij BIP-ova
kao nacrt u veljači 2026. Predlaže novu vrstu izlaza koja radi kao Taproot bez key patha, pa coini u njoj dok miruju
više ne pokazuju javni ključ. Ne dodaje post-kvantni potpis i ne zaustavlja napad tijekom slanja; shema potpisa
dolazi u zasebnim prijedlozima. Prateći nacrt, BIP-361, postupno bi ukinuo trošenje starim potpisima, što otvara
najteže Bitcoinovo pitanje: što s coinima čiji ih vlasnici nikad ne pomaknu, uključujući Satoshijeve. Početkom
prosinca izvješteno je da se devet Bitcoin Core developera obvezalo do kraja siječnja 2027. objaviti post-kvantne
prijedloge (shemu potpisa, njezinu integraciju u Script i vrstu izlaza). Čak i tada soft fork traži široku suglasnost
i aktivaciju, a suautor BIP-360 navodno procjenjuje cijeli prijelaz na oko sedam godina od trenutka kad se postigne
suglasnost.</p>
<h3>Ethereum: apstrakcija računa i potpisi na hashu</h3>
<p>Plan Ethereuma {S.a("eth_pq", "objavljen je na ethereum.org")}. Računi dobivaju "agilnost potpisa" preko
apstrakcije računa (EIP-8141, razmatra se za fork Hegotá), pa novčanik može prijeći na post-kvantnu shemu bez čekanja
promjene cijelog protokola. Validatori prelaze s BLS-a na leanXMSS, shemu na hashu, a mali zero-knowledge VM (leanVM)
sažima puno veće potpise. Plan cilja jezgru post-kvantne infrastrukture oko 2029.; neki istraživači ciljaju 2028. Do
tada svaki aktivni Ethereum račun ima vidljiv ključ, a poruka Zaklade običnim korisnicima je da ne trebaju ništa
hitno raditi osim čuvati se prevara.</p>
<h3>Solana: datum i ključevi za oporavak</h3>
<p>Solana Foundation je 3. prosinca {S.a("sol_pq", "postavila cilj")}: do 31. ožujka 2027. vlasnici bi trebali moći
zaštititi imovinu post-kvantnom kriptografijom, a konsenzus bi trebao biti post-kvantan do kraja 2027. Posao rade dva
dijela. Novi izvorni program dopušta korisnicima da unaprijed registriraju ključeve za oporavak pod više
post-kvantnih shema (navedeni su Falcon-512, ML-DSA-44 i SLH-DSA-128s); ako jedna shema padne, mreža je prestaje
prihvaćati i prelazi na ključ koji još držiš. A Quantumglow mijenja potpise na eliptičkim krivuljama u Alpenglow
konsenzusu shemom na hashu. Novčanici sa seed frazom uz to mogu i nakon proboja krivulje dokazati vlasništvo
Ed25519-PoKoS-om, dokazom bez otkrivanja znanja o seedu; ključevi uvezeni bez seeda dobit će zaseban put koji još
nije objavljen. Trezori po izboru na Solani već postoje: Blueshiftov Winternitz trezor od 2025. čuva sredstva
jednokratnim potpisima na hashu, a 2026. stigla je i Falcon implementacija za programe na lancu.</p>
<h3>Svi ostali</h3>
<p>Sui planira ML-DSA-65 račune i SLH-DSA trezore uz zadržavanje postojećih adresa, s izvornim računima na mainnetu
najkasnije u 1. kvartalu 2027. XRP Ledger testira ML-DSA na testnim mrežama i cilja potpuni prijelaz najkasnije 2028.
Cardano ima nacrt plana "provjeri staro, potpiši novo" s hibridnim potpisima i bez datuma. Starknetovi dokazi već su
na hashu, a predložio je kvantno otporan trezor za namiru u 1. kvartalu 2027., ovisno o glasanju. Zcash je predložio
"Bonsai" potpise na hashu za transparentne adrese. BNB Chain, Polygon i Avalanche objavili su planove u fazama bez
datuma za mainnet. Koristan istraživački rezultat za Ed25519 lance: rad Mysten Labsa pokazuje da, jer se Ed25519
ključevi izvode iz seeda, vlasnik može bez otkrivanja dokazati da zna seed i odobriti novi post-kvantni ključ bez
promjene adrese. Na toj ideji grade i Solana i Sui. Za neke velike lance (npr. Tron, Polkadot, Hedera i Cosmos
lance) nismo našli javan plan s datumima; to je rupa u onome što smo našli, ne dokaz da plana nema.</p>

<h2 id=tablica>Cijela tablica</h2>
<p>Svaki lanac i vrsta tokena iz ovog vodiča, sa stvarno zaštićenim dijelom i izvorom za svaki redak. Filtriraj
po statusu, traži po imenu ili tickeru ili poredaj po datumu.</p>
<!--w:pq_table-->

<h2 id=vremenska-crta>Vremenska crta</h2>
<!--w:pq_timeline-->

<h2 id=meme>Zašto "kvantni" meme coin nije kvantno siguran</h2>
<p>Ovo je najvažniji dio ako trguješ Solana meme coinima. Token na Solani je zapis u token računu čiji je vlasnik
tvoj novčanik. Za pomicanje treba Ed25519 potpis tvog novčanika. Ime tokena, logo, web stranica i whitepaper na taj
potpis ne utječu ništa. Token koji se zove QUANTUM, QSAFE ili ima "post-quantum" u opisu, lansiran na pump.funu,
Raydiumu, Ethereumu, Baseu ili BNB Chainu, izložen je točno kao i svaki drugi token na tom lancu, i točno je onoliko
zaštićen koliko i lanac kad jednom prijeđe.</p>
<p>Kvantni naslovi su i odličan materijal za prevare. Prije nego kupiš nešto što se prodaje kao kvantno sigurno,
provjeri:</p>
<ol>
<li><b>Na kojem lancu živi?</b> Ako je odgovor Solana, Ethereum ili bilo koji EVM lanac, token nasljeđuje potpise
tog lanca. "Kvantno otporan" može biti samo zaseban blockchain s vlastitim post-kvantnim potpisima.</li>
<li><b>Koja shema potpisa i gdje radi?</b> Pravi projekt je imenuje (XMSS, ML-DSA, Falcon, SLH-DSA) i kaže radi li
na mainnetu ili samo na testnetu.</li>
<li><b>Postoji li neovisna revizija ili rad?</b> Marketinške riječi kao "quantum-proof" ili "nehakabilno" su crvena
zastavica; ozbiljni timovi kažu "otporno na poznate kvantne napade" i linkaju svoju reviziju.</li>
<li><b>Tko drži količinu?</b> Napravi uobičajenu <a href=/hr/provjera>provjeru ruga</a>: mint authority,
najveći imatelji, bundlano lansiranje. Kvantna priča ne sprječava developera da proda.</li>
<li><b>Je li ti se netko javio oko "migracije" novčanika?</b> Nijedan lanac ne traži da pošalješ coine na novu adresu
preko poruke, maila ili telefona. To je sljedeća omiljena rečenica
<a href=/hr/blog/lazna-podrska-ledger-prevara>lažne podrške</a>; nadogradnje će se događati u službenim
novčanicima.</li>
</ol>

<h2 id=sto-sada>Što napraviti sada</h2>
<ol>
<li><b>Ne prodaj u panici i ne žuri.</b> Nijedan novčanik nije provaljen kvantnim računalom, a svaki ozbiljan plan
daje vlasnicima mjesece ili godine. Žurba je put na phishing stranice.</li>
<li><b>Bitcoin: prestani ponovno koristiti adrese.</b> Neka novčanik za svako primanje koristi novu adresu. Za
dugoročno čuvanje SegWit (bc1q) adresa s koje nikad nisi slao skriva ključ; Taproot (bc1p) adresa ga pokazuje.</li>
<li><b>Ethereum: velike dugoročne iznose drži na adresi s koje nikad nisi slao.</b> Ključ tvog aktivnog novčanika je
vidljiv; to je zasad u redu, ali planiraj prijelaz na post-kvantni račun kad postoji.</li>
<li><b>Solana: čuvaj seed frazu, offline.</b> Nakon proboja krivulje ona postaje tvoj dokaz vlasništva. Dugoročni
iznosi idu u novčanik sa seed frazom, ne u novčanik bota ili terminala s uvezenim ključem.</li>
<li><b>Registriraj ključeve za oporavak kad ih tvoj lanac uvede,</b> isključivo iz službene aplikacije novčanika
(Solana cilja 1. kvartal 2027.). Prati bilješke uz firmware svog
<a href=/hr/rjecnik/hardverski-novcanik>hardverskog novčanika</a> zbog post-kvantne podrške.</li>
<li><b>Pitaj svoju mjenjačnicu.</b> Coini na mjenjačnici ovise o njezinim novčanicima, koji često ponovno koriste
adrese. Dobra mjenjačnica znat će reći kako i kada prelazi.</li>
<li><b>Ignoriraj ponude "kvantno sigurnih" tokena i poruke.</b> Pogledaj popis iznad i kako
<a href=/hr/blog/address-poisoning-provjera-adrese>address poisoning</a> hvata ljude koji sredstva sele u žurbi.</li>
</ol>

<h2 id=ne-zna-se>Što još nitko ne zna</h2>
<ul>
<li><b>Kada će postojati kriptografski relevantno kvantno računalo.</b> Procjene padaju, a hardver raste; nijedan
izvor koji smo provjerili ne daje pouzdan datum.</li>
<li><b>Koje će sheme potpisa izdržati.</b> Sheme na hashu počivaju na najslabijoj pretpostavci; sheme na rešetkama
su novije. Ključevi za oporavak pod više shema i hibridi postoje jer nitko ne može biti siguran.</li>
<li><b>Što će Bitcoin napraviti s nepomaknutim coinima.</b> Zamrznuti ih, pustiti da ih netko uzme ili nešto između
je društvena odluka bez suglasnosti.</li>
<li><b>Hoće li se datumi održati.</b> Svaki rok u ovom vodiču je cilj. Stranicu ćemo ažurirati kako se ciljevi
ostvaruju ili promašuju.</li>
<li><b>Detalji koje nismo mogli provjeriti.</b> Abelianova točna shema, točna količina izloženih bitcoina i izvještaji
o prijedlozima koji još nisu objavljeni iznad su tako i označeni.</li>
</ul>
{RISK}
""",
    faq=[
        ("Može li kvantno računalo danas ukrasti moj kripto?",
         "Ne. Nijedno javno kvantno računalo nije ni blizu dovoljno veliko. Googleova procjena iz 2026. traži oko 1.200 "
         "logičkih qubita s ispravkom grešaka za 256-bitnu eliptičku krivulju; najbolji javni strojevi u "
         "eksperimentima pokazuju nekoliko desetaka. Rizik je u budućnosti i zato lanci prelaze sada."),
        ("Koje su kriptovalute sada kvantno otporne?",
         "Na mainnetu, 5. prosinca 2026.: QRL (XMSS od 2018.) i Quantus (ML-DSA od rujna 2026.); Abelian kaže da koristi "
         "kriptografiju na rešetkama. Algorand je djelomično zaštićen: Falcon state proofs i Falcon računi po izboru, "
         "ali zadani računi i dalje su na eliptičkim krivuljama."),
        ("Je li Solana kvantno sigurna?",
         "Još nije. Svaka Solana adresa je Ed25519 javni ključ, pa je vidljiva od prvog dana. Solana Foundation cilja 31. "
         "ožujka 2027. za registraciju post-kvantnih ključeva za oporavak i kraj 2027. za post-kvantni konsenzus. "
         "Novčanici sa seed frazom mogu dokazati vlasništvo i nakon proboja krivulje."),
        ("Je li Bitcoin kvantno siguran?",
         "Još nije. BIP-360 (P2MR) i BIP-361 su nacrti, a post-kvantni potpis nije odabran. Coini na adresama s kojih "
         "se nikad nije slalo skriveni su iza hasha; coini u starim P2PK izlazima, na ponovno korištenim adresama i u "
         "Taproot izlazima pokazuju javni ključ."),
        ("Je li meme coin koji se zove 'quantum' na Solani kvantno otporan?",
         "Nije. Token na Solani, Ethereumu, Baseu ili BNB Chainu pomiče potpis novčanika njegova vlasnika na tom lancu. "
         "Ime ni whitepaper ne mijenjaju ništa; izložen je točno kao svaki drugi token tamo."),
        ("Što da sada napravim sa svojim novčanikom?",
         "Ne koristi ponovno Bitcoin adrese, dugoročne iznose drži na adresama s kojih nisi slao, seed frazu čuvaj "
         "offline, registriraj post-kvantne ključeve za oporavak iz službenog novčanika kad ih lanac uvede i ignoriraj "
         "svakoga tko ti se javi oko seljenja coina."),
        ("Jesu li Anthropicovi radovi o rešetkama probili post-kvantnu kriptografiju?",
         "Nisu. Opisuju teorijski kvantni algoritam koji je na stvarnim veličinama ključeva sporiji od poznatih "
         "napada; recenzenti nisu našli praktičan učinak na ML-KEM ni ML-DSA. Ipak su dodali opreza oko strukturiranih "
         "rešetki, što je jedan od razloga zašto lanci planiraju ključeve na hashu ili pod više shema."),
    ])
