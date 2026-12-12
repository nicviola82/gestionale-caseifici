# ============================================================
# MODULO: PERIODI - "valido dal periodo selezionato"
# Le modifiche (disattivare/eliminare un conferitore o un prodotto,
# cambiare il lotto di un prodotto) devono valere DAL periodo (settimana
# o mese) selezionato in poi, MAI retroattivamente sui periodi precedenti
# (richiesta dell'utente, 22/11). Questo modulo e' puro Python (nessuna
# query): lavora sui record gia' caricati, cosi' si puo' usare ovunque.
#
# - conferitori/prodotti: colonna `attivo` (stato attuale) + `disattivato_dal`
#   (primo giorno in cui NON e' piu' attivo). Un record disattivato compare
#   ancora in tutti i giorni PRIMA di quella data.
#   Retrocompatibilita': record con attivo=False e disattivato_dal vuoto
#   (disattivati prima di questa modifica) restano non attivi ovunque, come prima.
# - lotto prodotto: colonna `storico_lotto` (lista JSON di {dal, tipo_lotto,
#   giorni_scadenza}); se vuota si usano tipo_lotto/giorni_scadenza correnti.
# ============================================================
import datetime as _dt


def data_effetto(session_state):
    """Data da cui valgono le modifiche = inizio del periodo selezionato (se presente),
    altrimenti oggi."""
    return session_state.get("periodo_inizio") or _dt.date.today()


def _s(d):
    return str(d)


def attivo_alla_data(rec, data):
    """True se il record (conferitore/prodotto) risulta attivo in quel giorno."""
    if rec.get("attivo", True):
        return True
    dal = rec.get("disattivato_dal")
    if not dal:
        return False
    return _s(data) < _s(dal)


def attivo_nel_periodo(rec, ini, fine):
    """True se il record e' attivo in almeno un giorno del periodo [ini, fine]."""
    return attivo_alla_data(rec, ini)


def incluso_storico(rec):
    """Per i calcoli storici (giacenze cumulative): include chi e' attivo oggi e chi e'
    stato disattivato da una certa data in poi (ma ha comunque dati nel passato)."""
    return bool(rec.get("attivo", True) or rec.get("disattivato_dal"))


def config_lotto_alla_data(prodotto, data):
    """Ritorna (tipo_lotto, giorni_scadenza) in vigore per il prodotto in quel giorno."""
    storico = prodotto.get("storico_lotto") or []
    if storico:
        valide = [e for e in storico if _s(e.get("dal", "")) <= _s(data)]
        if valide:
            e = sorted(valide, key=lambda x: _s(x["dal"]))[-1]
            return e.get("tipo_lotto"), int(e.get("giorni_scadenza") or 0)
    return prodotto.get("tipo_lotto"), int(prodotto.get("giorni_scadenza") or 0)


def aggiorna_storico_lotto(prodotto, nuovo_tipo, nuovi_giorni, dal):
    """Ritorna il nuovo storico_lotto dopo una modifica valida dal giorno `dal`.
    Alla prima modifica salva anche il valore PRECEDENTE (valido da sempre)."""
    storico = list(prodotto.get("storico_lotto") or [])
    if not storico:
        storico.append({
            "dal": "0001-01-01",
            "tipo_lotto": prodotto.get("tipo_lotto"),
            "giorni_scadenza": int(prodotto.get("giorni_scadenza") or 0),
        })
    storico = [e for e in storico if _s(e["dal"]) != _s(dal)]
    storico.append({"dal": _s(dal), "tipo_lotto": nuovo_tipo, "giorni_scadenza": int(nuovi_giorni)})
    return sorted(storico, key=lambda x: _s(x["dal"]))
