# Reporting review evidence notes

This review uses the November 30, 2026 utility snapshots. The figures below were rechecked from the saved normalized records and derived grid. A service edit, the date a utility studied a circuit, and the date the records were retrieved describe different events.

| Check | What the evidence supports |
| --- | --- |
| AEP Ohio coverage | 34,710 of 35,075 shared-grid hexagons with AEP Ohio load records have usable results. The denominator contains the published grid records. Assessing AEP Ohio’s stated system coverage would require a full system inventory or comparable information about excluded equipment. |
| AEP Ohio study ceiling | 2,592 Ohio source load areas report 7,500 kW in the area field. The circuit maximum is a different field. Reaching the ceiling leaves higher capacity unmeasured. |
| AES Ohio zeros | Of 18,724 source load areas, 13,107 contain an unstudied zero, 605 contain a modeled zero with a constraint, and six contain a modeled zero with no reason recorded. |
| FirstEnergy possible placeholders | 14,108 of the 70,952 source load areas show 0.16 MW and name Thermal for Load with zero in that source field. The project flags this pattern. Its meaning remains unconfirmed by FirstEnergy. |
| Duke Energy Ohio queue and map values | The November records include 577.2 MW queued for one source area. Duke colors its official load map by the area minimum. The shared grid uses the area maximum. The company’s displayed and downloadable totals still need a common release date and calculation before they can be reconciled. |
| Reporting cadence and scale | Duke’s May, August and November files show a publication cadence. Other utilities’ service edits leave the scope of each refresh unclear. The observed scale bar leaves the full required scale range unverified. |

## Comparison with IREC

The [saved December 2 PUCO filing](https://saramgutierrez.github.io/ohio-grid-watch/documents/irec-ohio-hosting-capacity-workshop-2026-11-17.pdf) includes Shay Banton’s November 17 slides as Attachment 1. PDF page 9 defines the stages and page 13 gives IREC’s preliminary Ohio ratings. The [roadmap comparison](https://saramgutierrez.github.io/ohio-grid-watch/analysis.html#roadmap) pairs those ratings with observations from the November 30 utility snapshot.

The comparison treats published area summaries as the initial stage for spatial detail. FirstEnergy’s mapped substation locations and voltage support the intermediate stage for substation context. All four utilities have separate generation and load maps. Duke’s May, August and November releases establish its recent publication cadence. A full Stage 2 update determination also needs evidence of event-triggered updates. A queryable ArcGIS service establishes access to records and leaves the public map’s CSV export capability open. The workshop slide gives the presentation date. The dates of the observations IREC used for its ratings remain unspecified.

The 2021 IREC guide distinguishes how finely the utility models capacity from how finely it publishes results (§9). It also distinguishes a release schedule from changes to load, generation or equipment that trigger a circuit update (§6), and describes map, API, table and GIS access as separate ways to serve users (§11). [Key Decisions for Hosting Capacity Analyses](https://irecusa.org/resources/key-decisions-for-hosting-capacity-analyses/)

The 2022 NREL and IREC report describes evidence of a validation process, including checks of circuit models against field conditions (§4.2), screening blanks, zeros, duplicates and large release-to-release changes (§4.3, Table 8), and tracking user reports and fixes (§§4.4–4.5). These checks help explain which records would support a stage. The national guidance provides no additional evidence about the Ohio utilities’ November 30 practices. [Data Validation for Hosting Capacity Analyses](https://irecusa.org/our-work/hosting-capacity-analysis-data-validation/)
