# PHASE 16.6.1 — MOBILE CRANE V6 CABIN IDENTITY, HYDRAULIC VISIBILITY & MECHANICAL ANIMATION REFINEMENT REPORT

**FINAL STATUS:** `V6.1 ARTWORK REFINEMENT COMPLETE — READY FOR VISUAL REVIEW`

---

## 1. CABIN COMPARISON AND CORRECTIONS

- **Front Driver Cabin (`v6_1_driver_cabin.png`, `338x443`) vs Upper Operator Cabin (`v6_1_upper_cab_frame.png` + `v6_1_upper_cab_glass.png` / unified `v6_1_upper_operator_cabin.png`, `337x315`)**:
  - Inspected against `C:\Users\sk\Downloads\construction vehicle\new Mobile Crane\full crane new.png` (`2560x1566`).
  - The two cabins remain strictly distinct modular sprites (`reuses_driver_cabin: false`):
    - **Front Driver Cabin (`world_placement_xy=[2037.0, 924.0]`)**: tall forward truck cab with single rectangular door window, vertical mirror frame, wheel-arch skirt, front bumper tow hook, entry step, and roof amber beacon.
    - **Upper Operator Cabin (`world_placement_xy=[928.0, 739.0]`)**: crane operator enclosure mounted on the slewing superstructure deck with swept front glazing, rear quarter pane, vertical mullion divider, interior seat/headrest, armrest, steering wheel & console, louvred rear engine shroud, separate tubular roof grab rail (`v6_1_handrail.png`, `157x23`), and intact roof beacon (`x=1152..1192, y=740..789`).
  - Removed the diagonal opaque Telea smear residue present in V6's `v6_upper_operator_cabin.png` and separated the upper cabin cleanly into structural frame/interior (`v6_1_upper_cab_frame.png`) + translucent glass panes (`v6_1_upper_cab_glass.png`).

---

## 2. HYDRAULIC VISIBILITY DEFECT ROOT CAUSE

Visual and code audit identified three compounding causes for the static-window vs moving-hydraulic defect:

1. **Static Ghost Smudge Inside Opaque V6 Cab Glass**: `full crane new.png` depicts the crane's luffing hydraulic barrel running **behind** the semi-transparent blue operator cabin windows (`dist = 290..495 px` from the boom clevis pin). V6 (`build_v6_master.py`) attempted inpainting only the window interior while leaving window pixels 100% opaque (`alpha=255`) with a visible diagonal ridge inside the front glass (`v6_upper_operator_cabin.png`), and truncated the live cylinder barrel at the cab exterior front shoulder (`x=1221.4, y=802.4`).
2. **No Separate Frame vs Translucent Glass Layers in V5 Runtime (`mobile_crane_v5_parts.dart`)**: `MobileCraneV5UpperStructureGroup` renders `v5_upper_operator_cabin` as a single opaque `SpriteComponent` at `priority: 16` above `luffingBarrel` (`priority: 13`) and `luffingPiston` (`priority: 12`), preventing live behind-cab cylinder visibility through the window glass.
3. **Truncated Single-Stage Stroke Range**: V6's `168x77` exterior barrel + `230x46` piston could not articulate through full boom elevations behind the cab.

### Required Correction Implemented in V6.1 Artwork
- **`v6_1_upper_cab_frame.png`** (`Layer 8`): opaque cab sheet metal, rubber mullions, interior seat backrest/headrest, armrest, steering wheel, and dashboard, with both window panes cut completely transparent (`alpha=0`).
- **`v6_1_upper_cab_glass.png`** (`Layer 9`): pure semi-translucent blue-tinted glass panes (`alpha = 86..122`) with feathered diagonal glare reflections ONLY (`baked_static_hydraulic_present: false`).
- **`v6_1_upper_operator_cabin.png`**: unified fallback composite retaining genuine translucent glass alpha (`alpha < 125`) in both panes.
- **`v6_1_luffing_cylinder_barrel.png` + `v6_1_luffing_piston_rod.png`** (`Layer 7`): rendered directly behind `Layer 8` and `Layer 9` so one single physical hydraulic assembly tilts and telescopes smoothly behind the seat, steering wheel, and translucent glass across all boom angles.

