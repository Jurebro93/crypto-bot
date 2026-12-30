# MemeSonar: stalna pravila (Jure)

- Odgovaraj kratko, na hrvatskom, prvo izravan odgovor; uvijek odvoji "Provjereno" od "Pretpostavka".
- Jednostavno (15.12., vlasnik: „Ne mogu čitati 500 riječi da bi odgovorio sa da ili ne ... objasni mi kao da sam
  8. osnovne”): sažetak i prijedlog u 3-4 kratke rečenice, svakodnevnim riječima, bez stručnih izraza i bez tablica;
  pitanje za da/ne na kraju. Detalji samo ako ih vlasnik zatraži.
- **KONSTANTNO preispituj efikasnost: kako više učiti za manje novca i kako postati profitabilniji.** Prije svakog
  novog troška (API, pretplata, SOL za podatke) izmjeri što stvarno koristimo i predloži jeftiniji način; svaki tjedan
  u izvještaju navedi trošak po izvoru i što je od toga donijelo odluku ili trade. (6.11.2026.)
- Tokeni ispod 30k $ mcapa se ne kupuju automatski (ni Grok); vlasnik ih smije kupiti ručno uz upozorenje i upisan
  razlog (11.11.). Smiju se analizirati i mjeriti u sjeni (scanner od 10k $; 10.11.).
- Ručna kupnja vlasnika nadjačava limite (ulog, strop po tokenu, broj pozicija, dnevni gubitak, trošak, SL) uz okvir
  upozorenja i njegovu potvrdu; kill switch, stanje walleta, rug i Autopilot isključen ostaju tvrdi (11.11.).
  Novi pump.fun tokeni se ne kupuju dok su na krivulji; kupuju se bondani.
- Pravi novac (14.11., vlasnik): kad vlasnik uključi prekidač pravi_novac_sve, sve strategije trguju pravim novcem
  unutar stropova: 0,1 SOL po tradeu, najviše 10 otvorenih, 100 tradeova dnevno, dnevni gubitak 0,5 SOL. Bez
  prekidača pravi novac samo uz dokaz u demu. SOLANA_PRIVATE_KEY se nikad ne kopira u sandbox. PumpPortal novčanik
  za podatke drži samo male iznose (strop LIVE_MAX_TRADES_DAY).
- Midcap dnevni raspon (16.11., vlasnik): 5 pozicija × 0,1 SOL (0,2 SOL tek kad povijesni test novog pravila stopa
  pokaže plus; globalni strop za midcap raspon dopušta do 0,2 SOL); dok je BTC miran samo široki stop −20 % od ulaza; uži
  stop (4 % ispod cijene, ili na ulaz ako je pozicija u plusu) tek kad BTC padne 1,5 % u 4 h ili je u slobodnom padu;
  kad se BTC smiri, vraća se široki stop. Bez vremenskog stopa; na +5 % neto stop ide na ulaz; cijeli profit na cilju.
  Automatske kupnje staju kad vrijednost novčanika padne ispod 1 SOL. Ostale automatske kupnje ostaju na 0,1 SOL.
- Demo istraživač (18.11., vlasnik: „što više demo tradeova”): drugi demo račun kupuje kandidate koje dnevno pravilo
  odbije (šira zona, svijeće još padaju, Grokov „kupi” s X-a), svaki s oznakom; nikad pravi novac, ne ulazi u dokaz.
  Grok bot je analitičar (X, objave, hype) i drugi kritičar uz OpenAI; Grok autotrade pravim novcem pali samo vlasnik.
- Knjiga sjene (18.11., vlasnik: „1000 demo tradeova dnevno da bi program mogao naučiti”): svaki midcap kandidat
  ulazi kao zamišljeni trade u pet profila izlaza (samo redci, bez računa i novca); ocjena po token-danu, ćelija
  vrijedi tek uz 20 token-dana i potvrdu na kasnijim danima; ništa što odlučuje o trgovanju je ne čita.
  Broj tradeova nije cilj (18.11.): cilj je da program nauči koje kombinacije (mjesto u zoni, svijeće, BTC, makro,
  Grok, izlaz) zarađuju na danima koje nije vidio, uz stvarni trošak (nikad ispod 3 %), i da demo bude u plusu.
