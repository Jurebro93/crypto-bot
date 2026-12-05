"""Interactive pieces of the quantum-resistant crypto guide (5.12.2026, /blog/quantum-resistant-crypto).

Unlike ui/blogcharts.py these are not measured from our databases: they are hand-checked public facts (each row and
milestone carries the key of a source in ui/blogsources.S, fetched and read on 5.12.2026) and small tools that run in
the reader's browser. Nothing is sent anywhere, no address is asked for, no request leaves the page.

Pieces (ui/blog.page swaps the <!--w:NAME--> markers through ui/blogcharts.fill):
    pq_table     chains and tokens: status, signature scheme, what is protected, date, source; filter, search, sort
    pq_check     "Is my wallet's public key exposed?": chain + how the address was used -> plain explanation
    pq_flow      where the public key becomes visible: Bitcoin / Ethereum vs Solana (HTML, no script)
    pq_qubits    log-scale bars: qubits shown in labs vs qubits estimated to break 256-bit elliptic curves (SVG)
    pq_timeline  milestones done and targets, filterable (done / target)
Mobile first: every piece fits 372 px without horizontal page scroll (the table turns into cards under 640 px).
"""
import json
import math

from ui.html import esc

UPDATED = "2026-12-05"


def _src(key, lang):
    """Outbound link to a checked source (ui/blogsources.S), '' for None."""
    if not key:
        return ""
    from ui import blogsources as BS
    s = BS.S[key]
    return f'<a href="{esc(s[0])}" {BS.REL}>{esc(s[1])}</a>'


def _js(x):
    return json.dumps(x, ensure_ascii=False).replace("</", "<\\/")


# ---------- the table ------------------------------------------------------------------------------------------------
# status: live = post-quantum signatures protect accounts on mainnet; part = partly (opt-in or only some layers);
# prog = a public plan or work in progress, nothing protecting ordinary accounts on mainnet yet; none = not post-quantum.
STATUS = {"en": {"live": "PQ live", "part": "Partly PQ", "prog": "In progress", "none": "Not PQ"},
          "hr": {"live": "PQ uživo", "part": "Djelomično", "prog": "U tijeku", "none": "Nije PQ"}}
ORDER = {"live": 0, "part": 1, "prog": 2, "none": 3}

