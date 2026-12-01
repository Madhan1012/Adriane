# Ariadne Phase 0c — Answers for Claude

Seed: `20261201`. Raw data was read only. Scripts: `REPORTS/Artifacts/AfTS-Db_v3_Phase0c/scripts/`; results: `REPORTS/Artifacts/AfTS-Db_v3_Phase0c/results/`. All YES/NO statements state the literal criterion and the numbers used.

## Required answers

1. Did V-A reproduce the 0b figures exactly? (State differences.) — **YES** — Criterion: exact equality of largest-component node fraction, hubs in largest component and mutually reachable hub-pair percentage; V-A = 0.9766456406931613, 464, 97.46132559089054; Phase 0b = 0.9766456406931613, 464, 97.46132559089054; differences: largest_component_node_fraction: difference = 0.0; hubs_in_largest_component: difference = 0; hub_pairs_mutually_reachable_pct: difference = 0.0. (Task 0c-1)
2. In V-B (open rail only), is the largest-component fraction of nodes at least 90%? (State it.) — **YES** — Criterion: largest-component nodes / all nodes >= 0.90; V-B open = 2,110,981/2,170,173 = 0.9727247551232091; open+rehabilitation second run = 2,112,891/2,170,173 = 0.9736048692892225. (Task 0c-1)
3. In V-C (freight-usable transfers), are at least 90% of hubs in the largest component? (State the count.) — **YES** — Criterion: hubs in largest component / all hubs >= 0.90; 464/470 = 98.723404%. (Task 0c-1)
4. In V-D (secondary-and-above roads), are at least 90% of hubs in the largest component? (State the count.) Which hubs are outside? — **NO** — Criterion: hubs in largest component / all hubs >= 0.90; 373/470 = 79.361702%; 97 hubs are outside (all airports; full list in section 0c-1). (Task 0c-1)
5. What fraction of hub pairs is mutually reachable in V-D? (Also with tertiary added.) — **YES** — Criterion: mutually reachable hub pairs / all hub pairs; V-D = 69,378/110,215 = 62.947874608719324%; V-D plus tertiary = 69,378/110,215 = 62.947874608719324%. (Task 0c-1)
6. How many freight-usable transfer links exist, and how many hubs have at least one? — **YES** — Criterion: `usage_type` in ['freight', 'freight/passenger']; 1,842 links; 467 of 470 hubs touch at least one. (Task 0c-1)
7. Is East Africa {KEN, UGA, TZA, RWA, BDI} land-contiguous per country_adjacency.csv, and are at least 90% of its hubs in its own largest component in V-D? — **NO** — Criterion: both induced-subgraph contiguity and hub fraction >= 0.90; land_contiguous = TRUE, hubs in own largest component = 17/44 = 38.636364%; hub-pair reachability = 191/946 (20.190275%). (Task 0c-2)
8. Same question for Southern Africa and for West Africa. (Two answers.) — **Southern Africa: NO; West Africa: NO** — Criterion: both induced-subgraph contiguity and hub fraction >= 0.90. Southern Africa: land_contiguous = TRUE, 10/49 = 20.408163%; West Africa: land_contiguous = TRUE, 13/40 = 32.500000%. (Task 0c-2)
9. Does any land-contiguous group of 4 to 7 countries contain at least 1 seaport, 1 IWW port, 1 airport and 500 km of open rail in V-D? (List the top three.) — **YES** — Criterion: induced-subgraph contiguity, seaports >= 1, IWW ports >= 1, airports >= 1 and open-rail length >= 500 km; 57,716 groups pass out of 1,000,000 enumerated; cap = 1,000,000, capped = True. Top three: AGO; BEN; BFA; DZA; EGY; LBY; TUN (41 hubs in largest component); AGO; BEN; BWA; DZA; EGY; LBY; TUN (40 hubs in largest component); AGO; BEN; BFA; DZA; EGY; LBY; SDN (38 hubs in largest component). (Task 0c-2)
10. For seaports, are time_*_h and capacity_*_tons non-null for more than 50% of seaports? (State both percentages.) — **YES** — Criterion: mean non-null percentage across the five fields in each group > 50% of 178 seaports; time_*_h = 69.213483% (field range 56.741573–76.404494%); capacity_*_tons = 68.876404% (field range 55.617978–75.842697%). (Task 0c-3)
11. Are airline routes directed (reciprocal edges present for at least 90% of routes)? — **YES** — Criterion: reciprocal A→B and B→A present for >= 90% of route edges; 1,010/1,034 = 97.678917%; reciprocal unordered pairs = 520/529, self-loops = 0. The edge table stores directed rows, but reciprocal rows cover the stated criterion. (Task 0c-4)
12. Are the road shortest-path / great-circle ratios in 0c-5 between 1.0 and 2.0 for all 5 pairs? (List them.) — **NO** — Criterion: every ratio >= 1.0 and <= 2.0 for all five seeded pairs; ratios = 1.398618, 1.926813, 2.375057, 1.676180, 1.816833; 1 of 5 outside the interval. Graph: V-D land edges (open rail, motorway/trunk/primary/secondary roads, freight-usable multimodal access links), symmetric minimum length per node pair. (Task 0c-5)
13. Is anything blocked or unfinished? (List exactly what and why.) — **NO** — Criterion: no task 0c-1 to 0c-5 incomplete; all scripts ran and all results were saved. Enumeration cap status: True at 1,000,000 groups. (Tasks 0c-1 to 0c-5)