---

## 3. HYDRAULIC ARTWORK CORRECTIONS

- **`v6_1_luffing_cylinder_barrel.png` (`408x61`)**: extruded cleanly along the true `31.6326 deg` reference axis to the rear superstructure base clevis pin at `barrel_base_world_xy = [1014.5, 929.85]` (`dist = 525.0 px` from boom lug `[1461.5, 654.5]`), giving `391.0 px` pin-to-gland barrel length with rounded dark-steel rear clevis boss and pin (`barrel_base_local_pivot = [15.0, 24.0]`).
- **`v6_1_luffing_piston_rod.png` (`436x36`)**: extended seamlessly with `326 px` internal chrome stroke (`436.0 px` total from boom lug tip `piston_tip_local_pivot = [460.0, 18.0]`).
- **`v6_1_hydraulic_clevis_pin.png` (`67x67`)**: dedicated boom underside clevis pin bracket centered at `[1461.5, 654.5]`.
- **Articulation Overlap Audit Across Full Boom Envelope (`9.5° .. 50.0°`)**:
  - `9.50°` (min stowed, clears roof beacon by `+13 px`): `cyl_len = 476.59 px`, `cyl_ang = 18.04°`, overlap **`+350.41 px`** (`0` rear poke-out).
  - `17.24°` (reference pose): `cyl_len = 525.00 px`, `cyl_ang = 31.63°`, overlap **`+302.00 px`**.
  - `34.00°` (intermediate): `cyl_len = 659.49 px`, `cyl_ang = 55.30°`, overlap **`+167.51 px`**.
  - `50.00°` (maximum): `cyl_len = 803.46 px`, `cyl_ang = 72.77°`, overlap **`+23.54 px`** (`PASS` — zero separation, zero stage-bridge patch).

---

## 4. TYRE-SIDE HYDRAULIC AUDIT

Inspecting `[420..2150, 1040..1455]` in `full crane new.png` confirmed:
- **Axles 1–2 and Axles 3–4 tandem equalizer/suspension brackets**: strictly stationary structural chassis brackets in the reference (`no invented suspension bounce/rotation`).
- **Mid-Front Tyre-Side Hydraulic Outrigger (`between Axle 4 and Axle 5`, `x=1720..1784`)**:
  - Separated from `v6_1_carrier_chassis.png` into stationary bolted cylinder pocket **`v6_1_mid_outrigger_housing.png` (`73x155`, fixed X/Y)**, independently sliding vertical chrome piston **`v6_1_mid_outrigger_piston.png` (`29x146`, `+96 px` inner chrome sleeve for `+68 px` vertical drop with zero gap)**, and **`v6_1_mid_outrigger_footpad.png` (`95x40`)**.
  - Chassis pocket wall behind the mid-front housing sealed opaque (`30, 34, 40`) in `v6_1_carrier_chassis.png`.
- **Rear Hydraulic Outrigger (`x=268..366`)**:
  - Stationary `v6_1_outrigger_housing.png` (`94x186`), horizontal box `v6_1_outrigger_beam.png` (`243x91`, `-72 px` slide), outer vertical cylinder sleeve `v6_1_outrigger_leg.png` (`69x165`), telescoping chrome `v6_1_rear_outrigger_piston.png` (`32x148`, `+68 px` drop), and `v6_1_outrigger_footpad.png` (`95x43`).
- **5 Circular Wheels (`v6_1_wheel_axle_1..5.png`, `250x250`)**: pivot cleanly at `[125, 125]`; wheel rotation (`+15°` verified in preview) causes zero rotation of outriggers or chassis brackets.