# (name, ticker, status, sort year, scheme EN, scheme HR, what is protected EN, HR, when EN, when HR, source key)
ROWS = [
    ("QRL", "QRL", "live", 2018,
     "XMSS (hash-based)", "XMSS (na hashu)",
     "Every account signature since launch in 2018. QRL 2.0 (ML-DSA-87, smart contracts) is on testnet with no mainnet "
     "date.",
     "Svaki potpis računa od pokretanja 2018. QRL 2.0 (ML-DSA-87, pametni ugovori) je na testnetu, bez datuma za mainnet.",
     "2018", "2018.", "qrl2"),
    ("Quantus", "QTC", "live", 2026,
     "ML-DSA-65 / ML-DSA-87 (lattice)", "ML-DSA-65 / ML-DSA-87 (rešetke)",
     "Every transaction signature from the first block. A young, small proof-of-work network.",
     "Svaki potpis transakcije od prvog bloka. Mlada, mala proof-of-work mreža.",
     "Sep 2026", "rujan 2026.", "quantus"),
    ("Abelian", "ABEL", "live", 2022,
     "Lattice-based (project's own description)", "Na rešetkama (kako projekt sam navodi)",
     "Accounts and the privacy layer, according to the project. We found no independent audit to link.",
     "Računi i sloj privatnosti, prema projektu. Nismo našli neovisnu reviziju koju bismo mogli linkati.",
     "2022", "2022.", None),
    ("Algorand", "ALGO", "part", 2022,
     "Falcon (state proofs, opt-in accounts); Ed25519 by default",
     "Falcon (state proofs, računi po izboru); zadano Ed25519",
     "State proofs signed with Falcon since 2022; native Falcon-1024 accounts since August 2026, opt-in. Default "
     "accounts, the consensus VRF and participation keys are still elliptic-curve.",
     "State proofs potpisani Falconom od 2022.; izvorni Falcon-1024 računi od kolovoza 2026., po izboru. Zadani računi, "
     "VRF konsenzusa i ključevi sudjelovanja i dalje su na eliptičkim krivuljama.",
     "2022 / Aug 2026", "2022. / kolovoz 2026.", "algorand_pq"),
    ("Solana", "SOL", "prog", 2027,
     "Ed25519 today; recovery keys (Falcon, ML-DSA, SLH-DSA); hash-based consensus (Quantumglow)",
     "Danas Ed25519; ključevi za oporavak (Falcon, ML-DSA, SLH-DSA); konsenzus na hashu (Quantumglow)",
     "Target: holders can secure assets with post-quantum keys by 31 March 2027; post-quantum consensus by end of "
     "2027. Opt-in on-chain vaults already exist.",
     "Cilj: vlasnici mogu zaštititi imovinu post-kvantnim ključevima do 31. ožujka 2027.; post-kvantni konsenzus do "
     "kraja 2027. Trezori po izboru već postoje.",
     "Mar 2027 (target)", "ožujak 2027. (cilj)", "sol_pq"),
    ("Sui", "SUI", "prog", 2027,
     "Ed25519 today; ML-DSA-65 accounts, SLH-DSA vaults planned",
     "Danas Ed25519; planirani ML-DSA-65 računi i SLH-DSA trezori",
     "Same addresses, new key. Vaults planned on mainnet in 2026, native accounts by Q1 2027 (Mysten's worst case).",
     "Iste adrese, novi ključ. Trezori planirani na mainnetu 2026., izvorni računi do 1. kv. 2027. (najgori slučaj "
     "prema Mystenu).",
     "Q1 2027 (target)", "1. kv. 2027. (cilj)", "sui_pq"),
    ("Ethereum", "ETH", "prog", 2029,
     "ECDSA today; PQ via account abstraction (EIP-8141); leanXMSS for validators",
     "Danas ECDSA; PQ preko apstrakcije računa (EIP-8141); leanXMSS za validatore",
     "No post-quantum accounts on mainnet yet. Core post-quantum infrastructure targeted around 2029; some "
     "researchers aim earlier.",
     "Još nema post-kvantnih računa na mainnetu. Jezgra post-kvantne infrastrukture ciljano oko 2029.; neki "
     "istraživači ciljaju ranije.",
     "~2029 (target)", "~2029. (cilj)", "eth_pq"),
    ("Bitcoin", "BTC", "prog", 2030,
     "ECDSA / Schnorr today; BIP-360 P2MR (draft); no PQ signature chosen",
     "Danas ECDSA / Schnorr; BIP-360 P2MR (nacrt); PQ potpis nije odabran",
     "Nothing activated. BIP-360 removes Taproot's key-path exposure but adds no post-quantum signature; core "
     "contributors reportedly aim to publish post-quantum BIPs by end of January 2027.",
     "Ništa nije aktivirano. BIP-360 uklanja izloženost Taprootovog key patha, ali ne dodaje post-kvantni potpis; "
     "core developeri navodno žele objaviti post-kvantne BIP-ove do kraja siječnja 2027.",
     "no date", "bez datuma", "bip360"),
    ("XRP Ledger", "XRP", "prog", 2028,
     "secp256k1 / Ed25519 today; NIST PQ schemes in testing (ML-DSA on AlphaNet)",
     "Danas secp256k1 / Ed25519; NIST PQ sheme u testu (ML-DSA na AlphaNetu)",
     "Test networks only; full transition targeted no later than 2028. Key rotation already lets an account change "
     "its key.",
     "Samo testne mreže; potpuni prijelaz najkasnije 2028. Rotacija ključa već omogućuje računu da promijeni ključ.",
     "2028 (target)", "2028. (cilj)", "ripple_pq"),
    ("Cardano", "ADA", "prog", 2030,
     "Ed25519 today; hybrid classical + PQ signatures (draft)",
     "Danas Ed25519; hibridni klasični + PQ potpisi (nacrt)",
     "Draft roadmap \"verify old, sign new\" (3 December 2026), no cutoff date; CIP-0206 proposes PQ verification in "
     "Plutus.",
     "Nacrt plana \"provjeri staro, potpiši novo\" (3. prosinca 2026.), bez roka; CIP-0206 predlaže PQ provjeru u "
     "Plutusu.",
     "no date", "bez datuma", "cardano_cb"),
    ("Zcash", "ZEC", "prog", 2027,
     "Elliptic curves today; \"Bonsai\" hash-based signatures for transparent addresses (proposal)",
     "Danas eliptičke krivulje; \"Bonsai\" potpisi na hashu za transparentne adrese (prijedlog)",
     "Proposal covers transparent addresses only; shielded pools still rely on elliptic curves.",
     "Prijedlog pokriva samo transparentne adrese; zaštićeni poolovi i dalje ovise o eliptičkim krivuljama.",
     "proposed Dec 2026", "predloženo pros. 2026.", "theblock_pq"),
    ("Starknet", "STRK", "prog", 2027,
     "STARK proofs (hash-based); post-quantum L1 vault proposed",
     "STARK dokazi (na hashu); predložen post-kvantni L1 trezor",
     "Proofs are already hash-based; the proposed quantum-resistant vault for Q1 2027 depends on a holder vote.",
     "Dokazi su već na hashu; predloženi kvantno otporni trezor za 1. kv. 2027. ovisi o glasanju vlasnika.",
     "Q1 2027 (proposed)", "1. kv. 2027. (prijedlog)", "theblock_pq"),
    ("BNB Chain", "BNB", "prog", 2030,
     "ECDSA today; BEP-713 four-phase plan", "Danas ECDSA; BEP-713, plan u četiri faze",
     "Verification tools go to testnet first; keys without changing addresses later; no mainnet date.",
     "Alati za provjeru prvo na testnet; ključevi bez promjene adrese kasnije; bez datuma za mainnet.",
     "no date", "bez datuma", "theblock_pq"),
    ("Polygon", "POL", "prog", 2030,
     "PQ signature verification on devnet", "PQ provjera potpisa na devnetu",
     "Testnet and mainnet to follow; a detailed roadmap is due in early 2027.",
     "Slijede testnet i mainnet; detaljan plan najavljen za početak 2027.",
     "no date", "bez datuma", "theblock_pq"),
    ("Avalanche", "AVAX", "prog", 2030,
     "PQ working group: smart-wallet auth, P-Chain / X-Chain signing",
     "PQ radna grupa: autentikacija pametnih novčanika, potpisi na P-Chainu i X-Chainu",
     "Work announced, no dates given.", "Rad najavljen, bez datuma.",
     "no date", "bez datuma", "theblock_pq"),
    ("IOTA", "IOTA", "none", 2021,
     "Ed25519 (hash-based W-OTS until 2021)", "Ed25519 (W-OTS na hashu do 2021.)",
     "Started hash-based; the Chrysalis upgrade replaced W-OTS with Ed25519, which the project itself called less "
     "quantum robust.",
     "Počela je na hashu; nadogradnja Chrysalis zamijenila je W-OTS s Ed25519, za koji je i sam projekt rekao da je "
     "manje kvantno otporan.",
     "—", "—", "iota_chrys"),
    ("\"Quantum\" tokens on Solana, Ethereum, Base, BNB", "—", "none", 2031,
     "Whatever the host chain uses (Ed25519 / ECDSA)", "Ono što koristi matični lanac (Ed25519 / ECDSA)",
     "A token is held by a wallet on its chain. Its name, logo or whitepaper does not change the signature that "
     "moves it.",
     "Token drži novčanik na njegovu lancu. Ime, logo ni whitepaper ne mijenjaju potpis kojim se token pomiče.",
     "—", "—", None),
]