## 0c-1 — Four graph variants

Node universe: all endpoints of all six edge layers plus all five node layers = 2,170,173 nodes. Hub set: all airports + maritime nodes with `infra='port'` + IWW nodes with `infra='IWW port'` = 470. All variants use scipy.sparse; no NetworkX was used for roads.

| Variant | Edge records | Unique undirected edges | Nodes | Components | Largest component nodes | Largest fraction | Hubs in largest | Hub pairs reachable | Hub-pair % |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| V-A | 2,310,184 | 2,304,101 | 2,170,173 | 362 | 2,119,490 | 0.9766456406931613 | 464/470 | 107,417/110,215 | 97.46132559089054 |
| V-B-open | 2,301,230 | 2,295,160 | 2,170,173 | 9,209 | 2,110,981 | 0.9727247551232091 | 464/470 | 107,417/110,215 | 97.46132559089054 |
| V-B-open-rehabilitation | 2,303,194 | 2,297,124 | 2,170,173 | 7,250 | 2,112,891 | 0.9736048692892225 | 464/470 | 107,417/110,215 | 97.46132559089054 |
| V-C | 2,294,414 | 2,291,752 | 2,170,173 | 9,267 | 2,108,680 | 0.9716644709891792 | 464/470 | 107,417/110,215 | 97.46132559089054 |
| V-D | 2,079,239 | 2,076,764 | 2,170,173 | 215,222 | 1,871,380 | 0.8623183497352516 | 373/470 | 69,378/110,215 | 62.947874608719324 |
| V-D-plus-tertiary | 2,153,478 | 2,150,999 | 2,170,173 | 142,352 | 1,920,309 | 0.8848644785461804 | 373/470 | 69,378/110,215 | 62.947874608719324 |

V-A reproduction against Phase 0b:

| Metric | Phase 0b | V-A | Difference |
| --- | ---: | ---: | ---: |
| `largest_component_node_fraction` | 0.9766456406931613 | 0.9766456406931613 | 0.0 |
| `hubs_in_largest_component` | 464 | 464 | 0 |
| `hub_pairs_mutually_reachable_pct` | 97.46132559089054 | 97.46132559089054 | 0.0 |

`africa_multimodal.gpkg::edges.usage_type` distinct values and counts:

| Usage value | Count | Freight-usable |
| --- | ---: | --- |
| `passenger` | 6,816 | FALSE |
| `freight/passenger` | 1,228 | TRUE |
| `freight` | 614 | TRUE |

Freight-usable transfer links = 1,842; hubs touching at least one = 467/470.

Hubs outside the V-D largest component (97 rows):

