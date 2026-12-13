"""Report HTML (leggibile anche dal telefono) e CSV per Excel."""

from __future__ import annotations

import csv
import html
import urllib.parse
from datetime import datetime
from typing import List, Optional, Tuple

from . import VERSIONE
from .analisi import RisultatoRiga
from .config import NOME_CLASSE
from .economia import Riepilogo
from .ricerca import MERCATI, NOME_MERCATO, SIGLA_MERCATO, Ricerca, riassumi_scarti
from .stati import NOME_STATO, STATI
from .testo import codice_spaziato, euro

e = html.escape


def _q(s: str) -> str:
    return urllib.parse.quote_plus(s)


def link_manuali(r: Ricerca) -> List[Tuple[str, str]]:
    """Ricerche già pronte da aprire a mano (niente scraping: si aprono nel browser)."""
    de, it = r.query_manuale("EBAY_DE"), r.query_manuale("EBAY_IT")
    slug = "-".join(w for w in de.lower().replace("/", " ").split() if w)
    out = [
        ("Venduti eBay.de", "https://www.ebay.de/sch/i.html?_nkw={}&LH_Sold=1&LH_Complete=1".format(_q(de))),
        ("Venduti eBay.it", "https://www.ebay.it/sch/i.html?_nkw={}&LH_Sold=1&LH_Complete=1".format(_q(it))),
        ("Conclusi eBay.de (venduti + invenduti)", "https://www.ebay.de/sch/i.html?_nkw={}&LH_Complete=1".format(_q(de))),
        ("Conclusi eBay.it (venduti + invenduti)", "https://www.ebay.it/sch/i.html?_nkw={}&LH_Complete=1".format(_q(it))),
        ("Subito.it", "https://www.subito.it/annunci-italia/vendita/usato/?q={}".format(_q(it))),
        ("Kleinanzeigen.de", "https://www.kleinanzeigen.de/s-{}/k0".format(urllib.parse.quote(slug))),
        ("Louis.de", "https://www.google.com/search?q={}".format(_q("site:louis.de " + de))),
        ("Motorrad-Stark", "https://www.google.com/search?q={}".format(_q("site:motorrad-stark.de " + de))),
    ]
    if r.codice:
        out += [
            ("RealOEM (modelli e sostituzioni)", "https://www.realoem.com/bmw/enUS/partxref?q={}".format(r.codice)),
            ("Prezzo nuovo BMW", "https://www.google.com/search?q={}".format(_q("leebmann24 " + r.codice))),
        ]
    return out


def _freccia(attuale: Optional[float], prec) -> str:
    if not attuale or not prec:
        return ""
    data, med, _ = prec
    var = (attuale - med) / med * 100 if med else 0
    quando = datetime.strptime(data[:10], "%Y-%m-%d").strftime("%d/%m/%y")
    if abs(var) <= 3:
        return "stabile rispetto al {} ({:+.0f}%)".format(quando, var)
    return "{} {:+.0f}% rispetto al {}".format("▲" if var > 0 else "▼", var, quando)