T = {
    "en": dict(
        t_h="Which chains and tokens are quantum-resistant? (checked 5 December 2026)",
        t_sub="Tap a filter or search. \"PQ live\" means post-quantum signatures protect accounts on mainnet today; "
              "\"in progress\" means a plan, testnet or proposal, not protection.",
        all="All", search="Search a chain or ticker", sort="Sort", s_status="By status", s_name="By name",
        s_year="By date",
        cols=("Chain / token", "Status", "Signature scheme", "What is actually protected", "Since / target", "Source"),
        nosrc="project's own claim, not checked", count="{n} of {m} shown",
        c_h="Is my wallet's public key exposed?",
        c_sub="Three questions, no address needed. Nothing leaves this page.",
        q1="Where are your coins?", q2="How was this wallet or address made?", q3="Have you ever sent from it?",
        chains=(("btc", "Bitcoin"), ("eth", "Ethereum or an EVM chain (Base, BNB, Arbitrum)"),
                ("sol", "Solana (including every SPL and meme token)"), ("cex", "On an exchange (Binance, Coinbase, ...)")),
        kinds={"btc": (("leg", "Legacy or SegWit (starts with 1, 3 or bc1q)"), ("tr", "Taproot (starts with bc1p)"),
                       ("p2pk", "Mined or received in 2009-2010 and never moved")),
               "eth": (("eoa", "A normal wallet (MetaMask, Rabby, Ledger, ...)"),
                       ("sc", "A smart-contract wallet (Safe, a smart account)")),
               "sol": (("seed", "Created from a seed phrase (Phantom, Solflare, Backpack, Ledger)"),
                       ("raw", "Imported private key (trading bot, terminal, generated key file)")),
               "cex": ()},
        sent=(("no", "Never sent anything from it"), ("once", "Sent, and the rest moved to a fresh address"),
              ("yes", "Yes, I send from it and keep using it")),
        pick="Answer the questions above.",
        lv=("Hidden for now", "Exposed only while you spend", "Exposed on the chain", "Not in your hands"),
    ),
    "hr": dict(
        t_h="Koji su lanci i tokeni kvantno otporni? (provjereno 5. prosinca 2026.)",
        t_sub="Odaberi filtar ili pretraži. \"PQ uživo\" znači da post-kvantni potpisi danas štite račune na mainnetu; "
              "\"u tijeku\" znači plan, testnet ili prijedlog, ne zaštitu.",
        all="Svi", search="Pretraži lanac ili ticker", sort="Poredaj", s_status="Po statusu", s_name="Po imenu",
        s_year="Po datumu",
        cols=("Lanac / token", "Status", "Shema potpisa", "Što je stvarno zaštićeno", "Od / cilj", "Izvor"),
        nosrc="tvrdnja projekta, nije provjereno", count="prikazano {n} od {m}",
        c_h="Je li javni ključ mog novčanika izložen?",
        c_sub="Tri pitanja, adresa nije potrebna. Ništa ne napušta ovu stranicu.",
        q1="Gdje su ti coini?", q2="Kako je nastao ovaj novčanik ili adresa?", q3="Jesi li ikad slao s njega?",
        chains=(("btc", "Bitcoin"), ("eth", "Ethereum ili EVM lanac (Base, BNB, Arbitrum)"),
                ("sol", "Solana (uključujući svaki SPL i meme token)"),
                ("cex", "Na mjenjačnici (Binance, Coinbase, ...)")),
        kinds={"btc": (("leg", "Legacy ili SegWit (počinje s 1, 3 ili bc1q)"), ("tr", "Taproot (počinje s bc1p)"),
                       ("p2pk", "Iskopano ili primljeno 2009.-2010. i nikad pomaknuto")),
               "eth": (("eoa", "Običan novčanik (MetaMask, Rabby, Ledger, ...)"),
                       ("sc", "Novčanik pametnog ugovora (Safe, smart account)")),
               "sol": (("seed", "Napravljen iz seed fraze (Phantom, Solflare, Backpack, Ledger)"),
                       ("raw", "Uvezen privatni ključ (trading bot, terminal, generirana datoteka ključa)")),
               "cex": ()},
        sent=(("no", "Nikad nisam ništa poslao s njega"), ("once", "Poslao sam, a ostatak je otišao na novu adresu"),
              ("yes", "Da, šaljem s njega i dalje ga koristim")),
        pick="Odgovori na pitanja iznad.",
        lv=("Zasad skriven", "Izložen samo dok šalješ", "Izložen na lancu", "Nije u tvojim rukama"),
    ),
}