| Hub ID | Name | Country | Hub type | Component label |
| --- | --- | --- | --- | ---: |
| `airportn_2` | AbouBakr Belkaid | DZA | airport | 40106 |
| `airportn_6` | Ain Beida Airport | DZA | airport | 203971 |
| `airportn_7` | Ain Draham | TUN | airport | 67147 |
| `airportn_9` | Al Alamain International Airport | EGY | airport | 210766 |
| `airportn_10` | Alula Aba Nega | ETH | airport | 178680 |
| `airportn_14` | Arua | UGA | airport | 210100 |
| `airportn_16` | Aswan International Airport | EGY | airport | 181589 |
| `airportn_17` | Asyut | EGY | airport | 131650 |
| `airportn_18` | Atar International Airport | MRT | airport | 202425 |
| `airportn_19` | Bahar Dar | ETH | airport | 176045 |
| `airportn_24` | Bazaruto Island Airport | MOZ | airport | 149402 |
| `airportn_26` | Bejaia Airport | DZA | airport | 204176 |
| `airportn_27` | Benguerra Island Airport | MOZ | airport | 146466 |
| `airportn_28` | Beni Mellal National | MAR | airport | 17441 |
| `airportn_30` | Berbera | SOM | airport | 214787 |
| `airportn_36` | Bouake Airport | CIV | airport | 202100 |
| `airportn_39` | Bukoba | TZA | airport | 212836 |
| `airportn_40` | Bunia | COD | airport | 210076 |
| `airportn_42` | Cabinda | AGO | airport | 205326 |
| `airportn_45` | Cap Skirring | SEN | airport | 214850 |
| `airportn_48` | Charif Al Idrissi | MAR | airport | 202660 |
| `airportn_50` | Chimoio Airport | MOZ | airport | 211658 |
| `airportn_53` | Dag-Dag | MLI | airport | 202422 |
| `airportn_56` | Dongola | SDN | airport | 125785 |
| `airportn_59` | El Arish International | EGY | airport | 213921 |
| `airportn_60` | El Obeid | SDN | airport | 210151 |
| `airportn_64` | Ferhat Abbas | DZA | airport | 204010 |
| `airportn_68` | Gardabya | LBY | airport | 206036 |
| `airportn_69` | Garoua International | CMR | airport | 58666 |
| `airportn_73` | Guemar | DZA | airport | 40094 |
| `airportn_74` | Gulu | UGA | airport | 213526 |
| `airportn_76` | Hammamet | TUN | airport | 68007 |
| `airportn_80` | Impfondo | COG | airport | 63289 |
| `airportn_81` | Indigo Bay Lodge | MOZ | airport | 149379 |
| `airportn_82` | Inhambane | MOZ | airport | 142608 |
| `airportn_83` | International Airport | EGY | airport | 214236 |
| `airportn_89` | Kaduna | NGA | airport | 203330 |
| `airportn_90` | Kamembe | RWA | airport | 117678 |
| `airportn_93` | Kasenga Airport | COD | airport | 118551 |
| `airportn_94` | Kassala | SDN | airport | 213812 |
| `airportn_102` | Kisumu | KEN | airport | 211947 |
| `airportn_105` | Kuruman Airport | ZAF | airport | 207973 |
| `airportn_106` | Labraq | LBY | airport | 210744 |
| `airportn_109` | Leopold Sedar Senghor International | SEN | airport | 197712 |
| `airportn_112` | Lokichogio Airport | KEN | airport | 213546 |
| `airportn_114` | Luderitz | NAM | airport | 204680 |
| `airportn_119` | Malakal | SSD | airport | 175815 |
| `airportn_121` | Manu Dayak International Airport | NER | airport | 205812 |
| `airportn_123` | Maradi Airport | NER | airport | 37587 |
| `airportn_124` | Marillac | MDG | airport | 214331 |
| `airportn_125` | Marsa Alam International Airport | EGY | airport | 213680 |
| `airportn_126` | Massawa International | ERI | airport | 213861 |
| `airportn_127` | Matmata Airport | TUN | airport | 66339 |
| `airportn_130` | Mavivi | COD | airport | 209391 |
| `airportn_134` | Mersa Matruh | EGY | airport | 210956 |
| `airportn_135` | Mfuwe | ZMB | airport | 145697 |
| `airportn_138` | Mogador Airport | MAR | airport | 17446 |
| `airportn_140` | Mohamed Khider Airport | DZA | airport | 204009 |
| `airportn_144` | Mostepha Ben Boulaid Airport | DZA | airport | 204271 |
| `airportn_146` | Mtwara | TZA | airport | 164896 |
| `airportn_156` | Nefta | TUN | airport | 65644 |
| `airportn_157` | Ngaoundere | CMR | airport | 205548 |
| `airportn_161` | Noumerat | DZA | airport | 40124 |
| `airportn_163` | Nyala | SDN | airport | 210155 |
| `airportn_165` | Ondjiva | AGO | airport | 204957 |
| `airportn_167` | Osubi | NGA | airport | 202962 |
| `airportn_171` | Ouarzazate | MAR | airport | 19437 |
| `airportn_172` | Oued Irara | DZA | airport | 204290 |
| `airportn_182` | Quelimane | MOZ | airport | 211692 |
| `airportn_183` | Rabah Bitat | DZA | airport | 204055 |
| `airportn_184` | Rabil Airport | CPV | airport | 214914 |
| `airportn_187` | Rughenda Airport | COD | airport | 117855 |
| `airportn_188` | Rumbek Airport | SSD | airport | 210164 |
| `airportn_189` | Saint Louis | SEN | airport | 197242 |
| `airportn_190` | Sais | MAR | airport | 202662 |
| `airportn_191` | Salak | CMR | airport | 205786 |
| `airportn_193` | Sambava | MDG | airport | 214588 |
| `airportn_194` | San Pedro | CPV | airport | 215001 |
| `airportn_195` | Sania Ramel Airport | MAR | airport | 202661 |
| `airportn_197` | Sebha | LBY | airport | 206275 |
| `airportn_199` | Setif | DZA | airport | 203941 |
| `airportn_200` | Sharm el-Sheikh Interrnational | EGY | airport | 214309 |
| `airportn_201` | Singita Safari Lodge | ZAF | airport | 206787 |
| `airportn_204` | Spriggs Payne | LBR | airport | 10597 |
| `airportn_205` | Sun City | ZAF | airport | 90771 |
| `airportn_206` | Taba International Airport | EGY | airport | 186901 |
| `airportn_207` | Tazadit | MRT | airport | 14809 |
| `airportn_209` | Tindouf | DZA | airport | 202640 |
| `airportn_210` | Tiska | DZA | airport | 205811 |
| `airportn_213` | Toliara | MDG | airport | 189568 |
| `airportn_222` | Yaounde-Ville Apt | CMR | airport | 205596 |
| `airportn_224` | Zarsis Airport | TUN | airport | 206035 |
| `airportn_225` | Zenata | DZA | airport | 204326 |
| `airportn_226` | Ziguinchor | SEN | airport | 214857 |
| `airportn_227` | Zinder Airport | NER | airport | 205814 |
| `airportn_228` | Sân Bay Dr. Antonio Agostinho Neto Angola International Airport | AGO | airport | 8749 |
| `airportn_1658` | RAF Station | SHN | airport | 9779 |

