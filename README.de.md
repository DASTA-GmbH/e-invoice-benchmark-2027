# DASTA E-Rechnungs-Benchmark 2027

[English](README.md) · [Testdaten und Messwerte](https://huggingface.co/datasets/Dasta-GmbH/e-invoice-benchmark-2027) · [Rechenbeispiel](https://www.dasta-gmbh.de/wissen/e-rechnungs-benchmark-2027/)

**Wie können acht Dichtringe zu viel auf der Rechnung stehen, obwohl die Summe stimmt?** Öffnen Sie in `fixtures.zip` den Ordner `E27-219`. Die Bestellung lautet über 97,45 Euro netto. Auf der Rechnung steht derselbe Betrag. Zur Bestellposition 20 sind zwei Wareneingänge über 15 und 16 Stück erfasst. Acht Stück gingen zurück. Die Rechnung umfasst alle 31 Stück, obwohl nach den Regeln der Übung nur 23 übrig sind.

Im Kontrollfall `E27-106` stellt der Lieferant 23 Stück in Rechnung. Der Rechnungsbetrag von 82,29 Euro passt zu den Warenbewegungen. Ein bloßer Vergleich der Nettosummen übersieht im ersten Fall die Abweichung und löst im zweiten einen Fehlalarm aus.

Die 360 synthetischen Fälle eignen sich für Regressionstests und Schulungen im Rechnungseingang. Hier geht es um den Abgleich von Rechnung, Bestellung und Wareneingang. Die separate Sammlung [E-Invoice Consistency 100](https://huggingface.co/datasets/Dasta-GmbH/e-invoice-consistency-100) behandelt die Übereinstimmung von PDF-Seite und eingebettetem XML.

## Lokal starten

Wechseln Sie ins Stammverzeichnis des Quellprojekts. Das Beispiel setzt eine POSIX-Shell und Python ab 3.10 voraus. Die Installation kann setuptools aus dem Netz laden. Danach genügen die Python-Standardbibliothek und lokale Dateien.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
python -m unittest discover -s tests -v
dasta-invoice-benchmark generate generated
dasta-invoice-benchmark evaluate generated > evaluated.json
cmp generated/results.json evaluated.json
dasta-invoice-benchmark predict generated > predictions.jsonl
dasta-invoice-benchmark score generated predictions.jsonl
```

Für `generate` muss der Zielordner neu sein. Wer die bereitgestellten Dateien prüfen möchte, legt `fixtures.zip`, `cases.jsonl` und `results.json` in `generated/` ab und beginnt bei `evaluate`. Das ZIP bleibt gepackt. Der Aufruf über `python -m dasta_invoice_benchmark` funktioniert ebenfalls.

## Eine Rechnung aus Python prüfen

```python
import json
from zipfile import ZipFile
from dasta_invoice_benchmark import compare, totals_differ

with ZipFile("generated/fixtures.zip") as archive:
    xml = archive.read("E27-219/invoice.xml")
    order = json.loads(archive.read("E27-219/order.json"))
    history = json.loads(archive.read("E27-219/history.json"))

assert totals_differ(xml, order) is False
assert compare(xml, order, history) == ["quantity:20"]
```

`compare` erwartet UTF-8-Bytes und zwei eingelesene JSON-Objekte. Das Ergebnis ist eine sortierte Liste von Befunden. Unbekannte Bestellpositionen, widersprüchliche Bestellnummern oder unpassende Warenbewegungen führen zu einem `ValueError`. Die Funktion ist für vertrauenswürdige Testdaten im beschriebenen Format ausgelegt. Weitere Rechnungsfelder können unberücksichtigt bleiben.

Die Bibliotheksfunktion `generate(directory)` erzeugt ZIP und Lösungsdatei. Das Kommando `generate` speichert zusätzlich die Rückgabe von `evaluate(directory)` als `results.json`. `predict(directory)` liefert für jeden Fall ein Dictionary allein aus dem ZIP. `score(directory, predictions_path)` wertet eine eigene JSONL-Datei anhand der Sollwerte aus. Beide Auswertungsfunktionen geben Dictionaries zurück.

## Zwölf Varianten je Grundbestellung

Zu jeder der 30 Grundbestellungen gibt es zwölf Variationen mit jeweils eigener Rechnungs- und Bestellnummer. Die beiden Positionen können im XML vertauscht sein. Entscheidend ist die Zuordnung von `OrderLineReference/LineID` zu `line_id` samt passender Artikelnummer des Lieferanten. Die Nummer im Befund bezeichnet die **Bestellposition**. Bei geraden Grundbestellungen wie Nummer 8 betrifft die Änderung Position 20, bei ungeraden Position 10.

| Fall | Variante | Prüfsituation | Sollbefund |
|---|---|---|---|
| E27-346 | full | Vollständig geliefert und berechnet | [] |
| E27-089 | partial_ok | Nur bisher gelieferte Menge berechnet | [] |
| E27-106 | return_ok | Rückgabe berücksichtigt | [] |
| E27-304 | prior_ok | Bereits berechnete Menge abgezogen | [] |
| E27-129 | partial_excess | Trotz Teillieferung volle Menge berechnet | quantity:20 |
| E27-219 | return_excess | Rückgabe übergangen | quantity:20 |
| E27-287 | prior_excess | Schon berechnete Menge erneut in Rechnung gestellt | quantity:20 |
| E27-042 | unit_changed | Einheit ohne Umrechnungsregel geändert | unit:20 |
| E27-292 | price_changed | Vereinbarten Preis erhöht | price:20 |
| E27-348 | discount_missing | Festen Rabatt weggelassen | allowance:20 |
| E27-258 | half_cent_down | Exakten halben Cent abgerundet | line_net:20 |
| E27-080 | already_posted | Rechnungsnummer desselben Lieferanten bereits gebucht | duplicate |

## Die Regeln dieser Übung

1. `order.json` enthält `order_id`, `supplier_id`, `currency`, den Nettowert `net_total` der vollständigen Bestellung und zwei `lines`. Jede Position hat `line_id`, `sku`, `unit`, `ordered`, `unit_price` und `fixed_discount`. Eurobeträge stehen als Zeichenketten in der Datei. Der feste Positionsrabatt gilt für die aktuelle Rechnung auch bei einer Teilmenge in voller Höhe.
2. In `history.json` steht dieselbe `order_id`. Addieren Sie je `line_id` und `unit` die ganzzahligen Mengen `quantity` der `movements`. Rückgaben haben negative Vorzeichen. Ziehen Sie die schon berechnete Menge aus `previously_billed` ab. Eine höhere Rechnungsmenge löst einen Befund aus. Bei abweichender Einheit entfällt der Mengen- und Einzelpreisvergleich. Es gibt keine automatische Umrechnung.
3. Der bestellübergreifende Index `posted_keys` prüft die exakte Kombination aus `supplier_id` und `invoice_id`. Die gleiche Rechnungsnummer eines anderen Lieferanten ist zulässig. Der Index liefert keine Mengen für die Positionsrechnung.
4. `invoice.xml` enthält eine Rechnung im Format UBL Invoice 2.1. Vergleichen Sie `PriceAmount` mit dem vereinbarten Einzelpreis mal `BaseQuantity` (1 oder 10). Prüfen Sie den festen Rabatt `AllowanceCharge/Amount` gegen die Bestellung. Ein fehlender Rabatt zählt als null.
5. Berechnen Sie den Nettowert jeder Position separat aus den Rechnungsangaben. Multiplizieren Sie die Menge mit dem Preis, teilen Sie durch die Preisbasismenge und ziehen Sie den Rabatt ab. Runden Sie erst dann auf Cent, bei einem halben Cent aufwärts. In `E27-258` ergeben 31 × 18,950 ÷ 10 − 0,25 genau 58,495 Euro. Der ausgewiesene Betrag von 58,49 Euro liegt einen Cent unter dem Sollwert von 58,50 Euro. Die Verwendung des Rechnungspreises verhindert, dass ein abweichender Preis zusätzlich als Rechenfehler zählt.

## Ein eigenes Verfahren messen

Geben Sie dem Verfahren ausschließlich `fixtures.zip`. Die Datei `cases.jsonl` enthält Pfade, SHA-256-Prüfsummen, Grundbestellung, Variante und Sollbefunde. `results.json` enthält Einzelbeobachtungen und Kennzahlen. Halten Sie beide Dateien bis zur Auswertung zurück.

Schreiben Sie für jede der 360 Fallnummern genau eine JSON-Zeile. Zwei davon könnten so aussehen.

```jsonl
{"case_id":"E27-219","findings":["quantity:20"]}
{"case_id":"E27-106","findings":[]}
```

Mit `dasta-invoice-benchmark score generated eigene-ergebnisse.jsonl` erfolgt die Zuordnung über die Fallnummer. Fehlende, doppelte oder unbekannte Nummern, doppelte Befunde und unbekannte Codes führen zum Abbruch. Eine nicht leere Liste gilt als Alarm. Ein Befund zur falschen Bestellposition kann deshalb in der Alarmentscheidung richtig liegen, verfehlt aber den exakten Sollbefund. `finding_mismatches` nennt die Fallnummern mit abweichenden Befundmengen.

## Messung mit Version 0.1.0

| Verfahren | Treffer | Fehlalarme | Übersehen | Korrekt ohne Alarm | Präzision | Erkennungsrate |
|---|---:|---:|---:|---:|---:|---:|
| Bestellnetto ungleich TaxExclusiveAmount der Rechnung | 90 | 90 | 150 | 30 | 50 % | 37,5 % |
| Referenzabgleich einschließlich Dublettenprüfung | 240 | 0 | 0 | 120 | 100 % | 100 % |

Die Präzision setzt Treffer zu allen Alarmen ins Verhältnis. Die Erkennungsrate bezieht sich auf die 240 Fälle mit Sollbefund. `accuracy` zählt die richtigen Alarmentscheidungen unter allen 360 Fällen. Bei einem Nenner von null steht `null` im Ergebnis. Die Referenzprüfung traf alle 360 erwarteten Befundmengen. Der Summenvergleich liefert nur Ja oder Nein. Er übersah alle Mengenüberschreitungen, Einheitenwechsel und Dubletten. Die drei Kontrollgruppen mit reduzierten Mengen erklären seine 90 Fehlalarme.

Der Generator legt die Sollbefunde anhand der Variante fest und rechnet mit ganzzahligen Tausendstel Euro und Cent. Die Prüfsoftware liest die fertigen Dateien und verwendet `Decimal`. `evaluate` kontrolliert die Namen und Prüfsummen aller 1.080 ZIP-Einträge. Tests rechnen zusätzlich alle 720 Positionen als Brüche nach und ändern Eingaben und Sollbefunde getrennt.

### Optionale Strukturprüfung

Mit installiertem lxml und einem lokalen UBL-2.1-Schemaverzeichnis einschließlich der importierten Dateien lässt sich die XML-Struktur separat prüfen.

```sh
python tools/check_xsd.py generated /pfad/zu/ubl-2.1/maindoc/UBL-Invoice-2.1.xsd
```

Alle 360 Rechnungen bestanden diese Strukturprüfung mit lxml 6.0.2 und den UBL-2.1-Schemadateien aus factur-x 7.10 unter `facturx/xsd_and_schematron/ubl-2.1`. Die SHA-256-Prüfsumme der Hauptdatei lautet `936eedc8e9abdff73d2c08e69e04e760fd053b3332f739b8700eb48d14ac92fc`.

## Grenzen und Weiterverwendung

DASTA hat Fälle, Regeln und Referenzprogramm gemeinsam entwickelt. Der Regressionstest enthält wiederkehrende Grundbestellungen und offene Lösungen. Häufigkeiten und Trefferquoten lassen sich daraus für echte Rechnungen nicht ableiten. Es gibt keinen verdeckten Testbestand. Die Übung umfasst Nettowerte, ganzzahlige Mengen und jeweils höchstens eine eingebaute Abweichung. Sie prüft weder Steuerberechnung, Rechts- oder Profilkonformität noch Echtheit und erteilt keine Zahlungsfreigabe. Die synthetischen Belege dürfen nicht gebucht werden. „2027“ bezeichnet die Ausgabe.

Code © 2026 DASTA GmbH, [Apache-2.0](LICENSE). Synthetische Eingaben, Sollbefunde und Ergebnisse © 2026 DASTA GmbH, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Als Quellenangabe eignet sich DASTA GmbH, [E-Invoice Benchmark 2027, v0.1.0](https://huggingface.co/datasets/Dasta-GmbH/e-invoice-benchmark-2027), CC BY 4.0. Bitte Änderungen kenntlich machen.