# Answers of the self-check: key -> (level 0..3, text). Keys: chain + kind + sent ('*' = any).
ANS = {
    "en": {
        "btc.leg.no": (0, "Only a hash of your public key is on the chain. A quantum computer has nothing to attack "
                          "until you spend. When you do, the key is visible for the minutes until the transaction is "
                          "mined; Google's 2026 estimate says a future machine might need only minutes, so this window "
                          "is the remaining risk."),
        "btc.leg.once": (0, "Fine if the old address is now empty: the key it revealed protects nothing. Keep using a "
                            "fresh address for every receive, which most wallets do by default."),
        "btc.leg.yes": (2, "Your public key has been on the chain since your first spend, and the coins still sit "
                           "behind it. This is the case estimates count as exposed. Move the balance to a fresh "
                           "address you have never spent from, and stop reusing addresses."),
        "btc.tr.*": (2, "A Taproot (bc1p) address contains the public key itself, so it is visible even if you never "
                        "spent. BIP-360 (P2MR) proposes an output type without this, but it is a draft and not active. "
                        "For long-term storage a never-spent bc1q address hides the key today."),
        "btc.p2pk.*": (2, "The oldest coins sit in pay-to-public-key outputs: the key is written on the chain in full. "
                          "These, including coins attributed to Satoshi, are the first target in every estimate and the "
                          "reason Bitcoin argues about freezing unmoved coins (BIP-361, a draft)."),
        "eth.eoa.no": (0, "An Ethereum address is a hash of the public key, so a wallet that has only received shows "
                          "no key. Your first outgoing transaction reveals it for good."),
        "eth.eoa.once": (2, "After the first outgoing transaction an Ethereum account's public key is public forever, "
                            "and the account stays the same (there is no change address). Every balance still in this "
                            "account is behind a visible key. Ethereum plans post-quantum accounts through account "
                            "abstraction; until then a fresh, never-used address hides the key."),
        "eth.eoa.yes": (2, "After the first outgoing transaction an Ethereum account's public key is public forever. "
                           "Every balance in it sits behind a visible key until Ethereum's post-quantum accounts exist "
                           "and you move to one."),
        "eth.sc.*": (1, "The contract itself has no private key; what matters are the owner keys that sign for it. If "
                        "those owners have sent transactions, their keys are visible. Smart accounts are also the route "
                        "by which Ethereum plans to add post-quantum signatures, so they may upgrade without moving "
                        "funds."),
        "sol.seed.*": (2, "Every Solana address is an Ed25519 public key, so it is visible from the moment the wallet "
                          "exists, whether you sent or not. The good news: a wallet made from a seed phrase can still "
                          "prove ownership after a curve break with a zero-knowledge proof (Ed25519-PoKoS), and Solana "
                          "targets 31 March 2027 for registering post-quantum recovery keys. Keep your seed phrase "
                          "offline; it becomes the proof."),
        "sol.raw.*": (2, "Every Solana address is an Ed25519 public key, visible from day one. A key imported without "
                         "a seed phrase cannot use the seed-based ownership proof; Solana says a separate migration path "
                         "will be detailed later. Do not park long-term holdings in bot or terminal wallets; keep them "
                         "in a seed-phrase wallet."),
        "cex.*.*": (3, "Coins on an exchange sit in the exchange's wallets, and your account is a database entry. "
                       "Exchanges often reuse addresses, so their keys tend to be visible; Ethereum researcher Justin "
                       "Drake urged custodians in December 2026 to move funds away from addresses with known public "
                       "keys. Ask your exchange for its post-quantum plan."),
    },
    "hr": {
        "btc.leg.no": (0, "Na lancu je samo hash tvog javnog ključa. Kvantno računalo nema što napasti dok ne potrošiš. "
                          "Kad pošalješ, ključ je vidljiv onih nekoliko minuta dok transakcija ne uđe u blok; Googleova "
                          "procjena iz 2026. kaže da bi budućem stroju mogle biti dovoljne minute, pa je taj prozor "
                          "preostali rizik."),
        "btc.leg.once": (0, "U redu ako je stara adresa sada prazna: ključ koji je otkrila više ništa ne čuva. Za svako "
                            "primanje koristi novu adresu, što većina novčanika radi sama."),
        "btc.leg.yes": (2, "Tvoj javni ključ je na lancu od prvog slanja, a coini su i dalje iza njega. To je slučaj "
                           "koji procjene broje kao izložen. Prebaci saldo na novu adresu s koje nikad nisi slao i "
                           "prestani ponovno koristiti adrese."),
        "btc.tr.*": (2, "Taproot (bc1p) adresa sadrži sam javni ključ, pa je vidljiv i ako nikad nisi slao. BIP-360 "
                        "(P2MR) predlaže vrstu izlaza bez toga, ali je nacrt i nije aktivan. Za dugoročno čuvanje "
                        "danas ključ skriva bc1q adresa s koje nikad nisi slao."),
        "btc.p2pk.*": (2, "Najstariji coini su u pay-to-public-key izlazima: ključ je na lancu zapisan u cijelosti. Oni, "
                          "uključujući coine koji se pripisuju Satoshiju, prva su meta u svakoj procjeni i razlog zašto "
                          "se u Bitcoinu raspravlja o zamrzavanju nepomaknutih coina (BIP-361, nacrt)."),
        "eth.eoa.no": (0, "Ethereum adresa je hash javnog ključa, pa novčanik koji je samo primao ne pokazuje ključ. "
                          "Prva odlazna transakcija ga otkriva zauvijek."),
        "eth.eoa.once": (2, "Nakon prve odlazne transakcije javni ključ Ethereum računa javan je zauvijek, a račun ostaje "
                            "isti (nema adrese za ostatak). Sav saldo na ovom računu je iza vidljivog ključa. Ethereum "
                            "planira post-kvantne račune preko apstrakcije računa; do tada ključ skriva nova, nekorištena "
                            "adresa."),
        "eth.eoa.yes": (2, "Nakon prve odlazne transakcije javni ključ Ethereum računa javan je zauvijek. Sav saldo je "
                           "iza vidljivog ključa dok ne postoje post-kvantni računi Ethereuma i dok ne prijeđeš na "
                           "jedan."),
        "eth.sc.*": (1, "Sam ugovor nema privatni ključ; važni su ključevi vlasnika koji potpisuju za njega. Ako su ti "
                        "vlasnici slali transakcije, njihovi ključevi su vidljivi. Smart računi su i put kojim Ethereum "
                        "planira dodati post-kvantne potpise, pa bi se mogli nadograditi bez seljenja sredstava."),
        "sol.seed.*": (2, "Svaka Solana adresa je Ed25519 javni ključ, pa je vidljiva od trenutka kad novčanik nastane, "
                          "slao ti ili ne. Dobra vijest: novčanik napravljen iz seed fraze i nakon proboja krivulje "
                          "može dokazati vlasništvo dokazom bez otkrivanja znanja (Ed25519-PoKoS), a Solana cilja 31. "
                          "ožujka 2027. za registraciju post-kvantnih ključeva za oporavak. Seed frazu drži offline; "
                          "ona postaje dokaz."),
        "sol.raw.*": (2, "Svaka Solana adresa je Ed25519 javni ključ, vidljiv od prvog dana. Ključ uvezen bez seed "
                         "fraze ne može koristiti dokaz vlasništva temeljen na seedu; Solana kaže da će zaseban put "
                         "migracije objasniti kasnije. Ne drži dugoročne iznose u novčanicima botova i terminala; drži "
                         "ih u novčaniku sa seed frazom."),
        "cex.*.*": (3, "Coini na mjenjačnici leže u novčanicima mjenjačnice, a tvoj račun je zapis u bazi. "
                       "Mjenjačnice često ponovno koriste adrese, pa su im ključevi obično vidljivi; Ethereum "
                       "istraživač Justin Drake u prosincu 2026. pozvao je skrbnike da sredstva maknu s adresa s "
                       "poznatim javnim ključem. Pitaj svoju mjenjačnicu za njezin post-kvantni plan."),
    },
}

