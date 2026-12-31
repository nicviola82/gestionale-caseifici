# ============================================================
# PAGINA: CONTROLLI GIORNALIERI (per le schede di autocontrollo)
# Pensata per il CELLULARE: una sola colonna, scelte C / NC con un tocco.
# I valori inseriti qui compilano poi le schede del manuale (pagina "Schede Autocontrollo"):
# pulizia e pre-operativa, temperatura refrigeranti, salamoia, controllo latte al ritiro.
# Nessun valore viene inventato dal programma: il pulsante "Tutto conforme" segna C solo
# sulle voci ancora non compilate e SOLO per il giorno che stai guardando.
# ============================================================
import datetime as _dt
from zoneinfo import ZoneInfo

import streamlit as st

from auth import login_form, logout_button
from db import get_client
from schede_autocontrollo import (AREE_PULIZIA, CHIAVI_SALAMOIA, VERIFICHE_PERIODICHE,
                                  carica_controlli_giorno, salva_controlli)
from ui_helpers import mostra_header_caseificio

st.set_page_config(page_title="Controlli giornalieri", layout="centered", initial_sidebar_state="collapsed")
if not login_form():
    st.stop()
logout_button()
client = get_client()

st.title("✅ Controlli del giorno")
mostra_header_caseificio()

caseificio_id = st.session_state.get("caseificio_id")
if not caseificio_id:
    st.info("Seleziona prima il caseificio dalla pagina principale (Seleziona Caseificio).")
    st.stop()

try:
    oggi = _dt.datetime.now(ZoneInfo("Europe/Rome")).date()
except Exception:
    oggi = _dt.date.today()

data = st.date_input("Giorno", value=oggi, format="DD/MM/YYYY")
salvati = carica_controlli_giorno(client, caseificio_id, data)
sfx = str(data)

refrigeranti = (client.table("refrigeranti").select("*").eq("caseificio_id", caseificio_id)
                .eq("attivo", True).order("codice").execute().data)

conferimenti = []
conferitori = client.table("conferitori").select("id, ragione_sociale").eq("caseificio_id", caseificio_id).execute().data
per_id = {c["id"]: c for c in conferitori}
if per_id:
    conferimenti = [r for r in client.table("conferimenti").select("conferitore_id, kg")
                    .in_("conferitore_id", list(per_id)).eq("data", str(data)).execute().data
                    if float(r["kg"] or 0) > 0]
temp_ddt = {}
try:
    for d in client.table("ddt_ritiri").select("conferitore_id, temperatura").eq("caseificio_id", caseificio_id).eq("data", str(data)).execute().data:
        if d.get("temperatura"):
            temp_ddt.setdefault(d["conferitore_id"], d["temperatura"])
except Exception:
    pass

SCELTE = ["—", "C", "NC"]


def scelta(etichetta, chiave):
    """Radio C/NC con tre stati: — (non compilato), C, NC."""
    attuale = salvati.get(chiave)
    idx = SCELTE.index(attuale) if attuale in SCELTE else 0
    return st.radio(etichetta, SCELTE, index=idx, horizontal=True, key=f"{chiave}_{sfx}")


def testo(etichetta, chiave, valore_default=""):
    return st.text_input(etichetta, value=salvati.get(chiave, valore_default) or "", key=f"{chiave}_{sfx}")


