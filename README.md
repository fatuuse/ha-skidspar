# Skidspår för Home Assistant

[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2025.8+-blue?logo=home-assistant)](https://www.home-assistant.io/)
[![Release](https://img.shields.io/github/v/release/fatuuse/ha-skidspar)](https://github.com/fatuuse/ha-skidspar/releases)
[![HACS](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://hacs.xyz)
[![skidspar.se](https://img.shields.io/website?url=https%3A%2F%2Fwww.skidspar.se&label=skidspar.se)](https://www.skidspar.se)
[![Tester och kontroller](https://img.shields.io/github/check-runs/fatuuse/ha-skidspar/main?label=tester)](https://github.com/fatuuse/ha-skidspar/actions)
[![Installationer](https://img.shields.io/badge/dynamic/json?label=installationer&query=%24.skidspar.total&url=https%3A%2F%2Fanalytics.home-assistant.io%2Fcustom_integrations.json)](https://analytics.home-assistant.io/custom_integrations.json)

Följ längdskidspår från [skidspar.se](https://www.skidspar.se): när spåren senast spårades, omdömen, meddelanden och nya rapporter.

Skidspar.se har inget dokumenterat API, och `api.skidspar.se` stänger ute automatiska hämtningar i sin `robots.txt`, så det används inte. Integrationen läser samma data som anläggningssidan själv laddar: först den lätta `.data`-varianten av sidan (bara anläggningsdelen) och, om den inte går att läsa, sidans HTML. Det är ett anrop per uppdatering, och det anropet innehåller alla spår och rapporterna.

> [!NOTE]
> Integrationen är inte skapad av, godkänd av eller kopplad till Skidspår.se. Den läser sajtens publika sidor och saknar stöd från sajtens ägare. Ändrar sajten sina sidor, sin data eller sina villkor kan integrationen sluta fungera, utan förvarning. Använd den på egen risk.

## Vad du får

En enhet per anläggning. De spår du följer läggs på samma enhet.

För anläggningen:
- **Senaste rapport**: kommentaren i den senaste rapporten. Attribut: datum, betyg, om den kommer från anläggningen. Författarens namn sparas inte.
- **Senaste rapport datum**.
- **Meddelande**: anläggningens meddelande (hela texten finns i attributet `full_text`).
- **Senast hämtad** (diagnostik).
- **Uppdatera nu** (knapp): hämtar senaste status direkt, utanför schemat. Tryck inom 30 sekunder efter en hämtning ignoreras.
- **Anläggningsuppdatering** (event): `new_report` när en ny rapport syns (med kommentar, betyg och datum som attribut).

För varje spår du följer (namnet börjar med spårets namn):
- **… senast spårat**: tidpunkt. Attribut: tid för klassiskt och skate, längd, aktivt, klassiskt spår, skatespår, belysning, konstsnö, hund tillåten, spåravgift, spår-id och länk.
- **… omdöme**: stjärnbetyg 0–5 (snitt, en decimal), klassiskt i första hand, annars skate. Attribut: omdöme klassiskt och skate, som tal och som sajtens ord (`Bra`, `Helt okej` …).
- **… uppdatering** (event): `groomed` när spåret har spårats, `status_changed` när omdömet ändras.

Events skickas inte vid omstart, bara när något ändras mellan två uppdateringar.

## Installation

[![Lägg till i HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=fatuuse&repository=ha-skidspar&category=integration)

1. HACS → Integrationer → ⋮ → Anpassade arkiv → lägg till repot som *Integration*.
2. Installera **Skidspår** och starta om Home Assistant.
3. Inställningar → Enheter och tjänster → Lägg till integration → **Skidspår**.
4. Sök på anläggningens namn eller klistra in länken, och välj sedan spår.

## Uppdatering

Var sjätte timme som standard (06:00, 12:00 och 18:00, mellan 06:00 och 22:00). Intervall (1–18 timmar) och timmar ändras i Alternativ. Ett slut före starten (t.ex. 22–06) går över midnatt. Home Assistant hämtar också vid start.

**Hänsyn till sajten:** alla anrop, från alla anläggningar och sökningen, hålls minst 3 sekunder isär. Tidsgränser och serverfel (5xx) prövas igen två gånger (efter 5 och 15 sekunder). Svarar sajten HTTP 429 (eller 503 med `Retry-After`) pausas alla anrop så länge sajten ber om, annars 15 minuter.

**Lugna perioder:** har inget spår spårats och ingen rapport skrivits på 48 timmar hämtas anläggningen högst var tolfte timme (06:00 och 18:00 med standardtider). Det vanliga intervallet gäller igen så fort något nytt syns.

**Lågsäsong:** har inget spår spårats och ingen rapport skrivits på 14 dagar hämtas anläggningen bara en gång per dygn (vid starttimmen). Så fort något nytt syns gäller det vanliga intervallet igen. Knappen *Uppdatera nu* fungerar alltid.

## Automation

Färdiga exempel finns i mappen [`examples/`](examples/):

- [`alla-spar.yaml`](examples/alla-spar.yaml): **en** automation för alla spår och anläggningar, via bus-eventet `skidspar_update`.
- [`nypistat.yaml`](examples/nypistat.yaml): notis när ett spår har spårats.
- [`omdome-andrat.yaml`](examples/omdome-andrat.yaml): notis när omdömet ändras.
- [`forsta-snon.yaml`](examples/forsta-snon.yaml): approximation av första snön för säsongen.
- [`ny-rapport.yaml`](examples/ny-rapport.yaml): notis vid ny rapport på anläggningen.

Byt `notify`-tjänst (och entitetsnamn i de enskilda exemplen). Kopiera in i en ny automation (⋮ → Redigera i YAML).

### Event på event-bussen

Vid varje upptäckt ändring skickas även eventet `skidspar_update` (förutom event-entiteterna). Data:

| Nyckel | Innehåll |
|---|---|
| `change` | `groomed`, `status_changed` eller `new_report` |
| `facility`, `facility_path`, `facility_id` | anläggningen |
| `trail_id`, `trail_name` | spåret, med längd i namnet, t.ex. `Konstsnöspår (2,5 km)` (tomma för `new_report`) |
| `last_groomed`, `last_groomed_classic`, `last_groomed_skate` | vid `groomed` |
| `classic_quality`, `skate_quality`, `previous_…` | vid `status_changed` |
| `report_id`, `created`, `comment`, `grade`, `by_admin`, `new_reports` | vid `new_report` |
| `report_trail_ids`, `report_trail_names` | spåren rapporten gäller (om användaren angett spår) |
| `report_classic_rating`, `report_skate_rating` | betyg 0,5–5, bara om rapporten gäller exakt ett spår |
| `report_classic_rating_text`, `report_skate_rating_text` | betyget i ord, t.ex. `Helt okej` |
| `report_classic_groomed`, `report_skate_groomed` | när spåret enligt den som rapporterar senast spårades: `Nyspårat`, `Igår`, `+2 dagar`, `+4 dagar` eller `+7 dagar` |
| `automated`, `unverified` | 1 för automatiska rapporter (t.ex. öppet/stängt-meddelanden) respektive overifierade rapporter |

Skickas inte vid omstart eller första hämtningen. Rapportförfattarnas namn tas aldrig med.

## Felsökning

- **Diagnostik**: Enheter och tjänster → Skidspår → ⋮ → Ladda ner diagnostik.
- **Debug-loggning**:
  ```yaml
  logger:
    logs:
      custom_components.skidspar: debug
  ```
- Om en anläggning eller ett spår försvinner från sajten, eller sidan inte går att läsa, visas ett ärende under Reparationer.
- Lägger anläggningen till ett nytt spår visas en varning under Reparationer. Den försvinner när du sparar Alternativ, med eller utan det nya spåret.
- Alternativ går att öppna även när sajten inte svarar; den senast hämtade datan används.

## Begränsningar

- Sajten kan ändra formatet på den inbäddade datan. Då blir sensorerna otillgängliga med ett tydligt fel i loggen och ett ärende.
- Sidan visar bara de senaste rapporterna.