- Twitter API krediti (18.11., vlasnik): za midcapove koje pratimo: tko ih zove i gura, izmjerena moć poziva (kretanje
  nakon objave iznad prosjeka tokena), pa praćenje najjačih kad pozovu mali token (demo). Makro influenceri: dohvat
  zaustavljen dok vlasnik ne odobri. Pretraga po midcapu: strop 4 $ dnevno, oko 2,50 $ po tjednom prolazu.
  (19.11.: zamijenjeno fokusom na novčanike, vidi dolje)
- Vijeće (18.11., vlasnik: „kad Grok pošalje prijedlog, Claude i OpenAI moraju biti kritični, doraditi ga i prihvatiti
  ako se slažu; isto za OpenAI i Claude”): prijedlog jednog člana (Grok, OpenAI, Claude) ocjenjuju druga dva; kad su oba
  bez „protiv”, prihvaća se sam (dopuštena postavka se primijeni, najviše do sjene; ostalo ide Claude Codeu za izvedbu),
  oba protiv = odbijeno, podijeljeno = vlasnik. Pravi novac (ulog, broj pozicija, TP, SL, copy.*, live, autotrade, kill)
  vijeće nikad ne primjenjuje: samo vlasnik. Grok ima 6 h, zatim se odlučuje bez njega. Budžet 0,60 $ dnevno po članu
  (OpenAI, Claude); sjednica o smjeru jednom tjedno (ponedjeljak) i kad se presuda učenja promijeni.