---

## 5. SPRITE INTEGRITY AUDIT

Executed `scratch/verify_v6_1_audit.py` across all `45` V6.1 component PNGs (`output/prepared_sprites/mobile_crane_v6_1/manifests/v6_1_integrity_audit.json`):
- **Color Mode & Uniqueness**: `45/45` RGBA, `duplicate_sha256: {}` (`0` duplicates), `white_halo: []` (`0` white-matte halos across all 45 sprites).
- **Border-Touch & Pinhole Notes (Exact Observed Output)**:
  - `border_clipped` reported `6` PNGs whose pixel mask touches row/col `0` or `max` by design: the `4` extruded sliding cylinder/piston sleeves (`v6_1_luffing_cylinder_barrel.png`, `v6_1_luffing_piston_rod.png`, `v6_1_mid_outrigger_piston.png`, `v6_1_rear_outrigger_piston.png`) whose internal sliding ends abut their canvas edge cleanly inside parent bores, plus `v6_1_upper_cab_frame.png` / `v6_1_upper_operator_cabin.png` at bottom mounting flange `y=1053` and mirror edge.
  - `pinholes_le_18px`: `1–5 px` sub-pixel AA voids along curved interior boundaries (`v6_1_boom_head.png`, `v6_1_upper_cab_frame.png`, `v6_1_upper_cab_glass.png`, `v6_1_upper_operator_cabin.png`) — intentionally skipped from auto-fill where `preserve_holes=True` protects genuine open cab windows and pulley yokes.
  - `tiny_frags_lt_20px`: minor `1–18 px` disconnected ink details preserved on `v6_1_boom_base.png` (`[1,1]`), `v6_1_boom_head.png` (`[1,2]`), `v6_1_boom_section_1.png` (`[8,1,2,1]`), `v6_1_boom_section_2.png` (`[18,1]`), and `v6_1_driver_cabin.png` (`[2]`); `v6_1_rotating_superstructure.png`, `v6_1_carrier_chassis.png`, `v6_1_counterweight.png`, and `v6_1_handrail.png` now have `0` specks and `0` unintended pinholes.
- **Reassembly Match vs Cleaned V6 Master**: Foreground mask **`IoU = 0.947077`**, mean RGB diff **`3.353`** (`higher diff reflects cleaner translucent window glass replacing the smeared opaque V6 patch`).

---

## 6. CONNECTION AND PIVOT METADATA

