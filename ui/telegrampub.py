"""Public Telegram channels (9.11.2026; 19.11.2026: informational only; 23.11.2026: filtered).

- /telegram-channels, /telegram/<channel>            English (x-default)
- /hr/telegram-kanali, /hr/telegram/<channel>        Croatian

19.11. (vlasnik: "Makni Telegram KOL-ove iz izračuna. Ali zadrži popis kanala, osvježen jednom tjedno, samo za broj
pratitelja"): the pages no longer rank channels by what their calls did.
23.11. (vlasnik: "Ne želimo izlistavati podatke koji nisu dobro profiltrirani, kao Telegram kanali. Ne želimo
izlistati 137.000 kanala"): the hub lists only the FILTERED channels (ui/seoindex.tg_filtered: the channels we tracked
as crypto call channels, 'tg:<channel>' in kol.db with at least 10 clean measured calls, that are on the
follower list), at most HUB_MAX by followers, with one sentence saying what the list is. A channel page (a short card,
noindex) exists only for a channel on that list; every other /telegram/<x> answers 410 Gone (ui/public.route, no
database read). Without a filtered list the hub only explains that and is noindex and out of the sitemap.
No addresses, keys or internal service names appear here.
26.12. (vlasnik: "Telegram kanale ćemo kompletno maknuti ... ostaviti kao listu na javnoj stranici i generalno nekakve
zaključke. Na primjer, u zadnjih 30 dana koliko su poziva imali ... Jesu li pozivi bili točni?"): nothing is collected any
more (the weekly follower count is off, start.sh), so no text promises a refresh and every count carries its day. The hub
starts with what the stored calls say about the last WINDOW_D days of tracking and lists, per channel, its calls and how
many were in profit a day later. Those numbers are frozen: izracunaj() reads kol.db once, called by ui/seoindex.ensure
(kept in public.db seo_kv, computed again only when missing or when PRAVILO changes); a page request only reads the kept
result, and until there is one the page is the list without the conclusion and without the two columns.
"""
import datetime as dt
import json
import os
import re
import time

from ui.html import esc

CH = re.compile(r"[A-Za-z0-9_]{3,40}")
SINCE = {"en": "19 Nov 2026", "hr": "19. 11. 2026."}

WINDOW_D = 30        # the conclusion covers the last 30 days before the last stored Telegram call

