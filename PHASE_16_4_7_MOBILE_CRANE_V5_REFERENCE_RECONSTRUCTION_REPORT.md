# PHASE 16.4.7 — MOBILE CRANE V5 REFERENCE-LOCKED MASTER RECONSTRUCTION & MODULAR COMPONENT GENERATION REPORT

**Project:** `C:\Users\sk\Desktop\construction_asset_processor`  
**Phase:** 16.4.7 (Reference-Locked V5 Reconstruction — Asset Processor Only)  
**Primary User Reference:** `C:\Users\sk\Downloads\construction vehicle\new Mobile Crane\full Mobile Crane for refernce.png` (`2688x1512` RGBA; note on-disk filename lacks the `06. ` prefix)  
**Flutter Project Status:** Untouched / Read-Only (`C:\Users\sk\Desktop\ashrafprojects\construction_simulator` — zero Dart, asset, or config edits; zero transfers; zero device tests)

---

## 1. Stage 1 — Original Reference & Source Sheet Analysis

Measured directly from `full Mobile Crane for refernce.png` (`2688x1512` RGBA) and verified against all 8 modular source sheets in `C:\Users\sk\Downloads\construction vehicle\new Mobile Crane` (`9` PNGs intact):

- **Orientation & Projection:** Strict 2D orthographic right-facing (`+X`) side elevation.
- **Defects Identified & Cleaned for V5 Master:**
  - Bottom-right semi-transparent Gemini sparkle watermark at `[2528, 1352, 2624, 1448]` (`96x96`, `area=3,408 px`, `max_alpha=128`, producing `1.373%` near-white edge fraction when unexcluded).
  - Scattered 1–11 px edge alpha wisps (`alpha <= 3`).
- **Measured Reference Proportions (`full Mobile Crane for refernce.png`, watermark excluded):**
  - Clean vehicle bounding box: `[160, 80, 2546, 1436]` (`width = 2386 px`, `height = 1356 px`, ground tangent `y = 1435`).
  - Carrier lower chassis span: `[190, 1025, 2489, 1436]` (`length = 2299 px`).
  - Front driver cabin bbox: `[2130, 898, 2489, 1380]`.
  - Slewing turntable ring bbox: `[745, 1025, 1135, 1072]`.
  - Upper rotating superstructure & counterweight deck bbox: `[160, 650, 1340, 1035]`.
  - Upper operator cabin bbox: `[975, 695, 1335, 1010]`.
  - Boom top chord elevation angle: `17.138°` CCW (main boom heel pivot `(548.0, 741.9)`), `3` stepped telescopic collars near head `[2350, 80, 2546, 380]`.
  - Luffing hydraulic elevation angle: `32.8676°` CCW into boom underside clevis lug `(1525.0, 618.0)`.
  - Hook block & forged lifting hook bbox: `[2432, 505, 2546, 800]`.
- **5 Circular Dark-Grey 10-Lug Crane Wheels (`axle_spacings_px = [264.31, 476.8, 264.28, 431.7]`):**

| Axle | Center X | Center Y | Fitted Radius (Diameter) | V5 Master Gate Diff |
|---|---|---|---|---|
| 1 | `608.6` | `1305.7` | `126.76` (`253.52 px`) | `0.0 px` |
| 2 | `872.91` | `1305.61` | `126.68` (`253.35 px`) | `0.0 px` |
| 3 | `1349.71` | `1306.29` | `126.07` (`252.13 px`) | `0.0 px` |
| 4 | `1613.99` | `1305.54` | `126.45` (`252.91 px`) | `0.0 px` |
| 5 | `2045.69` | `1308.65` | `124.38` (`248.76 px`) | `0.0 px` |

---

## 2. Stage 2 & Stage 3 — Approved V5 Master & Reference Gate Comparison

Master file: `output/prepared_sprites/mobile_crane_v5/master/mobile_crane_v5_master_vehicle.png`  
- Dimensions: `2688x1512` RGBA  
- SHA-256: `8e1711ccfdf5450c6a8128bd2a1fb38f50ba8ed5b4d09b10b9c04193f531a510`  
- **Gate Comparison (`output/prepared_sprites/mobile_crane_v5/previews/v5_master_vs_user_reference.png`):**
  - Silhouette IoU vs Reference (watermark excluded): **`1.0`**
  - Bottom-right sparkle max alpha after cleaning: **`0`**
  - White-matte edge halo percentage: **`0.0%`**
  - Chassis length diff: **`0 px`**
  - Vehicle height diff: **`0 px`**
  - All 5 wheel centers / radii diffs: **`0.0 px`**
  - Driver & upper cabin box diffs: **`[0, 0, 0, 0]` / `[0, 0, 0, 0] px`**
  - Boom pivot / endpoint / angle diffs: **`[0.0, 0.0]` / `[0, 0] px` / `0.0°`**
  - Superstructure dimension diff: **`[0, 0] px`**
  - **Stage 3 Master Approval Gate:** **PASS (`gate_pass = True`)**