# Milestones: (sort key, done, date EN, date HR, text EN, text HR, source key)
MILESTONES = [
    ("2018-06", 1, "Jun 2018", "lipanj 2018.", "QRL launches with hash-based XMSS signatures on every account.",
     "QRL kreće s XMSS potpisima na hashu na svakom računu.", "qrl2"),
    ("2021", 1, "2021", "2021.", "IOTA's Chrysalis upgrade swaps hash-based W-OTS for Ed25519: a step away from quantum "
     "resistance, for speed and size.", "IOTA-in Chrysalis mijenja W-OTS na hashu za Ed25519: korak od kvantne "
     "otpornosti, zbog brzine i veličine.", "iota_chrys"),
    ("2022", 1, "2022", "2022.", "Algorand starts signing state proofs with Falcon.",
     "Algorand počinje potpisivati state proofove Falconom.", "algorand_pq"),
    ("2024-08", 1, "Aug 2024", "kolovoz 2024.", "NIST publishes FIPS 203 (ML-KEM), 204 (ML-DSA) and 205 (SLH-DSA).",
     "NIST objavljuje FIPS 203 (ML-KEM), 204 (ML-DSA) i 205 (SLH-DSA).", "nist_pqc"),
    ("2025-05", 1, "May 2025", "svibanj 2025.", "Gidney: RSA-2048 could fall in under a week to fewer than a million "
     "noisy qubits (was 20 million in 2019).", "Gidney: RSA-2048 mogao bi pasti za manje od tjedan dana s manje od "
     "milijun šumnih qubita (2019. bilo je 20 milijuna).", "gidney_rsa"),
    ("2025-11", 1, "Nov 2025", "studeni 2025.", "Quantinuum Helios: 98 physical qubits, 48 error-corrected logical "
     "qubits in an experiment.", "Quantinuum Helios: 98 fizičkih qubita, 48 logičkih qubita s ispravkom grešaka u "
     "eksperimentu.", "helios"),
    ("2026-02", 1, "Feb 2026", "veljača 2026.", "BIP-360 (P2MR) merged into the BIPs repository as a draft.",
     "BIP-360 (P2MR) uvršten u repozitorij BIP-ova kao nacrt.", "bip360"),
    ("2026-03", 1, "Mar 2026", "ožujak 2026.", "Google: 256-bit elliptic curves with fewer than 1,200 logical and "
     "under 500,000 physical qubits; Google moves its own migration deadline to 2029.", "Google: 256-bitne eliptičke "
     "krivulje s manje od 1.200 logičkih i ispod 500.000 fizičkih qubita; Google svoj rok za migraciju stavlja na "
     "2029.", "google_blog"),
    ("2026-08", 1, "Aug 2026", "kolovoz 2026.", "Algorand turns on native Falcon-1024 accounts (opt-in).",
     "Algorand uključuje izvorne Falcon-1024 račune (po izboru).", "algorand_pq"),
    ("2026-09", 1, "Sep 2026", "rujan 2026.", "Quantus mainnet launches with ML-DSA signatures from block one.",
     "Quantus mainnet kreće s ML-DSA potpisima od prvog bloka.", "quantus"),
    ("2026-12-01", 1, "1 Dec 2026", "1. pros. 2026.", "Anthropic publishes theoretical lattice papers; outside "
     "cryptographers: no practical threat to today's standards.", "Anthropic objavljuje teorijske radove o "
     "rešetkama; vanjski kriptografi: nema praktične prijetnje današnjim standardima.", "theblock_anthropic"),
    ("2026-12-02", 1, "2 Dec 2026", "2. pros. 2026.", "NSA, ONCD and CISA urge a faster move to post-quantum "
     "cryptography; Bitcoin drops below $51,000 the next day.", "NSA, ONCD i CISA traže brži prijelaz na post-kvantnu "
     "kriptografiju; Bitcoin idući dan pada ispod 51.000 $.", "theblock_pq"),
    ("2026-12-03", 1, "3 Dec 2026", "3. pros. 2026.", "Solana sets 31 March 2027; Cardano, BNB Chain, Starknet, "
     "Zcash and Polygon publish plans or proposals.", "Solana postavlja 31. ožujka 2027.; Cardano, BNB Chain, "
     "Starknet, Zcash i Polygon objavljuju planove ili prijedloge.", "sol_pq"),
    ("2027-01", 0, "Jan 2027", "siječanj 2027.", "Bitcoin: post-quantum BIPs (signature, script, output type) "
     "expected from core contributors (reported).", "Bitcoin: očekuju se post-kvantni BIP-ovi (potpis, skripta, "
     "vrsta izlaza) core developera (prema izvještajima).", "tftc_btc"),
    ("2027-03", 0, "31 Mar 2027", "31. ožu. 2027.", "Solana: holders can register post-quantum recovery keys "
     "(target).", "Solana: vlasnici mogu registrirati post-kvantne ključeve za oporavak (cilj).", "sol_pq"),
    ("2027-03b", 0, "Q1 2027", "1. kv. 2027.", "Sui: native ML-DSA-65 accounts on mainnet (worst-case target).",
     "Sui: izvorni ML-DSA-65 računi na mainnetu (cilj u najgorem slučaju).", "sui_pq"),
    ("2027-12", 0, "End 2027", "kraj 2027.", "Solana Quantumglow (hash-based consensus); Algorand \"broad quantum "
     "resilience\".", "Solana Quantumglow (konsenzus na hashu); Algorand \"široka kvantna otpornost\".", "algorand_pq"),
    ("2028", 0, "2028", "2028.", "XRP Ledger: full post-quantum transition, no later than.",
     "XRP Ledger: potpuni post-kvantni prijelaz, najkasnije.", "ripple_pq"),
    ("2029", 0, "2029", "2029.", "IBM Starling: 200 logical qubits, 100 million gates (target). Ethereum: core "
     "post-quantum infrastructure (target).", "IBM Starling: 200 logičkih qubita, 100 milijuna vrata (cilj). "
     "Ethereum: jezgra post-kvantne infrastrukture (cilj).", "ibm_starling"),
    ("2035", 0, "2035", "2035.", "NIST: quantum-vulnerable algorithms removed from its standards.",
     "NIST: kvantno ranjivi algoritmi izbačeni iz njegovih standarda.", "nist_pqc"),
]