with st.form(f"controlli_{sfx}"):
    valori = {}
    st.subheader("Pulizia e sanificazione")
    for chiave, etichetta in AREE_PULIZIA:
        valori[chiave] = scelta(etichetta, chiave)

    with st.expander("Verifiche settimanali / mensili (solo nel giorno in cui le fai)"):
        for chiave, etichetta in VERIFICHE_PERIODICHE:
            valori[chiave] = scelta(etichetta, chiave)

    if refrigeranti:
        st.subheader("Temperatura refrigeranti")
        for fr in refrigeranti:
            valori[f"temp:r{fr['id']}"] = scelta(fr.get("nome") or fr["codice"], f"temp:r{fr['id']}")
    else:
        st.caption("Nessun refrigerante inserito: aggiungilo in Impostazioni Fisse per compilare la scheda temperature.")

    st.subheader("Salamoia e liquido di governo")
    for chiave, etichetta in CHIAVI_SALAMOIA:
        valori[chiave] = testo(etichetta, chiave)

    if conferimenti:
        st.subheader("Controllo del latte al ritiro")
        for r in conferimenti:
            cid = r["conferitore_id"]
            st.markdown(f"**{per_id[cid]['ragione_sociale']}** — {float(r['kg']):g} kg")
            valori[f"latte:c{cid}:acidita"] = testo("Acidità (°SH/50 ml)", f"latte:c{cid}:acidita")
            valori[f"latte:c{cid}:pulizia"] = scelta("Controllo visivo pulizia", f"latte:c{cid}:pulizia")
            valori[f"latte:c{cid}:temp"] = testo("Temperatura (°C)", f"latte:c{cid}:temp", temp_ddt.get(cid, ""))
    else:
        st.caption("Nessun latte ritirato in questo giorno (i ritiri compaiono qui dopo aver creato il DDT o inserito i conferimenti).")

    col1, col2 = st.columns(2)
    salva = col1.form_submit_button("💾 Salva", type="primary", width="stretch")
    tutto_ok = col2.form_submit_button("✅ Tutto conforme", width="stretch")

if salva or tutto_ok:
    da_salvare = {}
    for chiave, v in valori.items():
        if v == "—":
            v = None
        # "Tutto conforme": C solo sulle voci C/NC non ancora compilate di pulizia giornaliera,
        # refrigeranti e pulizia visiva del latte (non tocca verifiche periodiche ne' valori numerici)
        if tutto_ok and v is None:
            giornaliera = chiave in [k for k, _ in AREE_PULIZIA] or chiave.startswith("temp:") or chiave.endswith(":pulizia")
            if giornaliera:
                v = "C"
        da_salvare[chiave] = v
    salva_controlli(client, caseificio_id, data, da_salvare)
    st.success(f"Controlli del {data.strftime('%d/%m/%Y')} salvati.")
    st.rerun()

st.divider()
with st.expander("Recupera più giorni: segna C su giorni senza dati"):
    st.caption("Per i giorni in cui i controlli di pulizia e temperatura sono stati realmente eseguiti ma non ancora registrati. "
               "Mette C sulle voci giornaliere vuote (pulizia e refrigeranti), senza toccare quelle già compilate.")
    c1, c2 = st.columns(2)
    dal = c1.date_input("Dal", value=data.replace(day=1), format="DD/MM/YYYY", key="rec_dal")
    al = c2.date_input("Al", value=data, format="DD/MM/YYYY", key="rec_al")
    solo_lavorativi = st.checkbox("Escludi le domeniche", value=True)
    if st.button("Segna C nei giorni selezionati"):
        if al < dal or (al - dal).days > 62:
            st.error("Periodo non valido (massimo 62 giorni).")
        else:
            chiavi = [k for k, _ in AREE_PULIZIA] + [f"temp:r{fr['id']}" for fr in refrigeranti]
            esistenti = client.table("controlli_giornalieri").select("data, chiave").eq("caseificio_id", caseificio_id) \
                .gte("data", str(dal)).lte("data", str(al)).execute().data
            gia = {(e["data"], e["chiave"]) for e in esistenti}
            nuovi = []
            g = dal
            while g <= al:
                if not (solo_lavorativi and g.weekday() == 6):
                    nuovi += [{"caseificio_id": caseificio_id, "data": str(g), "chiave": k, "valore": "C"}
                              for k in chiavi if (str(g), k) not in gia]
                g += _dt.timedelta(days=1)
            if nuovi:
                client.table("controlli_giornalieri").upsert(nuovi, on_conflict="caseificio_id,data,chiave").execute()
            st.success(f"Aggiunte {len(nuovi)} voci conformi.")
