"""Five posts from the SEO plan of 7 November 2026 (English), added 9 November 2026.

Unlike the November-1 posts, these use MemeSonar's own measurements, taken from a copy of the database on
8 November 2026 and said so in the text. Every claim about an account or a channel points to the live pages
(/influencers, /telegram-channels), which carry the current numbers; the posts never name an account as
profitable, because on 8 November no account passed the honesty tests described in them.
3 December 2026: the two Telegram posts say that Telegram calls are no longer measured (since 19 November) and carry
measured charts, a channel checklist and a channel-kind classifier from ui/blogcharts.py (<!--w:...--> markers).
"""
from ui import blogsources as S
from ui.blog import video_facade
from ui.blogposts import post
from ui.blogviz import bars, stats

D = "2026-11-09"

# 1 ────────────────────────────────────────────────────────────────────────
post(
    "best-crypto-telegram-channels", "Telegram",
    "Best crypto Telegram channels in 2026: ranked by what their calls did, not by members",
    "Best crypto Telegram channels 2026 by measured hit rate",
    "We measured token calls in 1,900 crypto Telegram channels: price 1 h and 24 h later, rugs. What the data showed, "
    "why 'best channels' lists are wrong and a checklist to score any channel.",
    ["best crypto telegram channels", "crypto telegram channels", "crypto signal telegram channel",
     "telegram crypto group"], 11,
    "A crypto Telegram channel is only as good as what the price did after its calls. We measured every post with a "
    "contract address in 1,916 call channels the same way we measure an influencer on X: 1 hour later, 24 hours "
    "later, and whether the token rugged. Since 19 November 2026 we no longer measure Telegram calls; this post keeps "
    "the method, what the data showed until then, and a one-minute checklist to judge any channel yourself.",
    f"""
<h2>Why member counts and screenshots are useless</h2>
<p>Every "best crypto Telegram channels" list you find ranks by members or by the admin's own screenshots of winners.
Neither tells you what happened to the people who bought on the call. A channel with 80,000 members and a 1,000 %
screenshot can lose money on nine calls out of ten; the screenshot is the tenth.</p>
<p>We do the boring thing instead. Our bot reads the public t.me pages of call channels, pulls every post with a
Solana <a href=/glossary/contract-address>contract address</a>, and measures the token's price 1 hour and 24 hours
after the post, plus whether it fell 90 % or more (a <a href=/glossary/rug-pull>rug</a>). The same measurement we
run on every <a href=/glossary/kol>KOL</a> on X.</p>
<p class=tldr><b>Update, 26 December 2026</b>Since 19 November 2026 we no longer measure Telegram calls and the
<a href=/telegram-channels>Telegram channels page</a> lists the channels with their last follower
count and, where we measured enough calls, how those of the last 30 measured days did; it is no longer updated and ranks no channel.
X accounts are still measured every day on the <a href=/influencers>influencer ranking</a>, and you can check any X
account for free with <a href=/check-influencer>Check an influencer</a>. The numbers below are the final ones from
our Telegram measurements.</p>

<h2>What the first weeks of data say</h2>
{bars("Telegram posts with a contract address in our database (8 Nov 2026)", [
    ("All posts with a contract address", 80658, "from 1,916 channels"),
    ("Calls a person wrote", 40772, "the only posts a channel can be scored on"),
    ("Posts by alert bots (templates)", 36600, "same text for every new token, excluded from any score"),
    ("Reposts / forwards", 3286, "forwarded from another channel"),
    ("Calls with a measured outcome", 2194, "of the 40,772 calls a person wrote; measurement was starved by other jobs until 8 Nov"),
], sub="count", fmt="num", hl=(4,), source="MemeSonar call measurements as of 8 Nov 2026")}
<p>Two things stand out. First, <a href=/glossary/bot-account>alert bots</a> post almost as much as people do:
36,600 template posts against 40,772 calls a person wrote. The templates are scanner messages that fire on every new
token. They are not calls and we drop them before any channel is scored. Second, only 5 % of the calls a person wrote
(2,194 of 40,772) had a measured outcome on 8 November, because the free price-history API was shared with other jobs and the Telegram calls kept losing the
queue. We fixed the queue, and on 19 November stopped measuring Telegram calls altogether.</p>
<p>So on 8 November we could not honestly name a single "best" channel. A channel got a verdict only after 10 clean
measured calls, and the list showed how many calls each verdict rested on.</p>

<h3>Telegram against X, on the final numbers</h3>
<p>The chart below is recounted every night from the stored measurements (nothing new comes in for Telegram). It
puts the clean calls of Telegram channels next to the clean calls of X accounts, with the same filter: no bots, no
late calls, no calls found by searching for tokens that already went up.</p>
<!--w:tg_outcome-->
<p>If the two groups look alike, that is the point: where a call is posted does not make it good. What matters is
who chose the token and when.</p>

<h2>How to read a channel's page</h2>
<ul>
<li><b>Clean calls</b>: real call posts with a measured outcome, excluding <a href=/glossary/late-call>late calls</a>
(the price had already doubled in the 2 hours before) and calls found through searches that start from winning
tokens, which would make any channel look good.</li>
<li><b>Higher after 1 hour</b>: the share of calls where the price was above the post price an hour later. It is the
simplest thing a follower could have traded. Across all clean X and Telegram calls in our data that share is 29 %.</li>
<li><b>Reached +15 % in 24 hours</b> and <b>median 24 h result</b>: a quick spike is not a result; the median tells you
what a typical call did a day later. For all clean calls together it was −55 %.</li>
<li><b>Calls per day</b>: a channel that posts 30 contract addresses a day is a feed, not a signal. Twelve posts a
day with a 30 % <a href=/glossary/hit-rate>hit rate</a> is noise you could get from a random token list.</li>
</ul>

<h2>What a good channel would look like</h2>
<p>Higher after 1 hour well above 29 %, a median 24 h result near zero or positive, a rug share under 10 %, and no
more than a handful of calls a day, sustained over two separate months. We did not see one before we stopped
measuring Telegram on 19 November. The same bar still applies to X accounts, which we keep measuring.</p>

<h2>Score a channel yourself in one minute</h2>
<p>You do not need our data to rule most channels out. Open the channel, scroll one day back and tick what is true.
A single red flag outweighs every good sign, because each one is a mark of a pump group or a bot.</p>
<!--w:tg_check-->

<h2>Pump groups dressed as signal channels</h2>
<p>Some "signal" channels are pump-and-dump groups: the admins buy first, announce a coin to the members, and sell
into their buying. The U.S. CFTC warns that these groups organise in chat rooms with thousands of members, and the
research on Telegram pump groups linked in the sources below found the same pattern: a fixed time, a coin revealed
at the last second, and a price that falls back within minutes. The short video below explains how such a pump runs
and how to spot one.</p>
{video_facade("CakdQBB5QnQ", "Crypto Pump and Dump EXPLAINED: How to Spot and Avoid It", "CoinGecko")}

<h2>Step by step: test a channel on paper for 30 days</h2>
<ol>
<li><b>Write down every call, not only the ones you like.</b> Time of the post, the token and its price at that
minute. A spreadsheet is enough.</li>
<li><b>Record the price one hour and 24 hours later.</b> Use the token's chart on DexScreener. A wick is not a
result; use the candle close.</li>
<li><b>Mark late calls.</b> If the price had already doubled in the two hours before the post, put it in its own
column. Those are the calls that hurt followers most.</li>
<li><b>Mark rugs.</b> A call that fell 90 % or more within a day. Run every new call through a
<a href=/rug-check>rug check</a> before you would have bought; count how many it would have stopped.</li>
<li><b>Compare with the baseline.</b> After 30 calls, work out the share higher after one hour and the median 24 h
result. Across all clean calls we measured, 29 % were higher after an hour and the median after a day was −55 %. A
channel has to beat both clearly to be worth money.</li>
<li><b>Only then use a small amount.</b> And keep counting: a channel that worked for a month can stop working when
it grows and bots start buying its calls first.</li>
</ol>

<h2>How many followers these channels have</h2>
<p>Followers are the number most lists rank by. The chart shows how the channels on our list are
spread by size, by the last count from each channel's public page; it says nothing about the quality of the
calls.</p>
<!--w:tg_follow-->

<h2>Common mistakes</h2>
<ul>
<li><b>Picking by member count.</b> Members can be bought, and a big audience means more bots buying the call before
you.</li>
<li><b>Believing screenshots.</b> A screenshot shows the peak of the best call. Ask for the full list of calls with
times, or keep it yourself.</li>
<li><b>Buying the call a minute late.</b> On a small token the first buyers move the price. Our
<a href=/blog/why-big-influencer-calls-are-hard-to-trade>bot-queue calculator</a> shows how much more you pay behind
them.</li>
<li><b>Paying for VIP.</b> A paid tier is usually where the pump group sells to its own members.</li>
<li><b>Following one channel's tokens without a rug check.</b> Many calls are tokens with mint authority still on or
a few wallets holding most of the supply.</li>
</ul>
<p>Prefer measured X accounts to Telegram channels? See the <a href=/influencers>influencer ranking</a>. Members get
measured calls from X and wallets that buy early, with a rug check on every token (<a href=/pricing>pricing</a>).
Or start from the <a href=/solana-meme-coins>top 100 Solana meme coins</a>, each with a safety check.</p>
""", related=("memecoin-telegram-groups-explained", "how-to-check-a-kol-track-record", "what-is-a-kol-in-crypto"),
    date=D, updated="2026-12-03", faq=[
        ("What are the best crypto Telegram channels?",
         "No channel passed our honesty tests while we measured Telegram calls (until 19 November 2026): none had a "
         "clearly better share of calls higher after one hour than the 29 % average, with a median 24 h result near "
         "zero and few rugs. Judge a channel by its full call record, not by members or screenshots."),
        ("Are crypto signal Telegram channels worth it?",
         "Most are not. Across all clean calls we measured on X and Telegram, the price was higher one hour later 29 % "
         "of the time and the median result after a day was −55 %. A channel is worth money only if it beats that "
         "clearly over two separate months."),
        ("How can I tell if a crypto Telegram channel is a scam?",
         "Red flags: a paid VIP tier, guaranteed returns, a set time to buy, the same template for every token, and "
         "admins who write to you first. Any one of these is enough to leave."),
        ("Do you still rank Telegram channels?",
         "No. Since 19 November 2026 we no longer measure Telegram calls. The Telegram channels page lists the "
         "channels with their last follower count and past calls; it is no longer updated. X accounts are still measured on the influencer ranking."),
        ("How many calls do I need to judge a channel?",
         "At least 10 clean calls for a first look and 30 for a fair verdict, spread over more than one month. Fewer "
         "calls than that is luck, good or bad."),
    ])

