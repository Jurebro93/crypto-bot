"""A complete on-chain list of pump.fun migrations (lane LT2-E): the migration account the list is read from.

The reading itself (signatures per day, sample days, CoinGecko paths) follows in the next change."""
# The pump.fun migration account: a plain system account that every pump.fun -> PumpSwap migration lists (as a key of
# the transaction, not as its signer: the signers are different senders). Found and checked in the sandbox on
# 8 Dec 2026 with 19 public node requests (7 of them got no answer, see below) and 6 keyless GeckoTerminal requests:
#   * three pump.fun pools taken from GeckoTerminal's PumpSwap pool pages, created 8 Dec 2026 16:37-17:11 UTC:
#     BVBHBmbzntHDGk1cZPBUYoKj6M7ea94MQwixzqJHVtBa, CVRvmpvfB7FzE9RNtVrKb1XJzmEXew6NVaxKHyJh16RW,
#     86rSaF9uYKsj8SUxfcEYfpMWWneyE78noae3ppngEov2. Each one's creation transaction is in this account's signature
#     list at the pool's creation second, runs both programs (MigrateV2 + CreatePool), has this account as key 1 and a
#     different signer each time; the three pool accounts are owned by PumpSwap with base mint = the token, quote = WSOL
#   * two PumpSwap pools of the same hours whose mint is not a pump.fun mint have no transaction in the list
#   * 200 signatures spanned 3.3 hours (about 1,450 a day, 5 % failed); roughly every second or third one is a
#     migration, the rest are repeat calls for a token that had already migrated (no balance change)
# Measured limits of the public node on that evening: signature pages reaching further back than about 3.5 hours got
# no answer within 45-100 seconds (7 of 7 tries, any page size), pages inside that window answered in 1-2 seconds;
# migration transactions are version 1, so the transaction read must allow version 1.
ANCHOR = "39azUYFWPz3VHgKCf3VChUwbpURdCHRxjWVowf5jUJjg"