CSS = """
.pq{margin:28px 0;border:1px solid var(--line);border-radius:18px;padding:18px 18px 14px;background:#fff;min-width:0}
.pq figcaption{display:flex;flex-direction:column;gap:2px;margin-bottom:12px}.pq figcaption b{font-size:17px;line-height:1.3}
.pq figcaption span{color:var(--mut);font-size:14px;line-height:1.45}
.pq .pqf{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 10px}
.pq .pqf button{font:inherit;font-size:13.5px;border:1px solid var(--line);background:var(--soft);color:var(--fg);
border-radius:999px;padding:5px 12px;cursor:pointer}.pq .pqf button.on{background:var(--fg);color:#fff;border-color:var(--fg)}
.pq .pqs{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 10px}.pq .pqs input,.pq .pqs select{font:inherit;font-size:15px;
padding:8px 10px;border:1px solid var(--line);border-radius:10px;background:#fff;color:var(--fg);min-width:0;flex:1 1 160px}
.pq .pqn{color:var(--mut);font-size:13px;margin:0 0 6px}
.pqt{width:100%;border-collapse:collapse;font-size:14px}.pqt th{text-align:left;font-size:12px;color:var(--mut);
padding:8px 6px;border-bottom:1px solid var(--line);background:var(--soft);white-space:normal}.pqt td{padding:9px 6px;
border-bottom:1px solid var(--line);vertical-align:top;line-height:1.45;white-space:normal;overflow-wrap:anywhere}
.pqt td:nth-child(4){min-width:180px}.pqt td a{color:var(--acc);font-weight:500}
.pqt td.nm b{display:block}.pqt td.nm span{color:var(--mut);font-size:13px}
.pqb{display:inline-block;font-size:12px;font-weight:650;border-radius:999px;padding:2px 9px;white-space:nowrap}
.pqb.live{background:#dcfce7;color:#14532d}.pqb.part{background:#e0f2fe;color:#0c4a6e}
.pqb.prog{background:#fef3c7;color:#78350f}.pqb.none{background:#fee2e2;color:#7f1d1d}
@media(max-width:640px){.pqt thead{display:none}.pqt,.pqt tbody,.pqt tr,.pqt td{display:block;width:auto}
.pqt tr{border:1px solid var(--line);border-radius:14px;padding:8px 12px;margin:0 0 10px}
.pqt td{border:0;padding:3px 0;min-width:0!important}.pqt tr[hidden]{display:none}.pqt td[data-l]:before{content:attr(data-l);display:block;font-size:11.5px;
color:var(--mut);text-transform:uppercase;letter-spacing:.05em}}
.pq .pqo{margin:14px 0 0;padding:12px 14px;border-radius:12px;background:var(--soft);font-size:15.5px;line-height:1.55}
.pq .pqo b{display:block;font-size:16px;margin-bottom:4px}.pq .pqo.l0{border-left:4px solid #16a34a}
.pq .pqo.l1{border-left:4px solid #d97706}.pq .pqo.l2{border-left:4px solid #dc2626}.pq .pqo.l3{border-left:4px solid #64748b}
.pq fieldset{border:0;padding:0;margin:10px 0 0;min-width:0}.pq legend{font-weight:650;font-size:15px;padding:0;
margin-bottom:6px}.pq fieldset label{display:flex;gap:10px;align-items:flex-start;font-size:15px;line-height:1.4;
margin:7px 0;cursor:pointer;color:var(--fg)}.pq fieldset input{width:18px;height:18px;margin:1px 0 0;flex:none}
.pq fieldset[hidden]{display:none}
.pqw{display:grid;gap:12px}.pqw .row{border:1px solid var(--line);border-radius:14px;padding:12px}
.pqw .row>b{display:block;font-size:15px;margin-bottom:8px}.pqw .st{display:flex;flex-wrap:wrap;align-items:center;gap:6px}
.pqw .bx{border-radius:10px;padding:6px 10px;font-size:13.5px;line-height:1.3;background:var(--soft);border:1px solid var(--line)}
.pqw .bx.sec{background:#1f2937;color:#fff;border-color:#1f2937}.pqw .bx.pub{background:#fee2e2;border-color:#fecaca;color:#7f1d1d}
.pqw .bx.hid{background:#dcfce7;border-color:#bbf7d0;color:#14532d}.pqw .ar{color:var(--mut);font-size:13px}
.pqw .row p{margin:8px 0 0;font-size:14.5px;line-height:1.5;color:var(--mut)}
.pq svg{display:block;width:100%;height:auto;overflow:visible}.pq svg text{fill:var(--fg);font-family:inherit}
.pq svg .mu{fill:var(--mut)}.pq svg .gr{stroke:var(--line)}
.pql{list-style:none;padding:0;margin:0;border-left:2px solid var(--line)}.pql li{position:relative;margin:0 0 12px;
padding:0 0 0 16px;font-size:15px;line-height:1.5}.pql li:before{content:"";position:absolute;left:-7px;top:6px;
width:12px;height:12px;border-radius:50%;background:#2a78d6}.pql li.t:before{background:#fff;border:2px solid #2a78d6;
width:8px;height:8px}.pql li b{display:block;font-size:13px;color:var(--mut);text-transform:uppercase;letter-spacing:.04em}
.pql li a{color:var(--acc);font-size:13px}.pql li[hidden]{display:none}
.art nav.toc{background:var(--soft);border:1px solid var(--line);border-radius:18px;padding:14px 20px;margin:18px 0}
.art nav.toc b{display:block;font-size:13px;color:var(--mut);text-transform:uppercase;letter-spacing:.06em}
.art nav.toc ol{margin:6px 0 0;padding-left:20px}.art nav.toc li{font-size:15.5px;margin:3px 0}
"""


def pq_table(lang="en", stored=None):
    t, k, st = T[lang], "pqt" + lang, STATUS[lang]
    i = 0 if lang == "en" else 1
    rows = []
    for r in ROWS:
        name, tick, s, year = r[0], r[1], r[2], r[3]
        scheme, prot, when = r[4 + i], r[6 + i], r[8 + i]
        src = _src(r[10], lang) or f"<span class=mut>{esc(t['nosrc'])}</span>"
        rows.append(f"<tr data-s={s} data-o={ORDER[s]} data-y={year} data-n=\"{esc((name + ' ' + tick).lower())}\">"
                    f"<td class=nm data-l=\"{esc(t['cols'][0])}\"><b>{esc(name)}</b><span>{esc(tick)}</span></td>"
                    f"<td data-l=\"{esc(t['cols'][1])}\"><span class='pqb {s}'>{esc(st[s])}</span></td>"
                    f"<td data-l=\"{esc(t['cols'][2])}\">{esc(scheme)}</td>"
                    f"<td data-l=\"{esc(t['cols'][3])}\">{esc(prot)}</td>"
                    f"<td data-l=\"{esc(t['cols'][4])}\">{esc(when)}</td>"
                    f"<td data-l=\"{esc(t['cols'][5])}\">{src}</td></tr>")
    chips = (f"<button type=button class=on data-f=all>{esc(t['all'])}</button>"
             + "".join(f"<button type=button data-f={s}>{esc(st[s])}</button>" for s in ("live", "part", "prog", "none")))
    head = "".join(f"<th>{esc(c)}</th>" for c in t["cols"])
    return (f"<figure class=pq id={k}><figcaption><b>{esc(t['t_h'])}</b><span>{esc(t['t_sub'])}</span></figcaption>"
            f"<div class=pqf role=group>{chips}</div><div class=pqs><input type=search id={k}q "
            f"placeholder=\"{esc(t['search'])}\" aria-label=\"{esc(t['search'])}\"><select id={k}o aria-label=\"{esc(t['sort'])}\">"
            f"<option value=o>{esc(t['s_status'])}</option><option value=n>{esc(t['s_name'])}</option>"
            f"<option value=y>{esc(t['s_year'])}</option></select></div><p class=pqn id={k}c aria-live=polite></p>"
            f"<table class=pqt><thead><tr>{head}</tr></thead><tbody id={k}b>{''.join(rows)}</tbody></table></figure>"
            f"<script>(function(){{var k='{k}',C={_js(t['count'])},f='all';function $(x){{return document.getElementById(k+x)}}"
            "var b=$('b'),rs=[].slice.call(b.rows);function u(){var q=$('q').value.toLowerCase().trim(),o=$('o').value,n=0;"
            "rs.sort(function(x,y){var a=o=='n'?x.dataset.n:+x.dataset[o],c=o=='n'?y.dataset.n:+y.dataset[o];"
            "return a<c?-1:a>c?1:(x.dataset.n<y.dataset.n?-1:1)});rs.forEach(function(r){var v=(f=='all'||r.dataset.s==f)"
            "&&(!q||r.dataset.n.indexOf(q)>=0||r.textContent.toLowerCase().indexOf(q)>=0);r.hidden=!v;if(v)n++;b.appendChild(r)});"
            "$('c').textContent=C.replace('{n}',n).replace('{m}',rs.length)}"
            "var bt=document.querySelectorAll('#'+k+' .pqf button');for(var i=0;i<bt.length;i++)bt[i].addEventListener('click',"
            "function(){for(var j=0;j<bt.length;j++)bt[j].classList.remove('on');this.classList.add('on');f=this.dataset.f;u()});"
            "$('q').addEventListener('input',u);$('o').addEventListener('change',u);u()})()</script>")


