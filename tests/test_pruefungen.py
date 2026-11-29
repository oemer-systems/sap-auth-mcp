"""Automatische Tests für alle Prüfungen. Ausführen mit: python -m pytest"""
import csv

import import_sap
import server


# Benutzersuche

def test_suche_ueber_kennung_und_namen():
    assert server.finde_benutzer("mmuster")["name"] == "Max Mustermann"
    assert server.finde_benutzer("Anna Weber")["benutzer"] == "AWEBER"


def test_unbekannter_benutzer_liefert_fehler():
    assert "fehler" in server.sod_pruefen("XYZ")


# SoD-Prüfung

def test_sod_konflikte_mmuster():
    ergebnis = server.sod_pruefen("MMUSTER")
    assert ergebnis["anzahl_konflikte"] == 3
    assert [k["regel_id"] for k in ergebnis["konflikte"]] == ["SOD01", "SOD02", "SOD03"]


def test_s4_transaktion_bp_wird_erkannt():
    konflikte = server.sod_pruefen("KBAUER")["konflikte"]
    assert {k["regel_id"] for k in konflikte} == {"SOD01", "SOD02"}
    assert all(k["transaktionen_a"] == ["BP"] for k in konflikte)


def test_sauberer_benutzer_hat_keine_konflikte():
    assert server.sod_pruefen("TSCHMIDT")["anzahl_konflikte"] == 0


# Genehmigte Ausnahmen

def test_gueltige_ausnahme_sichert_konflikt_ab():
    ergebnis = server.sod_pruefen("LKRAUSE")
    assert ergebnis["anzahl_konflikte"] == 1
    assert ergebnis["davon_offen"] == 0
    assert ergebnis["konflikte"][0]["status"] == "abgesichert"


def test_abgelaufene_ausnahme_wird_erkannt():
    status = {k["regel_id"]: k["status"] for k in server.sod_pruefen("AWEBER")["konflikte"]}
    assert status == {"SOD04": "offen", "SOD05": "ausnahme_abgelaufen"}


# Weitere Prüfungen

def test_gesperrte_mit_rollen():
    ergebnis = server.gesperrte_mit_rollen()
    assert [b["benutzer"] for b in ergebnis["benutzer"]] == ["NWOLF"]


def test_inaktive_benutzer_mit_schwelle():
    assert [b["benutzer"] for b in server.inaktive_benutzer()["benutzer"]] == ["DSCHULZ"]
    assert {b["benutzer"] for b in server.inaktive_benutzer(30)["benutzer"]} == {"DSCHULZ", "FIREFIGHTER_01"}


def test_zu_hohe_inaktiv_schwelle_wird_gesenkt():
    # Mit 365 Tagen würden Benutzer, die z. B. 200 Tage inaktiv sind, aus der Liste verschwinden
    ergebnis = server.inaktive_benutzer(365)
    assert ergebnis["schwelle_tage"] == 90
    assert "gesenkt" in ergebnis["hinweise"][0]
    uebersicht = server.risiko_uebersicht(inaktiv_tage=365)
    assert uebersicht["inaktiv_ab_tagen"] == 90
    assert uebersicht["anzahl_befunde"] == 19


def test_kleinere_inaktiv_schwelle_ist_erlaubt():
    # So hat die KI im Chat aufgerufen: 30 Tage ergeben mehr Alarm, das ist zulässig
    uebersicht = server.risiko_uebersicht(inaktiv_tage=30)
    assert uebersicht["inaktiv_ab_tagen"] == 30 and uebersicht["hinweise"] == []
    assert uebersicht["anzahl_befunde"] == 20


def test_kritische_berechtigungen():
    treffer = {b["benutzer"] for b in server.kritische_berechtigungen()["benutzer"]}
    assert treffer == {"JBECKER", "FIREFIGHTER_01", "MMUSTER", "TSCHMIDT", "KBAUER"}


# Risikoübersicht

