"""The Helius reads of lanac/, all through wallets/rpc.post (the app's client: its pace, its 429 pause, its usage counter), under a
hard daily ceiling. The credits of a call are booked in lanac.db BEFORE the call, so a killed pass cannot spend twice."""
import base64
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
CFG = os.path.join(HERE, "projekti.json")
KREDITA_MAX = 3000        # credits a day, all projects together: the owner's ceiling, the config can only lower it
STRANICA = 100            # transactions a page
CIJENA = {"getTransactionsForAddress": 10, "getProgramAccounts": 10}     # credits; every other method used here costs 1
ATA = "ATokenGPvbdGVxr1b2hvZbsiqW5xWH25efTNsLJA8knL"
SYSTEM = "11111111111111111111111111111111"
RASPORED = "strmRqUCoQUgGUan5YhzUZa6KqdzwX5L6FpUxfmKg5m"     # the program of the payout contracts
# where its contract keeps what is read here (checked on 27.12. on two contracts, one of each payout wallet: the accounts named there hold this token)
UG_ISPLACENO, UG_OTKAZAN, UG_SALJE, UG_PRIMA, UG_RACUN, UG_TOKEN, UG_DULJINA = 17, 25, 49, 113, 145, 177, 209
SKRIPTA = "praćenje projekata"   # the name of these credits in the usage counter


class Strop(Exception):
    """The day's credits are used up."""


class Greska(Exception):
    """A read without an answer. The text never carries the URL."""


def config(path=None):
    with open(path or CFG, encoding="utf-8") as f:
        c = json.load(f)
    c["kredita_dan"] = max(0, min(KREDITA_MAX, int(c.get("kredita_dan") or 0)))
    c["projekti"] = [p for p in c.get("projekti") or [] if p.get("ukljuceno") is True]
    return c


def racun_tokena(novcanik, mint, program):
    """The address of a wallet's own account for a token, computed without a call. None for something that is no address."""
    from longtail import pumpcurve as pc
    try:
        return pc.find_pda([pc.b58decode(x) for x in (novcanik, program, mint)], ATA)[0]
    except ValueError:
        return None


class Citac:
    def __init__(self, con, dan, strop, post=None):
        self.con, self.dan, self.strop, self._post = con, dan, strop, post
        self.kredita, self.poziva, self.gresaka = 0, 0, 0

    def potroseno(self):
        return self.con.execute("SELECT COALESCE(SUM(kredita), 0) FROM trosak WHERE dan=?", (self.dan,)).fetchone()[0]

    def ostalo(self):
        return self.strop - self.potroseno()

    def zovi(self, metoda, params):
        if self.gresaka >= 5:
            raise Strop("previše grešaka zaredom")
        kr = CIJENA.get(metoda, 1)
        if self.ostalo() < kr:
            raise Strop("dnevni strop")
        self.con.execute("INSERT INTO trosak VALUES (?,?,?,1) ON CONFLICT (dan, metoda) DO UPDATE SET kredita=kredita+excluded.kredita, "
                         "poziva=poziva+1", (self.dan, metoda, kr))
        self.con.commit()
        self.kredita += kr
        self.poziva += 1
        post = self._post
        if post is None:
            from wallets import rpc
            post = rpc.post
        try:
            a = post(metoda, params)
        except Exception as e:  # noqa: BLE001 - its text may carry the key
            self.gresaka += 1
            raise Greska(f"{metoda}: {type(e).__name__}") from None
        if not isinstance(a, dict) or a.get("result") is None:
            self.gresaka += 1
            kod = (a.get("error") or {}).get("code") if isinstance(a, dict) and isinstance(a.get("error"), dict) else "?"
            raise Greska(f"{metoda}: greška {kod}")
        self.gresaka = 0
        return a["result"]

    def ponuda(self, mint):
        v = self.zovi("getTokenSupply", [mint])["value"]
        return int(v["amount"]) / 10 ** int(v["decimals"])

    def stanja(self, racuni):
        """{token account: (owner, amount)}; (None, None) for an account that does not exist."""
        out, racuni = {}, list(racuni)
        for i in range(0, len(racuni), 100):
            dio = racuni[i:i + 100]
            v = self.zovi("getMultipleAccounts", [dio, {"encoding": "jsonParsed"}])["value"]
            if len(v) != len(dio):
                raise Greska("getMultipleAccounts: nepotpun odgovor")
            for a, x in zip(dio, v):
                try:
                    inf = x["data"]["parsed"]["info"]
                    out[a] = (inf["owner"], int(inf["tokenAmount"]["amount"]) / 10 ** int(inf["tokenAmount"]["decimals"]))
                except (TypeError, KeyError, ValueError):
                    out[a] = (None, None)
        return out

    def najveci(self, mint):
        return [a["address"] for a in self.zovi("getTokenLargestAccounts", [mint])["value"] or []]

    def programi(self, adrese):
        """{address: (True when a program owns it (a pool, a contract), False for a wallet; its SOL)}."""
        adrese = list(adrese)[:100]
        v = self.zovi("getMultipleAccounts", [adrese, {"encoding": "base64", "dataSlice": {"offset": 0, "length": 0}}])["value"]
        return {a: (bool(x) and x.get("owner") != SYSTEM, (x or {}).get("lamports", 0) / 1e9) for a, x in zip(adrese, v)}

    def ugovori(self, mint, salje, decimale):
        """[(recipient, its token account, paid out so far)] of the payout contracts this wallet created for the token; one that was cancelled
        before it paid anything is left out. No contract at all is an answer we do not believe."""
        from longtail import pumpcurve as pc
        r = self.zovi("getProgramAccounts", [RASPORED, {"encoding": "base64", "dataSlice": {"offset": 0, "length": UG_DULJINA}, "filters": [
            {"memcmp": {"offset": UG_TOKEN, "bytes": mint}}, {"memcmp": {"offset": UG_SALJE, "bytes": salje}}]}])
        out = []
        for x in r:
            d = base64.b64decode(x["account"]["data"][0])
            adresa = lambda o, d=d: pc.b58encode(d[o:o + 32])  # noqa: E731
            if len(d) < UG_DULJINA or adresa(UG_TOKEN) != mint or adresa(UG_SALJE) != salje:
                raise Greska("getProgramAccounts: nepoznat oblik ugovora")
            isplaceno = int.from_bytes(d[UG_ISPLACENO:UG_ISPLACENO + 8], "little")
            if isplaceno or not int.from_bytes(d[UG_OTKAZAN:UG_OTKAZAN + 8], "little"):
                out.append((adresa(UG_PRIMA), adresa(UG_RACUN), isplaceno / 10 ** decimale))
        if not out:
            raise Greska("getProgramAccounts: nijedan ugovor")
        return out

    def stranica(self, adresa, od, do=None):
        """(transactions that changed a token balance in [od, do), oldest first; True when there are more)."""
        bt = {"gte": int(od)}
        if do:
            bt["lt"] = int(do)
        r = self.zovi("getTransactionsForAddress", [adresa, {
            "transactionDetails": "full", "encoding": "jsonParsed", "maxSupportedTransactionVersion": 1, "limit": STRANICA, "sortOrder": "asc",
            "filters": {"status": "succeeded", "tokenAccounts": "balanceChanged", "blockTime": bt}}])
        d = r.get("data") if isinstance(r, dict) else None
        if not isinstance(d, list):
            raise Greska("getTransactionsForAddress: nepoznat oblik")
        return d, len(d) >= STRANICA
