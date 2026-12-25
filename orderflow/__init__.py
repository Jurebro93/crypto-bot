"""Order flow of the tokens whose every trade we receive (25.12.2026.): who pushes the price right now, buyers or sellers.

    metrics.py   TokenOrderFlow, the rolling numbers of one token; OrderFlowBook, all followed tokens
    store.py     hype.db table orderflow_metrics: one row a token a minute (the newest row = the latest state)

Fed by live/pumpportal.py, which already receives the trades: no new request, subscription or cost. Only tokens we are
subscribed to are counted. A trade that reaches us because we follow its WALLET says nothing about the rest of that
token's trading. Nothing that buys or sells reads this yet."""
