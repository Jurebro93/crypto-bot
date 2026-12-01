"""Long Tail survival tracker (CoinGecko x Superteam hackathon, built from 1 Dec 2026).

What happens to pump.fun tokens after they graduate to PumpSwap? This package follows every graduation pool from the
moment CoinGecko's onchain API first lists it, re-reads it on a fixed schedule and turns the paths into survival
curves. Solana RPC adds what the market data cannot: mint/freeze authority and top-holder concentration at graduation.
Measurement only: nothing here signs a transaction or touches a wallet key.
"""