def test_risiko_uebersicht_zahlen():
    ergebnis = server.risiko_uebersicht()
    assert ergebnis["anzahl_befunde"] == 19
    assert ergebnis["nach_prioritaet"] == {"hoch": 8, "mittel": 3, "prüfen": 8}
    assert len(ergebnis["abgesicherte_konflikte"]) == 1


def test_risiko_uebersicht_meldet_nicht_benoetigte_rolle_ohne_doppelung():
    befunde = server.risiko_uebersicht()["befunde"]
    neu = [b for b in befunde if b["kategorie"] == "Rolle nicht benötigt"]
    assert [b["benutzer"] for b in neu] == ["JBECKER"]
    assert "Z_BC_ROLLENADMIN" in neu[0]["detail"] and "SOD07" in neu[0]["detail"]
    # MMUSTER und KBAUER: bestehender Befund wird ergänzt, kein zweiter Befund
    rollenbefunde = ("Rolle außerhalb des Rollenkonzepts", "Rolle nicht benötigt")
    mmuster = [b for b in befunde if b["benutzer"] == "MMUSTER" and b["kategorie"] in rollenbefunde]
    assert len(mmuster) == 1
    assert "Entzug prüfen: Z_FI_ZAHLLAUF (in 13 Monaten Nutzungsdaten ab 11/2025 nie genutzt)" in mmuster[0]["detail"]
    assert mmuster[0]["detail"].count("Z_FI_ZAHLLAUF") == 1  # Rollenname nur einmal
    kbauer = [b for b in befunde if b["benutzer"] == "KBAUER" and b["kategorie"] in rollenbefunde]
    assert len(kbauer) == 1 and kbauer[0]["kategorie"] == "Rolle außerhalb des Rollenkonzepts"
    assert "Z_S4_GP_PFLEGE (in 13 Monaten" in kbauer[0]["detail"]


def test_risiko_uebersicht_ist_nach_prioritaet_sortiert():
    reihenfolge = [server.REIHENFOLGE[b["prioritaet"]] for b in server.risiko_uebersicht()["befunde"]]
    assert reihenfolge == sorted(reihenfolge)


# Simulation

def test_simulation_entzug_zahllauf_loest_alle_konflikte():
    ergebnis = server.simuliere_entzug("MMUSTER", ["Z_FI_ZAHLLAUF"])
    assert ergebnis["verlorene_transaktionen"] == ["F110"]
    assert ergebnis["geloeste_konflikte"] == ["SOD01", "SOD02", "SOD03"]
    assert ergebnis["verbleibende_konflikte"] == []
    assert ergebnis["bewertung"].startswith("Empfehlenswert")


def test_simulation_warnt_bei_rollen_der_abteilung():
    ergebnis = server.simuliere_entzug("MMUSTER", ["Z_FI_AP_SACHBEARBEITER"])
    assert ergebnis["rollen_der_abteilung_betroffen"] == ["Z_FI_AP_SACHBEARBEITER"]
    assert ergebnis["bewertung"].startswith("Achtung")


def test_simulation_erkennt_transaktion_statt_rolle():
    ergebnis = server.simuliere_entzug("MMUSTER", ["F110"])
    assert "fehler" in ergebnis
    assert "Z_FI_ZAHLLAUF" in ergebnis["hinweise"][0]
    assert "bewertung" not in ergebnis


def test_loesungsvorschlaege_mmuster():
    ergebnis = server.loesungsvorschlaege("MMUSTER")
    assert ergebnis["empfehlung"] == "Z_FI_ZAHLLAUF"
    assert ergebnis["optionen"][0]["loest"] == ["SOD01", "SOD02", "SOD03"]


def test_loesungsvorschlaege_kennen_die_nutzung():
    option = server.loesungsvorschlaege("MMUSTER")["optionen"][0]
    assert option["rolle_nicht_benoetigt"] is True
    assert option["davon_genutzt"] == []