def pq_check(lang="en", stored=None):
    t, k = T[lang], "pqc" + lang
    radios = lambda name, opts: "".join(f"<label><input type=radio name={k}{name} value={v}>{esc(lab)}</label>"  # noqa: E731
                                        for v, lab in opts)
    kinds = "".join(f"<fieldset id={k}k{c} hidden><legend>{esc(t['q2'])}</legend>{radios('k' + c, opts)}</fieldset>"
                    for c, opts in t["kinds"].items() if opts)
    return (f"<figure class=pq id={k}><figcaption><b>{esc(t['c_h'])}</b><span>{esc(t['c_sub'])}</span></figcaption>"
            f"<fieldset><legend>{esc(t['q1'])}</legend>{radios('c', t['chains'])}</fieldset>{kinds}"
            f"<fieldset id={k}s hidden><legend>{esc(t['q3'])}</legend>{radios('s', t['sent'])}</fieldset>"
            f"<div class=pqo id={k}o aria-live=polite>{esc(t['pick'])}</div></figure>"
            f"<script>(function(){{var k='{k}',A={_js(ANS[lang])},L={_js(list(t['lv']))},P={_js(t['pick'])};"
            "function v(n){var e=document.querySelector('input[name='+k+n+']:checked');return e?e.value:''}"
            "function $(x){return document.getElementById(k+x)}function u(){var c=v('c'),ks=['btc','eth','sol'];"
            "ks.forEach(function(x){$('k'+x).hidden=x!=c});var kd=c&&c!='cex'?v('k'+c):'*';"
            "var needS=(c=='btc'&&kd=='leg')||(c=='eth'&&kd=='eoa');$('s').hidden=!needS;var s=needS?v('s'):'*';"
            "var o=$('o');o.className='pqo';if(!c||!kd||!s){o.textContent=P;return}"
            "var a=A[c+'.'+kd+'.'+s]||A[c+'.'+kd+'.*']||A[c+'.*.*'];if(!a){o.textContent=P;return}"
            "o.className='pqo l'+a[0];o.textContent='';var b=document.createElement('b');b.textContent=L[a[0]];"
            "o.appendChild(b);o.appendChild(document.createTextNode(a[1]))}"
            "var x=document.querySelectorAll('#'+k+' input');for(var i=0;i<x.length;i++)x[i].addEventListener('change',u)})()"
            "</script>")


FLOW = {
    "en": dict(h="When does your public key become visible?",
               sub="Shor's algorithm needs the public key. What the chain shows decides when an attacker gets it.",
               rows=(("Bitcoin (bc1q, 1..., 3...) and Ethereum",
                      ("Private key", "Public key", "Hash", "Address on chain"), (0, 2, 2, 1),
                      "Only the hash is public until your first spend. The spend reveals the key; on Ethereum the "
                      "account keeps that key for good, on Bitcoin only coins left at that address stay exposed."),
                     ("Bitcoin Taproot (bc1p) and very old P2PK",
                      ("Private key", "Public key = address on chain"), (0, 3),
                      "The key is on the chain from the moment coins arrive."),
                     ("Solana (every wallet, every SPL and meme token)",
                      ("Seed phrase", "Private key", "Public key = address"), (0, 0, 3),
                      "The address is the Ed25519 public key, visible from day one. Defence: the seed behind it "
                      "(a quantum computer can recover the key, not the seed) and post-quantum recovery keys from "
                      "2027.")),
               leg=("secret", "visible on chain", "hidden by hash")),
    "hr": dict(h="Kada tvoj javni ključ postaje vidljiv?",
               sub="Shorov algoritam treba javni ključ. Ono što lanac pokazuje odlučuje kada ga napadač dobiva.",
               rows=(("Bitcoin (bc1q, 1..., 3...) i Ethereum",
                      ("Privatni ključ", "Javni ključ", "Hash", "Adresa na lancu"), (0, 2, 2, 1),
                      "Do prvog slanja javan je samo hash. Slanje otkriva ključ; na Ethereumu ga račun zadržava "
                      "zauvijek, na Bitcoinu izloženi ostaju samo coini koji su ostali na toj adresi."),
                     ("Bitcoin Taproot (bc1p) i vrlo stari P2PK",
                      ("Privatni ključ", "Javni ključ = adresa na lancu"), (0, 3),
                      "Ključ je na lancu od trenutka kad coini stignu."),
                     ("Solana (svaki novčanik, svaki SPL i meme token)",
                      ("Seed fraza", "Privatni ključ", "Javni ključ = adresa"), (0, 0, 3),
                      "Adresa je Ed25519 javni ključ, vidljiv od prvog dana. Obrana: seed iza njega (kvantno "
                      "računalo može izračunati ključ, ne seed) i post-kvantni ključevi za oporavak od 2027.")),
               leg=("tajno", "vidljivo na lancu", "skriveno hashom")),
}


def pq_flow(lang="en", stored=None):
    t = FLOW[lang]
    cls = {0: "sec", 1: "hid", 2: "", 3: "pub"}
    rows = []
    for title, boxes, kinds, note in t["rows"]:
        parts = []
        for j, (b, c) in enumerate(zip(boxes, kinds)):
            if j:
                parts.append("<span class=ar aria-hidden=true>→</span>")
            parts.append(f"<span class='bx {cls[c]}'>{esc(b)}</span>")
        rows.append(f"<div class=row><b>{esc(title)}</b><div class=st>{''.join(parts)}</div><p>{esc(note)}</p></div>")
    leg = (f"<div class=st><span class='bx sec'>{esc(t['leg'][0])}</span>"
           f"<span class='bx pub'>{esc(t['leg'][1])}</span><span class='bx hid'>{esc(t['leg'][2])}</span></div>")
    return (f"<figure class=pq id=pqf{lang}><figcaption><b>{esc(t['h'])}</b><span>{esc(t['sub'])}</span></figcaption>"
            f"<div class=pqw>{''.join(rows)}{leg}</div></figure>")