# 2 ────────────────────────────────────────────────────────────────────────
post(
    "top-crypto-twitter-accounts-by-call-accuracy", "Influencers",
    "Top crypto Twitter (X) accounts to follow in 2026: by call accuracy, not followers",
    "Top crypto Twitter accounts 2026, ranked by call accuracy | MemeSonar",
    "We measured 5,092 clean token calls from crypto X accounts: price higher after 1 hour in 29 % of cases, median "
    "24 h result −55 %. What 'accuracy' has to mean before you follow anyone.",
    ["best crypto twitter accounts", "top crypto twitter accounts 2026", "crypto influencers to follow",
     "crypto twitter calls"], 8,
    "Follower count says nothing about whether an account's calls make money. We measured 5,092 clean Solana token "
    "calls from X accounts: an hour after the post the price was higher only 29 % of the time and the median result "
    "after 24 hours was −55 %. Of 39 accounts with 20+ clean calls, two were positive in both halves of their "
    "history, and shuffling the outcomes at random produces one such account anyway. The live leaderboard shows who "
    "is ahead today, with the number of calls behind every figure.",
    f"""
<h2>The test most lists fail</h2>
<p>Pick any "top crypto influencers" list. It ranks by followers, by engagement or by a few famous wins. We asked a
different question: if you had bought every token an account called, at the moment it was posted, and sold an hour
later, would you have money left? That is the simplest <a href=/glossary/crypto-call>call</a> you can actually
trade; everything fancier (ladders, trailing stops) builds on it.</p>

<h2>The numbers (8 November 2026)</h2>
{stats([("5,092", "clean measured calls"), ("29 %", "price higher 1 h after the post"), ("−55 %", "median result after 24 h"), ("2 of 39", "accounts positive in both halves")])}
<p>"Clean" matters. We exclude <a href=/glossary/bot-account>bot accounts</a>, calls posted after the price had
already doubled (<a href=/glossary/late-call>late calls</a>, 10–30 % of what accounts post) and calls we found
through searches that start from tokens that already pumped: those make any account look brilliant by construction.
What is left is what a follower could really have traded.</p>
{bars("Price higher one hour after the call, by market cap at the call", [
    ("Under $50k", 25, "median 1 h result −19 %"),
    ("$50k – $200k", 30, "−18 %"),
    ("$200k – $1M", 38, "−6 %"),
    ("Over $1M", 26, "−4 %"),
], sub="share of clean calls, %", fmt="pct", hl=(2,), source="MemeSonar call measurements, 3,929 clean calls with a 1 h price")}
<p>The least bad place to follow a call is a token already worth $200k to $1M: enough <a href=/glossary/liquidity>
liquidity</a> that the caller's own followers do not move it, not so big that nothing happens. Below $50k a call is
mostly a sniper's exit.</p>

<h2>Why "100 % hit rate" accounts lose money</h2>
<p>Many trackers (ours included, until this week) counted a call as a hit when the price <i>touched</i> +50 % at any
point in 24 hours. By that measure some accounts scored 85 to 100 %. Their median result 24 hours after the call was
−84 % to −99 %. The spike is the moment the caller and the bots sell; a wick is not a trade anyone else made. On
our profile pages the <a href=/glossary/hit-rate>hit rate</a> you should look at is "higher after 1 hour", next to
"reached +15 %" and the median 24 h result, always with the number of calls.</p>

<h2>Skill or luck: the shuffle test</h2>
<p>Of 39 accounts with 20 or more clean calls, two had a positive average 1-hour result in both the first and the
second half of their history. We then shuffled all outcomes randomly across the same accounts 100 times: the median
run produced one such account, the 95th percentile three. Two is not evidence of skill. It may become evidence with
more calls, which is why every profile shows its history month by month.</p>

<h2>How to use the leaderboard</h2>
<ol>
<li>Open the <a href=/influencers>influencer leaderboard</a> and ignore followers.</li>
<li>Open a profile and read "higher after 1 h", "median 24 h" and the number of clean calls. Under 10 calls there is
no verdict and the page says so.</li>
<li>Check the month-by-month table: a good first month followed by a bad second one is the normal shape of luck.</li>
<li>Compare with the median account shown on the page. "Better than the median" still means most calls lose.</li>
<li>Members see the account's calls live and our entry rule per account; this public page is 24 hours behind.</li>
</ol>
<p>Not financial advice. Meme coins are extremely risky and most go to zero.</p>
""", related=("how-to-check-a-kol-track-record", "why-big-influencer-calls-are-hard-to-trade", "what-is-a-kol-in-crypto"),
    date=D)