CSS = """
:root{--b:#1f2933;--m:#5f6b7a;--l:#e4e7eb;--bg:#f6f7f9;--ok:#1b7f3b;--warn:#b26a00;--bad:#b3261e;--acc:#0b5cad}
*{box-sizing:border-box}body{margin:0;font:15px/1.45 -apple-system,Segoe UI,Roboto,Arial,sans-serif;color:var(--b);background:var(--bg)}
header{background:#14213d;color:#fff;padding:14px 16px}header h1{margin:0;font-size:20px}header p{margin:4px 0 0;color:#cfd6e0;font-size:13px}
main{padding:12px;max-width:1500px;margin:auto}
.demo{background:#ffb703;color:#000;font-weight:700;padding:2px 8px;border-radius:4px;margin-left:6px;font-size:12px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px;margin:8px 0 14px}
.card{background:#fff;border:1px solid var(--l);border-radius:10px;padding:10px 12px}
.card .t{font-size:12px;color:var(--m);text-transform:uppercase;letter-spacing:.03em}.card .v{font-size:22px;font-weight:700;margin-top:2px}
.card.big{border:2px solid var(--ok)}.card.big .v{color:var(--ok);font-size:26px}.card .s{font-size:12px;color:var(--m)}
.box{background:#fff;border:1px solid var(--l);border-radius:10px;padding:10px 14px;margin:10px 0}
.box h2{font-size:16px;margin:2px 0 8px}.avv{border-left:4px solid var(--warn)}.err{border-left:4px solid var(--bad)}
ul{margin:4px 0;padding-left:20px}
table{width:100%;border-collapse:collapse;background:#fff;border:1px solid var(--l);border-radius:10px;overflow:hidden}
th,td{padding:7px 8px;border-bottom:1px solid var(--l);vertical-align:top;text-align:left}
th{background:#eef1f5;font-size:12px;color:var(--m);position:sticky;top:0}
td.n{text-align:right;white-space:nowrap}tr.desc td{background:#fff8d6}tr.blocco td{color:#777}tr.vuota td{background:#fdecea}
.piccolo{font-size:12px;color:var(--m)}.pz{font-weight:600}
.b{display:inline-block;padding:1px 7px;border-radius:9px;font-size:12px;font-weight:600;white-space:nowrap}
.alta{background:#d8f3dc;color:#1b5e20}.media{background:#fff3c4;color:#7a5600}.bassa{background:#fde0dc;color:#8c1d18}.nessuna{background:#eee;color:#666}
.mk{font-weight:700;color:var(--acc)}
details summary{cursor:pointer;color:var(--acc);font-size:13px}details a{display:inline-block;margin:3px 8px 3px 0;font-size:13px}
.note{font-size:12px;color:var(--warn)}
footer{color:var(--m);font-size:12px;padding:16px;text-align:center}
@media (max-width:820px){
 table,thead,tbody,tr,td{display:block;width:100%}thead{display:none}table{border:0;background:none}
 tr{background:#fff;border:1px solid var(--l);border-radius:10px;margin:0 0 10px;padding:6px 10px}
 tr.desc{background:#fff8d6}tr.desc td{background:none}tr.vuota{background:#fdecea}tr.vuota td{background:none}
 td{border:0;padding:3px 0;text-align:left!important;white-space:normal!important}
 td[data-l]::before{content:attr(data-l);display:block;font-size:11px;color:var(--m);text-transform:uppercase}
 td:first-child{display:none}td.pezzo{font-size:16px}.cards{grid-template-columns:1fr 1fr}.card .v{font-size:19px}
}
"""


def _cella_mercato(ris: RisultatoRiga, m: str) -> str:
    dm = ris.mercati.get(m)
    v = ris.valutazione
    if dm is None:
        return "–"
    if dm.errore and not dm.accettati:
        return '<span class="note">errore: {}</span>'.format(e(dm.errore[:80]))
    s = v.mercati.get(m) if v else None
    cond = v.stato if v else "funzionante"
    st = dm.stats.get(cond)
    righe = []
    if s:
        righe.append('<b>{}</b> <span class="piccolo">realizzabile</span>'.format(euro(s.rif_totale)))
        righe.append('<span class="piccolo">netto {} · {}</span>'.format(euro(s.netto), e(s.fonte)))
    else:
        righe.append("nessun dato")
    if st:
        righe.append('<span class="piccolo">annunci {}: {}–{}, mediana {}</span>'.format(
            st.n, euro(st.minimo), euro(st.massimo), euro(st.mediana)))
        trend = _freccia(st.mediana, dm.precedente.get(cond))
        if trend:
            righe.append('<span class="piccolo">{}</span>'.format(e(trend)))
    for altra in STATI:
        sa = dm.stats.get(altra)
        if altra != cond and sa:
            righe.append('<span class="piccolo">{}: mediana {} ({})</span>'.format(
                NOME_STATO[altra], euro(sa.mediana), sa.n))
    nv = sum(len(x) for x in dm.venduti.values())
    ni = sum(len(x) for x in dm.invenduti.values())
    if nv or ni:
        righe.append('<span class="piccolo">registrati: {} venduti, {} invenduti{}</span>'.format(
            nv, ni, " ({:.0f}% venduto)".format(nv / (nv + ni) * 100) if ni else ""))
    if dm.spariti_oggi:
        righe.append('<span class="piccolo">{} annunci spariti dall\'ultimo controllo</span>'.format(dm.spariti_oggi))
    return "<br>".join(righe)


def _dettagli_ricerca(ris: RisultatoRiga) -> str:
    parti = []
    for m in MERCATI:
        dm = ris.mercati.get(m)
        if not dm:
            continue
        scarti = riassumi_scarti(dm.scarti)
        txt = "{}: cercato «{}», {} annunci letti, {} tenuti".format(
            SIGLA_MERCATO[m], " | ".join(dm.query), dm.trovati, len(dm.accettati))
        if scarti:
            txt += "; scartati: " + ", ".join("{} {}".format(n, k) for k, n in scarti)
        parti.append(e(txt))
        for nota in dm.note:
            parti.append('<span class="note">{}: {}</span>'.format(SIGLA_MERCATO[m], e(nota)))
    return "<br>".join(parti)