def test_nicht_benoetigte_abteilungsrolle_wird_abgestimmt_nicht_empfohlen():
    ergebnis = server.loesungsvorschlaege("JBECKER")
    assert ergebnis["empfehlung"] is None
    assert ergebnis["mit_fachbereich_abstimmen"] == "Z_BC_ROLLENADMIN"
    # Fakten, die die KI sonst raten müsste
    assert ergebnis["abteilung"] == "IT-Basis"
    assert ergebnis["konflikte"][0]["regel_id"] == "SOD07"
    assert ergebnis["konflikte"][0]["transaktionen"] == ["SU01", "PFCG"]
    # Die Bewertung darf der Nutzung nicht widersprechen
    beste = ergebnis["optionen"][0]
    assert beste["rolle_entziehen"] == "Z_BC_ROLLENADMIN"
    assert "nicht benötigt" in beste["bewertung"] and "eingeschränkt" not in beste["bewertung"]


def test_ohne_nutzungsdaten_bleibt_es_bei_der_alten_reihenfolge(monkeypatch, tmp_path):
    for datei in server.DATA.glob("*.csv"):
        (tmp_path / datei.name).write_bytes(datei.read_bytes())
    (tmp_path / "nutzung.csv").write_text("benutzer,tcode,monat,anzahl\n", encoding="utf-8")
    monkeypatch.setattr(server, "DATA", tmp_path)
    ergebnis = server.loesungsvorschlaege("JBECKER")
    assert ergebnis["mit_fachbereich_abstimmen"] is None
    assert all(o["davon_genutzt"] == "keine Nutzungsdaten" for o in ergebnis["optionen"])
    assert server.loesungsvorschlaege("MMUSTER")["empfehlung"] == "Z_FI_ZAHLLAUF"


def test_loesungsvorschlaege_ignorieren_abgesicherte_konflikte():
    ergebnis = server.loesungsvorschlaege("LKRAUSE")
    assert ergebnis["offene_konflikte"] == []
    assert ergebnis["optionen"] == []


def test_simulation_aendert_keine_daten():
    vorher = server.transaktionen_von("AWEBER")
    server.simuliere_entzug("AWEBER", ["Z_MM_EINKAUF"])
    assert server.transaktionen_von("AWEBER") == vorher


# Least Privilege

def test_nicht_benoetigte_rollen():
    ergebnis = server.ungenutzte_rechte()
    assert ergebnis["zeitraum"] == "11/2025 bis 11/2026"
    gefunden = {(e["benutzer"], e["rolle"]) for e in ergebnis["nicht_benoetigte_rollen"]}
    assert gefunden == {("MMUSTER", "Z_FI_ZAHLLAUF"), ("KBAUER", "Z_S4_GP_PFLEGE"),
                        ("JBECKER", "Z_BC_ROLLENADMIN"), ("AWEBER", "Z_MM_EINKAUF"),
                        ("AWEBER", "Z_MM_EINKAUF_FREIGABE"), ("AWEBER", "Z_MM_WARENEINGANG")}


def test_nicht_benoetigte_rolle_kennt_abteilung_und_sod():
    jbecker = next(e for e in server.ungenutzte_rechte()["nicht_benoetigte_rollen"] if e["benutzer"] == "JBECKER")
    assert jbecker["rolle_gehoert_zur_abteilung"] is True
    assert jbecker["loest_sod_konflikte"] == ["SOD07"]


def test_seltene_taetigkeit_zaehlt_bei_13_monaten():
    # LKRAUSE nutzt FD32 nur im Dezember 2025, das liegt im 13-Monats-Zeitraum
    gefunden = {(e["benutzer"], e["rolle"]) for e in server.ungenutzte_rechte()["nicht_benoetigte_rollen"]}
    assert ("LKRAUSE", "Z_FI_KREDITMANAGEMENT") not in gefunden