- Pravi novac PAUZIRAN (19.11., vlasnik: „Autopilot kupovinu s pravim novcem isključi"): automatske kupnje pravim novcem
  stoje (pet prekidača isključeno + pauza), otvorene pozicije zadržavaju izlaze, ručna kupnja vlasnika ostaje; uključuje
  samo vlasnik svojim prekidačem; dotad što više demo tradeova s praćenjem novčanika. Ranije (18.11.): Pravi novac
  (18.11., vlasnik: „Ne želim da se pravi novac pauzira, nego da se da sve od sebe da tradeovi s pravim novcem postanu
  profitabilni. To mi je najbitnije."): pravi novac se ne pauzira; najvažniji cilj svih resursa je profitabilnost
  tradeova pravim novcem. Što pravi novac kupuje mijenja samo vlasnik svojim prekidačem (pravi_novac_veliki,
  pravi_novac_nauceno); nalog iz chata („odmah na naučeno pravilo", 18.11.) izvršava se jednom i samo ako ga ispravljeni
  test učenja (bez curenja budućnosti) potvrdi, inače pravi novac ostaje na dosadašnjem pravilu. Mjerenje troška jednim
  stvarnim krugom pri 0,1 / 0,3 / 0,5 SOL je odobreno (18.11.), jednokratno.
- Fokus novčanici (19.11., vlasnik: „svi resursi u pronalaženje profitabilnih voleta"): prvo novčanici koji kupuju prije
  pumpe i prodaju u pumpu (svaki dan; Helius; traženje od 2 M $ naviše, prednost pumpama do 15-200 M $; i bundle
  novčanici koji pomiču cijenu), drugo ulaz i izlaz za midcapove: novi ulazi pravim novcem samo od 15 M $, demo kao
  dosad od 2 M $ (otvorene pozicije se ne diraju). Influenceri, Telegram i skeniranje X-a osvježavaju se jednom u 5 dana
  i ne dobivaju druge resurse. Kopiranje pravim novcem tek kad povijesni test izvan uzorka (odabir samo iz prošlosti,
  kašnjenje, stvarni trošak, promašene kupnje brojane) bude u plusu s intervalom iznad nule; prekidač pali samo vlasnik.
- Demo nikad ne staje (23.11., vlasnik: „Demo tradanje nikad ne treba prestati. Bez obzira koliko je volumen pao, to
  treba vrijediti samo za pravi novac. Ne vrijede ista pravila za demo."): filtri tržišta (makro risk-off, pad volumena,
  BTC u padu, strah, medvjeđi indeks) zaustavljaju samo pravi novac; demo, istraživač i knjiga sjene uvijek ulaze, svaki
  ulaz s oznakom režima. Demo traži profitabilnu strategiju, ona se zatim koristi na pravom novcu, a demo i dalje radi u
  pozadini. Dokaz za pravi novac broji samo ulaze koje bi i pravi novac uzeo. Ostaju čuvari kvalitete tokena (rug, lažni
  pool, krivulja, likvidnost) i prag 30k $.
- SEO (23.11., vlasnik: „Ne želimo izlistavati podatke koji nisu dobro profiltrirani, kao Telegram kanali ... niti toliko
  odjedanput stranice dodavati"): javno se objavljuju samo filtrirani, relevantni podaci; u sitemapu je samo jezgra
  relevantnih stranica; nove javne stranice dodaju se postupno, nikad stotine odjednom; sadržaj se osvježava stvarnim
  novim podacima i linka na autoritativne izvore. Svaku promjenu indeksiranja (noindex, sitemap, robots, nova skupina
  javnih stranica) prije deploya opisati vlasniku: što se mijenja, koliko stranica, koji je rizik.
- SEO, izmjena (21.12., vlasnik: „makni sve noindex oznake ... na javnom contentu”, „dodaj ih također sve u sitemap”):
  sve javne stranice s dovoljno vlastitih podataka smiju u indeks i sitemap, bez stropa od oko 40 adresa. Izvan ostaju
  aplikacija, hackathon klaster, Telegram kanali i stranice bez dovoljno podataka, dok vlasnik ne kaže drugačije.
- Smjer 27.11. (vlasnik): MemeSonar prodaje izmjerene podatke (pretplata, API, B2B), ne tvrdi da ima profitabilan bot.
  Autopilot je potpuno ugašen i ne troši resurse; pravi novac samo ručno (vlasnik) ili njegovim prekidačem; demo,
  istraživač i knjiga sjene rade dalje radi učenja. OpenAI kritičar isključen. Helius ostaje na istom planu: novčanici
  bez korisne kupnje tjedno izlaze iz praćenja (podaci se nikad ne brišu, mogu se vratiti), webhook samo kupnje i
  prodaje, prijenosi dnevno u skupnom dohvatu. Pravilo „influenceri jednom u 5 dana" ukinuto: X do 5 $ dnevno i
  100 $ mjesečno (prvo pozivi praćenih tokena, zatim novi influenceri, ostatak makro). Prikaz na stranicama osvježava
  se rjeđe; krediti idu na skupljanje podataka. Korisnici vide rezultat i 2–3 razloga, nikad težine, pragove ni
  formule. Veza novčanika s X računom samo za javne praćene influencere, kao „moguća veza" s dokazima, nikad javno
  indeksirano.
- Jutarnji izvještaj je UGAŠEN (26.12., vlasnik: „Makni jutarnji report ne zelim ga vise”): ne šalje se i nema ga u aplikaciji;
  uključuje se samo ako vlasnik zatraži. Unosi u share/novosti.json i dalje se pišu, čita ih „Što je novo”. Ranije (7.12., vlasnik: „što se na stranici dodalo, koji su novi podaci osvježeni, što je s BNB tokenima”):
  report/dnevni.py, bez AI poziva; odjeljak „Što je novo” čita PR-ove iz gita i share/novosti.json, pa svaki PR koji
  mijenja nešto vidljivo korisniku dodaje unos u share/novosti.json (datum, naslov, tekst, bez env imena i ključeva).
- Revizija 8.12. (vlasnik: „Odobravam sve prijedloge"): svih 13 prijedloga revizije se izvodi. Tablica Hyperliquid kitova na /macro-situation ostaje javna (jedina iznimka od pravila da adrese novčanika nisu javne). Disk: skupljaju se samo podaci koje stranice čitaju, ništa se ne briše i nema novog troška. Spojene izmjene Claude Code sam deploya kad provjere prođu (nikad 01–06), zatim javlja. Prekidač Solana | BNB Chain je samo na popisima coina, ne na stranici pojedinog coina.
- Graduation Survival 2 (8.12., vlasnik: „Prikaži sve javno”): adrese kreatora i novčanika koji se ponavljaju u tokenima
  koji umru ili se naglo sruše prikazuju se javno na trackeru, hackathon stranici i provjeri tokena (druga iznimka uz
  tablicu kitova); samo činjenice s brojem i razdobljem (koliko lansirao, koliko umrlo, koliko palo naglo), poveznica na
  explorer i metodu, bez etiketa poput „prevarant”, bez veze s X računom; stranice ostaju noindex.
- Hackathon (9.12., vlasnik): Claude Code ne šalje snimke zaslona ni preglede kao isporuku; adrese prodavača prije
  ruga javno tek od 11.12. i nakon pregleda (longtail/not_shown.txt); X praćenje u sekundi ugašeno. Popodne 9.12.
  (vlasnik: „napravi prodajni video prema skripti”): demo/prodajni video po skripti je dopušten.
- Hackathon klaster (9.12. popodne, vlasnik: „Pragovi i postoci javno može ... nije financijski savjet”, „Novčanici sa
  adresama javnim”, „Imaš povijesne podatke, poveži. Nema više čekanja”): na /hackathon i podstranicama, trackeru i
  provjeri tokena pragovi, razine market capa i postoci su javni, uvijek kao povijesno mjerenje s n, nikad „kupi”,
  uz „Not financial advice”; adrese novčanika javne samo ondje (činjenice, explorer, bez etiketa); umjesto „zarade”
  „od preporuke alata (ili ulaza po pravilu) do vrha”, uvijek uz cijenu 24 h i 7 d nakon ulaza; stranice noindex.
  Engagement na X-u kasnije; spominjanja samo iz besplatnih podataka koje već skupljamo.
- Zdravi tokeni (23.12., vlasnik: „Ne zelim takve tokene prikazane. Samo one provjerene i filtrirane ... koji su zdravi”):
  popisi u aplikaciji i na webu prikazuju mlade Solana tokene tek nakon provjere tko ih kupuje i tko ih drži
  (kvaliteta/zdravlje.py, jedno pravilo za sve popise). Namješten token ima upozorenje na svojoj stranici: činjenice, bez
  riječi „prevara”. Rast se ne obećava. (Demo i knjiga sjene: vidi 25.12.)
- Namješteni tokeni izvan svega (25.12., vlasnik: „Njih treba kompletno izbaciti sa stranice. Na njima ne kupujemo, ne
  učimo ništa. Samo one kvalitetne tokene”): token koji padne provjeru zdravlja (kvaliteta/zdravlje.py) ne kupuje
  nijedan demo račun, ne ulazi u knjigu sjene, iz njega se ne uči, nije ni na jednom popisu, a njegove javne stranice
  odgovaraju 410 i nisu u sitemapu (ui/zatvoreno.py). Dokaz strategije izostavlja samo ulaze nastale kad je token već
  bio označen: gubitak na tokenu koji je označen tek poslije ostaje u dokazu. Podaci se ne brišu, otvorene pozicije
  zadržavaju izlaze, stranica tokena u aplikaciji ostaje s upozorenjem. Neprovjeren token se kupuje, uz oznaku. Ručna
  kupnja vlasnika dobije upozorenje koje on može potvrditi (11.11.). To je čuvar kvalitete, ne filtar tržišta: demo i
  dalje ne staje.
- Zaključak prije brojki (25.12., vlasnik: „izvuče korelaciju i zaključak i ... jednostavnim rječnikom to opiše”, „sve mora
  biti data backed”): svaka tablica ili graf s mjerenjima počinje s 1–2 obične rečenice što to znači, a brojke su zatvorene
  iza „Prikaži brojke” (ui/zakljucci.py). Četiri razine: potvrđeno, naznaka, nema veze, premalo podataka. Uz naznaku uvijek
  piše broj slučajeva, koliko je to inače i koliko je veza provjereno; „događa se zajedno s” ili „nakon”, nikad „zbog”.
  Naznake ništa ne kupuju i ne ocjenjuju. Naslovi tokena govore što se dogodilo, nikad što napraviti.
- Snalaženje (25.12., vlasnik: „da u bilo kojem momentu mogu doći do najbitnijih informacija”): svaka glavna stavka ima red
  pogleda na vrhu, a „Izbornik” na svakom ekranu otvara pregled svega po kategorijama; nova stranica ulazi u taj pregled.
- Bez izvora i isprika (26.12., vlasnik: „Ne treba niko znati izvor”): u aplikaciji nigdje ne piše odakle dolaze brojke, što je
  besplatno ili plaćeno, što nam nedostaje ni kako se zove postavka; piše razdoblje, broj slučajeva i starost podatka, a podatak
  kojeg nema kaže se kratko, bez razloga. Iznimka: oznake koje traži licenca (CoinGecko, alternative.me, ECB, GDELT) ostaju, najviše
  jednom po stranici, dok vlasnik ne odluči drugačije. Vijesti navode izdavača, poveznice na DexScreener i slično ostaju, a javne
  stranice zadržavaju izvore. Čuva tests/test_bez_izvora_offline.py.
- Telegram kanali (26.12., vlasnik: „kompletno maknuti”): u aplikaciji ih nema nigdje (izbornik, tražilica, pozivi), ništa
  se o njima više ne skuplja (ni broj pratitelja) i ne ulaze ni u jedan izračun. Ostaje samo javni popis /telegram-channels
  (noindex, izvan sitemapa) sa zaključkom iz spremljenih poziva zadnjih 30 dana praćenja, izračunatim jednom i zamrznutim
  (ui/telegrampub.py). Podaci se ne brišu. Vlastita Telegram grupa tokena kao znak zajednice i dalje se gleda.
- Ozbiljni projekti (27.12., vlasnik: „Želim da se aplikacija lagano miče od low-cap meme coinova i prati samo one najbolje,
  ali da prati ozbiljne projekte i analizira”): aplikacija se postupno pomiče s malih meme tokena na najbolje meme tokene i
  ozbiljne projekte, uz analizu. Prvi korak: stranice prvih 20 projekata (/projekti, paket projekti/) i mjesta meme tokena
  među ostalima na njihovim karticama, samo u aplikaciji i bez novog troška. Kartone (projekti/kartoni/) piše Claude Code, a
  provjerava neovisni pregled: svaka tvrdnja ima svoj izvor, tekst o sadašnjosti ima rok, količine nose datum. Prihodi projekata (paket
  prihodi/) izrađeni su, ali isključeni u prihodi/config.json dok vlasnik ne odluči; dotad se ne dohvaćaju i nigdje ne
  prikazuju. Ništa od toga ne odlučuje o trgovanju. Demo, prag 30k $ i javne stranice time se ne mijenjaju.
- Top 20, 30 projekata i prognoza (28.12., vlasnik: „Cilj je sada strogo filtrirati da ostane top 20 meme coinova, da se dodaju
  pravi projekti veliki”, „Što se tiče analiza i predikcije gdje će ići, možeš dodati još 10 tokena. Kako njihove stranice
  poboljšati”): aplikacija prikazuje samo 20 Solana meme coina (kvaliteta/top20.py), po stvarnom prometu svih burzi zajedno i po
  vrijednosti. Ispada token koji se premalo trguje, koji je premalen ili premlad, kojem promet pada puno brže nego drugima, čijem
  prometu ne vjerujemo ili ga gotovo cijelog drži nekoliko novčanika. Promjena mora trajati tjedan dana; odmah izlazi samo onaj
  kojem se cijena sruši, koji se preseli na drugu mrežu ili padne provjeru. Izlazak ima datum i razlog riječima, a mjesto nije
  savjet. Stranica tokena koji je izašao i dalje se otvara, brojke mu se osvježavaju, a podaci se ne brišu. Demo, istraživač,
  knjiga sjene, učenje, ocjena kvalitete, provjera zdravlja, javne stranice i sitemap zadržavaju širi skup i taj popis ne čitaju;
  zbog TRUMP-a i ACT-a (veliki/dodatni.py) ne mijenjaju se DATA_MAX_MCAP ni NON_MEME. Prikaza „Novi” više nema, a „Dugoročni” i
  BNB popisi nisu u izborniku; njihove stranice i poslovi rade dalje. Projekata je 30 (projekti/): cijena i graf godine, što
  dolazi i što je bilo, svaki datum s izvorom; oznaka na grafu je činjenica, nikad uzrok. Prognoza (prognoza/) kaže samo raspon u
  kojem bi cijena mogla biti, izmjeren na spremljenim cijenama, uvijek uz to koliko je često takav raspon vrijedio, i prikazuje se
  samo dok pogađa. O smjeru, gore ili dolje, piše samo ono što je izmjereno. Po popisu i po prognozi ništa ne trguje i ne
  ocjenjuje. Nove stranice ne smiju koristiti podatke Binancea, ni brojke izmjerene na njima, dok vlasnik ne odluči o dozvoli;
  ono što je već uživo ostaje kako je.
- Likvidacije iz objava na X-u (28.12., vlasnik: „da, stavi oba grafa u aplikaciju i na javnu stranicu”): koliko je oklada s
  posuđenim novcem propalo i gdje bi mogle iduće prikazuje se iz objava 27 računa na X-u (likvidacije/, jedno čitanje dnevno,
  najviše 0,15 $), uvijek s imenom i poveznicom, kao njihova tvrdnja, a ne naše mjerenje. Iznos ide na dan koji njegova 24 sata
  najviše pokrivaju, a usamljen iznos triput veći od svih drugih čeka drugi račun. Račun
  aplikacije koja sama broji likvidacije (News_crypto) ne čitamo i ne brojimo: to bi bili njezini podaci. Naš je samo broj koliko je cijena stvarno
  došla do tih razina. Procijenjena karta i zbrojevi po burzama ne vraćaju se na stranice, a spremljeno se ne briše. Ništa od
  toga ne odlučuje o trgovanju.
- Smjer makro (28.12., vlasnik: „makro tržište smjer u kojem želim ići, a ne meme coinovi ... Meme coinovi bih htio da se troši
  20% resursa i da to bude korisno i ne treba biti u real time-u ... da alat konstantno uči iz povijesnih podataka”): makro i veliki
  coini su glavni, memecoini dobivaju oko petine poziva, noći i novca za X i osvježavaju se koliko treba. Demo, učenje, upozorenja
  i skupljeni podaci ostaju. Alat objašnjava što se dogodilo i broji svoje pogotke; smjer ne obećava.
- Petina (28.12., isti nalog): memecoini zajedno troše najviše zadani dio dnevnih poziva CoinGecka (sada pola, petina kad krene uzorak
  bondanja), a makro se nikad ne odbija i noću ide prvi. Cijena memecoina stiže svakih 2,5 minute i nikad rjeđe; svijeće jednom na
  dan ili rjeđe, a novi token i token koji skoči pitaju se ranije. Demo zadržava svoje cijene; tko mijenja ritam cijena, mijenja i
  dopušteno kašnjenje u mjerenju kopiranja (tests/test_petina_offline.py). Udjeli poziva, noći, X-a i procesora pišu samo u dnevni
  redak troška u logu. Novi posao mora dobiti skupinu u ops/skupine.py.
- Tržište ili samo ovaj coin (28.12., projekti/dan.py, ui/danstr.py): na stranici projekta piše što je cijena radila zadnjeg
  gotovog dana (UTC), a što Bitcoin i većina velikih coina. Svaka riječ mora se slagati sa slikom i brojkama ispod nje. Opisuje gotov
  dan, nikad razlog ni smjer; ništa što trguje, ocjenjuje ili javlja to ne čita. Tko mijenja pravilo, provjeri sve rečenice na
  stvarnim danima, pročita barem 20 dana uz brojke i diže PRAVILO.
- Izvori brojki (28.12., vlasnik: „ti podaci su nam važni i želimo ih prikazati”): tko smije stajati iza brojke i gdje, piše u
  makrosit/izvori.json. Brojka se nikad ne pripisuje izvoru iz kojeg nije; „s X-a” samo za ono što smo na X-u stvarno pročitali, uz broj
  računa i poveznicu. Kartica Bitcoina kaže samo jesu li s pomakom stigle nove oklade s posuđenim novcem; je li cijenu gurala obična
  kupnja ne tvrdi se nigdje, jer se iz dopuštenih brojki to ne vidi pouzdano. Kartica bez izmjerene veze piše „Samo iz toga se ne vidi
  kamo će cijena”.
- Zapisnik (28.12., zapisnik/): svaka procjena o tržištu (raspon, smjer s početne) upisuje se prije ishoda i više se ne mijenja; uz
  nju piše kad je rečena i kad je upisana. Presuđuje se jednom, uvijek uz to koliko se to događa i inače; ono što su ljudi vidjeli
  broji se odvojeno od onoga što nisu, a AI odvojeno od pravila. Nova vrsta procjene dobiva svoj redak prije nego što se prikaže; kad se
  smjer makne s početne, ista izmjena upisuje trenutak (SMJER_VIDLJIV_DO). Ništa što trguje ili obavještava ne čita zapisnik.
- Propale oklade s jedne burze (28.12., silom/): izmjerene brojke, u aplikaciji „na jednoj velikoj burzi”, bez imena; nikad kao udio
  pada, uzrok ili smjer; staro uvijek s datumom; zahvala (Hydromancer Reservoir, CC BY 4.0, s poveznicom) jednom na dnu stranice; samo u
  aplikaciji, ne u API-ju ni B2B bez pisanog pristanka; u repozitoriju samo zbrojevi, bez adresa i bez cijena burze. Od 30.12.
  (vlasnik 29.12.: „Pokaži”) vide ih svi u aplikaciji; prekidač je silom/config.json. Svježe brojke svaki dan čekaju Amazon račun, dotad piše datum.
  Na „gdje bi propale otvorene” odgovara današnje: dok je slika stara, na njezinu mjestu stoji ljestvica najvećih oklada; bez ljestvice
  stara slika smije stajati, u prošlom vremenu i s datumom. Bez kartice nema ni zahvale.
  Rečenica o jednom satu govori o satu s najviše dolara
  (silom/podaci.vrh) i ne zove ga najgorim. Stara slika govori u prošlom vremenu. Na Danas samo nakon dana s velikim satom i barem
  običnim iznosom.
- Novi izgled (29.12., ui/ekran.py, ui/danas.py, makrosit/stanje.py): tko ga vidi piše jednom riječju u ui/ekran.json: „nitko”, „pregled” (samo
  administrator koji je otvorio /pregled?novi=1) ili „svi”; od 30.12. je „svi” (vlasnik 29.12.: „Da”), a „nitko” svima vraća stari izgled. Spremaju se
  samo stranice starog izgleda, a novi se umeće u gotovu stranicu za jednog čitatelja (njegove riječi: ui/ekranrijeci.py).
  Rečenicu o tržištu piše samo makrosit/stanje.py: što se dogodilo, nikad zašto ni kamo. Mirna riječ
  („miran”, „miruje”, „blago”) stoji samo uz pomake ispod 3 %, i na putu. Tko mijenja pravilo, ponovno čita sve rečenice zadnje godine uz
  brojke. Na ekranu Danas najviše 160 riječi i 6 veličina slova, jedno vrijeme podatka, bez strelice. Veliki coini su samo Bitcoin i projekti
  s kartonom.
- Učenje (29.12., ucenje/, vlasnik: „da alat konstantno uči iz povijesnih podataka što je utjecalo na promjenu smjera i na kretanje”): svaki sat
  sprema otvorene oklade i izglede tržišta, svaku noć dijeli dan na ono što je išlo zajedno s dionicama i zlatom, na sate velikih objava, na
  sate s neobičnim razmakom cijene oklada i obične cijene i na ostatak koji naša mjerila ne objašnjavaju. Dio vrijedi tek kad je tri provjere
  zaredom jači od svoje kontrole; ispričan dan se više ne mijenja. Novi znak ulazi u upisnik sa smjerom prije mjerenja, najviše 4 mjesečno;
  ako radi obrnuto, ne vrijedi. Smjer se samo zapisuje, nevidljivo, do suda (150 jutara, 70 tjedana). Udio posuđenog novca nikad ne ide u
  rečenicu. Ništa što trguje, ocjenjuje tokene ili obavještava to ne čita; od stranica samo Naučeno i izgledi
  tržišta za odluku o kamati (Danas, Vijesti), samo u novom izgledu.
- Coini (29.12., ui/coini.py, vide ih svi): popis i stranica coina govore o zadnjem gotovom danu, riječima projekti/dan.py i
  makrosit/stanje.py, bez druge formule. Danas i Coini čitaju jučerašnji dan iz iste tablice (ui/danas._tablica), pa ga nikad ne pričaju na
  dva načina; mirna riječ traži i miran put. Naslov, riječ na popisu, okvir o danu prije i brojke ispod ne smiju si proturječiti. Tko
  mijenja riječi, ponovno ih čita na stvarnim danima uz brojke.
- Naučeno (29.12., ui/nauceno.py, vide ga svi): piše „završila u rasponu”, nikad „držao”. Izračunato poslije, rečeno unaprijed i
  nepokazano uvijek stoje odvojeno, a skriven ili prazan tjedan zadržava mjesto. Naznaka se ne broji kao veza, a usamljena se ne prikazuje.
  Smjer se ne pokazuje i ne uspoređuje dok vlastiti zapis ne prođe sud. Stranica ništa ne računa sama.
- Datumi (29.12., makrosit/kalendar.json): odluka Feda, inflacija i zaposlenost u SAD-u; isti dani i u ucenje/objave.json. Izglede tržišta za
  kamatu čita samo ui/danas.py: to je cijena oklada, ne naša procjena; bez poveznice na klađenje, nikad 0 ni 100 od 100.
- Uzorak bondanja (29.12., longtail/config.json own_key.uzorak, isključeno = 1.0): kad ga vlasnik uključi (0.10), broji se svako pump.fun
  bondanje, a cijena se prati samo slučajnom dijelu; odlučuje adresa i to se više ne mijenja. Praćeni token broji se od bondanja, ne od našeg
  prvog pogleda. Svaki tekst pita za svoj dan ili razdoblje (longtail/lt2.uzorak). Manji proračun (250 poziva) dolazi osam dana poslije,
  između 00 i 01 h po Zagrebu; premalen kod odbija (tests/test_uzorak_offline.py).
- Teški poslovi koji ne smiju biti prekinuti: 01–06 CET. Deploy skuplja više promjena u jedan merge.
- Za sve što se ne može poništiti (brisanje, plaćanje, slanje van, produkcija) pitaj prije.
- X objave (Buffer): samo sadržaj iz share/novosti.json, bez env imena, ključeva, adresa, troškova, internih servisa.