## 0c-2 — Land-contiguous regions

Adjacency source: country pairs with road edges (all classes) or open-rail edges where `from_iso3 != to_iso3`; air, sea, IWW and multimodal links ignored. Country pairs in `country_adjacency.csv`: 317. Candidate contiguity is the induced subgraph restricted to the candidate countries.

| Region | Countries | Contiguous | Airports | Seaports | IWW ports | Hubs | Open rail km | Secondary+ road km | Freight transfers | Hubs in own largest | Hub fraction | Reachable pairs | Pair % |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| East Africa | KEN; UGA; TZA; RWA; BDI | TRUE | 19 | 8 | 17 | 44 | 5243.792 | 78599.170 | 198 | 17 | 38.636364% | 191/946 | 20.190275% |
| Southern Africa | ZAF; MOZ; ZWE; ZMB; BWA; MWI | TRUE | 33 | 15 | 1 | 49 | 29666.669 | 145392.385 | 470 | 10 | 20.408163% | 276/1176 | 23.469388% |
| West Africa | NGA; BEN; TGO; GHA; CIV; BFA; NER | TRUE | 18 | 22 | 0 | 40 | 3972.631 | 123343.448 | 114 | 13 | 32.500000% | 78/780 | 10.000000% |

Enumeration: connected groups of 4–7 countries; cap = 1,000,000; groups enumerated = 1,000,000; capped = True; groups passing filter = 57,716. Filter: at least 1 seaport, 1 IWW port, 1 airport and 500 km of open rail in V-D.