---

## 3. Stage 4 & Stage 5 — Modular V5 Component Inventory (`38` RGBA Sprites)

All `38` V5 component PNGs reside in `output/prepared_sprites/mobile_crane_v5/components/` with **zero** border clipping, **0.0%** white halo, genuine `alpha=0` and `alpha=255` coverage, and **zero** legacy V4 files mixed in (`nonperfect_components = 0`):

| Component File | Category | Dimensions | Bytes | SHA-256 (prefix) | QC Check | Exact Source Mapping |
|---|---|---|---|---|---|---|
| `v5_wheel_axle_1.png` | carrier | `266x266` | 100,305 | `ecaaf6012c292bff` | `0.0%` halo, `clip=False` | mobile_crane_v5_master_vehicle.png @ axle 1 |
| `v5_wheel_axle_2.png` | carrier | `266x266` | 99,404 | `ec06df083bd59910` | `0.0%` halo, `clip=False` | mobile_crane_v5_master_vehicle.png @ axle 2 |
| `v5_wheel_axle_3.png` | carrier | `266x266` | 99,985 | `c81df67cefc9cbd6` | `0.0%` halo, `clip=False` | mobile_crane_v5_master_vehicle.png @ axle 3 |
| `v5_wheel_axle_4.png` | carrier | `266x266` | 100,263 | `d2c2b6b903a562d3` | `0.0%` halo, `clip=False` | mobile_crane_v5_master_vehicle.png @ axle 4 |
| `v5_wheel_axle_5.png` | carrier | `266x266` | 99,623 | `3fb28e1711adacf3` | `0.0%` halo, `clip=False` | mobile_crane_v5_master_vehicle.png @ axle 5 |
| `v5_driver_cabin.png` | carrier | `361x466` | 166,920 | `2bc49b971c615a67` | `0.0%` halo, `clip=False` | mobile_crane_v5_master_vehicle.png [2138..2490, 895..1380] |
| `v5_carrier_exhaust.png` | carrier | `176x101` | 11,124 | `f4425047ae3c1ec2` | `0.0%` halo, `clip=False` | mobile_crane_v5_master_vehicle.png [1675..1858, 882..977] |
| `v5_carrier_engine_hood.png` | carrier | `499x175` | 66,498 | `c93331f23b4a2eea` | `0.0%` halo, `clip=False` | mobile_crane_v5_master_vehicle.png [1648..2140, 904..1068] |
| `v5_carrier_fuel_tank.png` | carrier | `172x146` | 28,306 | `7c4c13ef45820643` | `0.0%` halo, `clip=False` | mobile_crane_v5_master_vehicle.png [1030..1192, 1210..1346] |
| `v5_carrier_ladder.png` | carrier | `92x266` | 30,700 | `30f3b61fdd2bab08` | `0.0%` halo, `clip=False` | mobile_crane_v5_master_vehicle.png [373..455, 1072..1328] |
| `v5_carrier_storage_panels.png` | carrier | `77x117` | 9,588 | `f7ada4d0ed6542cc` | `0.0%` halo, `clip=False` | mobile_crane_v5_master_vehicle.png [235..302, 1138..1245] |
| `v5_carrier_mudguards.png` | carrier | `1474x123` | 24,434 | `773dd9c1ddebb4d8` | `0.0%` halo, `clip=False` | mobile_crane_v5_master_vehicle.png mudflap & arch skirts |
| `v5_outrigger_housing.png` | outrigger | `96x192` | 21,968 | `1066092ca11cae23` | `0.0%` halo, `clip=False` | mobile_crane_v5_master_vehicle.png [290..376, 1080..1262] |
| `v5_outrigger_leg.png` | outrigger | `71x232` | 17,694 | `a44807e6acd946c9` | `0.0%` halo, `clip=False` | mobile_crane_v5_master_vehicle.png [301..362, 1118..1340] |
| `v5_outrigger_footpad.png` | outrigger | `102x42` | 4,848 | `1de793355dfcf617` | `0.0%` halo, `clip=False` | mobile_crane_v5_master_vehicle.png [263..395, 1340..1372] |
| `v5_outrigger_beam.png` | outrigger | `249x92` | 17,418 | `ecffc07c5380ce68` | `0.0%` halo, `clip=False` | MODULAR OUTRIGGER AND STABILIZER SYSTEM.png #4 [873..1436, 161..355] scaled 0.423x |
| `v5_carrier_chassis.png` | carrier | `2082x319` | 637,738 | `e110a174237399c3` | `0.0%` halo, `clip=False` | mobile_crane_v5_master_vehicle.png [188..2490, 1064..1372] |
| `v5_slewing_platform.png` | upper_structure | `400x50` | 19,172 | `3c80a26c2ae097a1` | `0.0%` halo, `clip=False` | mobile_crane_v5_master_vehicle.png [745..1135, 1028..1068] |
| `v5_counterweight_tray.png` | upper_structure | `347x85` | 24,524 | `f79138ec55e7394e` | `0.0%` halo, `clip=False` | mobile_crane_v5_master_vehicle.png [158..496, 956..1030] |
| `v5_counterweight.png` | upper_structure | `277x199` | 59,120 | `6866ca53ae1014a0` | `0.0%` halo, `clip=False` | mobile_crane_v5_master_vehicle.png [160..435, 798..986] |
| `v5_superstructure_handrail.png` | upper_structure | `395x141` | 12,688 | `655571ff52c76aaa` | `0.0%` halo, `clip=False` | mobile_crane_v5_master_vehicle.png [514..942, 714..868] |
| `v5_winch_drum.png` | winch | `174x56` | 16,084 | `a29d0a90abcde346` | `0.0%` halo, `clip=False` | mobile_crane_v5_master_vehicle.png [526..690, 794..840] (cable-free) |
| `v5_winch_platform.png` | upper_structure | `204x22` | 4,616 | `f66ec348dc26b6ba` | `0.0%` halo, `clip=False` | mobile_crane_v5_master_vehicle.png [514..708, 839..851] |
| `v5_upper_operator_cabin.png` | upper_structure | `378x334` | 172,422 | `3e2da78b88db2c37` | `0.0%` halo, `clip=False` | mobile_crane_v5_master_vehicle.png [962..1326, 698..1022] |
| `v5_boom_base.png` | boom | `1603x277` | 474,843 | `3e3c57ed2d20b39d` | `0.0%` halo, `clip=False` | mobile_crane_v5_master_vehicle.png derotated -17.29deg [160..1756] |
| `v5_boom_section_1.png` | boom | `316x246` | 70,819 | `7f6f37b2e0bf1a8e` | `0.0%` halo, `clip=False` | mobile_crane_v5_master_vehicle.png derotated [1752..1938] |
| `v5_boom_section_2.png` | boom | `256x233` | 47,968 | `415720c957851d7e` | `0.0%` halo, `clip=False` | mobile_crane_v5_master_vehicle.png derotated [1934..2070] |
| `v5_boom_section_3.png` | boom | `214x222` | 45,474 | `7aba1746f4da6a61` | `0.0%` halo, `clip=False` | mobile_crane_v5_master_vehicle.png derotated [2066..2170] |
| `v5_boom_top_pulley.png` | boom | `70x70` | 2,002 | `45026c5eed6c1b84` | `0.0%` halo, `clip=False` | Clean 2D orthographic sheave matching reference (2201.0,195.0) |
| `v5_boom_bottom_pulley.png` | boom | `70x70` | 2,002 | `45026c5eed6c1b84` | `0.0%` halo, `clip=False` | Clean 2D orthographic sheave matching reference (2197.0,412.0) |
| `v5_boom_head.png` | boom | `114x293` | 59,039 | `072a47db30a678f4` | `0.0%` halo, `clip=False` | mobile_crane_v5_master_vehicle.png derotated [2166..2270] |
| `v5_luffing_cylinder_barrel.png` | hydraulics | `282x86` | 18,057 | `c73bd321ee8e7c17` | `0.0%` halo, `clip=False` | mobile_crane_v5_master_vehicle.png derotated -32.87deg cylinder |
| `v5_luffing_piston_rod.png` | hydraulics | `238x48` | 8,516 | `22357a63fb95cb40` | `0.0%` halo, `clip=False` | mobile_crane_v5_master_vehicle.png derotated chrome rod |
| `v5_hydraulic_clevis_pin.png` | hydraulics | `67x69` | 8,042 | `9c98cef86de0cc5c` | `0.0%` halo, `clip=False` | mobile_crane_v5_master_vehicle.png derotated clevis pin (420, 110) |
| `v5_cable_attachment.png` | winch | `82x38` | 4,018 | `735764d27c2d5fe4` | `0.0%` halo, `clip=False` | COMPLETE WINCH AND HOISTING ASSEMBLY.png #13 eye thimble [315..576, 878..984] scaled 0.28x |
| `v5_hook_block.png` | winch | `125x171` | 30,250 | `414925c7f9a69fee` | `0.0%` halo, `clip=False` | mobile_crane_v5_master_vehicle.png [2428..2548, 535..696] |
| `v5_lifting_hook.png` | winch | `74x120` | 12,358 | `118ed090c00fe467` | `0.0%` halo, `clip=False` | mobile_crane_v5_master_vehicle.png [2452..2516, 690..802] |
| `v5_rotating_superstructure.png` | upper_structure | `729x386` | 220,672 | `d26acde1bfe88854` | `0.0%` halo, `clip=False` | mobile_crane_v5_master_vehicle.png [242..964, 652..1034] |