def test_zu_kurzer_zeitraum_wird_angehoben():
    # So hat die KI im Chat aufgerufen: mit 6 Monaten wäre LKRAUSE ein falscher Alarm
    ergebnis = server.ungenutzte_rechte(6)
    assert ergebnis["zeitraum"] == "11/2025 bis 11/2026"
    assert "angehoben" in ergebnis["hinweise"][0]
    gefunden = {(e["benutzer"], e["rolle"]) for e in ergebnis["nicht_benoetigte_rollen"]}
    assert ("LKRAUSE", "Z_FI_KREDITMANAGEMENT") not in gefunden


def test_wie_lange_nicht_benoetigt():
    rollen = {e["benutzer"]: e for e in server.ungenutzte_rechte()["nicht_benoetigte_rollen"]}
    assert rollen["MMUSTER"]["zuletzt_genutzt"] is None
    assert rollen["MMUSTER"]["nutzung"] == "in 13 Monaten Nutzungsdaten ab 11/2025 nie genutzt"


def test_keine_doppelmeldung_und_notfallbenutzer_ausgenommen():
    ausgenommen = {a["benutzer"] for a in server.ungenutzte_rechte()["ausgenommen"]}
    assert {"NWOLF", "DSCHULZ", "FIREFIGHTER_01"} <= ausgenommen


def test_teilweise_genutzte_rolle():
    teilweise = server.ungenutzte_rechte()["teilweise_genutzte_rollen"]
    entwickler = next(t for t in teilweise if t["benutzer"] == "JBECKER" and t["rolle"] == "Z_BC_ENTWICKLER")
    assert entwickler["ungenutzte_transaktionen"] == ["SE38", "SM30"]


def test_fehlende_monate_ergeben_hinweis():
    ergebnis = server.ungenutzte_rechte(24)
    assert "Nur 13 von 24 Monaten" in ergebnis["hinweise"][0]


def test_ohne_nutzungsdaten_keine_befunde(monkeypatch, tmp_path):
    for datei in server.DATA.glob("*.csv"):
        (tmp_path / datei.name).write_bytes(datei.read_bytes())
    (tmp_path / "nutzung.csv").write_text("benutzer,tcode,monat,anzahl\n", encoding="utf-8")
    monkeypatch.setattr(server, "DATA", tmp_path)
    assert "fehler" in server.ungenutzte_rechte()


# Änderungswünsche

def test_ausgetretene_werden_nie_entsperrt():
    for kennung in ["NWOLF", "DSCHULZ"]:
        ergebnis = server.aenderung_anfragen(kennung, "entsperren")
        assert ergebnis["ausgefuehrt"] is False
        assert ergebnis["zulaessig"] is False
        assert "ausgetreten" in ergebnis["begruendung"]
        assert "antrag" not in ergebnis


def test_kurzfassung_nennt_den_wahren_grund():
    # Im Test hat die KI aus "status_in_sap: gesperrt" gefolgert, Entsperren sei "nicht möglich".
    # Die Kurzfassung steht vorne und nennt den echten Grund: ausgetreten
    ergebnis = server.aenderung_anfragen("Nina Wolf", "entsperren")
    assert list(ergebnis)[0] == "kurzfassung"
    assert "nicht zulässig" in ergebnis["kurzfassung"] and "ausgetreten" in ergebnis["kurzfassung"]
    assert "gesperrt lassen" in ergebnis["kurzfassung"]
    assert "nichts ausgeführt" in ergebnis["kurzfassung"]


def test_entzug_ergibt_antrag_mit_begruendung():
    ergebnis = server.aenderung_anfragen("MMUSTER", "rollen_entziehen", ["Z_FI_ZAHLLAUF"])
    assert ergebnis["ausgefuehrt"] is False and ergebnis["zulaessig"] is True
    text = ergebnis["antrag_text"]
    assert "Rollen entziehen" in text and "SOD01, SOD02, SOD03" in text
    assert "nicht benötigt" in text and "Leitung Kreditorenbuchhaltung" in text
    assert "nicht eingereicht" in text


def test_entzug_einer_transaktion_statt_rolle_wird_abgelehnt():
    ergebnis = server.aenderung_anfragen("MMUSTER", "rollen_entziehen", ["F110"])
    assert ergebnis["zulaessig"] is False and "antrag" not in ergebnis