Recorded in:
- [v6_1_component_manifest.json](file:///c:/Users/sk/Desktop/construction_asset_processor/output/prepared_sprites/mobile_crane_v6_1/metadata/v6_1_component_manifest.json) (`45` components with dimensions, SHA-256, category, source, world placement, local pivot)
- [v6_1_kinematics_and_connections.json](file:///c:/Users/sk/Desktop/construction_asset_processor/output/prepared_sprites/mobile_crane_v6_1/metadata/v6_1_kinematics_and_connections.json) (`10`-layer Z-order specification, `12/12` hierarchical connections `PASS`, boom `9.5°..50.0°`, `+660 px` stroke across `v6_1_boom_section_1..3.png`, rear/mid-front hydraulic pivots, and multi-pose telemetry)
- [v6_1_package_manifest.json](file:///c:/Users/sk/Desktop/construction_asset_processor/output/prepared_sprites/mobile_crane_v6_1/manifests/v6_1_package_manifest.json)

---

## 7. MULTI-POSE VISUAL VERIFICATION

All 12 Stage 6 poses & checks rendered and visually verified (`zero detached hydraulics`, `zero baked glass ghosts`, `zero unintended seams`):
- Normal driving stowed & minimum angle (`9.5°`, boom clears cab beacon `+13 px`, outriggers retracted)
- Baseline reference (`17.24°`, retracted, IoU `0.9471`)
- Intermediate angle (`34.0°`, `+45%` boom ext, `+167.51 px` hyd overlap)
- Maximum permitted angle (`50.0°`, hyd extended `803.46 px`, `+23.54 px` overlap, zero separation)
- Boom fully extended (`+660 px` across sections 1–3, vertical twin hoist falls centered under lower sheave) & retracted
- Upper structure slew left (`-18 px` deck shift) & right (`+18 px` deck shift) moving upper cab, boom, counterweight, winch, rear pulley, and luffing cylinder together
- Tyre & carrier detail (`rear outrigger -72x / +68y`, `mid-front tyre-side piston +68y` inside stationary housing while wheels rotate `+15°`)

---

## 8. STAGE B — RUNTIME FEASIBILITY FINDINGS (FLUTTER READ-ONLY AUDIT)

Inspected `C:\Users\sk\Desktop\ashrafprojects\construction_simulator\lib\game\components\vehicles\mobile_crane\`:
- [mobile_crane_v5_geometry.dart](file:///C:/Users/sk/Desktop/ashrafprojects/construction_simulator/lib/game/components/vehicles/mobile_crane/mobile_crane_v5_geometry.dart)
- [mobile_crane_v5_parts.dart](file:///C:/Users/sk/Desktop/ashrafprojects/construction_simulator/lib/game/components/vehicles/mobile_crane/mobile_crane_v5_parts.dart)
- [mobile_crane_component.dart](file:///C:/Users/sk/Desktop/ashrafprojects/construction_simulator/lib/game/components/vehicles/mobile_crane/mobile_crane_component.dart)

**Exact Limitations & Bugs Identified in Current V5 Runtime**:
1. **Mid-Front Outrigger Horizontal Clipping Bug (`mobile_crane_v5_parts.dart:193-204`, `mobile_crane_v5_geometry.dart:96`)**: `MobileCraneV5OutriggerAssembly.updateDeployment()` shifts `legPart` and `footpadPart` horizontally by `slideX = _beamSlideMasterPx * _lastBeamRatio` even when `beamPart == null`. Combined with `frontOutriggerBeamSlideMasterPx = 56.0` and `housingSprite: null` (`line 270`), deploying outriggers pushes the mid-front tyre-side jack `+56 px` horizontally out of its chassis pocket toward Axle 5.
2. **Single Opaque Upper Cab Sprite (`mobile_crane_v5_parts.dart:842`)**: `upperDeck` mounts `'v5_upper_operator_cabin'` as one opaque `SpriteComponent` at `priority: 16` above `luffingPiston` (`12`) and `luffingBarrel` (`13`). It cannot render `v6_1_upper_cab_frame` + `v6_1_upper_cab_glass` layers with live cylinder visibility behind translucent glass.
3. **Hardcoded `_MobileCraneLuffingStageBridge` Workaround (`mobile_crane_v5_parts.dart:678-715`, `883-902`)**: Draws a flat grey stroke bridge between barrel gland and piston end when `cylLen > barrelReach + pistonReach - 12*s`. Once V6.1 `408x61` barrel + `436x36` piston are loaded with `BARREL_BASE_WORLD=[1014.5, 929.85]`, this bridge is obsolete up to `50°` (`overlap >= +23.5 px`).
4. **Missing V6/V6.1 Mechanical Components & V5 Constants**:
   - `MobileCraneV5GeometrySpec` hardcodes `2688x1512`, `masterGroundY=1435.0`, V5 `wheelMasterDiameterPx=252.134`, `boomReferenceAngleRad=17.2936°`, `+255 px` boom stroke, and `v5_counterweight_tray` (`line 781`, removed in V6/V6.1).
   - No `SpriteComponent` support yet for `rear_rope_guide_pulley` (rotating), `rear_rope_guide_bracket` (stationary), separated `mid_outrigger_housing` + `mid_outrigger_piston`, or `rear_outrigger_piston`.

---

## 9. ALL 12 FRESH V6.1 PREVIEW PATHS

All newly rendered under `C:\Users\sk\Desktop\construction_asset_processor\output\prepared_sprites\mobile_crane_v6_1\previews\`:
1. [v6_1_driver_cabin_detail.png](file:///c:/Users/sk/Desktop/construction_asset_processor/output/prepared_sprites/mobile_crane_v6_1/previews/v6_1_driver_cabin_detail.png) (`1120x540`)
2. [v6_1_upper_operator_cabin_detail.png](file:///c:/Users/sk/Desktop/construction_asset_processor/output/prepared_sprites/mobile_crane_v6_1/previews/v6_1_upper_operator_cabin_detail.png) (`1480x520`)
3. [v6_1_cabin_hydraulic_visibility.png](file:///c:/Users/sk/Desktop/construction_asset_processor/output/prepared_sprites/mobile_crane_v6_1/previews/v6_1_cabin_hydraulic_visibility.png) (`1600x620`)
4. [v6_1_hydraulic_extended.png](file:///c:/Users/sk/Desktop/construction_asset_processor/output/prepared_sprites/mobile_crane_v6_1/previews/v6_1_hydraulic_extended.png) (`1200x1355`)
5. [v6_1_hydraulic_retracted.png](file:///c:/Users/sk/Desktop/construction_asset_processor/output/prepared_sprites/mobile_crane_v6_1/previews/v6_1_hydraulic_retracted.png) (`1200x796`)
6. [v6_1_hydraulic_intermediate_pose.png](file:///c:/Users/sk/Desktop/construction_asset_processor/output/prepared_sprites/mobile_crane_v6_1/previews/v6_1_hydraulic_intermediate_pose.png) (`1600x560`)
7. [v6_1_tyre_side_hydraulic_detail.png](file:///c:/Users/sk/Desktop/construction_asset_processor/output/prepared_sprites/mobile_crane_v6_1/previews/v6_1_tyre_side_hydraulic_detail.png) (`1600x640`)
8. [v6_1_boom_minimum_angle.png](file:///c:/Users/sk/Desktop/construction_asset_processor/output/prepared_sprites/mobile_crane_v6_1/previews/v6_1_boom_minimum_angle.png) (`1920x924`)
9. [v6_1_boom_maximum_angle.png](file:///c:/Users/sk/Desktop/construction_asset_processor/output/prepared_sprites/mobile_crane_v6_1/previews/v6_1_boom_maximum_angle.png) (`1800x1169`)
10. [v6_1_complete_crane_assembly.png](file:///c:/Users/sk/Desktop/construction_asset_processor/output/prepared_sprites/mobile_crane_v6_1/previews/v6_1_complete_crane_assembly.png) (`1920x1220`)
11. [v6_1_sprite_integrity_inspection.png](file:///c:/Users/sk/Desktop/construction_asset_processor/output/prepared_sprites/mobile_crane_v6_1/previews/v6_1_sprite_integrity_inspection.png) (`1680x880`)
12. [v6_1_connection_overlay.png](file:///c:/Users/sk/Desktop/construction_asset_processor/output/prepared_sprites/mobile_crane_v6_1/previews/v6_1_connection_overlay.png) (`1920x1262`)

---

## 10. COMPLETE 45-COMPONENT SHA-256 INVENTORY

*(Directly observed from `output/prepared_sprites/mobile_crane_v6_1/manifests/v6_1_integrity_audit.json`)*:

| # | Filename | Dimensions | Bytes | SHA-256 |
|---|---|---|---:|---|
| 1 | `v6_1_boom_base.png` | 1479x257 | 348426 | `ac38e4a1f597b5fb490871fb441d47cd6a045be977063a40f72bdf49fbff9143` |
| 2 | `v6_1_boom_head.png` | 114x269 | 40495 | `cb6967595dd4e713523c2f657ed5f3163c484ffa99cfce29d789ad5c1cb50229` |
| 3 | `v6_1_boom_lower_pulley.png` | 94x94 | 2726 | `0e67a03529556f7c7475025447fe2f442b9d0c05156ab6df0a8569fec8e983a4` |
| 4 | `v6_1_boom_section_1.png` | 568x229 | 71760 | `d206b762ef2ac01e02e65b21ec6f0367cddf7c8f69fe74bc6a3b58ad1f457dbb` |
| 5 | `v6_1_boom_section_2.png` | 500x221 | 48354 | `6eae31ea2a738e4e873531d9f742db412658e6df4206c982f1be0c744f8d50fe` |
| 6 | `v6_1_boom_section_3.png` | 450x211 | 43706 | `11a8bb6a067f047ad26feb53b3fe0a88d017105ed534a0e19cf58488d9ef0bd3` |
| 7 | `v6_1_boom_tip_pulley.png` | 96x96 | 2845 | `713e403a3fd0a067fac6ee4a80c3987bdcfb6e411afd26e9517ee0466d72b445` |
| 8 | `v6_1_cable_attachment.png` | 79x37 | 3668 | `95f626aff3afc006b9531c7eeafcd0c7e74ce4d296fbbfd9272b22b12258724c` |
| 9 | `v6_1_carrier_chassis.png` | 1988x313 | 448663 | `39ce4c1d35b7ec31ab95461ceb1ef61d8edf604465268b12fb658cc6a9a6ab74` |
| 10 | `v6_1_carrier_engine_hood.png` | 480x174 | 62239 | `edddc53e4e99161cee51bddcc2419f74849bb43a9b7210b977db60c3c40ab2cb` |
| 11 | `v6_1_carrier_exhaust.png` | 168x95 | 8023 | `90b2740f1e03bd5c43146083627bfd9c5a0f220eab79096ded634ad6d0c8062f` |
| 12 | `v6_1_carrier_fuel_tank.png` | 168x144 | 24846 | `2ffd7589896f9029e1020703e9d27fe2ab2d51f943b2b200e84d798b897a9a34` |
| 13 | `v6_1_carrier_ladder.png` | 90x250 | 24812 | `9c4061830e0dd1cb5eb298afa6c4b65e2634c93ae85f84ea3e90778d7004f298` |
| 14 | `v6_1_carrier_mudguards.png` | 1397x117 | 22681 | `6cdb48793c30d797c3bfcab67fef63910459adc951f5a65e5a09b5410d9a1fd0` |
| 15 | `v6_1_carrier_storage_panels.png` | 78x114 | 7640 | `acd0a1f964a40e06d0cbe3ece2772e8b5196c3f04a6aa342594bafd1585e04d0` |
| 16 | `v6_1_counterweight.png` | 265x218 | 51644 | `2ac3bb1ae75ab02ad7ee91187612aabc485b2a515728e015be573c2a869ce781` |
| 17 | `v6_1_driver_cabin.png` | 338x443 | 139515 | `4122fc5751d4d2a9499a9aaac360389ad9c8c35aed64c087548ca0b21558d2d9` |
| 18 | `v6_1_handrail.png` | 157x23 | 2497 | `837b3f24b7fffca59070fd995bc7e203afe00a0cf0a0a6c3d8f0473c50f02786` |
| 19 | `v6_1_hook_block.png` | 116x166 | 24388 | `2d505525cc58a32530da4c05262f7a2356063591dc77e1752891d12558887ea0` |
| 20 | `v6_1_hydraulic_clevis_pin.png` | 67x67 | 8175 | `9e09d347e957a8cfa77d3405f31095e0836ef4de7f40668fdcb214941cccd205` |
| 21 | `v6_1_lifting_hook.png` | 70x120 | 7861 | `1d7c56833b355ed653ba74f2e7ad24befb63b3406039523d8e4e19dcb677ba94` |
| 22 | `v6_1_luffing_cylinder_barrel.png` | 408x61 | 11355 | `340aca39202449dad4eed7a4f2828533566b5fed4b38e02d24001438c0100a43` |
| 23 | `v6_1_luffing_piston_rod.png` | 436x36 | 7000 | `9cf9693e70c56a5a2e7669d58421887edcafb442bd6410da5ff92908361d4f6d` |
| 24 | `v6_1_mid_outrigger_footpad.png` | 95x40 | 4022 | `999af7e6caa4760775146a12db860284250e579008691be7333d161da32f454f` |
| 25 | `v6_1_mid_outrigger_housing.png` | 73x155 | 12338 | `1e58e4cc037fc798e3343ee6047043b89334126e2dcc9a4ad0b27d3692ec0f29` |
| 26 | `v6_1_mid_outrigger_piston.png` | 29x146 | 2369 | `068d48139420b93a793840838b3510ad4349e4b35f21bea51bb3584720dff6f7` |
| 27 | `v6_1_outrigger_beam.png` | 243x91 | 16195 | `a20e57ba0e60f1a21b8df6e96baa86cd0fd38badd39cdba0c0d89a0994385a7f` |
| 28 | `v6_1_outrigger_footpad.png` | 95x43 | 3938 | `3a5258a072432d72ff67ab121406f8cee6235ec1156257d14da5b06b13d0bbe8` |
| 29 | `v6_1_outrigger_housing.png` | 94x186 | 13624 | `68e4a8154c0cd51113ca1f6b2b73b56535883b9fab206c60920f71411696699b` |
| 30 | `v6_1_outrigger_leg.png` | 69x165 | 12282 | `519f440f3cb46302fb7188199a632d1d90c54f944345e227a81023bc97f56993` |
| 31 | `v6_1_rear_outrigger_piston.png` | 32x148 | 2282 | `ab6e59f40a15c78301b248f6ea72d653d56bd46661c3ca4fefb1aac290594f60` |
| 32 | `v6_1_rear_rope_guide_bracket.png` | 126x104 | 21519 | `dc5c325c4212125b66507189d4c492a4c588c1cb3d15f3ab8896533caa3e09c2` |
| 33 | `v6_1_rear_rope_guide_pulley.png` | 132x132 | 27761 | `98b5c9ed5be343776ea870af87111660ffec51dd180f838bbe789236cab8caa4` |
| 34 | `v6_1_rotating_superstructure.png` | 715x366 | 212669 | `4c0a740c541b9a8d2e67393c39ef421f0b6bfb04d5c39f796646730c44fc721d` |
| 35 | `v6_1_slewing_platform.png` | 380x50 | 16413 | `855f43a5d4eea9583d42e89f96aff1e82adadcc8aa0f881878da9df2496000dd` |
| 36 | `v6_1_upper_cab_frame.png` | 337x315 | 113969 | `7f066577cbd17dc65f91da26cc4a2f3faf92d993e21534b2ba3577e8a60bf61f` |
| 37 | `v6_1_upper_cab_glass.png` | 337x315 | 4284 | `e816dd7f5666edc3dd7ed1456b72788b2b2f8f332b0a88857485900d14cba9ae` |
| 38 | `v6_1_upper_operator_cabin.png` | 337x315 | 115834 | `a6d75b4ec4621e08998005dd21196027c67082ae6cc184114ebbefe5bfd9724a` |
| 39 | `v6_1_wheel_axle_1.png` | 250x250 | 77507 | `6c37a9983b4bedc015a3619621e9bb798a494a5ff647d65e2c5b9c483cfc142f` |
| 40 | `v6_1_wheel_axle_2.png` | 250x250 | 77574 | `47ef16a86cfa12809d9b874b436a89e05da710608e73a0ea838fde3f461e45cc` |
| 41 | `v6_1_wheel_axle_3.png` | 250x250 | 77034 | `1392d96d3316669115c508298d5b739a05edee6485fc5ddc8f3219d2241d19a5` |
| 42 | `v6_1_wheel_axle_4.png` | 250x250 | 77667 | `13f5864ad996501e1c1672e0869c154c16f59a81ac03c619231184f707bdefcb` |
| 43 | `v6_1_wheel_axle_5.png` | 250x250 | 77723 | `bd778c74f2ffd9be96530d93e9bd33cc182330de80a191a8864b4fc721617de6` |
| 44 | `v6_1_winch_drum.png` | 155x53 | 14202 | `4414277484e6e777404f65c66fcf3f11f8170687353d32d913bdc3ff8e53c91a` |
| 45 | `v6_1_winch_platform.png` | 192x21 | 4754 | `26b82dc846f8dff7bb8268e30ae16951310336ef38b595951d21c6d47be35821` |

---

## 11. V5 AND V6 PRESERVATION CONFIRMATION

Verified via `scratch/verify_v6_1_audit.py`:
- `mobile_crane_v2`: `27` files intact
- `mobile_crane_v3`: `43` files intact
- `mobile_crane_v4`: `93` files intact
- `mobile_crane_v5`: `64` files intact
- `mobile_crane_v6`: `58` files intact
- Catalog DB originals (`data/assets.db`, `id <= 161`): `161/161` SHA-256 intact.

---

## 12. FLUTTER PRESERVATION CONFIRMATION

- `git -C C:\Users\sk\Desktop\ashrafprojects\construction_simulator diff --name-only`: `""` (zero tracked edits).
- `git -C C:\Users\sk\Desktop\ashrafprojects\construction_simulator status -s`: pre-existing untracked Phase 16.5.2 files only (`PHASE_16_5_2_MOBILE_CRANE_V5_RMX5110_PHYSICAL_ACCEPTANCE_REPORT.md`, `verification/phase16_5_2/`). Zero V6.1 assets copied and zero Dart/pubspec modifications made.

---

## 13. REMAINING RUNTIME IMPLEMENTATION REQUIREMENTS (FOR SEPARATE AUTHORIZED FLUTTER PHASE)

1. Add a new `MobileCraneV6GeometrySpec` (`2560x1566`, `ground=1443.0`, `+660 px` stroke, `17.2393°` baseline, `9.5°..50.0°` boom envelope, `BARREL_BASE_WORLD=[1014.5, 929.85]`) alongside V5 or replacing V5 cleanly in an authorized phase.
2. Render upper cab layers strictly above luffing hydraulics: `luffingPiston -> luffingBarrel -> clevisPin` (`priority 12..14`) -> `upperCabFrame` (`priority 16`) -> `upperCabGlass` (`priority 17`) + `handrail` (`priority 18`).
3. Remove `_MobileCraneLuffingStageBridge` when V6.1 `408x61` barrel + `436x36` piston are active (`+23.5 px` minimum overlap guaranteed across `9.5°..50.0°`).
4. Fix mid-front tyre-side outrigger deployment: mount stationary `mid_outrigger_housing` (`priority 13`), lock horizontal beam slide strictly to `0.0` (`no X translation`), and drop `mid_outrigger_piston` + `mid_outrigger_footpad` vertically only (`+68 px`); update rear outrigger to animate `rear_outrigger_piston` cleanly inside `outrigger_leg`.
5. Mount rotating `rear_rope_guide_pulley` (`pivot [66,66]`) and stationary `rear_rope_guide_bracket` on `upperDeck`, omit `counterweight_tray`, and route hoist lines from `winchDrum -> rear_rope_guide_pulley -> midGuide -> boom_tip_pulley -> boom_lower_pulley -> hookBlock`.

---

**FINAL STATUS:** `V6.1 ARTWORK REFINEMENT COMPLETE — READY FOR VISUAL REVIEW`
