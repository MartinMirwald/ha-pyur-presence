# PŸUR Kabelbox für Home Assistant

Lokale Anwesenheitserkennung mit der PŸUR-Kabelbox **Sagemcom F@st 3896-15**. Home Assistant fragt die Geräteliste der Box alle 30 Sekunden ab und verwaltet für ausgewählte Geräte jeweils einen `device_tracker`. Die Integration verwendet die lokale HTTP-Oberfläche des Routers.

## Installation

Home Assistant ab 2026.12 und eine vom Home-Assistant-Host erreichbare Kabelbox mit privater IPv4-Adresse werden vorausgesetzt. Der API-Test auf einer PŸUR F@st 3896-15 war erfolgreich. Weitere Modelle und abweichende Provider-Firmware sind ungetestet.

[![Im Home Assistant Marketplace öffnen](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=MartinMirwald&repository=ha-pyur-presence&category=integration)

1. In Home Assistant unter **Einstellungen → Marketplace → Über Link hinzufügen** das Repository `MartinMirwald/ha-pyur-presence` eingeben. Wenn der Marketplace danach fragt, GitHub verbinden und als Typ **Integration** auswählen.
2. **PŸUR Kabelbox** im Marketplace öffnen und installieren. Home Assistant neu starten, falls der Marketplace dazu auffordert.
3. Die Einrichtung öffnen oder unter **Einstellungen → Geräte & Dienste → Integration hinzufügen** nach **PŸUR Kabelbox** suchen.
4. Die lokale Router-IP eingeben, meist `192.168.0.1`, und das Passwort für die Weboberfläche des Routers angeben.
5. Die Geräte auswählen, die als Anwesenheitstracker erscheinen sollen.

Für eine manuelle Installation den Ordner `custom_components/pyur_presence` aus diesem Repository nach `/config/custom_components/pyur_presence` kopieren. Danach mit Schritt 3 fortfahren, sobald Home Assistant neu gestartet ist.

## Anwesenheit

- Die Entitäten zeigen **Zuhause**, wenn die Kabelbox das Gerät als aktiv meldet, und **Abwesend**, wenn das Gerät als inaktiv gemeldet wird oder in einer erfolgreichen Abfrage fehlt.
- Bei einer fehlgeschlagenen Router-Abfrage werden die Tracker **nicht verfügbar**. Eine fehlgeschlagene Abfrage erzeugt keinen neuen Abwesenheitsstatus.
- Die Box kann eine WLAN-Trennung verzögert erkennen. Die Abfrage alle 30 Sekunden bestimmt nur, wie oft Home Assistant den gemeldeten Status übernimmt.
- Home Assistant speichert das Router-Passwort im lokalen Integrationseintrag. Zugangsdaten und private Netzwerkdaten bitte aus öffentlichen Fehlerberichten entfernen.

## English

Local presence tracking for the PŸUR Sagemcom F@st 3896-15 cable box. In **Settings → Marketplace → Add from link**, enter `MartinMirwald/ha-pyur-presence` and connect GitHub when prompted. Install **PŸUR Kabelbox** and open its setup flow or add it under **Settings → Devices & services**. Enter the router's private IPv4 address and web UI password, then choose which devices to track. Home Assistant polls the router every 30 seconds. A failed poll marks trackers unavailable. Other router models and ISP firmware are untested.

The modem authentication protocol is also documented in [DOCSight's PŸUR modem notes](https://github.com/itsDNNS/docsight/wiki/Modem-PYUR-FAST3896-15).
