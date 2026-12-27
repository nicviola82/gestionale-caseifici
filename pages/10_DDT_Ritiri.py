# ============================================================
# PAGINA: DDT RITIRI (latte ritirato alla stalla)
# Pensata soprattutto per il CELLULARE: pochi campi grandi, in un'unica
# colonna. Si sceglie il conferitore, si scrivono i kg, si preme "Crea DDT":
#   - il numero DDT (= giorno dell'anno, come nel modello), la data, i dati del
#     conferitore e del caseificio si compilano da soli nel PDF (formato A4);
#   - i kg e il numero DDT finiscono in automatico anche nei conferimenti
#     del giorno (pagina Dati Inseriti, fogli tr/MBC/RBC): niente doppio inserimento.
# I conferitori usati piu' di recente compaiono in cima alla lista.
# ============================================================
import datetime as _dt
from zoneinfo import ZoneInfo

import streamlit as st

from auth import is_owner, login_form, logout_button
from db import get_client
from periodi import attivo_alla_data
from stampa_ddt import (A_MEZZO, TIPI_LATTE_DDT, annulla_ritiro, etichetta_ddt,
                        genera_ddt_pdf_bytes, registra_ritiro)
from ui_helpers import mostra_header_caseificio

st.set_page_config(page_title="DDT Ritiri", layout="centered", initial_sidebar_state="collapsed")
if not login_form():
    st.stop()
logout_button()
client = get_client()

st.title("🚚 DDT ritiro latte")
mostra_header_caseificio()

caseificio_id = st.session_state.get("caseificio_id")
if not caseificio_id:
    st.info("Seleziona prima il caseificio dalla pagina principale (Seleziona Caseificio).")
    st.stop()

caseificio = client.table("caseifici").select("*").eq("id", caseificio_id).single().execute().data
try:
    ora_italia = _dt.datetime.now(ZoneInfo("Europe/Rome"))
except Exception:  # database fusi orari non disponibile sul server: si usa l'ora del server
    ora_italia = _dt.datetime.now()

# ------------------------------------------------------------
# Conferitori: tutti (per i PDF) e quelli attivi nel giorno scelto (per la lista)
# ------------------------------------------------------------
tutti = (
    client.table("conferitori")
    .select("*, conferitori_tipi_latte(tipo_latte)")
    .eq("caseificio_id", caseificio_id)
    .order("ordine")
    .execute()
    .data
)
per_id = {c["id"]: c for c in tutti}

data_ritiro = st.date_input("Data del ritiro", value=ora_italia.date(), format="DD/MM/YYYY")

attivi = [c for c in tutti if attivo_alla_data(c, data_ritiro)
          and any(t["tipo_latte"] in TIPI_LATTE_DDT for t in c.get("conferitori_tipi_latte", []))]

if not attivi:
    st.warning("Nessun conferitore attivo con un tipo di latte valido. Aggiungilo dalla pagina Conferitori.")
    st.stop()

# i piu' usati di recente in cima: scelta del conferitore con 2 tocchi
recenti = (
    client.table("ddt_ritiri").select("conferitore_id")
    .eq("caseificio_id", caseificio_id).order("created_at", desc=True).limit(40).execute().data
)
ordine_recenti = []
for r in recenti:
    if r["conferitore_id"] not in ordine_recenti:
        ordine_recenti.append(r["conferitore_id"])
attivi.sort(key=lambda c: (ordine_recenti.index(c["id"]) if c["id"] in ordine_recenti else 999, c.get("ordine") or 0))


def nome_conf(c):
    sigla = f"{c['codice_abbreviativo']} — " if c.get("codice_abbreviativo") else ""
    return f"{sigla}{c['ragione_sociale']}"


conf_scelto = st.selectbox("Conferitore", attivi, format_func=nome_conf,
                           help="Tocca e scrivi poche lettere per cercarlo")

tipi_validi = [t["tipo_latte"] for t in conf_scelto.get("conferitori_tipi_latte", []) if t["tipo_latte"] in TIPI_LATTE_DDT]
if len(tipi_validi) == 1:
    tipo_latte = tipi_validi[0]
    st.caption(f"Latte: **{TIPI_LATTE_DDT[tipo_latte]}**")
else:
    tipo_latte = st.radio("Tipo di latte", tipi_validi, format_func=lambda t: TIPI_LATTE_DDT[t], horizontal=True)