T = {
    "en": dict(
        hub_title="Crypto Telegram call channels: followers and past calls | MemeSonar",
        hub_desc="{n} crypto Telegram call channels: followers, calls in the last 30 days we tracked them and how many of "
                 "those calls were in profit a day later. A measurement of the past, no longer updated.",
        hub_h1="Crypto Telegram call channels",
        hub_title_d="Crypto Telegram call channels: follower counts | MemeSonar",
        hub_desc_d="{n} crypto Telegram call channels whose token calls we measured, with their follower counts and the "
                   "day each was counted.",
        z_calls="In the last 30 days of our tracking (to {d}) these channels posted {a} token calls; {n} of them "
                "count in the result. ",
        z_share="One day after the post, after a cost of {c}, {x} of 100 such calls were in profit{xs}.",
        z_x="; for influencers on X in the same 30 days it was {y} of 100 ({m} calls)",
        z_few="That is too few to say how the calls did.",
        z_past="This is a measurement of the past and it is no longer updated. Left out: calls whose price we could not "
               "measure, calls made after the price had already doubled, and very small tokens. They may have done "
               "differently.",
        hub_lead="These are the Telegram channels we tracked as crypto call channels until {since}: each posted Solana token "
                 "calls, at least {m} clean measured calls per channel. {since_up} we no longer measure the calls. "
                 "The follower counts are no longer updated either; next to each one is the day it was counted. The page "
                 "does not rank or recommend any channel.",
        hub_empty="This page would list the Telegram channels we tracked as crypto call channels (at least {m} clean "
                  "measured calls each). That list cannot be read right now, so no channel is shown.",
        cols=("Channel", "Followers", "Calls in 30 days", "In profit a day later"),
        of100="{x} of 100", few="too few calls", of_n="{n} measured",
        how="Calls: how many tokens the channel called for the first time in those 30 days. In profit: the token was worth more a day "
            "after the post than at the post, after the cost of buying and selling. Only calls with a measured price count: "
            "the channel's first post about a token, before the price had already doubled; very small tokens are left out.",
        hub_top="The {k} channels with the most followers, of {n} on the list.",
        back="← All Telegram channels",
        p_title="{c} Telegram channel: followers | MemeSonar",
        p_desc="Telegram channel {c}: {n} followers. Call performance is no longer measured.",
        p_lead="Followers: {n}. Since {since} we no longer measure the calls of Telegram channels.",
        p_desc_d="Telegram channel {c}: {n} followers, counted on {d}. Call performance is no longer measured.",
        p_lead_d="Followers: {n}. Counted on {d} from the channel's public page. Since {since} we no longer measure "
                 "the calls of Telegram channels.",
        p_date="Last count: {d}.", list_link="The list of crypto call channels (informational)",
        open_tg="Open the channel on Telegram",
        foot="Not financial advice. A list of public channels, not an endorsement.",
        hub="/telegram-channels", prof="/telegram/"),
    "hr": dict(
        hub_title="Kripto Telegram call kanali: pratitelji i prošli pozivi | MemeSonar",
        hub_desc="{n} kripto Telegram call kanala: pratitelji, pozivi u zadnjih 30 dana praćenja i koliko je tih poziva bilo "
                 "u plusu dan kasnije. Mjerenje prošlosti, više se ne osvježava.",
        hub_h1="Kripto Telegram call kanali",
        hub_title_d="Kripto Telegram call kanali: broj pratitelja | MemeSonar",
        hub_desc_d="{n} kripto Telegram call kanala čije smo pozive tokena mjerili, s brojem pratitelja i danom svakog "
                   "brojanja.",
        z_calls="U zadnjih 30 dana praćenja (do {d}) ovi su kanali objavili {a} {ap} tokena, a u rezultat ulazi {n}. ",
        z_share="Dan nakon objave, nakon troška od {c}, u plusu je bilo {x} od 100 takvih poziva{xs}.",
        z_x="; kod influencera s X-a u istih 30 dana {y} od 100 ({m} {mp})",
        z_few="To je premalo da kažemo kako su pozivi prošli.",
        z_past="To je mjerenje prošlosti i više se ne osvježava. Ne ulaze pozivi kojima nismo izmjerili cijenu, pozivi "
               "nakon što se cijena već udvostručila i vrlo mali tokeni; mogli su proći drukčije.",
        hub_lead="Ovo su Telegram kanali koje smo pratili kao kripto call kanale do {since} Svaki je objavljivao pozive "
                 "Solana tokena, najmanje {m} čistih izmjerenih poziva po kanalu. {since_up} pozive više ne mjerimo. "
                 "Ni broj pratitelja se više ne osvježava; uz svaki piše dan kad je brojan. Stranica ne rangira i ne "
                 "preporučuje nijedan kanal.",
        hub_empty="Ovdje bi bili Telegram kanali koje smo pratili kao kripto call kanale (najmanje {m} čistih izmjerenih "
                  "poziva svaki). Taj popis se trenutno ne može pročitati, pa nijedan kanal nije prikazan.",
        cols=("Kanal", "Pratitelja", "Poziva u 30 dana", "U plusu dan kasnije"),
        of100="{x} od 100", few="premalo poziva", of_n="izmjereno: {n}",
        how="Poziva: koliko je tokena kanal u tih 30 dana zvao prvi put. U plusu: token je dan nakon objave vrijedio više "
            "nego u trenutku objave, nakon troška kupnje i prodaje. Broje se samo pozivi s izmjerenom cijenom: prva objava "
            "kanala o tokenu, prije nego što se cijena već udvostručila; vrlo mali tokeni se ne broje.",
        hub_top="{k} kanala s najviše pratitelja, od {n} na popisu.",
        back="← Svi Telegram kanali",
        p_title="{c} Telegram kanal: pratitelji | MemeSonar",
        p_desc="Telegram kanal {c}: {n} pratitelja. Uspješnost poziva više ne mjerimo.",
        p_lead="Pratitelja: {n}. Od {since} više ne mjerimo pozive Telegram kanala.",
        p_desc_d="Telegram kanal {c}: {n} pratitelja, brojano {d}. Uspješnost poziva više ne mjerimo.",
        p_lead_d="Pratitelja: {n}. Brojano {d} s javne stranice kanala. Od {since} više ne mjerimo pozive Telegram "
                 "kanala.",
        p_date="Zadnje brojanje: {d}.", list_link="Popis kripto call kanala (informativno)",
        open_tg="Otvori kanal na Telegramu",
        foot="Nije financijski savjet. Popis javnih kanala, a ne preporuka.",
        hub="/hr/telegram-kanali", prof="/hr/telegram/"),
}
MON = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


