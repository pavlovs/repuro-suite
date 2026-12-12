# Calibration vMaster-CALIB: classifier vs Roman (11.12.2026)

Source: the Fly volume of repuro-suite (pipeline.db and review_research.json), pulled 11.12.2026 afternoon (all 200 decided: Enrich 75, Long list 64, Out 61). Classifier values = first `old_value` per field in `activity_log` since 09.12 (else the current value). Scripts and per-firm CSV: session scratchpad `553412406904\scratchpad\calib\` (build.py, sim.py, calib.csv). All figures below were computed by those scripts.

## 1. Codes: mostly right
- Segment kept on 177 of 200, role kept on 177 of 200. Category set by hand on 40 (Hygiene 17, Other 19, MTI 4).
- The disagreement is in the decision, not the codes.

## 2. Thesis fit vs decision (classifier codes, fit 4 best)
| Thesis fit | Enrich | Long list | Out | n |
|---|---|---|---|---|
| 4 | 39 | 15 | 12 | 66 |
| 3 | 24 | 13 | 19 | 56 |
| 2 | 10 | 13 | 19 | 42 |
| 1 | 2 | 23 | 11 | 36 |

Rule "fit 3-4 Enrich, fit 2 Long list, fit 1 Out" matches 87 of 200 (43.5%; re-derived by a second count).

Research fit (website read, only 73 of 200 have it): 4 = 18 / 2 / 1, 3 = 19 / 6 / 4, 2 = 6 / 3 / 1, 1 = 5 / 3 / 5 (Enrich / Long list / Out).

## 3. Why Roman put firms Out (61, primary reason, hand-mapped from comments, notes and site text)
| Reason | Out | of which matrix fit 3-4 |
|---|---|---|
| Not medtech (IT house, electrician, facility, industrial, other) | 24 | 9 |
| Sanitätshaus / homecare / B2C | 8 | 8 |
| Hygiene / sterilisation | 7 | 4 |
| Lab / pharma / biotech | 6 | 1 |
| Manufacturer (OEM/CDM) | 6 | 0 |
| Consumables distributor | 4 | 4 |
| Startup / too small | 2 | 1 |
| Group-owned / buy-and-build | 2 | 2 |
| Dental | 1 | 1 |
| Duplicate | 1 | 1 |

55 of 61 Outs are "wrong world" (category or exclusion); only 6 follow from the cell. Sanitätshaus 8/8 and consumables 4/4 scored fit 3-4.

## 4. Where the classifier goes wrong (mechanism)
- Sanitätshaus: wheelchairs, rollators, homecare map to `distribution_third_party_devices` = DEV x DST = fit 3. No homecare activity; customer "Consumer" is stored but unused.
- Consumables: `distribution_consumables` maps to OTH, but `SEG_ORDER` lets DEV beat OTH as soon as any device line exists, so consumables dealers land in DEV x DST = fit 3. The "consumables trade" flag only caps the hidden Prio.
- Hygiene: `reprocessing_sterilizer_validation` sits in DEV_SERVICE = DEV x SER = fit 4.
- General IT houses: `it_services_general` becomes MIT as soon as any healthcare customer is named = MIT x SER = fit 4. The "non-medical line" flag is set but has no effect.
- Ownership: "parent group named on site" on 55 firms carries no signal (17 / 21 / 17); research red flags that name a parent group do not reach the thesis fit.
- Matrix cells that break: DST x DEV (fit 3) 25 firms = 8 / 5 / 12; SER x OTH (fit 2) 11 = 1 / 3 / 7; OEM x DEV (fit 1) 21 = 0 / 13 / 8 (Long list, not Out); CDM x DEV (fit 2) 13 = 3 / 8 / 2.

## 5. Flags vs decision (Enrich / Long list / Out)
consumables trade 6/8/6; parent group named on site 17/21/17; non-medical line 5/13/19; axis from secondary activity 9/12/11; lab 4/6/4; OEM vs ASM unconfirmed 7/5/3; software only 3/0/0; no flag 38/20/19.
Staff known for 79 of 200 (unknown: 42 / 40 / 39).

## 6. Roman's calls against the thesis (to check)
1. Enrich although documented as not independent: amtrion.de (GESCO SE subsidiary, research), canvys.de (Richardson Electronics, Nasdaq, research), itd-cart.com (82.5% Soar/TouchPoint; own note 25.11 "NOT independent"), medstor.eu (Stamford group, research), vsat-med.com (100% subsidiary of VSAT GmbH, research). Long list on the same evidence: wiegandsystem.de (Wiegand AG), pasotec.de (Heidrive GmbH).
2. Enrich against the new Sanitätshaus / consumables rule: sanimed.de (site calls itself a Sanitätshaus, homecare), medicareag.ch (Arzt- und Spitalbedarf, homecare), gmd-gruppe.de (online shop, no site text). Long list that the rule makes Out: medcoweb.de (5,500 products), inmedi-service.com (research: core is consumables), gip-handel.info, jf-international.de, suesse.de.
3. Outside DE/AT: digitalxray.ch (Swiss FUJIFILM distributor), medicareag.ch.
4. Dental: ic-med.de (CGM Z1.PRO dental software, intraoral scanners, DentalCAD on the site).
5. One- or two-person firms enriched: valiprax.de (1), semimo-gbr.de (1), voltamed.de (2), medicareag.ch (1), valiplus.de (research: one person). ippen-industries.de went Long list for the same reason.
6. Hygiene split without a rule: Enrich valiplus, valiprax, smpgmbh (research: test lab for manufacturers); Long list dewetec-validierung, huecker-gmbh (research fit 4), schell-service, ha2-medizintechnik; Out medival-mpt, schembera (research fit 4, family-run since 1975).
7. Recodes that look like slips: tubbetec.de MIT to FIT (practice IT house), simpex.de FIT to MIT (medical furniture), med-systeme.com OEM to SER (makes steel furniture).
8. General IT split without a rule: Out netplans, ntfs.cloud, it-fabrik, mahr-edv, kramerundcrew; Long list cdh-computing, bunsieck, leitwerk; Enrich dresden-it (site: IT provider for the City of Dresden's companies and institutions; owner to check).
Not verified: nexus-chili.com (name suggests the NEXUS group; the stored site text does not say).

## 7. Test of a gate (in-sample, data the classifier already holds)
Out first for: Sanitätshaus / homecare, consumables-main dealer, OTH segment or general IT with a non-medical main line, lab dealer, ownership named in research or register notes, .ch. Then Hygiene = Long list; thesis fit 3-4 = Enrich, 1-2 = Long list. Agreement 111 of 200 (55.5%) vs 87. Of the 15 Enrich calls the gate would put Out, most are the items in section 6.

## 8. Approached firms in CALIB (Roman 11.12: "they should not even be in the calibration funnel")
25 of the 200 are approached per the ALLEX batch tag (`briefaktion` in BA1 to BA10 or testbatch; the screen shows "Letter sent in batch N", "Mailed in batch 9/10", "Test letter sent"): BA8 1, BA9 13, BA10 9, testbatch 2. Your calls on them: Enrich 11, Long list 6, Out 8.
meetb, inmedi-service (testbatch); eu-medical (BA8); valiplus, ihr-praxis-partner, koettermann, baldus-medical, schembera, geilert-gmbh, praxis-einrichtung, omnilab, saydamoebel, lean-medical, skills-med, huecker-gmbh, meiners-med (BA9); usmed-medizinprodukte, vsat-med, lasersupport, medival-mpt, hiefer-gmbh, heil-medizintechnik, bundw-service, theralando, opisto-gruppe (BA10).
Whether they were actually approached: no send record found. 0 of the 25 are in the BA1-8 Sent sheets (eu-medical BA8 not found there by domain or name), 0 in the BA9/BA10 e-mail list (116 domains from Roman's cc mailbox), 0 outreach mails in Roman's mailbox for schembera and medival; Flo's own mailbox not checked. 4 of the 13 BA9 rows carry the note "BA9-Tab v6: OUT ... Excluded (RD 22.09)".
Why the tag says sent: `briefaktion` records batch membership. Commit 5f630ab (09.12) set `db.MTI_SENT_BATCHES` = BA1-BA10 + testbatch, after the 08.12 finding that part of BA9/BA10 was e-mailed; the uncommitted Phase 2 screen prints "Mailed in batch 9/10" for every tagged firm. That overstates approaches for BA9, BA10 and testbatch.
Section 9 shows the 175 without them; on all 200 the same steps give 87 / 81 / 98 / 107 / 111 / 113 (classifier) and 99 / 97 / 112 / 115 / 116 / 118 (yours), the same conclusion. The CALIB set builder did not exclude by batch tag.

## 9. Round 2: Roman's matrix edits (11.12)
Edits on the fit scale (4 best): FIT x DST 3 to 2, FIT x ASM 3 to 2, FIT x OEM stays 2, DEV x DST 3 to 2, OEM x POC and OEM x MIT combined (taken as 3; 2 tested, see below). Category not MTI discounted.

| Fit (new) | POC | MIT | FIT | DEV | OTH |
|---|---|---|---|---|---|
| DST | 4 | 4 | 2 | 2 | 1 |
| SER | 4 | 4 | 3 | 4 | 2 |
| ASM | 4 | 4 | 2 | 3 | 1 |
| OEM | 3 | 3 | 2 | 1 | 1 |
| CDM | 2 | 2 | 2 | 2 | 1 |

Agreement with Roman's calls on the 175 non-approached firms (Enrich 64, Long list 58, Out 53). "Classifier" = pre-review codes plus a category derived from data only; "yours" = Roman's codes and Category (OTH = Other when Category is empty).

| Step | Classifier | Yours |
|---|---|---|
| Old matrix, fit 3-4 Enrich / 2 Long list / 1 Out | 75 | 88 |
| New matrix only | 69 | 84 |
| + not MTI minus one step | 82 | 96 |
| + Other = Out, fit 1-2 = Long list | 91 | 100 |
| + dealer with own device service +1 | 95 | 103 |
| + Hygiene capped at 2 (Long list) | 97 | 105 |

Old thesis fit (classifier codes) vs decision, 175: fit 4 = 35 / 14 / 10, fit 3 = 17 / 9 / 13, fit 2 = 10 / 12 / 19, fit 1 = 2 / 23 / 11 (Enrich / Long list / Out).
Final rule (your codes) vs decision, 175: rule Enrich = 52 / 13 / 8, rule Long list = 10 / 30 / 22, rule Out = 2 / 15 / 23.
Of the 12 fit-4 Outs, 2 were approached (schembera BA9, medival-mpt BA10); the other 10 are medworx (Sana), prilogy, activekey, ghg-hamburg, haendschke, heldele, chn-gmbh, ibo-gmbh.at, netplans, ntfs.cloud.
The figures and lists below this line are from the 200-firm run and still include the approached firms.

Why the service lift: Roman's DEV dealers with device service in the website research: Enrich 5, Long list 1, Out 0; without: 3 / 4 / 12. Without the lift DEV x DST = 2 sends glinik.at, k-m-t.at, lasersupport.de, sm-medizintechnik.de to Long list.

Residual at 118 (Roman's codes): 17 Enrich by rule / Long list by Roman, 9 Enrich / Out, 11 Long list / Enrich, 4 Out / Enrich, 16 Out / Long list, 25 Long list / Out.
Main cases (lists from the 116 and 118 variants):
- Out at fit 3-4 (9): medworx.team (owned by Sana), acl-america.com (duplicate of acl-mea), medicalcooling.com (startup), chn-gmbh.de (electrical installer), netplans.de (general IT), prilogy-systems.at (power supply, Austria), georgegger.at and talktools-gmbh.de (Sanitätshaus-type, Category not set), schembera.de (steriliser service, Category not set). None of these is a matrix question: ownership, duplicate, startup, not-medtech and Category are gate signals.
- Enrich at fit 1-2: CDM firms throl.de, peramed.de, trirad.de, ondal.de, canvys.de (Roman's CDM calls split 5 / 11 / 5); FIT x ASM dr-mach.de, heyer-aerotech.de (cell lowered to 2 but both enriched); bon.de, sanimed.de (DEV dealers without service); meiners-med.de, gmd-gruppe.de, vizacon.de, skills-med.de (Category Other or OTH).
- Long list at fit 3-4: Hygiene and firm-level reasons (ippen one person, maerz-network 250 staff and owner unclear, wiegandsystem subsidiary, ha2 107 staff, radstaak two people), general IT (cdh-computing, bunsieck), FIT firms (saydamoebel, theralando, hauser, ihr-praxis-partner, steinmetz, koettermann), tubbetec.de (recoded MIT to FIT).

## 10. Open sets
- vMaster: 500 undecided; the gate flags 51 Sanitätshaus and 37 consumables candidates (keyword and flag hits, to check).
- vMaster-CS (Chris): 9 Enrich firms hit the Sanitätshaus gate (e.g. mepromed.info, saegeling-mt.de, jochummed.de, butz-medizintechnik.de); check before register credits are spent.

## 11. Rules decided by Roman, 11.12 evening (session 2, Fly pull 11.12 ~16:30 UTC)
Basis: 175 CALIB firms without a BA8/BA9/BA10/testbatch tag. Old rule (fit 3-4 Enrich, 2 Long list, 1 Out) = 75 of 175 on classifier codes, 88 on Roman's codes (re-derived through `taxonomy_v2.cell_prio`).
- Wrong business = Out whatever the cell: not medtech, Sanitätshaus / OTH x DST, lab / pharma, dental. Category Other (or "customers don't fit") must remove fit 3-4.
- General IT: MIT x SER only for practice-type IT (practice software partners); some non-health clients are fine. A Systemhaus where clinics are one sector of many = Out.
- Ownership (group, PE, subsidiary) = Out.
- Consumables and Hygiene = Long list, never Enrich.
- Own devices = OEM (no recode to CDM to steer the fit).
- OEM makers (DEV x OEM) = Long list (Roman confirmed 11.12 evening; could be ASM). His 5 OEM Outs (neuromedex, oertli, ossenberg, tomed, copen) become Long list.
- BA9/BA10/testbatch firms stay on Enrich (tag alone = not approached).
Agreement with Roman's original calls under these rules (business type hand-labelled from site text, comments and research): 126 of 175 with OEM = Long list, 106 with OEM = Out.
Not about business type (no rule yet): size (ippen 1 person, maerz 250 staff, fairmed.at, hauser.at on Long list while 1-2 person firms are on Enrich); acl-america (duplicate of acl-mea) and medicalcooling (startup) carry no Out reason; tubbetec recode MIT to FIT; anovica, medcom-online Out at fit 2 without comment.
Research fit (fit-v3) now scored for all 175 and 653 of 678 incl. the undecided pool (research.db, 11.12); per-firm lists: `data/output/261211_CALIB_fit_mismatch_175.csv`, `261211_CALIB_rules_residual_49.csv`.