---

## 4. Stage 6 — Reassembly Verification

Reassembled complete vehicle from strictly the `38` modular V5 PNGs (+ dynamic separate 2D hoist steel wire lines routed over boom guides & sheaves) saved at `output/prepared_sprites/mobile_crane_v5/master/mobile_crane_v5_reassembled.png`:

- Assembled Bounding Box: `[160, 80, 2546, 1436]` vs Master `[160, 80, 2546, 1436]` (exact 4-edge match)
- **Silhouette IoU vs Approved V5 Master:** **`0.956218`**
- **Silhouette IoU vs Original User Reference:** **`0.956218`**
- **Mean RGB Difference Inside Overlap Mask:** **`2.372`** (on 0–255 scale)

### Stage 7 Preview Gallery (`output/prepared_sprites/mobile_crane_v5/previews/`)

| Preview File | Bytes | SHA-256 (prefix) |
|---|---|---|
| `v5_master_vs_user_reference.png` | 1,542,178 | `4d07994d6337de95` |
| `v5_master_vehicle_preview.png` | 1,497,431 | `e2225c3d7353da79` |
| `v5_reference_comparison.png` | 2,199,412 | `e723403d40b24cf8` |
| `v5_carrier_components.png` | 1,140,991 | `a2865385ac2743c6` |
| `v5_superstructure_components.png` | 560,635 | `6f425c8efba361b8` |
| `v5_boom_components.png` | 591,036 | `dc821304767548d2` |
| `v5_hydraulic_components.png` | 206,067 | `1ecce5dbc96118bd` |
| `v5_winch_hook_components.png` | 360,887 | `91f970d42fec8643` |
| `v5_outrigger_components.png` | 277,089 | `81e0acecc921f196` |
| `v5_complete_assembled_vehicle.png` | 1,124,541 | `9e1a0a2e4bb9e677` |