# 3 ────────────────────────────────────────────────────────────────────────
post(
    "memecoin-telegram-groups-explained", "Telegram",
    "Memecoin Telegram groups: signal, whale and sniper channels explained, with numbers",
    "Memecoin Telegram groups: signal, whale, sniper channels",
    "The three kinds of memecoin Telegram groups, how to tell them apart in five minutes, and what our measurement of "
    "40,772 call posts says about each.",
    ["memecoin telegram groups", "memecoin whale pumps telegram", "solana meme coin telegram groups",
     "free crypto signals telegram group"], 10,
    "Memecoin Telegram groups come in three kinds: signal channels (a person posts a token with a reason), whale or "
    "wallet channels (a bot posts what tracked wallets bought) and sniper or alert channels (a bot posts every new "
    "token). They need completely different reading. In our data alert bots posted 36,600 templates against 40,772 "
    "calls a person wrote, 47 % of the two together, and a template is worthless as a call; whale channels are only as good as the wallets behind them; signal "
    "channels are the only ones a hit rate even applies to. Pump groups are a fourth kind: leave them.",
    f"""
<h2>Three kinds of channel</h2>
<p><b>Signal channels</b>: a person (or a small team) posts a token, usually with a reason: a narrative, a chart, a
known developer. These are the channels a <a href=/glossary/hit-rate>hit rate</a> makes sense for, because someone
chose the token. They post a few calls a day at most.</p>
<p><b>Whale or wallet channels</b>: a bot posts "wallet X bought token Y for 40 SOL". The quality is the quality of
the wallet list behind it, which you cannot see. In our own data 1,504 of 6,792 scored wallets were profitable, and
582 of those were bots or snipers that hold a token for a median of 3 minutes; a channel relaying their buys shows
you trades that are already over.</p>
<p><b>Sniper or alert channels</b>: a bot posts every new launch, every <a href=/glossary/pump-fun>pump.fun</a>
<a href=/glossary/graduation>graduation</a>, every "paid DEX update". They post dozens to hundreds of times a day.
They are a feed, and their "calls" have the hit rate of a random token.</p>

<h2>What the data says</h2>
{bars("Telegram posts with a contract address, by kind (8 Nov 2026)", [
    ("Alert-bot templates", 36600, "scanner bots, same text for every token"),
    ("Calls a person wrote", 40772, "the only posts a channel can be scored on"),
    ("Reposts / forwards", 3286, "forwarded from another channel"),
], sub="count of posts, 80,658 in total", fmt="num", hl=(0,), source="MemeSonar call measurements, 1,916 channels")}
<p>Set the forwards aside and 47 % of the rest is a template: 36,600 bot posts against 40,772 calls a person wrote.
We detect them by shape: the same wording with
a different address, "AI signal", "migration spotted", "Liq / Holders / Top10" blocks, dozens of distinct tokens a
day. Those posts are excluded from every score on our pages.</p>
<p>The chart below is the same split counted again every night from everything we stored, with the calls of
channels we flagged as bots shown apart from the calls people wrote. We stopped collecting Telegram posts on 19
November 2026, so the totals no longer grow.</p>
<!--w:tg_mix-->

<h2>How to classify a channel in five minutes</h2>
<ol>
<li>Scroll one day back. Count the posts with addresses. More than 20 a day: it is a feed, treat it as a token list,
not as advice.</li>
<li>Read three posts. If every one has the same layout and no reason, it is a bot. If there is a reason, a person
wrote it.</li>
<li>Look at the timing. A whale channel posts "bought" after the wallet bought; by the time you read it, the wallet
is minutes from selling (median hold of profitable bots in our data: 3 minutes).</li>
<li>Check what the admin does not show: the calls that went to zero. Our <a href=/telegram-channels>channel list</a>
shows, where we measured enough calls, how many were in profit a day later, in the last 30 days we measured them.</li>
<li>Check for <a href=/glossary/late-call>late calls</a>: a call after the price already doubled is a sell signal
dressed as a buy.</li>
</ol>
<p>Or answer three questions and let the page tell you:</p>
<!--w:tg_kind-->

<h2>Why a whale alert is usually too late: a worked example</h2>
<p>Profitable bots in our wallet data held a token for a median of 3 minutes. Follow one alert through:</p>
<ol>
<li>The wallet buys at 12:00:00.</li>
<li>The channel's bot sees the transaction and posts it about half a minute later.</li>
<li>You notice the notification, open the chart and decide: a minute or two, at best.</li>
<li>Your buy lands around 12:02, behind every other follower of the same alert, each of them pushing the price up.</li>
<li>At the median hold, the wallet sells at about 12:03, into your buy.</li>
</ol>
<p>The timings in steps 2 to 4 are an illustration; the 3-minute median hold is measured. The point does not depend
on the exact seconds: a channel that relays fast traders shows you trades whose profit is already being taken. Our
<a href=/blog/why-big-influencer-calls-are-hard-to-trade>bot-queue calculator</a> shows how much the queue in front
of you costs.</p>

<h2>The fourth kind: pump groups</h2>
<p>Pump-and-dump groups announce a time, reveal a coin at that minute and ask members to buy and hold. The organisers
bought before the reveal and sell into the members. The U.S. CFTC warns about exactly this, and research on Telegram
pump groups (linked in the sources) describes the same script.</p>

<h2>Common mistakes</h2>
<ul>
<li><b>Reading an alert feed as advice.</b> A bot that posts every graduation has picked nothing. Its list is as good
as a random token.</li>
<li><b>Following a whale channel without knowing the wallets.</b> If you cannot see which wallets it tracks and how
long they hold, you cannot know whether you can follow them in time.</li>
<li><b>Counting only the wins.</b> Every group pins its best call. Scroll back a full day and count the losers.</li>
<li><b>Skipping the token check.</b> Whatever the channel, check the token before you buy: a
<a href=/rug-check>rug check</a> catches mint authority, concentrated holders and unlocked liquidity.</li>
<li><b>Joining a "pump at 18:00" group to be early.</b> You are not early. The admins are.</li>
</ul>

<h2>The honest expectation</h2>
<p>Across every clean call we measured on X and Telegram together, the price was higher one hour later 29 % of the
time and the median result after a day was −55 %. A memecoin group that beats that consistently is rare; one that
beats it with few calls a day and a low <a href=/glossary/rug-pull>rug</a> share is the only kind worth your money.
We measured Telegram calls until 19 November 2026; since then the <a href=/telegram-channels>Telegram channels
page</a> is a list of the channels and their past calls. To check a caller on X instead, use <a href=/check-influencer>Check an influencer</a>
(free), or see the <a href=/solana-meme-coins>top 100 Solana meme coins</a> with a safety check on each. Members get
measured X calls and early wallets live (<a href=/pricing>pricing</a>).</p>
""", related=("best-crypto-telegram-channels", "bundles-and-snipers", "what-is-wallet-tracking"), date=D,
    updated="2026-12-03", faq=[
        ("What are memecoin Telegram groups?",
         "Telegram channels that post Solana or other meme coin contract addresses. They come in three kinds: signal "
         "channels where a person picks tokens, whale channels where a bot relays tracked wallets' buys, and alert "
         "channels where a bot posts every new token. Pump-and-dump groups are a fourth, harmful kind."),
        ("Are memecoin whale alert channels profitable to follow?",
         "Rarely. Profitable bots in our wallet data held a token for a median of 3 minutes, so by the time an alert "
         "reaches you the wallet is often already selling."),
        ("How much of memecoin Telegram is bots?",
         "In our data alert bots posted 36,600 templates against 40,772 calls a person wrote: 47 % of the two "
         "together, forwards left out. Templates are not calls and we left them out of every score."),
        ("How do I tell a signal channel from a bot feed?",
         "Count the posts with a contract address in one day and read three of them. A few posts a day, each with a "
         "reason, is a person. Dozens a day in the same layout is a bot feed."),
        ("Should I join a memecoin pump group?",
         "No. The organisers buy before the announced time and sell into the members who buy at it. Regulators such as "
         "the U.S. CFTC warn against these schemes."),
    ])