def _scenari_html(v) -> str:
    """Confronto così com'è / revisionato per i pezzi revisionabili."""
    if not v.revisione or not v.cosi:
        return ""
    c, rv = v.cosi, v.revisione
    parti = []
    if c.stima:
        parti.append("così com'è: vale {}, netto {}, max {}".format(
            euro(c.stima.rif_totale), euro(c.netto_unit), euro(c.max_riga)))
    if rv.stima:
        parti.append("revisionato: vale {} − revisione {} = netto {}, max {}".format(
            euro(rv.stima.rif_totale), euro(rv.costo_revisione_unit), euro(rv.netto_unit), euro(rv.max_riga)))
    parti.append("<b>conviene {}</b>".format("revisionarlo" if v.scelto == "revisionato" else "venderlo così com'è"))
    return '<br><span class="piccolo">' + "<br>".join(parti) + "</span>"


def _riga_html(i: int, ris: RisultatoRiga) -> str:
    r, ric, v = ris.riga, ris.ricerca, ris.valutazione
    classi = []
    if not ric.codice:
        classi.append("desc")
    if v and v.blocco:
        classi.append("blocco")
    if not v or v.migliore is None:
        classi.append("vuota")
    titolo = e(codice_spaziato(ric.codice)) if ric.codice else e(ric.descrizione)
    sotto = e(ric.descrizione) if ric.codice and ric.descrizione else ("ricerca per descrizione" if not ric.codice else "")
    cond = v.stato if v else (ric.stato or r.condizione or "")
    info = '{} · {} · {} · {}'.format(e(NOME_STATO.get(cond, cond)), e(ric.unita),
                                     NOME_CLASSE.get(ric.classe, ric.classe), "x{}".format(r.quantita))
    pezzo = '<span class="pz">{}</span><br><span class="piccolo">{}</span><br><span class="piccolo">{}</span>'.format(
        titolo, sotto, info)

    if v and v.migliore:
        dove = '<span class="mk">{}</span>'.format(NOME_MERCATO[v.migliore])
        if v.diff_de_it_pct is not None:
            dove += '<br><span class="piccolo">DE {:+.0f}% rispetto a IT</span>'.format(v.diff_de_it_pct)
        s = v.stima
        dove += '<br><span class="piccolo">metti in vendita a {} + sped. {}{}</span>'.format(
            euro(s.prezzo_articolo), euro(s.costi["spedizione"]),
            " (da revisionato)" if v.scelto == "revisionato" else "")
        dove += _scenari_html(v)
        netto = euro(v.netto_unit)
        mx = "in blocco" if v.blocco else euro(v.max_riga)
        fid = '<span class="b {0}">{0}</span>'.format(v.fiducia)
    else:
        dove, netto, mx, fid = "–", "–", "–", '<span class="b nessuna">nessuna</span>'

    note = list(r.avvisi) + list(ric.avvisi) + (list(v.note) if v else [])
    if ris.errore:
        note.insert(0, "ERRORE: " + ris.errore)
    note_html = "".join('<div class="note">• {}</div>'.format(e(n)) for n in note)
    link = " ".join('<a href="{}" target="_blank" rel="noopener">{}</a>'.format(e(u), e(n))
                    for n, u in link_manuali(ric))
    det = ('<details><summary>verifica a mano</summary>{}<div class="piccolo" style="margin-top:6px">{}</div>'
           '</details>').format(link, _dettagli_ricerca(ris))
    return ('<tr class="{cl}"><td class="n" data-l="#">{i}</td><td class="pezzo" data-l="Pezzo">{pezzo}</td>'
            '<td data-l="eBay.de">{de}</td><td data-l="eBay.it">{it}</td><td data-l="Dove vendere">{dove}</td>'
            '<td class="n" data-l="Netto per pezzo">{netto}</td><td class="n" data-l="Massimo da pagare (riga)">{mx}</td>'
            '<td data-l="Fiducia">{fid}</td><td data-l="Note e link">{note}{det}</td></tr>').format(
        cl=" ".join(classi), i=i, pezzo=pezzo, de=_cella_mercato(ris, "EBAY_DE"), it=_cella_mercato(ris, "EBAY_IT"),
        dove=dove, netto=netto, mx=mx, fid=fid, note=note_html, det=det)


