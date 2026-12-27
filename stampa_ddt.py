# ============================================================
# MODULO: DDT DI RITIRO LATTE
# Modello fedele al "Documento di accompagnamento del latte bufalino"
# fornito dall'utente (D.L. 91/2014 art. 4, D.P.R. 472/1996, D.P.R. 696/1996), formato A4.
#
# - registra il ritiro e AGGIORNA in automatico anche i conferimenti del giorno
#   (kg + n. DDT): Dati Inseriti e fogli tr/MBC/RBC si compilano da soli;
# - NUMERO DDT = giorno dell'anno (dal modello: n. 245 = 1/9/2024, n. 246 = 2/9/2024).
#   Un secondo DDT dello stesso conferitore nello stesso giorno diventa "245/2";
# - se nello stesso giorno ci sono piu' ritiri dallo stesso conferitore, i kg si sommano
#   nel conferimento e i numeri DDT si elencano separati da virgola.
# Refusi del modello originale corretti (DESCRZIONE, conseganta, Caseficio, operatiova, conune).
# ============================================================
import datetime as _dt
import io

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

TIPI_LATTE_DDT = {
    "bufala_dop": "Latte di bufala MBC (DOP)",
    "bufala": "Latte di bufala",
    "vaccino": "Latte vaccino",
    "semilavorato_bufala": "Cagliata di bufala",
    "semilavorato_vaccino": "Cagliata vaccina",
}
A_MEZZO = {"cessionario": "Cessionario (caseificio)", "cedente": "Cedente (allevatore)", "vettore": "Vettore"}


def etichetta_ddt(ddt):
    sub = int(ddt.get("sub") or 1)
    return str(ddt["numero"]) if sub == 1 else f"{ddt['numero']}/{sub}"


def _togli_token(testo, token):
    parti = [p.strip() for p in (testo or "").split(",") if p.strip() and p.strip() != token]
    return ", ".join(parti)


def registra_ritiro(client, caseificio_id, conferitore_id, data, tipo_latte, kg, ora="", targa="",
                    autista="", note="", temperatura="", a_mezzo="cessionario"):
    """Crea il DDT e aggiorna il conferimento del giorno. Ritorna il record DDT."""
    numero = data.timetuple().tm_yday  # giorno dell'anno, come nel modello
    ddt = None
    for tentativo in range(3):  # ritenta se due persone creano lo stesso DDT nello stesso istante
        esistenti = (client.table("ddt_ritiri").select("sub")
                     .eq("conferitore_id", conferitore_id).eq("data", str(data)).execute().data)
        sub = max([int(e["sub"] or 1) for e in esistenti], default=0) + 1
        try:
            ddt = client.table("ddt_ritiri").insert({
                "caseificio_id": caseificio_id, "conferitore_id": conferitore_id, "anno": data.year,
                "numero": numero, "sub": sub, "data": str(data), "tipo_latte": tipo_latte, "kg": float(kg),
                "ora": ora or None, "targa": targa or None, "autista": autista or None, "note": note or None,
                "temperatura": temperatura or None, "a_mezzo": a_mezzo or "cessionario",
            }).execute().data[0]
            break
        except Exception:
            if tentativo == 2:
                raise
    esistente = (client.table("conferimenti").select("*")
                 .eq("conferitore_id", conferitore_id).eq("data", str(data)).execute().data)
    kg_prec = float(esistente[0]["kg"] or 0) if esistente else 0.0
    ddt_prec = (esistente[0].get("ddt") or "") if esistente else ""
    token = etichetta_ddt(ddt)
    client.table("conferimenti").upsert({
        "conferitore_id": conferitore_id, "data": str(data),
        "kg": kg_prec + float(kg),
        "ddt": f"{ddt_prec}, {token}" if ddt_prec else token,
    }, on_conflict="conferitore_id,data").execute()
    return ddt


def annulla_ritiro(client, ddt):
    """Elimina il DDT e toglie i suoi kg/numero dal conferimento del giorno."""
    esistente = (client.table("conferimenti").select("*")
                 .eq("conferitore_id", ddt["conferitore_id"]).eq("data", str(ddt["data"])).execute().data)
    if esistente:
        client.table("conferimenti").upsert({
            "conferitore_id": ddt["conferitore_id"], "data": str(ddt["data"]),
            "kg": max(0.0, float(esistente[0]["kg"] or 0) - float(ddt["kg"])),
            "ddt": _togli_token(esistente[0].get("ddt"), etichetta_ddt(ddt)),
        }, on_conflict="conferitore_id,data").execute()
    client.table("ddt_ritiri").delete().eq("id", ddt["id"]).execute()