# ---------- the frozen measurement (kol.db, computed once) ----------------------------------------------------------

def pravilo():
    """The rule the kept numbers were computed by; another one = compute again (ui/seoindex.ensure)."""
    from ui import kolstats as KS, naslovnica
    return f"1:{WINDOW_D}:{naslovnica.COST}:{KS.CLEAN}"


def izracunaj(con, now=None):
    """The last WINDOW_D days of Telegram tracking from kol.db: {"pravilo", "do": ts of the last stored Telegram call,
    "kanali": {channel in lower case: [calls, measured, in profit a day later after COST]}, "x": [measured, in profit] of
    the influencers on X in the same days, or None}; None while kol.db holds no Telegram call. Calls: a channel's first
    post on each token. Measured: the clean calls with a known 24 h result, exactly the rows of the home page's number
    (ui/kolstats.CLEAN, ui/naslovnica._clean). Two passes over `calls`, so never per page request."""
    from ui import kolstats as KS, naslovnica
    now = now or time.time()
    last = con.execute("SELECT MAX(ts) FROM calls WHERE handle LIKE 'tg:%' AND kind = 'call' AND ts < ?",
                       (int(now - KS.PUBLIC_DELAY_S),)).fetchone()[0]
    if not last:
        return None
    end, start = int(last) + 1, int(last) + 1 - WINDOW_D * 86400
    ok = f"({KS.CLEAN}) AND r24h IS NOT NULL"
    plus = "(1.0 + r24h) * %r > 1.0" % (1.0 - naslovnica.COST)
    kanali = {}
    for h, a, n, p in con.execute(
            f"SELECT handle, COUNT(*), SUM(CASE WHEN {ok} THEN 1 ELSE 0 END), SUM(CASE WHEN {ok} AND {plus} THEN 1 ELSE 0 END) "
            f"FROM {KS.source(('c.r24h',))} WHERE calls.rn = 1 AND ts >= ? AND handle LIKE 'tg:%' GROUP BY handle", (end, start)):
        old = kanali.get(h[3:].lower()) or (0, 0, 0)
        kanali[h[3:].lower()] = [int(x or 0) + y for x, y in zip((a, n, p), old)]
    xn, xp = naslovnica._clean(con, now, start, end, "", f"COUNT(*), SUM(CASE WHEN {plus} THEN 1 ELSE 0 END)")[0]
    return {"pravilo": pravilo(), "do": int(last), "kanali": kanali, "x": [int(xn), int(xp or 0)] if xn else None}


def mjera():
    """The kept result of izracunaj(), or None; a result of another rule (the cost changed, not counted again yet) is None
    too, because the page prints the cost of today's rule. In memory (ui/seoindex.state): no read of kol.db."""
    from ui import seoindex
    try:
        m = json.loads(seoindex.state()["kv"].get("tg_mjera") or "null")
        return m if m and m.get("kanali") and m.get("do") and m.get("pravilo") == pravilo() else None
    except Exception:  # noqa: BLE001 - the page is then the list alone
        return None


def _dan(ts, lang):
    d = dt.datetime.fromtimestamp(int(ts), dt.timezone.utc)
    return f"{d.day} {MON[d.month - 1]} {d.year}" if lang == "en" else f"{d.day}. {d.month}. {d.year}."


def _poziva(n):
    return "poziv" if n % 10 == 1 and n % 100 != 11 else "poziva"


def _od100(p, n):
    return int(100 * p / n + 0.5)


def _ukupno(m, names):
    """(calls, measured, in profit) of the listed channels together."""
    return tuple(sum((m["kanali"].get(k.lower()) or (0, 0, 0))[i] for k in names) for i in range(3))