QUBITS = {
    "en": dict(h="The gap: qubits shown in labs vs qubits needed for 256-bit elliptic curves",
               sub="Log scale: each grid line is 10× more. Logical qubits are error-corrected qubits built from many "
                   "physical ones. Estimates, not demonstrated attacks.",
               log="Logical qubits", phy="Physical qubits",
               rows=(("l", "Best demo: Quantinuum Helios (2025)", 48, "48", 0),
                     ("l", "IBM Starling target (2029)", 200, "200", 1),
                     ("l", "Needed: Google estimate (2026)", 1200, "~1,200–1,450", 2),
                     ("p", "Helios today", 98, "98", 0),
                     ("p", "Needed: Alice & Bob claim, other design", 29588, "~30,000", 2),
                     ("p", "Needed: Google, superconducting", 500000, "< 500,000", 2)),
               src="Sources"),
    "hr": dict(h="Jaz: qubiti pokazani u laboratoriju i qubiti potrebni za 256-bitne eliptičke krivulje",
               sub="Logaritamska skala: svaka linija je 10× više. Logički qubiti su qubiti s ispravkom grešaka, "
                   "sastavljeni od mnogo fizičkih. Procjene, ne izvedeni napadi.",
               log="Logički qubiti", phy="Fizički qubiti",
               rows=(("l", "Najbolji demo: Quantinuum Helios (2025.)", 48, "48", 0),
                     ("l", "Cilj IBM Starlinga (2029.)", 200, "200", 1),
                     ("l", "Potrebno: Googleova procjena (2026.)", 1200, "~1.200–1.450", 2),
                     ("p", "Helios danas", 98, "98", 0),
                     ("p", "Potrebno: tvrdnja Alice & Boba, drugi dizajn", 29588, "~30.000", 2),
                     ("p", "Potrebno: Google, supravodljivi", 500000, "< 500.000", 2)),
               src="Izvori"),
}


QSRC = ("helios", "ibm_starling", "arxiv_ecdlp26", "coindesk_ab")


def pq_qubits(lang="en", stored=None):
    t = QUBITS[lang]
    w, step, x0 = 340, 46, 0
    top = 1e6
    span = math.log10(top)
    color = {0: "#2a78d6", 1: "#93b9e8", 2: "#dc2626"}
    out, y = [], 0
    for grp, title in (("l", t["log"]), ("p", t["phy"])):
        y += 6
        out.append(f"<text x=0 y={y + 12} font-size=13 font-weight=700>{esc(title)}</text>")
        y += 22
        for g, lab, v, txt, c in t["rows"]:
            if g != grp:
                continue
            bw = max(w * math.log10(max(v, 1)) / span, 3)
            out.append(f"<g><title>{esc(lab)}: {esc(txt)}</title><text x=0 y={y + 13} font-size=13>{esc(lab)}</text>"
                       f"<rect x={x0} y={y + 19} width={bw:.1f} height=14 rx=3 fill='{color[c]}'/>"
                       f"<text x={min(bw + 6, w - 70):.1f} y={y + 31} font-size=12.5 font-weight=600"
                       f"{' fill=#fff' if bw + 6 > w - 70 else ''}>{esc(txt)}</text></g>")
            y += step
    h = y + 22
    grid = "".join(f"<line class=gr x1={w * d / span:.1f} x2={w * d / span:.1f} y1=0 y2={y} stroke-dasharray='2 3'/>"
                   f"<text class=mu x={w * d / span:.1f} y={y + 14} font-size=11 text-anchor=middle>"
                   f"{('1', '10', '100', '1k', '10k', '100k', '1M')[d]}</text>" for d in range(0, 7))
    svg = f"<svg viewBox='-4 0 {w + 8} {h}' role=img aria-label=\"{esc(t['h'])}\">{grid}{''.join(out)}</svg>"
    return (f"<figure class=pq id=pqq{lang}><figcaption><b>{esc(t['h'])}</b><span>{esc(t['sub'])}</span></figcaption>"
            f"{svg}<div class=bvs>{esc(t['src'])}: "
            + " · ".join(_src(x, lang) for x in QSRC) + "</div></figure>")


TL = {"en": dict(h="Milestones: done and promised", sub="Filled dots happened; hollow dots are targets, which slip.",
                 all="All", done="Done", tgt="Targets"),
      "hr": dict(h="Prekretnice: obavljeno i obećano", sub="Puni krugovi su se dogodili; prazni su ciljevi, koji "
                 "znaju kasniti.", all="Sve", done="Obavljeno", tgt="Ciljevi")}


def pq_timeline(lang="en", stored=None):
    t, k = TL[lang], "pql" + lang
    i = 0 if lang == "en" else 1
    items = "".join(f"<li class={'d' if m[1] else 't'} data-d={m[1]}><b>{esc(m[2 + i])}</b>{esc(m[4 + i])} "
                    f"{_src(m[6], lang)}</li>" for m in MILESTONES)
    chips = (f"<button type=button class=on data-f=a>{esc(t['all'])}</button><button type=button data-f=1>"
             f"{esc(t['done'])}</button><button type=button data-f=0>{esc(t['tgt'])}</button>")
    return (f"<figure class=pq id={k}><figcaption><b>{esc(t['h'])}</b><span>{esc(t['sub'])}</span></figcaption>"
            f"<div class=pqf role=group>{chips}</div><ol class=pql>{items}</ol></figure>"
            f"<script>(function(){{var k='{k}',b=document.querySelectorAll('#'+k+' .pqf button'),"
            "li=document.querySelectorAll('#'+k+' li');for(var i=0;i<b.length;i++)b[i].addEventListener('click',function(){"
            "for(var j=0;j<b.length;j++)b[j].classList.remove('on');this.classList.add('on');var f=this.dataset.f;"
            "for(var j=0;j<li.length;j++)li[j].hidden=f!='a'&&li[j].dataset.d!=f})})()</script>")


WIDGETS = {"pq_table": pq_table, "pq_check": pq_check, "pq_flow": pq_flow, "pq_qubits": pq_qubits,
           "pq_timeline": pq_timeline}


def sources_used():
    """Source keys the pieces link to (tests: every one exists in ui/blogsources.S)."""
    return sorted({r[10] for r in ROWS if r[10]} | {m[6] for m in MILESTONES if m[6]} | set(QSRC))