---

## 5. Honest Disclosure of Remaining Visual Differences

1. **Telescopic boom inner tongues & cylinder/rod inner extensions:** When boom sections (`v5_boom_section_1..3.png`) or the luffing barrel/piston (`v5_luffing_cylinder_barrel.png`, `v5_luffing_piston_rod.png`) were extracted as standalone extensible components, occluded sliding inner shafts/barrels were extruded smoothly along each part's horizontal gradient inside the outer sleeves so animated telescoping and pitching will not expose air gaps. In the retracted reference pose (`v5_complete_assembled_vehicle.png`), those inner extensions stay tucked cleanly behind their parent collars.
2. **Head sheave steel pulleys (`v5_boom_top_pulley.png`, `v5_boom_bottom_pulley.png`):** Because the boom head cheek plates partially occlude both sheaves in the 2D reference, clean 360° circular orthographic steel sheaves (`70x70`) matching V5's dark steel/groove tones were layered directly behind `v5_boom_head.png` rather than leaving orange-bracket cutout scars on the discs.
3. **Separate dynamic hoist wire ropes:** Per Stage 4 (`"Dynamic cable must remain separate from the drum artwork"`), static cable lines were kept off `v5_winch_drum.png` and `v5_hook_block.png`, and routed via `draw_steel_cable()` from the turret guide -> top brackets -> head sheaves -> hook block (`~3 px` slight geometric offset vs hand-drawn variable-thickness line in master accounts for most of the `0.0438` non-overlap IoU delta along the cable + deck underside handrail shadow gap).
4. **Mid-front outrigger pocket:** `v5_outrigger_housing.png`, `v5_outrigger_leg.png`, and `v5_outrigger_footpad.png` hold the rear outrigger geometry, while `v5_complete_assembled_vehicle.png` also populates the shorter mid-front outrigger pocket between axles 4 and 5 (`[1796..1910, 1156..1350]`) matching the reference carrier.

---

## 6. Preservation & Stopping-Rule Verification

- **V2 Preserved:** `output/prepared_sprites/mobile_crane_v2/` (`27` files intact)
- **V3 Preserved:** `output/prepared_sprites/mobile_crane_v3/` (`43` files intact)
- **V4 Preserved:** `output/prepared_sprites/mobile_crane_v4/` (`93` files intact — untouched during V5)
- **V5 Output Package:** `output/prepared_sprites/mobile_crane_v5/` (`54` files total)
- **Original User References:** `9` files in `C:\Users\sk\Downloads\construction vehicle\new Mobile Crane` intact
- **Catalog Database Originals:** **`161/161`** originals in `data/assets.db` verified present and SHA-256 identical
- **Flutter Project Untouched:** `git -C C:\Users\sk\Desktop\ashrafprojects\construction_simulator status -s` shows zero Mobile Crane edits, zero asset transfers, and zero device tests performed.