# ------------------------------------------------------------
# PDF - modello A4
# ------------------------------------------------------------
NERO = colors.black
GRIGIO = colors.HexColor("#555555")
_st = getSampleStyleSheet()


def P(**k):
    return ParagraphStyle("x", parent=_st["Normal"], **k)


S_MIN = P(fontSize=7.5, leading=9.5, textColor=NERO)
S_ETI = P(fontSize=7, leading=8.5, textColor=GRIGIO)
S_VAL = P(fontName="Helvetica-Bold", fontSize=10.5, leading=13)
S_VALP = P(fontName="Helvetica-Bold", fontSize=9.5, leading=12)
S_TIT = P(fontName="Helvetica-Bold", fontSize=13, leading=16, alignment=2)
S_SOTT = P(fontSize=7.5, leading=9.5, alignment=2)
S_NUM = P(fontName="Helvetica-Bold", fontSize=11, leading=14)
S_TIMBRO = P(fontName="Helvetica-Bold", fontSize=8.5, leading=11, alignment=1)
S_BOXTIT = P(fontSize=7.5, leading=9)
S_MEZZO = P(fontSize=6.8, leading=9)

L, R = 10.9 * cm, 7.0 * cm  # larghezza colonna sinistra / destra (totale 17,9 cm)


def _fmt(d):
    return d.strftime("%d/%m/%y")


def _x(flag):
    return "__X__" if flag else "_____"


def _anagrafica_righe(a):
    sede = a.get("sede_operativa") or a.get("sede_legale") or ""
    righe = [(a.get("ragione_sociale") or "").upper(), sede.upper()]
    if a.get("piva"):
        righe.append(f"P.IVA {a['piva']}")
    return righe