# 4 ────────────────────────────────────────────────────────────────────────
post(
    "how-to-spot-a-pump-fun-runner", "Guides",
    "How to spot a pump.fun runner in the first 10 minutes: what 129 launches show",
    "How to spot a pump.fun runner in the first 10 minutes (129 launches measured) | MemeSonar",
    "A viral X post says a pump.fun runner shows $40k market cap and $13k volume by minute 10. We checked 129 fresh "
    "launches: none did, and the two that later reached $100k looked ordinary at minute 10.",
    ["pump fun runner", "how to find runners pump fun", "pump.fun early signals", "pump fun sniping"], 7,
    "We tested the popular rule 'a runner has $40k market cap and $13k volume by minute 10' on 129 fresh pump.fun "
    "launches. Zero matched the rule. Two of the 129 later reached $100k market cap, and both were small at minute "
    "10. Copying the 'runner' wallets the post names was no better: in our wallet data their style wins 22 to 24 % of "
    "the time. What does help is waiting for graduation and a $30k+ market cap, then judging the token like any other.",
    f"""
<h2>The claim</h2>
<p>A widely shared post on X gives a recipe: a <a href=/glossary/pump-fun>pump.fun</a> token that shows $40k market
cap and $13k of volume ten minutes after launch is a "runner", and a few named wallets catch them every time. It is
the kind of rule that feels right because the runners you remember did look busy early. The question is how many
busy-looking tokens went nowhere.</p>

<h2>The test</h2>
<p>We took 129 fresh launches from the live feed over one evening, recorded market cap and volume at minute 10, and
followed each for 24 hours.</p>
{stats([("129", "fresh launches followed"), ("0", "met the $40k + $13k rule at minute 10"), ("2", "reached $100k within 24 h"), ("−9.7 %", "median 5 min after graduation, 117 tokens")])}
<p>Not one of the 129 matched the rule, so the rule would have told you to buy nothing, which is at least cheap. The
two tokens that did reach $100k had small market caps at minute 10 and nothing in their first ten minutes separated
them from the other 127. Early volume did not predict anything in this sample; this is one evening and 129 tokens,
not a law.</p>

<h2>The wallets named in the post</h2>
<p>The post names a few wallets as runner catchers. We score wallets by their own on-chain history. The style the
post describes, buying in the first minute and selling in the first ten, wins 22 to 24 % of the time in our data, with
a copy score of 2 and 12 out of 100. A wallet that trades a few hundred times a day and holds for three minutes cannot
be copied by a person two minutes behind it; by the time your buy lands, it is selling to you. More on this in our
<a href=/blog/what-is-wallet-tracking>wallet tracking guide</a>.</p>
<p>Update, 23 November 2026: a larger test points the same way. Copying wallets that buy before pumps, chosen from the
past only and copied 2 seconds after them with 1 % slippage, averaged −7.6 % per copy (1,202 copies); at 60 seconds
the average was positive but not proven. Independent research on 200,443 pump.fun launches found that following the
earliest group signal {S.a("arxiv_earlybuyers", "lost money out of sample in all 32 configurations")}. Details:
<a href=/blog/does-copying-smart-wallets-pay>does copying smart wallets pay?</a></p>

<h2>What the data does support</h2>
{bars("Where buying a token after a call went least badly (clean calls, 1 h later)", [
    ("Under $50k market cap", 25, "mostly a sniper's exit"),
    ("$50k – $200k", 30, ""),
    ("$200k – $1M", 38, "best band in our data"),
    ("Over $1M", 26, ""),
], sub="share of calls with a higher price 1 h later, %", fmt="pct", hl=(2,), source="MemeSonar call measurements, 3,929 calls, 8 Nov 2026")}
<ol>
<li>Skip the bonding curve. Tokens under $30k are not analysed by our tool at all; the first minutes belong to
<a href=/glossary/sniper-bot>sniper bots</a> and bundles.</li>
<li>Wait for <a href=/glossary/graduation>graduation</a>, then wait again: in our 117 measured graduations the median
price five minutes after the pool opened was −9.7 %. The "buy the graduation" bot strategy lost.</li>
<li>Judge the token at $30k to $1M like any other: <a href=/glossary/liquidity>liquidity</a> to market cap, holder
spread, a dev wallet that is not selling, and who is calling it. Our <a href=/solana-meme-coins>meme coin list</a>
and the rug check on every coin page do exactly this.</li>
<li>If you still want early tokens, size for 90 % losses: most of them end at zero.</li>
</ol>
<p>Members get the live feed of graduations with the safety checks applied; this guide is the public version. Not
financial advice.</p>
""", related=("what-is-pump-fun", "does-copying-smart-wallets-pay", "bundles-and-snipers"), date=D, updated="2026-11-23")