def test_zuordnung_warnt_vor_neuen_konflikten():
    ergebnis = server.aenderung_anfragen("TSCHMIDT", "rollen_zuordnen", ["Z_FI_AP_STAMMDATEN"])
    assert ergebnis["zulaessig"] == "nur mit Ausnahme"
    assert ergebnis["neue_konflikte"] == ["SOD01", "SOD02"]


def test_ausgetretener_benutzer_soll_gesperrt_werden():
    ergebnis = server.aenderung_anfragen("DSCHULZ", "sperren")
    assert ergebnis["zulaessig"] is True
    assert "ausgetreten" in ergebnis["antrag_text"]


def test_aenderungswunsch_aendert_keine_daten():
    vorher = {d.name: d.read_bytes() for d in server.DATA.glob("*.csv")}
    server.aenderung_anfragen("MMUSTER", "rollen_entziehen", ["Z_FI_ZAHLLAUF"])
    server.aenderung_anfragen("NWOLF", "entsperren")
    server.aenderung_anfragen("TSCHMIDT", "rollen_zuordnen", ["Z_FI_AP_STAMMDATEN"])
    assert {d.name: d.read_bytes() for d in server.DATA.glob("*.csv")} == vorher


# Protokoll

def test_jeder_aufruf_wird_protokolliert():
    server.sod_pruefen("MMUSTER")
    server.gesperrte_mit_rollen()
    zeilen = server.LOG.read_text(encoding="utf-8").splitlines()
    assert len(zeilen) == 2
    assert '"werkzeug": "sod_pruefen"' in zeilen[0]


# Import