def genera_ddt_pdf_bytes(caseificio, conferitore, ddt):
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=1.55 * cm, rightMargin=1.55 * cm,
                            topMargin=1.3 * cm, bottomMargin=1.3 * cm, title=f"DDT {etichetta_ddt(ddt)}")
    data = ddt["data"] if isinstance(ddt["data"], _dt.date) else _dt.date.fromisoformat(str(ddt["data"]))
    tipo = ddt["tipo_latte"]
    a_mezzo = ddt.get("a_mezzo") or "cessionario"
    num = etichetta_ddt(ddt)
    qta = f"{float(ddt['kg']):g}".replace(".", ",")
    ora = ddt.get("ora") or ""
    temperatura = (ddt.get("temperatura") or "").strip()
    if temperatura and not temperatura.upper().endswith("C"):
        temperatura = f"{temperatura}°C"

    genere = "bufalino" if tipo in ("bufala", "bufala_dop", "semilavorato_bufala") else "vaccino"
    nome_allev = conferitore.get("ragione_sociale") or ""
    sede_allev = conferitore.get("sede_operativa") or conferitore.get("sede_legale") or ""
    nome_cas = caseificio.get("ragione_sociale") or ""
    sede_leg_cas = caseificio.get("sede_legale") or caseificio.get("sede_operativa") or ""
    sede_op_cas = caseificio.get("sede_operativa") or caseificio.get("sede_legale") or ""

    # chi trasporta (trasportatore) in base a "a mezzo"
    if a_mezzo == "cedente":
        trasp_nome, trasp_ind, trasp_cf, trasp_stamp = nome_allev, sede_allev, conferitore.get("piva"), _anagrafica_righe(conferitore)
    elif a_mezzo == "vettore":
        trasp_nome, trasp_ind, trasp_cf, trasp_stamp = (ddt.get("autista") or ""), "", "", [(ddt.get("autista") or "").upper()]
    else:
        trasp_nome, trasp_ind, trasp_cf, trasp_stamp = nome_cas, sede_leg_cas, caseificio.get("piva"), _anagrafica_righe(caseificio)

    def blocco_timbro(titolo, ruolo, righe_t):
        return [Paragraph(titolo + (f"<br/><font size=7>{ruolo}</font>" if ruolo else ""), S_BOXTIT),
                Spacer(1, 3), Paragraph("<br/>".join(r for r in righe_t if r), S_TIMBRO)]

    righe = []

    def R_(sx, dx=""):
        righe.append([sx, dx])
        return len(righe) - 1

    # --- intestazione ---
    R_(Paragraph("<b>Ministero delle Politiche Agricole e forestali</b>", S_MIN), Paragraph("DOCUMENTO DI TRASPORTO", S_TIT))
    R_(Paragraph("Applicazione delle Disposizioni di cui all'art. 4 del Decreto legge 24 giugno 2014, n. 91", S_MIN),
       Paragraph("(D.d.t.) D.P.R. 472 del 14.08.1996 - D.P.R. 696 del 21.12.1996", S_SOTT))
    R_(Paragraph(f"Documento di accompagnamento del latte {genere} n. <b>{num}</b> DEL <b>{data.strftime('%d/%m/%Y')}</b>", S_MIN),
       Paragraph(f"N. <b>{num}</b> del <b>{_fmt(data)}</b>", S_NUM))
    i_cod = R_(Paragraph(f"Codice Aziendale: <b>{conferitore.get('codice_stalla') or ''}</b>", S_MIN),
               Paragraph(f"a mezzo: {_x(a_mezzo == 'vettore')} Vettore &nbsp;{_x(a_mezzo == 'cedente')} Cedente &nbsp;{_x(a_mezzo == 'cessionario')} cessionario", S_MEZZO))

    # --- allevatore ---
    i_all = R_([Paragraph("Allevatore", S_MIN), Paragraph(nome_allev.upper(), S_VAL), Paragraph("Nome/denominazione/Ragione sociale", S_ETI)])
    R_([Paragraph("C.fiscale/P. iva :", S_MIN), Paragraph(conferitore.get("piva") or "&nbsp;", S_VALP)])
    i_all_fine = R_([Paragraph("Sede operativa", S_MIN), Paragraph(sede_allev, S_VALP),
                     Paragraph("via/località &nbsp;&nbsp; n° &nbsp;&nbsp; comune &nbsp;&nbsp; provincia", S_ETI)])
    righe[i_all][1] = blocco_timbro("Allevatore (timbro e firma)", "cedente", _anagrafica_righe(conferitore))

    # --- trasportatore ---
    i_tr = R_([Paragraph("Trasportatore", S_MIN), Paragraph(trasp_nome.upper(), S_VAL), Paragraph("Nome/denominazione/Ragione sociale", S_ETI)])
    R_([Paragraph("Indirizzo :", S_MIN), Paragraph(trasp_ind, S_VALP), Paragraph("via/località &nbsp;&nbsp; n° &nbsp;&nbsp; comune &nbsp;&nbsp; provincia", S_ETI)])
    R_([Paragraph(f"identificativo fiscale &nbsp; <b>{trasp_cf or ''}</b> &nbsp;&nbsp;&nbsp;&nbsp;&nbsp; targa automezzo &nbsp; <b>{ddt.get('targa') or ''}</b>", S_MIN)])
    i_tr_fine = R_([Paragraph(f"data inizio trasporto &nbsp; <b>{_fmt(data)}</b> &nbsp;&nbsp;&nbsp;&nbsp;&nbsp; Ora del ritiro &nbsp; <b>{ora}</b>", S_MIN)])
    righe[i_tr][1] = blocco_timbro("Trasportatore (timbro e firma)", "", trasp_stamp)

    # --- ditta acquirente ---
    i_acq = R_([Paragraph("Ditta Acquirente", S_MIN), Paragraph(nome_cas.upper(), S_VAL), Paragraph("Nome/denominazione/Ragione sociale", S_ETI)])
    R_([Paragraph("sede legale", S_MIN), Paragraph(sede_leg_cas, S_VALP), Paragraph("via/località &nbsp;&nbsp; n° &nbsp;&nbsp; comune &nbsp;&nbsp; provincia", S_ETI)])
    R_([Paragraph("sede operativa", S_MIN), Paragraph(sede_op_cas, S_VALP), Paragraph("via/località &nbsp;&nbsp; n° &nbsp;&nbsp; comune &nbsp;&nbsp; provincia", S_ETI)])
    R_([Paragraph("Albo Reg.le n.", S_MIN)])
    R_([Paragraph(f"identificativo fiscale &nbsp; <b>{caseificio.get('piva') or ''}</b>", S_MIN)])
    i_acq_fine = R_([Paragraph(f"Data di arrivo &nbsp; <b>{_fmt(data)}</b>", S_MIN)])
    righe[i_acq][1] = blocco_timbro("Ditta Acquirente (timbro e firma)", "cessionario", _anagrafica_righe(caseificio))
    i_dest = R_([Paragraph("&nbsp;", S_MIN)], Paragraph("Destinatario se diverso dal cessionario", S_MIN))

    def interna(elementi):
        """Riga con piu' elementi: etichetta a sinistra, valore (e didascalia) a destra."""
        if len(elementi) == 1:
            return elementi[0]
        t_in = Table([[elementi[0], [elementi[1]] + elementi[2:]]], colWidths=[2.9 * cm, L - 3.1 * cm])
        t_in.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                  ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0),
                                  ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
        return t_in

    dati = [[interna(sx) if isinstance(sx, list) else sx, dx] for sx, dx in righe]
    t = Table(dati, colWidths=[L, R])
    base = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOX", (0, 0), (-1, -1), 0.8, NERO),
            ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ("LINEAFTER", (0, 0), (0, -1), 0.8, NERO)]
    for i in (2, i_cod, i_all_fine, i_tr_fine, i_dest):
        base.append(("LINEBELOW", (0, i), (-1, i), 0.8, NERO))
    base += [("SPAN", (1, i_all), (1, i_all_fine)), ("SPAN", (1, i_tr), (1, i_tr_fine)), ("SPAN", (1, i_acq), (1, i_acq_fine)),
             ("LINEBELOW", (1, i_all_fine), (1, i_all_fine), 0.8, NERO),
             ("LINEBELOW", (1, i_tr_fine), (1, i_tr_fine), 0.8, NERO),
             ("LINEBELOW", (1, i_acq_fine), (1, i_acq_fine), 0.8, NERO)]
    t.setStyle(TableStyle(base))
    el = [t, Spacer(1, 4)]

    # --- descrizione del bene ---
    is_bufala = tipo == "bufala"
    is_dop = tipo == "bufala_dop"
    altro = tipo in ("vaccino", "semilavorato_bufala", "semilavorato_vaccino")
    desc = [
        [Paragraph("<b>DESCRIZIONE DEL BENE</b>", S_MIN), Paragraph("<b>Q.tà consegnata</b>", S_MIN), ""],
        [Paragraph(f"[{'X' if is_bufala else '&nbsp;&nbsp;'}] &nbsp;<b>Latte di Bufala</b>", S_MIN), Paragraph("Kg", S_MIN),
         Paragraph(qta if is_bufala else "", S_VAL)],
        [Paragraph(f"[{'X' if is_dop else '&nbsp;&nbsp;'}] &nbsp;<b>LATTE di Bufala \"idoneo a Mozzarella di Bufala Campana D.O.P.\"</b>", S_MIN),
         Paragraph("Kg", S_MIN), Paragraph(qta if is_dop else "", S_VAL)],
        [Paragraph(f"temperatura al ritiro &nbsp; <b>{temperatura}</b> &nbsp;&nbsp;&nbsp;&nbsp;&nbsp; varie: <b>{ddt.get('note') or ''}</b>", S_MIN), "", ""],
        [Paragraph(f"ALTRO &nbsp; <b>{TIPI_LATTE_DDT.get(tipo, '') if altro else ''}</b>", S_MIN),
         Paragraph("KG", S_MIN), Paragraph(qta if altro else "", S_VAL)],
    ]
    d = Table(desc, colWidths=[L + 0.5 * cm, 1.4 * cm, R - 0.5 * cm - 1.4 * cm],
              rowHeights=[0.62 * cm, 0.8 * cm, 0.8 * cm, 0.75 * cm, 0.8 * cm])
    d.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.8, NERO), ("LINEBELOW", (0, 0), (-1, 0), 0.8, NERO),
                           ("LINEAFTER", (0, 0), (0, -1), 0.8, NERO), ("SPAN", (1, 0), (2, 0)),
                           ("SPAN", (0, 3), (2, 3)), ("LINEBELOW", (0, 2), (-1, 2), 0.4, GRIGIO),
                           ("LINEBELOW", (0, 3), (-1, 3), 0.4, GRIGIO),
                           ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 5)]))
    el.append(d)
    doc.build(el)
    return buf.getvalue()