def zakljucak(m, names, lang):
    """The sentences on top, or "": the calls of the listed channels (`names`) together."""
    from ui import naslovnica
    if not m:
        return ""
    t = T[lang]
    a, n, p = _ukupno(m, names)
    if not a:
        return ""
    out = t["z_calls"].format(d=_dan(m["do"], lang), a=_n(a, lang), ap=_poziva(a), n=_n(n, lang))
    if n < naslovnica.KOL_MIN_N:
        return out + t["z_few"]
    xn, xp = m.get("x") or (0, 0)
    xs = t["z_x"].format(y=_od100(xp, xn), m=_n(xn, lang), mp=_poziva(xn)) if xn >= naslovnica.KOL_MIN_N else ""
    c = f"{naslovnica.COST * 100:.0f}" + ("%" if lang == "en" else " %")
    return out + t["z_share"].format(c=c, x=_od100(p, n), xs=xs)


def _path():
    from ui import public
    return os.environ.get("TG_DB") or os.path.join(public.ROOT, "tg.db")


ROWS_TTL_S = 600   # 23.11.: the list hardly changes; one copy per process, read by one thread (ui/javniteret)


def _rows():
    from ui import public
    try:
        from tg import pratitelji
        rs = pratitelji.pregled(_path())
    except Exception:  # noqa: BLE001 - no tg.db: an empty list
        return []
    return [r for r in rs if CH.fullmatch(r["kanal"] or "") and not public.BAD.search(r["kanal"])]


def rows(now=None):
    """[{kanal, naslov, pratitelji, d7, d30, ts}] of the list (tg/pratitelji.pregled), safe names only.
    23.11. (hitno): a shared copy (ROWS_TTL_S, or until tg.db changes): 12 crawler requests at once each read the
    whole list before and took 15 s together on the fixture (100-330 s in production) instead of 0.01 s each.
    The rows are shared: do not change them."""
    from ui import javniteret
    p = _path()
    return javniteret.shared(("tg_rows", p), ROWS_TTL_S, _rows, version=javniteret.file_version(p))


def one(channel):
    """The list row of one channel ({kanal, naslov, pratitelji, ts}) or None, read with bounded queries (one channel
    row, its newest weekly count): what the channel page shows, without reading the whole list (23.11.)."""
    from tg import pratitelji, store
    con = store.ro(_path())
    if con is None:
        return None
    try:
        try:
            q = (f"SELECT name, title, subs, checked_ts FROM channels WHERE name = ? AND {pratitelji.LIST_SQL}")
            r = con.execute(q, (channel,)).fetchone() or con.execute(
                q.replace("name = ?", "name = ? COLLATE NOCASE") + " ORDER BY name LIMIT 1", (channel,)).fetchone()
        except Exception:  # noqa: BLE001 - an old or empty file
            return None
        if r is None:
            return None
        name, title, subs, checked = r
        try:
            last = con.execute("SELECT ts, pratitelji FROM tg_pratitelji WHERE kanal = ? ORDER BY ts DESC LIMIT 1",
                               (name,)).fetchone()
        except Exception:  # noqa: BLE001 - the table comes with the first weekly pass
            last = None
    finally:
        con.close()
    ts, n = (int(last[0]), int(last[1])) if last else (checked, subs)
    return {"kanal": name, "naslov": title, "pratitelji": n, "ts": ts}


def _day(ts):
    return dt.datetime.fromtimestamp(int(ts), dt.timezone.utc).strftime("%Y-%m-%d") if ts else None


def urls():
    """[(path_en, path_hr, priority, lastmod)]: the hub while the filtered list is not empty (ui/seoindex builds the
    sitemap; channel pages are noindex)."""
    from ui import seoindex
    if not seoindex.tg_channels()[0]:
        return []
    try:
        from tg import pratitelji
        last = (pratitelji.zadnji(_path()) or {}).get("ts")
    except Exception:  # noqa: BLE001
        last = None
    return [("/telegram-channels", "/hr/telegram-kanali", "0.6", _day(last))]


ROBOTS = ("/telegram-channels", "/telegram/", "/hr/telegram-kanali", "/hr/telegram/")


def _n(x, lang):
    if x is None:
        return "–"
    s = f"{x:,.0f}"
    return s.replace(",", ".") if lang == "hr" else s


HUB_MAX = int(os.environ.get("TG_HUB_MAX") or 200)