def scrivi_html(percorso: str, risultati: List[RisultatoRiga], riep: Riepilogo, cfg, info: dict) -> None:
    regime = cfg.regime_iva
    roi = cfg.f("vendita", "roi_obiettivo_pct")
    carte = [
        ("Massimo da pagare", euro(riep.massimo), "rendimento minimo {:.0f}% già compreso".format(roi), True),
        ("Offerta d'apertura", euro(riep.offerta_apertura), "{:.0f}% del massimo".format(
            cfg.f("vendita", "offerta_apertura_pct")), False),
        ("Utile atteso", euro(riep.utile_all_apertura), "se paghi l'offerta d'apertura", False),
        ("Valore di mercato", euro(riep.valore_mercato), "prezzi realizzabili, sped. incl.", False),
        ("Netto atteso", euro(riep.netto_atteso), "dopo costi e invenduto, prima dell'IVA", False),
        ("Pezzi", "{} in {} righe".format(riep.pezzi, riep.righe), "meglio su eBay.de {} · eBay.it {}".format(
            riep.per_mercato.get("EBAY_DE", 0), riep.per_mercato.get("EBAY_IT", 0)), False),
    ]
    h = ['<!DOCTYPE html><html lang="it"><head><meta charset="utf-8">',
         '<meta name="viewport" content="width=device-width, initial-scale=1">',
         '<title>Boxer Stock – valutazione lotto</title><style>{}</style></head><body>'.format(CSS),
         '<header><h1>Valutazione lotto ricambi BMW boxer{}</h1><p>{} · file: {} · {}</p></header><main>'.format(
             '<span class="demo">DEMO – dati finti</span>' if info.get("demo") else "",
             e(info.get("data", "")), e(info.get("file", "")), e(info.get("fonte", "")))]
    if riep.prezzo_richiesto is not None:
        diff = riep.prezzo_richiesto - riep.massimo
        carte.insert(2, ("Prezzo richiesto", euro(riep.prezzo_richiesto),
                         "{} {} il massimo · utile {} ({:.0f}%)".format(
                             euro(abs(diff)), "SOPRA" if diff > 0 else "sotto", euro(riep.utile_al_richiesto),
                             riep.rendimento_al_richiesto_pct), False))
    h.append('<div class="cards">')
    for t, v, s, big in carte:
        h.append('<div class="card{}"><div class="t">{}</div><div class="v">{}</div><div class="s">{}</div></div>'.format(
            " big" if big else "", e(t), e(v), e(s)))
    h.append("</div>")

    avvisi = list(info.get("avvisi", []))
    if riep.in_blocco:
        avvisi.append("{} righe valgono troppo poco per un'inserzione singola: vendile in blocco "
                      "(non contate nel massimo).".format(riep.in_blocco))
    if riep.senza_prezzo:
        avvisi.append("{} righe senza alcun prezzo: verificale con i link prima di fare l'offerta.".format(riep.senza_prezzo))
    if riep.fiducia_bassa:
        avvisi.append("{} righe con pochi dati (fiducia bassa): apri i link dei venduti.".format(riep.fiducia_bassa))
    if info.get("errori"):
        h.append('<div class="box err"><h2>Problemi</h2><ul>{}</ul></div>'.format(
            "".join("<li>{}</li>".format(e(x)) for x in info["errori"])))
    if avvisi:
        h.append('<div class="box avv"><h2>Da sapere</h2><ul>{}</ul></div>'.format(
            "".join("<li>{}</li>".format(e(x)) for x in avvisi)))

    h.append('<table><thead><tr><th>#</th><th>Pezzo</th><th>eBay.de</th><th>eBay.it</th><th>Dove vendere</th>'
             '<th>Netto/pezzo</th><th>Max riga</th><th>Fiducia</th><th>Note e link</th></tr></thead><tbody>')
    ordinati = sorted(enumerate(risultati, 1),
                      key=lambda ir: -(ir[1].valutazione.max_riga if ir[1].valutazione else 0))
    for i, ris in ordinati:
        h.append(_riga_html(i, ris))
    h.append("</tbody></table>")

    h.append('<div class="box"><h2>Come è calcolato</h2><ul>'
             '<li><b>Prezzo realizzabile</b>: quanto paga l\'acquirente, spedizione compresa. Fonte, dalla più affidabile: '
             'tuoi venduti (venduti.csv) → annunci spariti tra due controlli → annunci attivi × {fv:.2f}. '
             'Ogni stato (nuovo, revisionato, funzionante, da revisionare) ha prezzi suoi; se i venduti non dicono lo '
             'stato, il da revisionare vale il {qd:.0f}° percentile, il funzionante la mediana, il revisionato il '
             '{qr:.0f}° percentile.</li>'
             '<li><b>Revisione</b>: per i pezzi revisionabili si confronta il valore così com\'è con il valore da '
             'revisionato meno ricambi e ore (tariffa {tar:.0f} €/h) e si tiene il più conveniente.</li>'
             '<li><b>Netto per pezzo</b>: prezzo realizzabile − spedizione reale dall\'Italia − imballo − commissioni eBay '
             '({prof}) − resi {resi:.0f}% − tempo ({min:.0f} min a {ora:.0f} €/h).</li>'
             '<li><b>Massimo da pagare</b>: considera che si vende l\'{qv:.0f}% dei pezzi (meno se i dati sono pochi o i pezzi '
             'uguali sono tanti), IVA in regime «{reg}», costi fissi del lotto {fissi}, e lascia almeno il {roi:.0f}% di '
             'rendimento sul prezzo pagato.</li>'
             '<li>Righe gialle: cercate per descrizione (meno precise). Righe grigie: da vendere in blocco.</li>'
             '<li>Annunci all\'asta esclusi; una coppia si confronta solo con coppie e un pezzo singolo solo con singoli; '
             'doppioni e stesso annuncio su .de e .it contati una volta.</li>'
             '</ul><p class="piccolo">Stime, non garanzie. Le regole fiscali (regime del margine, IVA, forfettario) vanno '
             'verificate con il commercialista. IVA stimata al prezzo massimo: {iva}.</p></div>'.format(
                 fv=cfg.f("vendita", "fattore_prezzo_venduto"), prof=cfg.profilo,
                 qd=cfg.f("stati", "quantile_da_revisionare"), qr=cfg.f("stati", "quantile_revisionato"),
                 tar=cfg.f("revisione", "tariffa_oraria"),
                 resi=cfg.f("vendita", "resi_pct"), min=cfg.f("vendita", "minuti_per_pezzo"),
                 ora=cfg.f("vendita", "costo_orario"), qv=cfg.f("vendita", "quota_vendita") * 100, reg=regime,
                 fissi=euro(riep.costi_fissi), roi=roi, iva=euro(riep.iva_al_massimo)))
    h.append('</main><footer>Boxer Stock {} · dati eBay dalla Browse API ufficiale (annunci attivi) · '
             'nessuno scraping</footer></body></html>'.format(VERSIONE))
    with open(percorso, "w", encoding="utf-8") as fh:
        fh.write("\n".join(h))