def lies_csv(pfad):
    with open(pfad, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def test_import_ergibt_dieselben_daten(monkeypatch, tmp_path):
    monkeypatch.setattr(import_sap, "ZIEL", tmp_path)
    import_sap.main()
    for datei in ["benutzer.csv", "benutzer_rollen.csv", "rollen.csv", "nutzung.csv"]:
        assert lies_csv(tmp_path / datei) == lies_csv(server.DATA / datei), datei


def test_import_ueberspringt_abgelaufene_rollenzuordnung(monkeypatch, tmp_path):
    monkeypatch.setattr(import_sap, "ZIEL", tmp_path)
    import_sap.main()
    zuordnungen = lies_csv(tmp_path / "benutzer_rollen.csv")
    assert {"benutzer": "PKLEIN", "rolle": "Z_MM_EINKAUF"} not in zuordnungen


def test_protokoll_enthaelt_zeitzone():
    # Im Container läuft die Uhr sonst ohne Hinweis in UTC. Mit Zeitzone ist jede Zeile eindeutig
    import json
    from datetime import datetime
    server.benutzer_rollen("MMUSTER")
    zeile = json.loads(server.LOG.read_text(encoding="utf-8").strip().splitlines()[-1])
    zeit = datetime.fromisoformat(zeile["zeit"])
    assert zeit.tzinfo is not None


# Abteilungswechsel: Für Rollen der alten Abteilung zählt nur die Nutzung seit dem Wechsel

def test_nutzungsbeginn_bei_abteilungswechsel():
    """AWEBER ist seit 01.10.2026 im Vertrieb. Für Einkaufsrollen zählt die Nutzung ab dem Wechsel,
    für alle anderen Benutzer und Rollen der ganze Zeitraum von 13 Monaten."""
    assert server.nutzungsbeginn("AWEBER", "Z_MM_EINKAUF") == "2026-10"
    assert server.nutzungsbeginn("AWEBER", "Z_SD_VERTRIEB") == "2025-11"     # Rolle der neuen Abteilung
    assert server.nutzungsbeginn("MMUSTER", "Z_FI_ZAHLLAUF") == "2025-11"    # Wechsel lange her
    assert server.nutzungsbeginn("NWOLF", "Z_FI_AP_STAMMDATEN") == "2025-11" # ausgetreten, kein Wechsel


def test_rollen_der_alten_abteilung_seit_wechsel_nicht_genutzt():
    """Vor dem Wechsel hat AWEBER ME21N genutzt, danach nicht mehr. Das darf den Entzug nicht blockieren."""
    rollen = {e["rolle"]: e for e in server.ungenutzte_rechte()["nicht_benoetigte_rollen"] if e["benutzer"] == "AWEBER"}
    assert set(rollen) == {"Z_MM_EINKAUF", "Z_MM_EINKAUF_FREIGABE", "Z_MM_WARENEINGANG"}
    assert rollen["Z_MM_EINKAUF"]["nutzung"] == "seit dem Abteilungswechsel am 01.10.2026 nicht genutzt, zuletzt 09/2026"
    option = server.loesungsvorschlaege("AWEBER")["optionen"][0]
    assert option["rolle_entziehen"] == "Z_MM_EINKAUF" and option["davon_genutzt"] == []
    assert option["rolle_nicht_benoetigt"] is True and option["nutzung_seit_wechsel"] == "2026-10-01"


def test_entzug_aller_alten_rollen_warnt_vor_weiter_genutzter_transaktion():
    """Einzeln ist jede Einkaufsrolle verzichtbar. Zusammen enthalten sie ME23N, das AWEBER im Vertrieb nutzt."""
    einzeln = server.aenderung_anfragen("AWEBER", "rollen_entziehen", ["Z_MM_EINKAUF"])["antrag"]["begruendung"]
    assert "Seit dem Abteilungswechsel am 01.10.2026 nicht genutzt: keine genutzte Transaktion fällt weg" in einzeln
    alle = server.aenderung_anfragen("AWEBER", "rollen_entziehen",
                                     ["Z_MM_EINKAUF", "Z_MM_EINKAUF_FREIGABE", "Z_MM_WARENEINGANG"])
    assert "Achtung, genutzte Transaktionen fallen weg: ME23N" in alle["antrag"]["begruendung"]
    wechsel = next(b for b in server.risiko_uebersicht()["befunde"] if b["kategorie"] == "Wechsel ohne Bereinigung")
    assert "Seit dem Wechsel wurde keine dieser Rollen genutzt" in wechsel["detail"]
    assert "fällt das weiter genutzte ME23N weg" in wechsel["detail"]



def test_ausgetreten_und_gesperrt_ist_mittel_ausgetreten_und_aktiv_ist_hoch():
    """Ein gesperrter Benutzer kann sich nicht anmelden, ein aktiver schon. Das zeigt die Priorität."""
    befunde = {b["benutzer"]: b for b in server.risiko_uebersicht()["befunde"]
               if b["benutzer"] in ("NWOLF", "DSCHULZ") and b["kategorie"].startswith("Ausgetreten")}
    assert befunde["NWOLF"]["prioritaet"] == "mittel"
    assert befunde["NWOLF"]["kategorie"] == "Ausgetreten, gesperrt, Rollen nicht entzogen"
    assert befunde["NWOLF"]["detail"].startswith("Austritt am 01.04.2026. Rollen: ")
    assert befunde["DSCHULZ"]["prioritaet"] == "hoch"
    assert befunde["DSCHULZ"]["kategorie"] == "Ausgetreten, Benutzer aktiv"



def test_datum_fuer_menschen_daten_bleiben_iso():
    """Texte zeigen 01.04.2026 und 11/2025, Datenfelder bleiben 2026-04-01, damit Programme rechnen können."""
    assert server.de("2026-04-01") == "01.04.2026" and server.de("2025-11") == "11/2025" and server.de(None) == ""
    nwolf = next(b for b in server.austritt_mit_rechten()["benutzer"] if b["benutzer"] == "NWOLF")
    assert nwolf["austritt"] == "2026-04-01"
    texte = " ".join(b["detail"] for b in server.risiko_uebersicht()["befunde"])
    assert not __import__("re").search(r"\d{4}-\d{2}", texte), "ISO-Datum in einem Befundtext"
