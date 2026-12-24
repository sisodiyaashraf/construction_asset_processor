# PHASE 16.6.1.1 — MOBILE CRANE V6.1 YELLOW SIDE HYDRAULIC REMOVAL & OUTRIGGER STRUCTURE CORRECTION REPORT

**PACKAGE VERSION:** `mobile_crane_v6_1_1`  
**PACKAGE PATH:** `C:\Users\sk\Desktop\construction_asset_processor\output\prepared_sprites\mobile_crane_v6_1_1\`

---

## 1. EXACT SOURCE OF DEFECT & CLASSIFICATION OF THE PART

- **Defective Component Identified**: `v6_1_outrigger_beam.png` (`243 x 91` RGBA, originally extracted as `v6_outrigger_beam.png` in V6, inherited unchanged into `mobile_crane_v6_1/components/v6_1_outrigger_beam.png`, `sha256=a20e57ba0e60f1a21b8df6e96baa86cd0fd38badd39cdba0c0d89a0994385a7f`).
- **Original Artwork Source (`v6_1_component_manifest.json`)**: `"MODULAR OUTRIGGER AND STABILIZER SYSTEM.png #4 scaled 0.412x"` (`[868..1442, 155..362]`), placed at `world_placement_xy = [215.0, 1138.0]` (`x = 215..458, y = 1138..1229`).
- **What the Part Actually Represents vs Root Cause of Visual Defect**:
  - In `MODULAR OUTRIGGER AND STABILIZER SYSTEM.png`, item `#4` is a **structural horizontal telescoping outrigger box beam** carrying the vertical outrigger jack (`leg + footpad`) away from the carrier frame (`world_placement_xy = [215, 1138]`, `pivot_local_xy = [190, 40]`), NOT a separate hydraulic cylinder.
  - However, reusing that yellow/orange concept-sheet sprite directly on `full crane new.png` (`whose carrier frame, rear bumper, and outrigger pocket are pure charcoal-grey & brushed steel`) produced two severe defects:
    1. **Oversized Horizontal Footprint (`243 px` wide > `~88 px` rear pocket)**: When stowed at `x=215..458`, its yellow left flange protruded across the rear storage panel edge (`x=215..225`), its yellow middle bar showed behind the vertical housing/ladder gap (`x=345..365`), and its orange vertical T-head end protruded behind/right of the side access ladder (`x=440..458`).
    2. **Alien Yellow/Orange Hydraulic-Like Appearance**: Its high-saturation orange-yellow paint and T-cylinder end conflicted directly with `full crane new.png`'s dark charcoal-steel rear outrigger housing and carrier frame.

---

## 2. EXACT CORRECTIONS IMPLEMENTED IN `mobile_crane_v6_1_1`

Instead of deleting the structural outrigger function or merely recolouring the oversized concept beam:

1. **Replaced [v6_1_1_outrigger_beam.png](file:///c:/Users/sk/Desktop/construction_asset_processor/output/prepared_sprites/mobile_crane_v6_1_1/components/v6_1_1_outrigger_beam.png) (`96 x 54` RGBA)**:
   - Constructed a properly proportioned charcoal-grey & brushed-steel structural box girder (`(54,60,68)` web, `(82,90,100)` top flange, `(42,47,54)` bottom flange, `(20,23,27)` 2-px ink borders, brushed saddle clamp `[6..24, 6..48]`, lock-pin details at `(34,27)` & `(72,27)`), matching `full crane new.png`'s carrier steel palette.
   - Stowed at `world_placement_xy = [280.0, 1164.0]` (`pivot_local_xy = [15.0, 27.0]`), completely retracted inside the rear outrigger bay with **zero visible protrusion** in stowed pose; deploys `-52 px` horizontally (`x=228..324`) while remaining cleanly engaged inside the housing bay and carrying `v6_1_1_outrigger_leg.png`, `v6_1_1_rear_outrigger_piston.png`, and `v6_1_1_outrigger_footpad.png`.
2. **Repaired [v6_1_1_carrier_chassis.png](file:///c:/Users/sk/Desktop/construction_asset_processor/output/prepared_sprites/mobile_crane_v6_1_1/components/v6_1_1_carrier_chassis.png) (`1988 x 313`)**:
   - Restored missing dark-grey rear overhang pixels (`[252..286, 1262..1300]`) and behind-ladder lower rail (`[344..394, 1262..1345]`) directly from `full crane new.png` / cleaned master, and sealed the rear pocket backing (`[286..346, 1140..1272]`) so no dark holes appear during deployment.
3. **Hollowed & Cleaned [v6_1_1_outrigger_housing.png](file:///c:/Users/sk/Desktop/construction_asset_processor/output/prepared_sprites/mobile_crane_v6_1_1/components/v6_1_1_outrigger_housing.png) (`94 x 186`)**:
   - Re-extracted outer housing frame stiles `[277..371, 1091..1277]` with inner bay `[292..346, 1134..1277]` opened cleanly (`alpha=0`), removing both the leftover V6 leg sliver and flat blocking rectangle inside the bay.
4. **Refined Seamless Vertical Chrome Pistons (`v6_1_1_rear_outrigger_piston.png`, `32x148` & `v6_1_1_mid_outrigger_piston.png`, `29x148`)**:
   - Extruded upper shafts strictly from clean mid-shaft rows (`[1310..1330]`), eliminating the horizontal dark lip seam visible on extended V6.1 pistons.
5. **Render Layering Fix for Assembly Previews (`assemble_v6_1_1`)**:
   - Stationary carrier side panels & ladder render beneath Layer 2 deployed outrigger components so the deployed dark-steel beam and jack sleeve extend cleanly in front of the side panel without clipping.

---

## 3. TECHNICAL AUDIT RESULTS (`scratch/verify_v6_1_1_audit.py`)

Verified against [v6_1_1_technical_audit.json](file:///c:/Users/sk/Desktop/construction_asset_processor/output/prepared_sprites/mobile_crane_v6_1_1/manifests/v6_1_1_technical_audit.json):
- **Format & Uniqueness**: `45/45` RGBA PNGs (`non_rgba: []`, `duplicate_sha256: {}`).
- **Yellow/Orange Elimination Check**:
  - Inside standalone `v6_1_1_outrigger_beam.png`: **`0` yellow/orange pixels** (`S > 40`, `H in 8..34`).
  - Inside assembled rear outrigger/carrier inspection box (`[220..480, 1080..1380]` stowed & deployed, outside tail lamp `x < 220`): raw `S>60` count = `6`, all verified by per-pixel readout as near-black outline ink (`RGB=(4,4,2)` / `(5,5,3)`, `V <= 5` on ladder/pocket edges) — **`0` visible yellow/orange (`V > 50`) pixels**.
- **Upper Deck & Cab Cleanup (Follow-up)**: Removed the exposed old V5 coiled-rope winch drum/platform from the default assembled deck view (`v6_1_1_winch_drum.png` and `v6_1_1_winch_platform.png` remain in `components/` for optional internal use), removed the floating left wire stump on `v6_1_1_upper_cab_frame.png` / `v6_1_1_upper_operator_cabin.png`, and cleaned the underside notch on `v6_1_1_boom_base.png`.
- **Reassembly Match vs Master**: `IoU = 0.949613`, `mean_rgb_diff = 2.787`.
- **Connections (`v6_1_1_kinematics_and_connections.json`)**: `12/12` hierarchical connections `PASS`; stowed & deployed outriggers show zero gaps, zero clipping, and zero floating parts.

---

## 4. ALL 8 REQUIRED V6.1.1 PREVIEWS

All newly generated inside `C:\Users\sk\Desktop\construction_asset_processor\output\prepared_sprites\mobile_crane_v6_1_1\previews\` and visually inspected:
1. [v6_1_1_side_assembly_closeup.png](file:///c:/Users/sk/Desktop/construction_asset_processor/output/prepared_sprites/mobile_crane_v6_1_1/previews/v6_1_1_side_assembly_closeup.png) (`1200x1237`)
2. [v6_1_1_before_after_comparison.png](file:///c:/Users/sk/Desktop/construction_asset_processor/output/prepared_sprites/mobile_crane_v6_1_1/previews/v6_1_1_before_after_comparison.png) (`1560x620`)
3. [v6_1_1_complete_crane_side_view.png](file:///c:/Users/sk/Desktop/construction_asset_processor/output/prepared_sprites/mobile_crane_v6_1_1/previews/v6_1_1_complete_crane_side_view.png) (`1920x1264`)
4. [v6_1_1_outrigger_stowed.png](file:///c:/Users/sk/Desktop/construction_asset_processor/output/prepared_sprites/mobile_crane_v6_1_1/previews/v6_1_1_outrigger_stowed.png) (`1200x1427`)
5. [v6_1_1_outrigger_deployed.png](file:///c:/Users/sk/Desktop/construction_asset_processor/output/prepared_sprites/mobile_crane_v6_1_1/previews/v6_1_1_outrigger_deployed.png) (`1200x1423`)
6. [v6_1_1_vertical_piston_footpad_detail.png](file:///c:/Users/sk/Desktop/construction_asset_processor/output/prepared_sprites/mobile_crane_v6_1_1/previews/v6_1_1_vertical_piston_footpad_detail.png) (`1480x620`)
7. [v6_1_1_structural_beam_chassis_detail.png](file:///c:/Users/sk/Desktop/construction_asset_processor/output/prepared_sprites/mobile_crane_v6_1_1/previews/v6_1_1_structural_beam_chassis_detail.png) (`1420x520`)
8. [v6_1_1_sprite_integrity_inspection.png](file:///c:/Users/sk/Desktop/construction_asset_processor/output/prepared_sprites/mobile_crane_v6_1_1/previews/v6_1_1_sprite_integrity_inspection.png) (`1540x560`)

---

## 5. V6.1.1 FILE & SHA-256 INVENTORY

*(Directly observed from `v6_1_1_technical_audit.json` — `45` components, plus `2` master PNGs, `2` metadata JSONs, `2` manifest JSONs, `8` preview PNGs)*:

| # | Filename | Dimensions | Bytes | SHA-256 |
|---|---|---|---:|---|
| 1 | `v6_1_1_boom_base.png` | 1479x257 | 348635 | `d608c6d53461c9b9cfab1c34066fa553ceabd6814a40b09dd1a19ce91363f002` |
| 2 | `v6_1_1_boom_head.png` | 114x269 | 40495 | `cb6967595dd4e713523c2f657ed5f3163c484ffa99cfce29d789ad5c1cb50229` |
| 3 | `v6_1_1_boom_lower_pulley.png` | 94x94 | 2726 | `0e67a03529556f7c7475025447fe2f442b9d0c05156ab6df0a8569fec8e983a4` |
| 4 | `v6_1_1_boom_section_1.png` | 568x229 | 71760 | `d206b762ef2ac01e02e65b21ec6f0367cddf7c8f69fe74bc6a3b58ad1f457dbb` |
| 5 | `v6_1_1_boom_section_2.png` | 500x221 | 48354 | `6eae31ea2a738e4e873531d9f742db412658e6df4206c982f1be0c744f8d50fe` |
| 6 | `v6_1_1_boom_section_3.png` | 450x211 | 43706 | `11a8bb6a067f047ad26feb53b3fe0a88d017105ed534a0e19cf58488d9ef0bd3` |
| 7 | `v6_1_1_boom_tip_pulley.png` | 96x96 | 2845 | `713e403a3fd0a067fac6ee4a80c3987bdcfb6e411afd26e9517ee0466d72b445` |
| 8 | `v6_1_1_cable_attachment.png` | 79x37 | 3668 | `95f626aff3afc006b9531c7eeafcd0c7e74ce4d296fbbfd9272b22b12258724c` |
| 9 | `v6_1_1_carrier_chassis.png` | 1988x313 | 450274 | `271bb58477c5532bb3b056a56cfa3720a21293e4b9f172334c0aa420647f3c91` |
| 10 | `v6_1_1_carrier_engine_hood.png` | 480x174 | 62239 | `edddc53e4e99161cee51bddcc2419f74849bb43a9b7210b977db60c3c40ab2cb` |
| 11 | `v6_1_1_carrier_exhaust.png` | 168x95 | 8023 | `90b2740f1e03bd5c43146083627bfd9c5a0f220eab79096ded634ad6d0c8062f` |
| 12 | `v6_1_1_carrier_fuel_tank.png` | 168x144 | 24846 | `2ffd7589896f9029e1020703e9d27fe2ab2d51f943b2b200e84d798b897a9a34` |
| 13 | `v6_1_1_carrier_ladder.png` | 90x250 | 24812 | `9c4061830e0dd1cb5eb298afa6c4b65e2634c93ae85f84ea3e90778d7004f298` |
| 14 | `v6_1_1_carrier_mudguards.png` | 1397x117 | 22681 | `6cdb48793c30d797c3bfcab67fef63910459adc951f5a65e5a09b5410d9a1fd0` |
| 15 | `v6_1_1_carrier_storage_panels.png` | 78x114 | 7640 | `acd0a1f964a40e06d0cbe3ece2772e8b5196c3f04a6aa342594bafd1585e04d0` |
| 16 | `v6_1_1_counterweight.png` | 265x218 | 51644 | `2ac3bb1ae75ab02ad7ee91187612aabc485b2a515728e015be573c2a869ce781` |
| 17 | `v6_1_1_driver_cabin.png` | 338x443 | 139515 | `4122fc5751d4d2a9499a9aaac360389ad9c8c35aed64c087548ca0b21558d2d9` |
| 18 | `v6_1_1_handrail.png` | 157x23 | 2497 | `837b3f24b7fffca59070fd995bc7e203afe00a0cf0a0a6c3d8f0473c50f02786` |
| 19 | `v6_1_1_hook_block.png` | 116x166 | 24388 | `2d505525cc58a32530da4c05262f7a2356063591dc77e1752891d12558887ea0` |
| 20 | `v6_1_1_hydraulic_clevis_pin.png` | 67x67 | 8175 | `9e09d347e957a8cfa77d3405f31095e0836ef4de7f40668fdcb214941cccd205` |
| 21 | `v6_1_1_lifting_hook.png` | 70x120 | 7861 | `1d7c56833b355ed653ba74f2e7ad24befb63b3406039523d8e4e19dcb677ba94` |
| 22 | `v6_1_1_luffing_cylinder_barrel.png` | 408x61 | 11355 | `340aca39202449dad4eed7a4f2828533566b5fed4b38e02d24001438c0100a43` |
| 23 | `v6_1_1_luffing_piston_rod.png` | 436x36 | 7000 | `9cf9693e70c56a5a2e7669d58421887edcafb442bd6410da5ff92908361d4f6d` |
| 24 | `v6_1_1_mid_outrigger_footpad.png` | 95x40 | 4022 | `999af7e6caa4760775146a12db860284250e579008691be7333d161da32f454f` |
| 25 | `v6_1_1_mid_outrigger_housing.png` | 73x155 | 12338 | `1e58e4cc037fc798e3343ee6047043b89334126e2dcc9a4ad0b27d3692ec0f29` |
| 26 | `v6_1_1_mid_outrigger_piston.png` | 29x148 | 1179 | `76df7eaec9804488ba2cf0dc7c7afb6e515c6028296ce2b6d9a0a79a9c2fcf17` |
| 27 | `v6_1_1_outrigger_beam.png` | 96x54 | 983 | `73cb795ad03adda843fb7cf9553b749c5cd92f308bab70e6a3f748c764330837` |
| 28 | `v6_1_1_outrigger_footpad.png` | 95x43 | 3938 | `3a5258a072432d72ff67ab121406f8cee6235ec1156257d14da5b06b13d0bbe8` |
| 29 | `v6_1_1_outrigger_housing.png` | 94x186 | 10967 | `4b5b1c25dbd49dc010295ef8474d79a7e810f7f3d8a1b9de8cc9a71f45819602` |
| 30 | `v6_1_1_outrigger_leg.png` | 69x165 | 12282 | `519f440f3cb46302fb7188199a632d1d90c54f944345e227a81023bc97f56993` |
| 31 | `v6_1_1_rear_outrigger_piston.png` | 32x148 | 1019 | `f09fa7dd851f3a112e802957871b6fd28b0d4445247827ff5da8002b011f66b6` |
| 32 | `v6_1_1_rear_rope_guide_bracket.png` | 126x104 | 21519 | `dc5c325c4212125b66507189d4c492a4c588c1cb3d15f3ab8896533caa3e09c2` |
| 33 | `v6_1_1_rear_rope_guide_pulley.png` | 132x132 | 27761 | `98b5c9ed5be343776ea870af87111660ffec51dd180f838bbe789236cab8caa4` |
| 34 | `v6_1_1_rotating_superstructure.png` | 715x366 | 212669 | `4c0a740c541b9a8d2e67393c39ef421f0b6bfb04d5c39f796646730c44fc721d` |
| 35 | `v6_1_1_slewing_platform.png` | 380x50 | 16413 | `855f43a5d4eea9583d42e89f96aff1e82adadcc8aa0f881878da9df2496000dd` |
| 36 | `v6_1_1_upper_cab_frame.png` | 337x315 | 113521 | `afde5eeea27598931ee41e5219c8bded88bf2c91392a6644217e97989a288a67` |
| 37 | `v6_1_1_upper_cab_glass.png` | 337x315 | 4284 | `e816dd7f5666edc3dd7ed1456b72788b2b2f8f332b0a88857485900d14cba9ae` |
| 38 | `v6_1_1_upper_operator_cabin.png` | 337x315 | 115270 | `c81ab3c98a0d060a51ddb42c3de13d2bbf688d3a0496d2445f9becd817410a3e` |
| 39 | `v6_1_1_wheel_axle_1.png` | 250x250 | 77507 | `6c37a9983b4bedc015a3619621e9bb798a494a5ff647d65e2c5b9c483cfc142f` |
| 40 | `v6_1_1_wheel_axle_2.png` | 250x250 | 77574 | `47ef16a86cfa12809d9b874b436a89e05da710608e73a0ea838fde3f461e45cc` |
| 41 | `v6_1_1_wheel_axle_3.png` | 250x250 | 77034 | `1392d96d3316669115c508298d5b739a05edee6485fc5ddc8f3219d2241d19a5` |
| 42 | `v6_1_1_wheel_axle_4.png` | 250x250 | 77667 | `13f5864ad996501e1c1672e0869c154c16f59a81ac03c619231184f707bdefcb` |
| 43 | `v6_1_1_wheel_axle_5.png` | 250x250 | 77723 | `bd778c74f2ffd9be96530d93e9bd33cc182330de80a191a8864b4fc721617de6` |
| 44 | `v6_1_1_winch_drum.png` | 155x53 | 14202 | `4414277484e6e777404f65c66fcf3f11f8170687353d32d913bdc3ff8e53c91a` |
| 45 | `v6_1_1_winch_platform.png` | 192x21 | 4754 | `26b82dc846f8dff7bb8268e30ae16951310336ef38b595951d21c6d47be35821` |

---

## 6. PRESERVATION CONFIRMATION

- **Prior Packages Intact**: `mobile_crane_v2` (`27` files), `mobile_crane_v3` (`43` files), `mobile_crane_v4` (`93` files), `mobile_crane_v5` (`64` files), `mobile_crane_v6` (`58` files), `mobile_crane_v6_1` (`64` files).
- **Catalog Originals**: `161/161` intact (`data/assets.db`, `id <= 161`).
- **Flutter Project**: Strictly read-only (`git -C construction_simulator diff --name-only == ""`, zero V6.1.1 asset transfers, zero Dart changes, zero device tests).
