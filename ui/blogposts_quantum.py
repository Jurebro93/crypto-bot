"""Quantum-resistant crypto guide (English), 5 December 2026.

A research post, not a measurement: every outside fact links to a source checked on 5.12.2026 (ui/blogsources.py;
the five main ones in the Sources block, the rest inside the table and the timeline of ui/blogquantum.py). Written in
the week of the U.S. agencies' post-quantum statement (2.12.2026) and the chains' announcements after it. Uncertain
items say so in the text. The Croatian version is ui/blogposts_hr_quantum.py.
"""
from ui import blogsources as S
from ui.blogposts import post
from ui.blogviz import bars, stats

D = "2026-12-05"
RISK = ("<p class=note><b>Not financial advice.</b> Nothing here is a recommendation to buy, sell or hold any coin. "
        "Post-quantum signatures protect keys; they do not make a token a good investment.</p>")

post(
    "quantum-resistant-crypto", "Security",
    "Quantum-resistant crypto in 2026: which coins are already protected, which are migrating, and what it means "
    "for your wallet",
    "Quantum-resistant crypto 2026: which chains are ready",
    "Which blockchains already use post-quantum signatures, which are migrating (Bitcoin, Ethereum, Solana) and how "
    "to check if your wallet's public key is exposed.",
    ["quantum resistant crypto", "quantum resistant coins", "post-quantum blockchain", "quantum computing bitcoin",
     "is solana quantum safe", "quantum safe tokens"], 19,
    "No quantum computer can break a crypto wallet today, and none is known to be close: the best estimate needs "
    "about 1,200 error-corrected qubits, labs show a few dozen. But migration takes years, so chains are moving now. "
    "Only a handful of small chains (QRL, Quantus, partly Algorand) sign accounts with post-quantum schemes on "
    "mainnet; Solana targets 31 March 2027, Ethereum about 2029, Bitcoin has drafts and no date. A meme token named "
    "\"quantum\" on Solana or Ethereum is exactly as exposed as every other token there.",
    f"""
<nav class=toc aria-label="Contents"><b>In this guide</b><ol>
<li><a href=#what-changed>What changed this week</a></li>
<li><a href=#threat>The threat in plain words</a></li>
<li><a href=#how-far>How far away is it?</a></li>
<li><a href=#exposed>When is your public key visible?</a></li>
<li><a href=#check>Check your own wallet</a></li>
<li><a href=#schemes>Post-quantum signatures: the menu</a></li>
<li><a href=#already>Already quantum-resistant: who really is</a></li>
<li><a href=#migrating>Migrating: Bitcoin, Ethereum, Solana and the rest</a></li>
<li><a href=#table>The full table</a></li>
<li><a href=#timeline>Timeline</a></li>
<li><a href=#meme>Why a "quantum" meme coin is not quantum-safe</a></li>
<li><a href=#todo>What to do now</a></li>
<li><a href=#unknown>What nobody knows yet</a></li>
</ol></nav>

<h2 id=what-changed>What changed this week</h2>
<p>Quantum risk to crypto has been a slow topic for a decade. In the last week of November and the first days of
December 2026 it became a fast one. On 1 December Anthropic published four theoretical papers on lattice
cryptography; outside cryptographers found no practical impact on today's standards, but the headlines did their
work. On 2 December the U.S. Office of the National Cyber Director, the NSA and CISA urged organisations to speed up
their move to post-quantum cryptography, while saying recent advances are not an immediate and widespread threat.
On 3 December Bitcoin traded below $51,000, and within a day Solana, Cardano, BNB Chain, Starknet, Zcash, Polygon and
Avalanche published plans or proposals. Ripple said it is moving faster. Bitcoin developers are reported to be
preparing proposals for January.</p>
<p>None of this means a wallet was broken. It means the industry moved its deadline from "someday" to "plan it
now", for one good reason: changing the signature scheme of a live blockchain takes years, and everybody has to move
their coins. This guide sorts out who is already protected, who is promising what and when, and what you can check
about your own wallet today. The dated list of events, with a source for each, is in the
<a href=#timeline>timeline</a> below.</p>

<h2 id=threat>The threat in plain words</h2>
<p>Your wallet is a pair of numbers. The private key stays secret; the public key can be shown to anyone, and every
transaction carries a signature that proves you hold the private key without revealing it. Bitcoin and Ethereum
sign with ECDSA or Schnorr on the secp256k1 curve; Solana, Sui, Aptos, Cardano and many others use Ed25519. All of
them rest on one assumption: that nobody can work backwards from the public key to the private key.</p>
<p>A large enough quantum computer breaks that assumption. <b>Shor's algorithm</b> computes the private key from the
public key. It is the same mathematics for every elliptic curve chain, and it does not matter how long or random your
password or seed is: the attack starts from the public key, not from your backup.</p>
<p>Hashes are a different story. <b>Grover's algorithm</b> speeds up guessing a hash input, but only by a square root:
a 256-bit hash keeps roughly 128 bits of security, which is still far beyond reach. That is why addresses that are
only a hash of a public key are safe until the key itself appears, and why hash-based signatures are the most
conservative post-quantum option. Proof-of-work mining is also hashing, so the quantum threat is about signatures,
not about blocks.</p>
<p>You will also read "harvest now, decrypt later". For encrypted messages it means recording traffic today and
reading it once a quantum computer exists. For a blockchain the version is "harvest now, forge later": every public
key already on the chain is already harvested. The day a machine exists, every coin behind a visible key can be
moved by whoever runs it. Privacy coins have the classic version too: their encrypted history could be read later.</p>

<h2 id=how-far>How far away is it?</h2>
{stats([("~1,200", "logical qubits Google estimates for a 256-bit curve (March 2026)"),
        ("< 500,000", "physical qubits for that, on superconducting hardware"),
        ("48", "error-corrected logical qubits shown on one machine (Quantinuum, 2025)"),
        ("0", "wallets broken by a quantum computer so far")])}
<p>In March 2026 a Google Quantum AI team with Dan Boneh and Justin Drake
{S.a("arxiv_ecdlp26", "published the most-cited estimate")}: Shor's algorithm against a 256-bit elliptic curve needs
fewer than 1,200 logical qubits and about 90 million Toffoli gates, and could run in minutes on fewer than half a
million physical qubits with today's error rates. That was a roughly 20-fold cut from earlier estimates, in the same
direction as Craig Gidney's 2025 result for RSA-2048 (under a million noisy qubits, down from 20 million in 2019).
Later papers reportedly trimmed the logical-qubit count a little further, and one company claims about 30,000 physical qubits
with a different hardware design. Those are estimates, and they keep falling.</p>
<p>The machines are far behind. The best public results are dozens of logical qubits in controlled experiments, and
IBM's roadmap aims for 200 logical qubits running 100 million gates in 2029. The chart shows the gap on a log scale;
every grid line is ten times more.</p>
<!--w:pq_qubits-->
<p>Two honest conclusions. First, the gap is still large: more than 20 times in logical qubits and thousands of
times in physical qubits. Second, the gap has been closing from both sides, estimates falling while hardware grows,
and nobody can promise it stays large for the five to ten years a migration takes. Google set 2029 as the deadline
for its own move to post-quantum cryptography and NIST plans to remove quantum-vulnerable algorithms from its
standards by 2035. Treat any precise "Q-Day" date you see on social media as a guess.</p>

<h2 id=exposed>When is your public key visible?</h2>
<p>An attacker with a quantum computer needs your public key. Whether a chain shows it, and when, is the single most
useful thing to understand about your own exposure.</p>
<!--w:pq_flow-->
<p><b>Bitcoin.</b> Most addresses (starting with 1, 3 or bc1q) are a hash of the public key. The key appears when
you spend. If the coins you leave behind go to a fresh change address, which wallets do by default, the revealed key
guards nothing. The exposed coins are those in very old pay-to-public-key outputs from 2009 and 2010 (including the
coins attributed to Satoshi), in reused addresses, and in Taproot outputs (bc1p), whose address contains the key.
Estimates of how much bitcoin sits behind a visible key range from about 1.7 million BTC in old P2PK outputs to over 7
million BTC when reuse and Taproot are counted; they depend on what is counted, change daily and come from analysts and trackers we have not independently
checked.</p>
<p><b>Ethereum and EVM chains.</b> An address is also a hash of the public key, but an account is used again and
again. After your first outgoing transaction the key is public for good, so almost every active Ethereum account is
exposed; an address that has only received is not.</p>
<p><b>Solana.</b> A Solana address is the Ed25519 public key itself. Every wallet, every token account owner and
every meme coin holder is visible from the first moment. Solana's answer is different from Bitcoin's: wallets made
from a seed phrase can prove ownership with a zero-knowledge proof of the seed even after the curve is broken, and
the chain plans post-quantum recovery keys (more below).</p>
<p>There are two kinds of attack. A <b>long-exposure</b> attack takes a key that has been public for months and
cracks it at leisure; this is what P2PK, reused addresses, Taproot and active Ethereum accounts face. An
<b>on-spend</b> attack cracks a key in the minutes between your broadcast and the block, and races your
transaction. Google's paper says a fast future machine might manage it; Bitcoin's ten-minute blocks make it the
harder problem to fix, and BIP-360 explicitly does not solve it.</p>

<h2 id=check>Check your own wallet</h2>
<p>Pick where your coins are and how you have used the wallet. The answer explains your exposure in plain words. No
address is asked for and nothing is sent anywhere.</p>
<!--w:pq_check-->

<h2 id=schemes>Post-quantum signatures: the menu</h2>
<p>Post-quantum cryptography means ordinary software on ordinary computers whose security does not rely on
problems a quantum computer solves. In August 2024 NIST {S.a("nist_pqc", "finalised the first standards")}:</p>
<ul>
<li><b>ML-DSA</b> (FIPS 204, formerly CRYSTALS-Dilithium): lattice-based signatures, the general-purpose default.</li>
<li><b>SLH-DSA</b> (FIPS 205, formerly SPHINCS+): stateless hash-based signatures. Security rests only on the hash
function, the most conservative assumption, at the cost of large signatures.</li>
<li><b>ML-KEM</b> (FIPS 203, formerly Kyber): key exchange for encryption, not signatures. HQC is a second key
exchange being standardised as a backup.</li>
<li><b>FN-DSA</b> (Falcon): compact lattice signatures, chosen by NIST but still being standardised as of December
2026. Solana, Algorand and others like it because the signature is small.</li>
<li><b>XMSS and LMS</b>: stateful hash-based signatures, standardised earlier. QRL has used XMSS since 2018; the
catch is that the wallet must never reuse a one-time key, so the software has to track its state.</li>
</ul>
<p>The price of post-quantum security is size. A blockchain stores every signature forever, so this matters more
than anywhere else:</p>
{bars("Signature size in bytes (lower is cheaper to store)", [
    ("Ed25519 / Schnorr (today)", 64, "what Solana and Bitcoin Taproot use now"),
    ("Falcon-512", 666, "lattice, NIST draft FN-DSA"),
    ("Falcon-1024", 1280, "Algorand's native accounts"),
    ("ML-DSA-44", 2420, "lattice, FIPS 204"),
    ("XMSS (SHA2, height 10)", 2500, "hash-based, stateful, QRL"),
    ("ML-DSA-65", 3309, "Sui's planned accounts"),
    ("SLH-DSA-128s", 7856, "hash-based, FIPS 205, small and slow variant"),
    ("SLH-DSA-256f", 49856, "hash-based, highest level, fast variant"),
], sub="bytes per signature", fmt="num", hl=(0, 1, 3, 6),
    source="FIPS 204 and 205 parameter tables, Solana Foundation, RFC 8391")}
<p>The second trade-off is trust in the mathematics. Lattice schemes are compact and fast, and NIST expects them
to be the workhorse. Anthropic's papers of 1 December found a theoretical quantum algorithm for the structured
lattice problems behind ML-KEM and ML-DSA; at real key sizes it is slower than known attacks and reviewers found no
practical impact, but it nudged the field toward caution. That is why several chains now plan to let users register
keys under more than one scheme, or to combine a classical and a post-quantum signature (a hybrid), and why
Ethereum and Bitcoin researchers lean on hash-based signatures for the long run.</p>

<h2 id=already>Already quantum-resistant: who really is</h2>
<p>"Quantum-resistant" is used loosely. A chain is only protected for its users when the signatures that move
ordinary accounts are post-quantum on mainnet. By that test the list on 5 December 2026 is short:</p>
<ul>
<li><b>QRL</b> (Quantum Resistant Ledger): every account signs with hash-based XMSS since its 2018 launch. Its next
version, QRL 2.0, moves to ML-DSA-87 with smart contracts and is on a public testnet with no mainnet date.</li>
<li><b>Quantus</b>: a new proof-of-work chain that launched on 9 September 2026 signing every transaction with
ML-DSA. Young and small, with the risks that come with that.</li>
<li><b>Abelian (ABEL)</b>: describes itself as using lattice-based cryptography for accounts and privacy since 2022.
We could not find an independent audit to link, so treat the details as the project's own claim.</li>
<li><b>Algorand</b>, partly: its state proofs have been signed with Falcon since 2022 and native Falcon-1024
accounts went live in August 2026, but they are opt-in. Default accounts, the consensus VRF and participation keys
are still elliptic-curve; Algorand's own target for "broad quantum resilience" is the end of 2027.</li>
</ul>
<p>And one cautionary tale: <b>IOTA</b> launched with hash-based Winternitz one-time signatures, then replaced them
with Ed25519 in its 2021 Chrysalis upgrade, for speed and size. The project said at the time that Ed25519 is less
quantum robust. Being quantum-resistant once is no guarantee of being so now; check the current scheme.</p>
<p>A post-quantum signature protects keys. It does not protect you from a thin order book, a small validator set,
a bug in young code or a price that already ran on quantum headlines. Small "quantum" coins tend to move hard on
quantum news in both directions; we have not measured this ourselves, so take it as a warning, not a statistic.</p>

<h2 id=migrating>Migrating: Bitcoin, Ethereum, Solana and the rest</h2>
<h3>Bitcoin: drafts, no date</h3>
<p>Nothing is activated. {S.a("bip360", "BIP-360 (Pay-to-Merkle-Root, P2MR)")} was merged into the BIP repository
as a draft in February 2026. It proposes a new output type that works like Taproot without the key path, so coins in
it no longer show a public key while they sit. It adds no post-quantum signature and does not stop an on-spend
attack; a signature scheme is to come in separate proposals. A companion draft, BIP-361, would phase out spending
with legacy signatures, which raises Bitcoin's hardest question: what happens to coins whose owners never move them,
including Satoshi's. In early December nine Bitcoin Core contributors were reported to have committed to publishing
post-quantum proposals (a signature scheme, its Script integration and an output type) by the end of January 2027.
Even then, a soft fork needs broad agreement and activation, and BIP-360's co-author has been quoted estimating
the whole migration at about seven years once consensus forms.</p>
<h3>Ethereum: account abstraction and hash-based signatures</h3>
<p>Ethereum's plan is {S.a("eth_pq", "published on ethereum.org")}. Accounts get "signature agility" through account
abstraction (EIP-8141, considered for the Hegotá fork), so a wallet can switch to a post-quantum scheme without
waiting for a protocol-wide change. Validators move from BLS to leanXMSS, a hash-based scheme, with a small
zero-knowledge VM (leanVM) compressing the much larger signatures. The roadmap targets core post-quantum
infrastructure around 2029; some researchers aim for 2028. Until then every active Ethereum account has a visible
key, and the Foundation's message to everyday users is that no immediate action is needed beyond avoiding scams.</p>
<h3>Solana: a date, and recovery keys</h3>
<p>On 3 December the Solana Foundation {S.a("sol_pq", "set a target")}: by 31 March 2027 holders should be able to
secure their assets with post-quantum cryptography, and consensus should be post-quantum by the end of 2027. Two
pieces do the work. A new native program lets users pre-register recovery keys under several post-quantum schemes
(Falcon-512, ML-DSA-44 and SLH-DSA-128s are listed); if one scheme breaks, the network stops accepting it and moves to
a key you still hold. And Quantumglow replaces the elliptic-curve signatures in Alpenglow consensus with a hash-based
scheme. Seed-phrase wallets can additionally prove ownership after a curve break with Ed25519-PoKoS, a
zero-knowledge proof of the seed; keys imported without a seed get a separate path that is not yet published. Opt-in
vaults already exist on Solana: Blueshift's Winternitz vault has protected funds with hash-based one-time signatures
since 2025, and a Falcon implementation for on-chain programs followed in 2026.</p>
<h3>Everyone else</h3>
<p>Sui plans ML-DSA-65 accounts and SLH-DSA vaults that keep existing addresses, with native accounts on mainnet in
Q1 2027 at the latest. The XRP Ledger tests ML-DSA on test networks and targets a full transition no later than 2028.
Cardano has a draft "verify old, sign new" roadmap with hybrid signatures and no date. Starknet's proofs are already
hash-based and it proposed a quantum-resistant settlement vault for Q1 2027, subject to a vote. Zcash proposed
hash-based "Bonsai" signatures for transparent addresses. BNB Chain, Polygon and Avalanche published phased plans
without mainnet dates. A useful research result for Ed25519 chains: a Mysten Labs paper shows that, because Ed25519
keys are derived from a seed, a holder can prove knowledge of the seed in zero knowledge and authorise a new
post-quantum key without changing address. Solana and Sui both build on that idea. We found no dated public plan for
some large chains (for example Tron, Polkadot, Hedera and Cosmos chains); that is a gap in what we found, not proof
there is none.</p>

<h2 id=table>The full table</h2>
<p>Every chain and token class from this guide, with what is actually protected and a source for each line. Filter
by status, search by name or ticker, or sort by date.</p>
<!--w:pq_table-->

<h2 id=timeline>Timeline</h2>
<!--w:pq_timeline-->

<h2 id=meme>Why a "quantum" meme coin is not quantum-safe</h2>
<p>This is the part that matters most if you trade Solana meme coins. A token on Solana is an entry in a token
account owned by your wallet. Moving it needs your wallet's Ed25519 signature. The token's name, logo, website and
whitepaper change nothing about that signature. A token called QUANTUM, QSAFE or anything with "post-quantum" in its
description, launched on pump.fun, Raydium, Ethereum, Base or BNB Chain, is exactly as exposed as every other token
on that chain, and exactly as protected once the chain itself migrates.</p>
<p>Quantum headlines are also prime material for scams. Before you buy anything sold as quantum-safe, check:</p>
<ol>
<li><b>Which chain does it live on?</b> If the answer is Solana, Ethereum or any EVM chain, the token inherits that
chain's signatures. Only a separate blockchain with its own post-quantum signatures can be "quantum-resistant".</li>
<li><b>Which signature scheme, and where is it live?</b> A real project names it (XMSS, ML-DSA, Falcon, SLH-DSA) and
says whether it runs on mainnet or only on a testnet.</li>
<li><b>Is there an independent audit or paper?</b> Marketing words like "quantum-proof" or "unhackable" are a red
flag; serious teams say "resistant to known quantum attacks" and link their review.</li>
<li><b>Who holds the supply?</b> Run the usual <a href=/rug-check>rug check</a>: mint authority, top holders, bundled
launch. A quantum story does not stop a dev from selling.</li>
<li><b>Did someone contact you about "migrating" your wallet?</b> No chain asks you to send coins to a new address
by DM, email or phone. This is the next favourite line of
<a href=/blog/zero-trust-support-calls>fake support callers</a>; upgrades will happen inside official wallets.</li>
</ol>

<h2 id=todo>What to do now</h2>
<ol>
<li><b>Do not panic-sell or rush.</b> No wallet has been broken by a quantum computer, and every serious plan gives
holders months or years. Rushing is how people end up on phishing sites.</li>
<li><b>Bitcoin: stop reusing addresses.</b> Let your wallet use a fresh address for every receive. For long-term
storage a never-spent SegWit (bc1q) address hides the key; a Taproot (bc1p) address shows it.</li>
<li><b>Ethereum: keep large long-term balances in an address that has never sent.</b> Your active wallet's key is
visible; that is fine for now, but plan to move to a post-quantum account when one exists.</li>
<li><b>Solana: keep your seed phrase, offline.</b> It becomes your proof of ownership after a curve break. Long-term
holdings belong in a seed-phrase wallet, not in a bot or terminal wallet with an imported key.</li>
<li><b>Register recovery keys when your chain ships them,</b> from your official wallet app only (Solana targets Q1
2027). Watch your <a href=/glossary/hardware-wallet>hardware wallet</a> maker's firmware notes for post-quantum
support.</li>
<li><b>Ask your exchange.</b> Coins on an exchange depend on its wallets, which often reuse addresses. A good exchange
will be able to say how and when it migrates.</li>
<li><b>Ignore "quantum-safe" token pitches and DMs.</b> See the checklist above, and how
<a href=/blog/address-poisoning>address poisoning</a> catches people who move funds in a hurry.</li>
</ol>

<h2 id=unknown>What nobody knows yet</h2>
<ul>
<li><b>When a cryptographically relevant quantum computer will exist.</b> Estimates fall and hardware grows; no
source we checked gives a reliable date.</li>
<li><b>Which signature schemes will hold.</b> Hash-based schemes rest on the weakest assumption; lattice schemes are
newer. Multi-scheme recovery keys and hybrids exist because nobody can be sure.</li>
<li><b>What Bitcoin does with unmoved coins.</b> Freezing them, letting them be taken, or something in between is a
social decision with no consensus.</li>
<li><b>Whether the dates hold.</b> Every target in this guide is a target. We will update this page as they are met or
missed.</li>
<li><b>Details we could not verify.</b> Abelian's exact scheme, the exact amount of exposed bitcoin, and reports about
proposals that are not yet published are marked as such above.</li>
</ul>
{RISK}
""",
    related=("zero-trust-support-calls", "address-poisoning", "how-to-buy-solana-meme-coins"), date=D,
    faq=[
        ("Can a quantum computer steal my crypto today?",
         "No. No public quantum computer is anywhere near large enough. Google's 2026 estimate needs about 1,200 "
         "error-corrected logical qubits for a 256-bit elliptic curve; the best public machines show a few dozen in "
         "experiments. The risk is in the future, which is why chains are migrating now."),
        ("Which cryptocurrencies are quantum-resistant right now?",
         "On mainnet, as of 5 December 2026: QRL (XMSS since 2018) and Quantus (ML-DSA since September 2026); Abelian "
         "says it uses lattice-based cryptography. Algorand is partly protected: Falcon state proofs and opt-in "
         "Falcon accounts, but default accounts are still elliptic-curve."),
        ("Is Solana quantum-safe?",
         "Not yet. Every Solana address is an Ed25519 public key, so it is visible from day one. The Solana "
         "Foundation targets 31 March 2027 for holders to register post-quantum recovery keys and end of 2027 for "
         "post-quantum consensus. Seed-phrase wallets can also prove ownership after a curve break."),
        ("Is Bitcoin quantum-safe?",
         "Not yet. BIP-360 (P2MR) and BIP-361 are drafts and no post-quantum signature has been chosen. Coins in "
         "addresses that never spent are hidden behind a hash; coins in old P2PK outputs, reused addresses and Taproot "
         "outputs show their public key."),
        ("Is a meme coin called 'quantum' on Solana quantum-resistant?",
         "No. A token on Solana, Ethereum, Base or BNB Chain is moved by its holder's wallet signature on that chain. "
         "Its name or whitepaper changes nothing; it is exactly as exposed as any other token there."),
        ("What should I do with my wallet now?",
         "Do not reuse Bitcoin addresses, keep long-term balances in addresses that never sent, keep your seed phrase "
         "offline, register post-quantum recovery keys from your official wallet when your chain ships them, and "
         "ignore anyone who contacts you about migrating your coins."),
        ("Did the Anthropic lattice papers break post-quantum cryptography?",
         "No. They describe a theoretical quantum algorithm that is slower than known attacks at real key sizes; "
         "reviewers found no practical impact on ML-KEM or ML-DSA. They did add caution about structured lattices, "
         "one reason chains plan hash-based or multi-scheme keys."),
    ])