def _top(limit, names):
    """([{kanal, naslov, pratitelji, d7, d30, ts}] of the `limit` channels of `names` (the filtered list) with the
    most followers, len(names)), read with bounded queries: the channel rows of these names and their weekly counts."""
    from tg import pratitelji, store
    from ui import public
    con = store.ro(_path())
    if con is None or not names:
        if con is not None:
            con.close()
        return [], len(names)
    try:
        has_rows = bool(con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='tg_pratitelji'").fetchone())
        found, series = [], {}
        names = sorted(names)
        for i in range(0, len(names), 500):
            part = names[i:i + 500]
            q = ",".join("?" * len(part))
            try:
                found += con.execute(f"SELECT name, title, subs, checked_ts FROM channels WHERE name IN ({q}) "
                                     f"AND {pratitelji.LIST_SQL}", part).fetchall()
            except Exception:  # noqa: BLE001 - an old or empty file
                return [], len(names)
            if has_rows:
                for k, ts, n in con.execute(f"SELECT kanal, ts, pratitelji FROM tg_pratitelji WHERE kanal IN ({q}) "
                                            f"ORDER BY kanal, ts", part):
                    series.setdefault(k, []).append((int(ts), int(n)))
    finally:
        con.close()
    out = []
    for name, title, subs, checked in found:
        if not CH.fullmatch(name or "") or public.BAD.search(name):
            continue
        r = {"kanal": name, "naslov": title, "pratitelji": subs, "ts": checked, "d7": None, "d30": None}
        sr = series.get(name) or []
        if sr:
            ts, n = sr[-1]
            d7, d30 = pratitelji.promjene(sr)
            r.update(pratitelji=n, ts=ts, d7=d7, d30=d30)
        out.append(r)
    out.sort(key=lambda r: (-(r["pratitelji"] or 0), r["kanal"]))
    return out[:limit], len(names)


def top(limit=None):
    """_top(HUB_MAX) of the filtered list as one shared copy per process (until tg.db or the list changes, at most
    ROWS_TTL_S). Shared: do not change."""
    from ui import javniteret, seoindex
    p, lim = _path(), int(limit or HUB_MAX)
    names = tuple(sorted(seoindex.tg_channels()[0]))
    return javniteret.shared(("tg_top", p, lim, names), ROWS_TTL_S, lambda: _top(lim, names),
                             version=javniteret.file_version(p))


def _ishod(t, r, lang):
    """The cell "in profit a day later" from [calls, measured, in profit]: "31 of 100" with its count, or too few."""
    from ui import kolstats as KS
    n, p = r[1], r[2]
    big = f"<span>{t['of100'].format(x=_od100(p, n))}</span>" if n >= KS.MIN_CLEAN else f"<span class=mut>{t['few']}</span>"
    return f"{big}<small class='mut tgpod'>{t['of_n'].format(n=_n(n, lang))}</small>"


HUB_CSS = ("<style>.tgpod{display:block;font-size:12px;white-space:nowrap}@media(max-width:600px){table.tgl td.n,table.tgl th{white-space:normal}"
           "table.tgl td,table.tgl th{padding:9px 7px}}</style>")   # nomob: all four columns fit a phone


def hub(lang):
    from ui import kolstats as KS, naslovnica, public, seoindex
    t = T[lang]
    rs, total = top()
    if not rs:   # 23.11.: no filtered list: only the explanation (the page is then noindex, out of the sitemap)
        body = (f"<section class=ph1><h1>{t['hub_h1']}</h1><p class=lead>{t['hub_empty'].format(m=KS.MIN_CLEAN)}</p>"
                f"</section><p class=mut style='margin-top:22px;font-size:13px'>{t['foot']}</p>")
        return public._shell(lang, t["hub_title_d"], t["hub_desc_d"].format(n=0), "/telegram-channels",
                             "/hr/telegram-kanali", body, noindex=True)
    m = mjera()
    names = seoindex.tg_channels()[0]
    zak = zakljucak(m, names, lang)
    udio = bool(zak) and _ukupno(m, names)[1] >= naslovnica.KOL_MIN_N   # the description promises a share only when there is one
    trs = []
    for r in rs:   # most followers first; no rank number: the order says nothing about who to follow
        name = esc(r["kanal"]) + (f" <span class=mut>{esc(r['naslov'])}</span>"
                                  if r.get("naslov") and not public.BAD.search(r["naslov"]) else "")
        cells = ""
        if zak:
            k = m["kanali"].get(r["kanal"].lower()) or (0, 0, 0)
            cells = f"<td class=n>{_n(k[0], lang)}</td><td class=n>{_ishod(t, k, lang)}</td>"
        day = f"<small class='mut tgpod'>{_dan(r['ts'], lang)}</small>" if r.get("ts") else ""
        trs.append(f"<tr><td><a href=\"{t['prof']}{esc(r['kanal'])}\">{name}</a></td>"
                   f"<td class=n>{_n(r['pratitelji'], lang)}{day}</td>{cells}</tr>")
    head = "".join(f"<th{' class=n' if j else ''}>{c}</th>" for j, c in enumerate(t["cols"][:4 if zak else 2]))
    table = (f"{HUB_CSS}<div class=tw><table class='tgl nomob'><thead><tr>{head}</tr></thead><tbody>{''.join(trs)}</tbody>"
             "</table></div>")
    jsonld = ('<script type="application/ld+json">' + json.dumps({
        "@context": "https://schema.org", "@type": "ItemList", "name": t["hub_h1"],
        "itemListElement": [{"@type": "ListItem", "position": i, "name": r["kanal"],
                             "url": f"https://t.me/{r['kanal']}"} for i, r in enumerate(rs[:50], 1)]}) + "</script>")
    since = SINCE[lang]
    lead = t["hub_lead"].format(since=since, since_up=f"{'Since' if lang == 'en' else 'Od'} {since}", m=KS.MIN_CLEAN)
    body = (f"<section class=ph1><h1>{t['hub_h1']}</h1>"
            + (f"<p class=lead id=zakljucak>{zak}</p><p class=mut>{t['z_past']}</p>" if zak else
               f"<p class=lead>{lead}</p>")
            + f"<p class=mut>{t['hub_top'].format(k=_n(len(rs), lang), n=_n(total, lang))}</p></section>{table}"
            + (f"<p class=mut style='margin-top:16px;font-size:14px'>{t['how']}</p>"
               f"<p class=mut style='font-size:14px'>{lead}</p>" if zak else "")
            + f"<p class=mut style='margin-top:22px;font-size:13px'>{t['foot']}</p>")
    return public._shell(lang, t["hub_title" if zak else "hub_title_d"],
                         t["hub_desc" if udio else "hub_desc_d"].format(n=_n(total, lang)),
                         "/telegram-channels", "/hr/telegram-kanali", body, jsonld=jsonld)


def profile(channel, lang):
    """One channel's card, or None (not on the list, bad name)."""
    from ui import public
    if not CH.fullmatch(channel or "") or public.BAD.search(channel):
        return None
    from ui import seoindex
    if not seoindex.tg_listed(channel):   # 23.11.: only a channel on the filtered list has a page
        return None
    t = T[lang]
    r = one(channel)   # 23.11.: one channel's rows, not the whole list per request
    if r is None or not CH.fullmatch(r["kanal"] or "") or public.BAD.search(r["kanal"]):
        return None
    ch = r["kanal"]
    title_h1 = esc(ch) + ((" <span class=mut style=font-weight:500>" + esc(r["naslov"]) + "</span>")
                          if r.get("naslov") and not public.BAD.search(r["naslov"]) else "")
    n = _n(r["pratitelji"], lang)
    day = _day(r.get("ts"))
    # 26.12.: the counts are frozen, so a count always gives its day
    lead = (t["p_lead_d"].format(n=n, since=SINCE[lang], d=day) if day
            else t["p_lead"].format(n=n, since=SINCE[lang]))
    desc = t["p_desc_d"].format(c=ch, n=n, d=day) if day else t["p_desc"].format(c=ch, n=n)
    body = (f"<section class=ph1><div class=crumb><a href={t['hub']}>{t['back']}</a></div><h1>{title_h1}</h1>"
            f"<p class=lead>{lead}</p>"
            + (f"<p class=mut>{t['p_date'].format(d=esc(day))}</p>" if day else "")
            + f"</section><p><a href={t['hub']}>{t['list_link']}</a> · "
            f"<a href=\"https://t.me/{esc(ch)}\" target=_blank rel=\"noopener nofollow\">{t['open_tg']}</a></p>"
            f"<p class=mut style='margin-top:22px;font-size:13px'>{t['foot']}</p>")
    return public._shell(lang, t["p_title"].format(c=ch), desc, f"/telegram/{ch}",
                         f"/hr/telegram/{ch}", body, noindex=True)
