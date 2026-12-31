# ============================================================
# PAGINA: SCHEDE DI AUTOCONTROLLO
# - "Genera schede": compila le schede del manuale per il mese scelto (formato Word del
#   laboratorio del caseificio) con i controlli inseriti e i dati gia' presenti nel programma.
# - "Modelli del laboratorio": carica i modelli Word delle schede (una volta per laboratorio;
#   un caseificio puo' avere una scheda in piu' o diversa, caricata solo per lui).
# ============================================================
import datetime as _dt
import io
import zipfile

import streamlit as st

from auth import is_owner, login_form, logout_button
from db import get_client
from schede_autocontrollo import (MESI, codice_da_nome, compilabile, elenco_modelli, genera_schede_mese,
                                  salva_modello, titolo_da_nome)
from ui_helpers import mostra_header_caseificio

st.set_page_config(page_title="Schede autocontrollo", layout="wide")
if not login_form():
    st.stop()
logout_button()
client = get_client()

st.title("Schede di autocontrollo")
mostra_header_caseificio()

caseificio_id = st.session_state.get("caseificio_id")
if not caseificio_id:
    st.info("Seleziona prima il caseificio dalla pagina principale (Seleziona Caseificio).")
    st.stop()

caseificio = client.table("caseifici").select("*").eq("id", caseificio_id).single().execute().data
laboratorio = (caseificio.get("laboratorio") or "").strip()

if not laboratorio:
    st.warning("Per questo caseificio non è indicato il laboratorio di analisi che lo segue. "
               "Vai in Seleziona Caseificio, 'Modifica dati anagrafici', e compila il campo Laboratorio (es. QAS).")
    st.stop()
st.caption(f"Laboratorio: **{laboratorio}**")

tab_gen, tab_mod = st.tabs(["Genera schede del mese", "Modelli del laboratorio"])

# ------------------------------------------------------------
with tab_gen:
    oggi = _dt.date.today()
    c1, c2 = st.columns(2)
    mese = c1.selectbox("Mese", list(range(1, 13)), index=oggi.month - 1, format_func=lambda m: MESI[m - 1].title())
    anno = c2.number_input("Anno", min_value=2020, max_value=2100, value=oggi.year, step=1)

    modelli = elenco_modelli(client, laboratorio, caseificio_id)
    if not modelli:
        st.info("Non ci sono ancora modelli di schede per questo laboratorio. Caricali nella scheda 'Modelli del laboratorio'.")
    else:
        pronte = [m for m in modelli if compilabile(laboratorio, m["codice"])]
        st.write(f"Schede compilabili automaticamente: **{', '.join(m['codice'] for m in pronte) or 'nessuna'}**")
        if st.button("📄 Genera le schede del mese", type="primary"):
            with st.spinner("Compilo le schede..."):
                file_generati, non_comp = genera_schede_mese(client, caseificio, int(anno), int(mese))
            if file_generati:
                buf = io.BytesIO()
                with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
                    for nome, contenuto in file_generati:
                        zf.writestr(nome, contenuto)
                st.session_state["schede_zip"] = (f"Schede_{int(anno)}-{int(mese):02d}.zip", buf.getvalue())
                st.session_state["schede_file"] = file_generati
            else:
                st.session_state.pop("schede_zip", None)
                st.warning("Nessuna scheda generata: controlla che ci siano dati per il mese scelto.")
            if non_comp:
                st.caption("Schede archiviate non ancora compilabili in automatico: " + "; ".join(non_comp))
        if st.session_state.get("schede_zip"):
            nome_zip, dati_zip = st.session_state["schede_zip"]
            st.download_button("⬇️ Scarica tutte le schede (.zip)", data=dati_zip, file_name=nome_zip,
                               mime="application/zip", type="primary")
            for i, (nome, contenuto) in enumerate(st.session_state.get("schede_file", [])):
                st.download_button(f"📄 {nome}", data=contenuto, file_name=nome, key=f"dl_sch_{i}",
                                   mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    st.caption("La firma del responsabile resta vuota: va apposta a mano. I controlli si inseriscono nella pagina 'Controlli giornalieri'.")

# ------------------------------------------------------------
with tab_mod:
    modelli = elenco_modelli(client, laboratorio, caseificio_id)
    if modelli:
        st.write("Modelli disponibili per questo caseificio:")
        st.table([{
            "Scheda": m["codice"], "Titolo": m["titolo"] or m["nome_file"],
            "Valido per": "solo questo caseificio" if m["caseificio_id"] else f"tutto il laboratorio {laboratorio}",
            "Compilazione automatica": "sì" if compilabile(laboratorio, m["codice"]) else "no (solo archiviata)",
        } for m in modelli])
    else:
        st.caption("Nessun modello caricato per questo laboratorio.")

    if is_owner():
        st.subheader("Carica modelli")
        st.caption("Carica i file Word (.docx) delle schede: il codice (es. 'MR 5') viene letto dal nome del file. "
                   "I file .doc vecchi vanno prima salvati come .docx.")
        ambito = st.radio("Valido per", [f"Tutto il laboratorio {laboratorio}", "Solo questo caseificio"], horizontal=True)
        file_caricati = st.file_uploader("File delle schede", type=["docx"], accept_multiple_files=True)
        if file_caricati and st.button("Salva i modelli"):
            ok, scartati = 0, []
            for f in file_caricati:
                codice = codice_da_nome(f.name)
                if not codice:
                    scartati.append(f.name)
                    continue
                salva_modello(client, laboratorio, caseificio_id if ambito.startswith("Solo") else None,
                              codice, titolo_da_nome(f.name), f.name, f.getvalue())
                ok += 1
            st.success(f"Salvati {ok} modelli.")
            if scartati:
                st.warning("Nome senza codice MR, non salvati: " + ", ".join(scartati))
            st.rerun()
        if modelli:
            with st.expander("Elimina un modello"):
                scelto = st.selectbox("Modello", modelli, format_func=lambda m: f"{m['codice']} — {m['titolo'] or m['nome_file']}")
                if st.button("Elimina"):
                    client.table("schede_modelli").delete().eq("id", scelto["id"]).execute()
                    st.rerun()