| Rank | Countries | Airports | Seaports | IWW ports | Hubs | Open rail km | Secondary+ road km | Freight transfers | Hubs in largest | Hub fraction | Reachable pairs | Pair % |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | AGO; BEN; BFA; DZA; EGY; LBY; TUN | 55 | 56 | 8 | 119 | 14852.594 | 232667.030 | 454 | 41 | 34.453782% | 820/7021 | 11.679248% |
| 2 | AGO; BEN; BWA; DZA; EGY; LBY; TUN | 57 | 56 | 8 | 121 | 15336.726 | 232197.800 | 464 | 40 | 33.057851% | 780/7260 | 10.743802% |
| 3 | AGO; BEN; BFA; DZA; EGY; LBY; SDN | 53 | 50 | 14 | 117 | 14228.577 | 231574.665 | 420 | 38 | 32.478632% | 703/6786 | 10.359564% |
| 4 | AGO; BEN; BFA; EGY; LBY; MAR; TUN | 51 | 57 | 8 | 116 | 12984.209 | 177375.042 | 436 | 38 | 32.758621% | 703/6670 | 10.539730% |
| 5 | AGO; BEN; BFA; EGY; LBY; SDN; TUN | 43 | 49 | 14 | 106 | 11965.978 | 158255.230 | 398 | 38 | 35.849057% | 703/5565 | 12.632525% |
| 6 | AGO; BEN; BWA; EGY; LBY; MAR; TUN | 53 | 57 | 8 | 118 | 13468.341 | 176905.812 | 446 | 37 | 31.355932% | 666/6903 | 9.647979% |
| 7 | AGO; BEN; BWA; EGY; LBY; SDN; TUN | 45 | 49 | 14 | 108 | 12450.111 | 157786.000 | 408 | 37 | 34.259259% | 666/5778 | 11.526480% |
| 8 | AGO; BEN; BWA; EGY; LBY; TUN; ZAF | 47 | 55 | 8 | 110 | 30241.443 | 225047.718 | 628 | 37 | 33.636364% | 687/5995 | 11.459550% |
| 9 | AGO; BEN; BFA; COD; EGY; SDN; SSD | 40 | 30 | 36 | 106 | 13702.981 | 171637.974 | 374 | 36 | 33.962264% | 652/5565 | 11.716083% |
| 10 | AGO; BEN; BFA; EGY; LBY; NGA; TUN | 44 | 60 | 8 | 112 | 12334.009 | 203634.394 | 412 | 36 | 32.142857% | 630/6216 | 10.135135% |

## 0c-3 — Port, IWW and airport transfer fields

Seaport definition: maritime nodes with `infra='port'`; n = 178.