def _num(v: Optional[float]) -> str:
    return "" if v is None else "{:.2f}".format(v).replace(".", ",")


def scrivi_csv(percorso: str, risultati: List[RisultatoRiga]) -> None:
    intest = ["riga", "codice", "descrizione", "quantita", "stato", "unita", "classe"]
    for m in ("DE", "IT"):
        intest += [m + "_annunci", m + "_mediana_annunci", m + "_prezzo_realizzabile", m + "_netto", m + "_fonte"]
    intest += ["mercato_migliore", "diff_DE_su_IT_pct", "netto_pezzo", "fiducia", "max_riga", "in_blocco",
               "scenario", "max_cosi_com_e", "valore_revisionato", "costo_revisione", "netto_revisionato",
               "max_revisionato", "note"]
    with open(percorso, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(intest)
        for ris in risultati:
            r, ric, v = ris.riga, ris.ricerca, ris.valutazione
            cond = v.stato if v else (ric.stato or r.condizione)
            riga = [r.numero, ric.codice, ric.descrizione, r.quantita, cond, ric.unita, ric.classe]
            for m in MERCATI:
                dm = ris.mercati.get(m)
                st = dm.stats.get(cond) if dm else None
                s = v.mercati.get(m) if v else None
                riga += [st.n if st else 0, _num(st.mediana if st else None), _num(s.rif_totale if s else None),
                         _num(s.netto if s else None), s.fonte if s else ""]
            riga += [SIGLA_MERCATO.get(v.migliore, "") if v and v.migliore else "",
                     _num(v.diff_de_it_pct) if v else "", _num(v.netto_unit if v and v.migliore else None),
                     v.fiducia if v else "nessuna", _num(v.max_riga if v else None),
                     "si" if v and v.blocco else "no"]
            rv = v.revisione if v else None
            riga += [("revisionato" if v.scelto == "revisionato" else "cosi") if v and v.migliore else "",
                     _num(v.cosi.max_riga if v and v.cosi and v.cosi.migliore else None),
                     _num(rv.stima.rif_totale if rv and rv.stima else None),
                     _num(rv.costo_revisione_unit if rv else None),
                     _num(rv.netto_unit if rv and rv.stima else None),
                     _num(rv.max_riga if rv and rv.stima else None),
                     " | ".join(list(r.avvisi) + list(ric.avvisi) + (list(v.note) if v else []))]
            w.writerow(riga)