# 5 ────────────────────────────────────────────────────────────────────────
post(
    "how-to-check-a-kol-track-record", "Influencers",
    "KOL in crypto: how to check a KOL's track record before you follow a call",
    "How to check a crypto KOL's track record",
    "Of 6,995 crypto accounts we track, 5,192 have no measured call. A five-step check for any KOL and the traps "
    "that make bad callers look good: wick hit rates, late calls, winner-selected samples.",
    ["kol crypto", "what is a kol in crypto", "kol meaning crypto", "crypto kol track record"], 7,
    "A KOL (key opinion leader) is an account whose token calls move prices. Before you follow one, check five things: "
    "how many of their calls were actually measured, whether the hit rate counts spikes or real results, how many "
    "calls came after the pump, whether the record was built from winners only, and whether the first half of their "
    "history looks like the second. Of 6,995 accounts in our database, 5,192 have zero measured calls, so most "
    "'proven KOLs' are unproven.",
    f"""
<h2>What a KOL is</h2>
<p>In crypto a <a href=/glossary/kol>KOL</a> is an account on X or Telegram whose <a href=/glossary/crypto-call>
calls</a> make other people buy. The word says nothing about whether those buyers made money. Our earlier post
<a href=/blog/what-is-a-kol-in-crypto>explains the term</a>; this one is the checklist.</p>

<h2>Step 1: how many calls were measured?</h2>
{bars("Crypto accounts in our database, by measured calls (8 Nov 2026)", [
    ("Zero measured calls", 5192, "nothing to judge"),
    ("1 to 9 measured", 1655, "page exists, no verdict"),
    ("10 or more clean calls", 148, "verdict possible"),
], sub="accounts", fmt="num", hl=(2,), source="MemeSonar call measurements, 6,995 accounts")}
<p>Most accounts people call KOLs have never had a call measured by anyone. A screenshot is not a measurement. We
need 10 clean measured calls before a page says anything, and the page shows the count.</p>

<h2>Step 2: what does "hit" mean?</h2>
<p>If a tracker counts a call as a hit when the price touched +50 % at any moment in 24 hours, it is counting wicks.
Accounts with 85 to 100 % such hits had median 24-hour results of −84 % to −99 % in our data. Ask for "price higher
one hour later" and "median 24 h result". Those are what a follower could have had. See
<a href=/glossary/hit-rate>hit rate</a>.</p>

<h2>Step 3: how many calls came after the pump?</h2>
<p>A <a href=/glossary/late-call>late call</a> is posted after the price already doubled in the previous two hours.
Depending on the source, 10 to 30 % of measured calls are late. They are exits, not entries, and a record that
includes them is a record of other people's exits.</p>

<h2>Step 4: how was the record built?</h2>
<p>Many trackers find callers by starting from tokens that pumped and asking "who posted this first?". Every
account found that way looks good: you only ever see their winners. We tag those sources and leave them out of the
public numbers; the honest record is built from an account's whole timeline, losers included.</p>

<h2>Step 5: does the first half look like the second?</h2>
<p>Split the calls in time. Of 39 accounts with 20+ clean calls in our data, two were positive in both halves, and
random shuffling of the same outcomes gives one such account anyway. A good month followed by a bad one is the shape
of luck. The month-by-month table on every <a href=/influencers>profile</a> shows it.</p>

<h2>What to do with a KOL that passes</h2>
<ul>
<li>Follow calls on tokens between $200k and $1M market cap (the only band where the 1-hour result was not badly
negative in our data).</li>
<li>Never enter a late call; never enter under $30k.</li>
<li>Plan the exit before the entry; our demo accounts sell half at +15 % and the rest with a 15 % trailing stop.</li>
<li>Expect most calls to lose anyway: the best accounts beat the median, they do not beat gravity.</li>
</ul>
<p>Members see each account's live calls and our entry rule per account. Not financial advice.</p>
""", related=("what-is-a-kol-in-crypto", "top-crypto-twitter-accounts-by-call-accuracy",
              "why-big-influencer-calls-are-hard-to-trade"), date=D)