kg = st.number_input("Kg ritirati", min_value=0.0, step=1.0, value=None, placeholder="Scrivi i kg", format="%g")

with st.expander("Altri dati (facoltativi)"):
    ora_txt = st.text_input("Ora del ritiro", value=ora_italia.strftime("%H:%M"))
    temperatura = st.text_input("Temperatura al ritiro (°C)", value=st.session_state.get("ddt_temp", "6"))
    a_mezzo = st.radio("Trasporto a cura di", list(A_MEZZO), format_func=lambda k: A_MEZZO[k],
                       index=list(A_MEZZO).index(st.session_state.get("ddt_a_mezzo", "cessionario")))
    targa = st.text_input("Targa automezzo", value=st.session_state.get("ddt_targa", ""))
    autista = st.text_input("Nome del vettore (solo se trasporta un vettore)", value=st.session_state.get("ddt_autista", ""))
    note = st.text_input("Varie / note")

if st.button("✅ Crea DDT", type="primary", width="stretch"):
    if not kg or kg <= 0:
        st.error("Scrivi i kg ritirati.")
    else:
        st.session_state["ddt_targa"] = targa
        st.session_state["ddt_autista"] = autista
        st.session_state["ddt_temp"] = temperatura
        st.session_state["ddt_a_mezzo"] = a_mezzo
        ddt = registra_ritiro(client, caseificio_id, conf_scelto["id"], data_ritiro, tipo_latte, kg,
                              ora=ora_txt, targa=targa, autista=autista, note=note,
                              temperatura=temperatura, a_mezzo=a_mezzo)
        st.session_state["ddt_ultimo"] = {
            "etichetta": etichetta_ddt(ddt),
            "nome_file": f"DDT_{etichetta_ddt(ddt).replace('/', '-')}_{ddt['data']}_{conf_scelto['ragione_sociale'][:20].strip().replace(' ', '_')}.pdf",
            "pdf": genera_ddt_pdf_bytes(caseificio, conf_scelto, ddt),
            "kg": float(kg), "conferitore": conf_scelto["ragione_sociale"],
        }
        st.rerun()

ultimo = st.session_state.get("ddt_ultimo")
if ultimo:
    st.success(f"DDT n. {ultimo['etichetta']} creato — {ultimo['conferitore']}, {ultimo['kg']:g} kg. "
               "I kg sono già nei conferimenti del giorno.")
    st.download_button("⬇️ Scarica / condividi il PDF", data=ultimo["pdf"], file_name=ultimo["nome_file"],
                       mime="application/pdf", type="primary", width="stretch", key="dl_ultimo")

# ------------------------------------------------------------
# DDT del giorno scelto
# ------------------------------------------------------------
st.divider()
st.subheader(f"DDT del {data_ritiro.strftime('%d/%m/%Y')}")
ddt_giorno = (
    client.table("ddt_ritiri").select("*")
    .eq("caseificio_id", caseificio_id).eq("data", str(data_ritiro)).order("created_at").execute().data
)
if not ddt_giorno:
    st.caption("Nessun DDT creato in questa data.")
for d in ddt_giorno:
    c = per_id.get(d["conferitore_id"], {"ragione_sociale": "(conferitore non trovato)"})
    with st.container(border=True):
        st.markdown(f"**N. {etichetta_ddt(d)}** — {c['ragione_sociale']}  \n{float(d['kg']):g} kg · {TIPI_LATTE_DDT.get(d['tipo_latte'], d['tipo_latte'])}")
        col1, col2 = st.columns(2)
        with col1:
            st.download_button("📄 PDF", data=genera_ddt_pdf_bytes(caseificio, c, d),
                               file_name=f"DDT_{etichetta_ddt(d).replace('/', '-')}_{d['data']}.pdf", mime="application/pdf",
                               key=f"dl_{d['id']}", width="stretch")
        with col2:
            if is_owner():
                if st.button("🗑️ Annulla", key=f"an_{d['id']}", width="stretch"):
                    st.session_state[f"conf_an_{d['id']}"] = True
        if st.session_state.get(f"conf_an_{d['id']}"):
            st.caption("Il DDT sarà eliminato e i suoi kg tolti dai conferimenti del giorno.")
            if st.button("Conferma annullamento", key=f"an_ok_{d['id']}"):
                annulla_ritiro(client, d)
                st.session_state.pop(f"conf_an_{d['id']}", None)
                st.session_state.pop("ddt_ultimo", None)
                st.rerun()
