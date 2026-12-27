# CLK–Q–01: Klikkerlokalisert kompetanseforsterkning

Status: HYPOTESE — IKKE VERIFISERT

## Kjerneidé

En ekstern klikker-/feedbackmekanisme kan brukes i to trinn:

1. Feedback etablerer søkeområdet ved å skille ønsket fra uønsket utførelse.
2. Aktiveringsanalyse identifiserer et internt subrom Q som bærer den ønskede kompetansen.
3. Q brukes deretter til selektiv forsterkning eller konsolidering.
4. Kompetansen må verifiseres på nye oppgaver uten den opprinnelige feedbacken.

Dette er ikke en påstand om at en separat kompetansemodul finnes. Q er et kandidat-subrom i modellens aktiveringsrom, og må behandles som en instrumentelt identifisert hypotese inntil transfer og retensjon er dokumentert.

## Hovedhypotese H1

Klikkerfeedback kan fungere som et lokaliseringssignal for intern kompetanse. Selektiv forsterkning av den lokaliserte representasjonen gir bedre sample efficiency, transfer og retensjon enn output-trening alene.

feedback → lokalisering av Q → selektiv forsterkning → transfer uten feedback → verifisert kompetansepakke

## Nullhypotese H0

Q tilfører ingen reell læringsverdi. Eventuell forbedring skyldes bare mer supervisjon, promptformat, ekstra trening, tilfeldig aktiveringsendring eller overtilpasning.

## Eksperimentdesign

### Fase 0 — Frysning

Frys modell, datasett, oppgaver, evalueringskriterier, random seeds, lag, aktiveringspunkt og compute-budsjett.

Del datasettet i:

- D_train: klikker- og treningsoppgaver
- D_dev: valg av Q og hyperparametere
- D_transfer: nye formuleringer og oppgaver
- D_holdout: uåpnet slutt-test

Q skal ikke bestemmes fra D_holdout.

### Fase 1 — Klikkerlokalisering

Modellen løser oppgaver med ekstern feedback. For hvert eksempel lagres input, output, korrekthet, feedback, aktiveringer, token-/compute-bruk og eventuell begrunnelse. Ingen vektoppdatering skjer i denne fasen.

### Fase 2 — Identifiser Q

Bruk D_train til å finne lag og retning/subrom som skiller korrekt kompetanseutførelse fra feil eller tilfeldig utførelse.

Test én retning, kontrastiv retning, todimensjonalt subrom, sparse subrom og lagspesifikke subrom. Q må velges før transfer-testen.

### Fase 3 — Forsterkning

Kjør minst fire armer med samme data- og compute-budsjett:

- A: vanlig output-trening
- B: output-trening + tilfeldig subrom med matchet dimensjon og norm
- C: output-trening + Q-styrt aktiveringsintervensjon
- D: output-trening + Q-projisert vektoppdatering

Arm C tester styring i aktiveringsrommet. Arm D tester faktisk konsolidering i modellvektene.

### Fase 4 — Transfer

Test uten klikkerfeedback på nye formuleringer, nye objekter, nye domener og lengre oppgaver.

Primærspørsmålet er: Virker kompetansen når klikkeren er borte?

### Fase 5 — Retensjon og skade

Test etter pause, ny trening, modellkomponering, kvantisering og kontekstendring. Mål katastrofal glemsel, overgeneralisering, interferens og ressursbruk.

## Måleparametere

Primære:

- læringshastighet
- sample efficiency
- transfer-score
- retensjon
- verifisert korrekt oppgave per joule/token

Sekundære:

- Q-stabilitet
- lag- og modellavhengighet
- train/dev/holdout-gap
- interferens med eksisterende kompetanse
- ytelse uten feedback
- kostnad per verifisert forbedring

## Falsifikasjon

H1 falsifiseres dersom:

- C eller D ikke slår A ved likt budsjett
- forbedringen forsvinner på D_transfer
- tilfeldig matchet subrom gir samme effekt
- Q varierer fritt mellom oppgaver uten stabil struktur
- modellen fortsatt trenger klikkerfeedback
- Q-forsterkning gir bedre treningsscore, men dårligere transfer eller retensjon
- effekten skyldes bare promptformat eller ekstra supervisjon

## Sterk støtte

Sterk støtte krever at Q-forsterkning gir bedre transfer, lavere databehov og høyere retensjon enn kontrollarmene, med effekt på uåpnet holdout og uten tilsvarende skade på andre oppgaver.

## Metodisk reservasjon

Paperet som utløste hypotesen bruker modellens egne vurderinger til å identifisere subrommet. Det gir risiko for sirkularitet. CLK–Q–01 må derfor bruke uavhengig feedback, randomiserte matched-subrom, forhåndsregistrert valg av Q og uåpnet transfer-test.

## Status

Dette er en forskningshypotese, ikke et etablert funn. Den kan bli en mekanisme for kompetansekompilering dersom Q-lokalisering, selektiv forsterkning og transfer verifiseres uavhengig.