| Group | Field | Non-null % | Min | Median | Max | Unit (METADATA) | Sheet / row / cell | Description |
| --- | --- | ---: | ---: | ---: | ---: | --- | --- | --- |
| capacity | `capacity_container_tons` | 69.662921 | 563.000 | 852455.000 | 160377628.000 | number | nodes / 32 / B32 | total volume capacity of cointainer vessels (metric tons) |
| capacity | `capacity_drybulk_tons` | 70.224719 | 705.000 | 1427493.000 | 50151874.000 | number | nodes / 33 / B33 | total volume capacity of drybulk vessels (metric tons) |
| capacity | `capacity_generalcargo_tons` | 73.033708 | 624.000 | 435278.000 | 7203917.000 | number | nodes / 34 / B34 | total volume capacity of general cargo vessels (metric tons) |
| capacity | `capacity_roro_tons` | 55.617978 | 24.000 | 40372.000 | 4332542.000 | number | nodes / 35 / B35 | total volume capacity of roro vessels (metric tons) |
| capacity | `capacity_tanker_tons` | 75.842697 | 183.000 | 1176056.000 | 23928992.000 | number | nodes / 36 / B36 | total volume capacity of tanker vessels (metric tons) |
| time | `time_container_h` | 69.662921 | 6.786 | 40.482 | 235.834 | number | nodes / 37 / B37 | turnaround time of cointainer vessels (in hours) |
| time | `time_drybulk_h` | 70.224719 | 5.599 | 94.417 | 263.450 | number | nodes / 38 / B38 | turnaround time of drybulk vessels (in hours) |
| time | `time_generalcargo_h` | 73.033708 | 9.009 | 47.636 | 194.869 | number | nodes / 39 / B39 | turnaround time of general cargo vessels (in hours) |
| time | `time_roro_h` | 56.741573 | 6.614 | 26.305 | 464.094 | number | nodes / 40 / B40 | turnaround time of roro vessels (in hours) |
| time | `time_tanker_h` | 76.404494 | 7.929 | 37.919 | 276.360 | number | nodes / 41 / B41 | turnaround timeof tanker vessels (in hours) |
| vessel_count | `vessel_count_total` | 100.000000 | 0.000 | 172.500 | 4046.000 | number | nodes / 24 / B24 | total number of vessels |
| vessel_count | `vessel_count_container` | 79.775281 | 0.000 | 40.500 | 2905.000 | number | nodes / 25 / B25 | total number of cointainer vessels |
| vessel_count | `vessel_count_drybulk` | 79.775281 | 0.000 | 38.000 | 1181.000 | number | nodes / 26 / B26 | total number of drybulk vessels |
| vessel_count | `vessel_count_generalcargo` | 79.775281 | 0.000 | 49.500 | 1122.000 | number | nodes / 27 / B27 | total number of general cargo vessels |
| vessel_count | `vessel_count_roro` | 79.775281 | 0.000 | 1.000 | 503.000 | number | nodes / 28 / B28 | total number of roro vessels |
| vessel_count | `vessel_count_tanker` | 79.775281 | 0.000 | 72.000 | 842.000 | number | nodes / 29 / B29 | total number of tanker vessels |
| share | `share_country_maritime_import` | 79.775281 | 0.000 | 8.895 | 100.000 | number | nodes / 30 / B30 | Port's Share of Economy's Maritime import Trade - based on AIS-derived imports volume at the port-level with respect to country totals during 2019-24. |
| share | `share_country_maritime_export` | 79.775281 | 0.000 | 8.855 | 100.000 | number | nodes / 31 / B31 | Port's Share of Economy's Maritime export Trade -based on AIS-derived exports volume at the port-level with respect to country totals during 2019-24. |

Group non-null percentages (mean of the five fields, plus field ranges):

| Group | Mean non-null % | Min field % | Max field % | Seaports with any field non-null % |
| --- | ---: | ---: | ---: | ---: |
| time | 69.213483 | 56.741573 | 76.404494 | 76.966292 |
| capacity | 68.876404 | 55.617978 | 75.842697 | 76.966292 |
| vessel_count | 83.146067 | 79.775281 | 100.000000 | 100.000000 |
| share | 79.775281 | 79.775281 | 79.775281 | 79.775281 |

IWW ports: n = 58; every non-id attribute:

| Field | Non-null % | Non-null count | Unit (METADATA) | Sheet / row / cell | Description |
| --- | ---: | ---: | --- | --- | --- |
| `name` | 100.000000 | 58 | point name | nodes / 13 / B13 | point name, if available (only if infra=port) |
| `country` | 100.000000 | 58 | country name | nodes / 23 / B23 | country name |
| `iso3` | 100.000000 | 58 | ISO 3166 Alpha-3 code of the country | nodes / 6 / A6 | country code |
| `infra` | 100.000000 | 58 | IWW port/IWW route | nodes / 14 / B14 | type of infrastructure |
| `waterbody` | 100.000000 | 58 | Nile river/Lake Victoria/… | nodes / 15 / B15 | associated water body |
| `component` | 100.000000 | 58 | number | nodes / 7 / A7 | different group of infrastructures |
| `source` | 100.000000 | 58 | Modelled/[specific source(s)] | nodes / 8 / A8 | source(s) of the component of the dataset |

Airports: `TotalSeats` n = 234; non-null = 233 (99.572650%); min = 47.663; median = 32237.520; max = 11260448.740; unit = number at METADATA nodes row 46 cell B46.

## 0c-4 — Directionality and edge facts

Airline routes: 1,034 rows; 1,010 (97.678917%) have a reciprocal; unordered pairs = 529; reciprocal unordered pairs = 520; self-loops = 0.

Maritime edges: 754; columns = `id`, `from_id`, `to_id`, `from_infra`, `to_infra`, `distance_km`, `source`; length field = `distance_km`; METADATA sheet `edges` row 11 cell A11: `length(/distance)_m (/km)` (number, length of the edge in meters (/km)); reciprocal edges = 754/754 (100.000000%).

Open rail gauge (edges with `status='open'`, n = 42,498):

| Gauge value | Edge count |
| --- | ---: |
| 1067 | 25,494 |
| 1435 | 10,228 |
| 1000 | 6,552 |
| 950 | 193 |
| dual | 31 |

Nodes with different non-null incident open-rail gauges: 2: `railn_555076508` (1000, 1435, dual); `railn_556042215` (1000, dual).

Road `length_m` share in the pooled 25,000-row five-offset sample (total 11,815,170.932 m):

| Road class | Length (km) | Share % | Edges |
| --- | ---: | ---: | ---: |
| motorway | 47.147 | 0.399036 | 29 |
| trunk | 3137.670 | 26.556280 | 7,453 |
| primary | 2387.236 | 20.204840 | 5,059 |
| secondary | 5072.577 | 42.932743 | 8,737 |
| tertiary | 501.297 | 4.242826 | 1,112 |
| other | 669.244 | 5.664275 | 2,610 |

## 0c-5 — Unit sanity check

Seed = 20261201; East Africa hubs = 44, with coordinates = 44; all hub pairs = 946; road-only hubs present = 0; road-only reachable hub pairs = 0; path graph hub pairs reachable = 10/946; selected from hub pairs mutually reachable on V-D land edges (open rail, restricted roads, freight-usable multimodal access links).

Shortest-path graph: V-D land edges (open rail, motorway/trunk/primary/secondary roads, freight-usable multimodal access links), symmetric minimum length per node pair. Road-only edges contain no hub endpoints, so the V-D land subgraph with freight access links was used for finite hub-to-hub lengths.

| Pair | From hub | From country | To hub | To country | Road km | Great-circle km | Ratio | In 1.0–2.0 |
| ---: | --- | --- | --- | --- | ---: | ---: | ---: | --- |
| 1 | `iwwn_123` | RWA | `iwwn_130` | TZA | 1015.819528 | 726.302162 | 1.398618 | TRUE |
| 2 | `iwwn_123` | RWA | `iwwn_134` | UGA | 1009.367045 | 523.853030 | 1.926813 | TRUE |
| 3 | `iwwn_123` | RWA | `iwwn_135` | UGA | 1105.385927 | 465.414488 | 2.375057 | FALSE |
| 4 | `iwwn_130` | TZA | `iwwn_134` | UGA | 1697.466587 | 1012.699670 | 1.676180 | TRUE |
| 5 | `iwwn_130` | TZA | `iwwn_135` | UGA | 1793.485468 | 987.149062 | 1.816833 | TRUE |
