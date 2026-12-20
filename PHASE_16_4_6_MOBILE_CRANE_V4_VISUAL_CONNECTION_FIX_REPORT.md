# PHASE 16.4.6 — MOBILE CRANE V4 VISUAL CONNECTION & ASSEMBLY FIX REPORT

**Project:** `C:\Users\sk\Desktop\construction_asset_processor`  
**Phase:** 16.4.6 (Visual Connection & Assembly Fix — Asset Processor Only)  
**Authoritative Visual Reference:** `C:\Users\sk\Desktop\construction_asset_processor\output\prepared_sprites\mobile_crane_v4\source_images\full Mobile Crane for refernce.png` (`2688x1512`, matching source file inside `C:\Users\sk\Downloads\construction vehicle\new Mobile Crane\full Mobile Crane for refernce.png`; note the on-disk filename does not carry the `06. ` prefix)  
**Flutter Project Status:** Untouched (`C:\Users\sk\Desktop\ashrafprojects\construction_simulator` — zero edits, zero asset transfers, zero device testing performed)

---

## 1. Three Required Preview Outputs

All three Phase 16.4.6 previews reside in `output/prepared_sprites/mobile_crane_v4/previews/`:

| # | Preview File | Dimensions / Mode | Size (bytes) | SHA-256 (prefix) | Purpose |
|---|---|---|---|---|---|
| 1 | `output/prepared_sprites/mobile_crane_v4/previews/v4_16_6_carrier_connection_check.png` | `1520x926` RGB | `982,874` | `ae0f356bee2e4c8e` | Reference vs V4 carrier chassis, front driver cab flush on chassis nose, 5 circular wheels centered (`+`) on carrier hubs tangent to `Y=1433.0`, and rear/mid-front outriggers |
| 2 | `output/prepared_sprites/mobile_crane_v4/previews/v4_16_6_upper_crane_connection_check.png` | `1520x1412` RGB | `862,117` | `643832ab1045ee60` | Reference vs V4 upper revolving superstructure, slewing ring, counterweight + tray, operator cab, pedestal boom pivot, telescopic boom at `18.0°` CCW, luffing cylinder + chrome piston + clevis, winch, cables, and hook block |
| 3 | `output/prepared_sprites/mobile_crane_v4/previews/v4_16_6_FINAL_COMPLETE_CONNECTED_CRANE.png` | `1600x1898` RGB | `1,509,506` | `004f21f5b0016610` | Reference vs final complete connected Mobile Crane V4 (`2688x1512` assembled view scaled for side-by-side comparison, ground baseline `Y=1433.0`) |

Machine-readable connection and hash manifests saved alongside existing metadata:
- `output/prepared_sprites/mobile_crane_v4/metadata/v4_16_6_corrected_connections.json`
- `output/prepared_sprites/mobile_crane_v4/metadata/v4_16_6_component_hashes.json`

---

## 2. Root Cause Fixed Before Assembly

Inspection of the pre-16.4.6 `components/` directory revealed that broken multi-part sheet dumps—not just offset numbers—caused the prior visual disconnection (`16` pre-16.4.6 files are preserved verbatim in `output/prepared_sprites/mobile_crane_v4/components_pre_16_4_6_backup/`):

- `crane_carrier_chassis.png` (`2606x763` old) was an entire multi-part source sheet collage.
- `crane_driver_cabin.png` (`1187x682` old) contained 1.5 cabins.
- `crane_hook_block.png` (`590x280` old) actually depicted a gear wheel + hydraulic motor rather than the hook block.
- `crane_luffing_cylinder.png` (`650x344` old) and `crane_luffing_piston_rod.png` (`680x365` old) were chopped sheet fragments.
- `crane_outrigger_foot.png` (`658x381` old) contained cylinders instead of the outrigger footpad.
- `crane_telescopic_boom.png` (`2509x756` old) contained 2 booms plus brackets.
- `crane_upper_operator_cab.png` (`1283x601` old) contained loose cab door frames.

In Phase 16.4.6, clean single-object RGBA sprites (`white_halo_pct = 0.0%`, `border_clipped = False`, genuine `alpha == 0` background and `alpha == 255` foreground) were extracted from `source_images/`, while the 4 existing circular wheels (`crane_rear_wheel_01.png`, `crane_rear_wheel_02.png`, `crane_front_wheel.png`, `crane_front_wheel_02.png`) were preserved byte-identically.

---

## 3. Corrected Connection Positions (`2688x1512` Reference Canvas)

All coordinates below come directly from `output/prepared_sprites/mobile_crane_v4/metadata/v4_16_6_corrected_connections.json` and `scratch/build_crane_v4_16_6_assembly.py`:

| # | Mechanical Connection | Component(s) | Corrected Coordinates / Anchor (`2688x1512` canvas) | Visual Verification Status |
|---|---|---|---|---|
| 1 | Driver cabin on carrier front nose | `crane_driver_cabin.png` + `crane_carrier_chassis.png` | `chassis_xy=[205, 1017]`, `chassis_size=[2330, 355]`; `driver_cab_xy=[2124, 914]`, `driver_cab_size=[346, 446]`; sits flush on carrier front overhang with engine hood (`scale=0.64`), air filter (`0.50`), exhaust (`0.52`), fuel tank (`0.64`), ladder (`0.64`) docked to carrier deck (`y=1099`) | Connected |
| 2 | All carrier wheels on axle hubs | `crane_rear_wheel_01.png`, `crane_rear_wheel_02.png`, `crane_front_wheel.png`, `crane_front_wheel_02.png`, + `crane_front_wheel.png` (axle 5) | Equal circular visible tyre diameter `242.0 px` (`1:1`, zero squash/stretch), axle baseline `Y_AXLE=1312.0`, ground tangent `Y_GROUND=1433.0`; hubs at `x=[617.1, 888.8, 1340.3, 1610.6, 2024.9]` | Connected (centered `+` crosshairs in `v4_16_6_carrier_connection_check.png`; see Section 5 on wheel rim style & 5th-axle reuse) |
| 3 | Upper superstructure on carrier slewing platform | `crane_slewing_ring.png`, `crane_superstructure_base.png`, `crane_superstructure_v4.png` | Carrier turntable top `[817, 1035]`; `slewing_ring_xy=[608, 957]` (`scale=1.25`); `superstructure_xy=[397, 797]` (`scale=1.40`) seated flush on `crane_superstructure_base.png` (`scale=1.32`) | Connected |
| 4 | Upper operator cabin on upper deck | `crane_upper_operator_cab.png` | `upper_cab_xy=[824, 718]` (`scale=0.56`) docked on right side of upper engine deck | Connected |
| 5 | Counterweight attached to rear upper structure | `crane_counterweight_tray.png` + `crane_counterweight.png` + `crane_beacon_rear.png` | `counterweight_xy=[203, 785]` (`scale=1.10`) mounted flush in counterweight tray (`scale=0.78`) behind superstructure; rear beacon sits flush atop rear pedestal deck | Connected |
| 6 | Main boom connected to boom pivot pedestal | `crane_boom_pedestal.png` + `crane_telescopic_boom.png` | `boom_heel_pivot=[592.4, 773.1]`, `boom_angle_ccw_deg=18.0`, `boom_scale=0.81` | Connected |
| 7 | Telescopic boom sections continuous (no gaps) | `crane_telescopic_boom.png` (`2510x261`) | Single continuous 4-section telescopic boom sprite (`2510x261`) rotated `18.0°` CCW about `[592.4, 773.1]`; boom tip and head sheaves fit completely inside canvas `[2395.1, 103.9]` / `[2448.9, 243.1]` | Connected |
| 8 | Hydraulic cylinder anchored to upper structure | `crane_luffing_cylinder.png` (`888x160`) | `luff_cyl_base=[949.4, 929.0]`, `scale=0.34`, barrel emerges cleanly past front cab recess toward boom underside | Connected |
| 9 | Piston rod inside cylinder barrel & pinned to boom lug | `crane_luffing_piston_rod.png` (`997x85`) + `crane_luffing_rod_clevis.png` (`180x139`) | `luff_cyl_head_lug=[1300.6, 609.4]`, `luff_span_px=474.8` (`scale=0.32` piston + `0.32` clevis), aligned inline with cylinder axis | Connected |
| 10 | Winch drum mounted on upper deck | `crane_winch_drum.png` (`575x368`) + `crane_superstructure_handrail.png` | `winch_xy=[581, 781]` (`scale=0.35`) seated on rear deck beside pedestal with safety handrail (`scale=0.92`) | Connected |
| 11 | Hoist cable from winch to boom-head pulley | Steel wire lines (`draw_steel_cable`) + boom guide/sheaves | Routed from winch exit over mid-boom upper guide collar to `boom_top_sheave=[2395.1, 103.9]`, then 2-part vertical lines from `boom_bot_sheave=[2448.9, 243.1]` | Connected (rendered via 2D `cv2.line` cable helper; see Section 5) |
| 12 | Hook block hanging from vertical hoist cables | `crane_hook_block.png` (`323x559`) | `hook_xy=[2383, 458]` (`scale=0.41`), dual vertical hoist lines attach directly into twin hook-block top sheaves (`y = 458 + 0.24 * 229`) | Connected |
| 13 | Outrigger beams in chassis pockets | `crane_outrigger_beam.png` (`579x210`) | Rear `pocket_x=319`, `beam_xy=[292, 1120]`; mid-front `pocket_x=1810`, `beam_xy=[1640, 1120]` (between axles 4 and 5) | Connected |
| 14 | Outrigger vertical legs & rods attached to beams | `crane_outrigger_leg.png` (`179x343`) + `crane_outrigger_leg_rod.png` (`90x337`) | Rear `leg_xy=[276, 1112]`; mid-front `leg_xy=[1767, 1112]`; vertical rods extend cleanly downward from legs into footpad pins | Connected |
| 15 | Footpads attached to bottoms of outrigger legs | `crane_outrigger_foot.png` (`462x165`) | Rear `foot_xy=[241, 1377]`; mid-front `foot_xy=[1732, 1377]` sitting flush at ground `Y_GROUND=1433.0` | Connected |

---

## 4. Actual Component Files Used (`output/prepared_sprites/mobile_crane_v4/components/`)

All `31` files currently in `components/` were verified via `scratch/finalize_crane_v4_16_6.py`:
- `COMPONENTS_TOTAL = 31`
- `COMPONENTS_NONPERFECT = 0` (every file is `RGBA`, contains both `alpha == 0` and `alpha == 255`, `border_clipped = False`, `white_halo_pct = 0.0%`)

### 4.1 Actively Assembled Sprites (30 files used in `v4_16_6_FINAL_COMPLETE_CONNECTED_CRANE.png`)

| Component File | Dimensions | Bytes | SHA-256 (prefix) | Status / Origin |
|---|---|---|---|---|
| `crane_carrier_chassis.png` | `1569x239` | `334,105` | `dbaedc6d7589` | Re-extracted clean single sprite (replaced `2606x763` multi-part collage) |
| `crane_carrier_engine_hood.png` | `681x229` | `184,767` | `9127a3adbe45` | Extracted clean single sprite |
| `crane_carrier_fuel_tank.png` | `258x222` | `67,539` | `e8f6a9b41db9` | Extracted clean single sprite |
| `crane_carrier_exhaust.png` | `116x358` | `42,212` | `1ee1162338a0` | Extracted clean single sprite |
| `crane_carrier_air_filter.png` | `274x227` | `47,461` | `e3dabd9c08d8` | Extracted clean single sprite |
| `crane_carrier_ladder.png` | `113x299` | `28,817` | `0fbcb058f5e5` | Extracted clean single sprite |
| `crane_driver_cabin.png` | `509x656` | `313,125` | `2193220b7c60` | Re-extracted clean single sprite (replaced `1187x682` multi-cab crop) |
| `crane_rear_wheel_01.png` | `378x377` | `204,182` | `008876936458` | Preserved byte-for-byte vs `components_pre_16_4_6_backup/` (`exact_match=true`) |
| `crane_rear_wheel_02.png` | `378x377` | `204,182` | `008876936458` | Preserved byte-for-byte vs `components_pre_16_4_6_backup/` (`exact_match=true`) |
| `crane_front_wheel.png` | `285x285` | `115,379` | `8102ebfc690a` | Preserved byte-for-byte (`exact_match=true`); used on axles 3 & 5 |
| `crane_front_wheel_02.png` | `285x285` | `115,379` | `8102ebfc690a` | Preserved byte-for-byte (`exact_match=true`); used on axle 4 |
| `crane_outrigger_beam.png` | `579x210` | `97,350` | `b094ee97d996` | Re-extracted clean single sprite (replaced `677x377` mixed crop) |
| `crane_outrigger_leg.png` | `179x343` | `58,137` | `0ab71e5d5534` | Re-extracted clean single sprite (replaced `680x355` mixed crop) |
| `crane_outrigger_leg_rod.png` | `90x337` | `34,060` | `4cb8c28ac76f` | Extracted clean single sprite |
| `crane_outrigger_foot.png` | `462x165` | `58,563` | `b1f2288ceef5` | Re-extracted clean single sprite (replaced `658x381` wrong cylinder sprite) |
| `crane_slewing_ring.png` | `334x112` | `48,661` | `8c7a959df73f` | Extracted clean single sprite |
| `crane_superstructure_base.png` | `495x101` | `49,205` | `ac0250159289` | Extracted clean single sprite |
| `crane_superstructure_v4.png` | `369x167` | `66,176` | `d317dd40731f` | Re-extracted clean single sprite (replaced `576x322` crop) |
| `crane_upper_operator_cab.png` | `509x523` | `318,351` | `531ce63b4772` | Re-extracted clean single sprite (replaced `1283x601` door-frame crop) |
| `crane_counterweight.png` | `244x185` | `51,191` | `6b3a4e9899ec` | Extracted clean single sprite |
| `crane_counterweight_tray.png` | `399x152` | `57,227` | `6a5acd3a4a79` | Extracted clean single sprite |
| `crane_boom_pedestal.png` | `222x200` | `49,131` | `4b795121320e` | Extracted clean single sprite |
| `crane_superstructure_handrail.png` | `233x170` | `24,710` | `d5d54bcd5365` | Extracted clean single sprite |
| `crane_beacon_rear.png` | `106x105` | `15,841` | `9b866528158d` | Extracted clean single sprite |
| `crane_telescopic_boom.png` | `2510x261` | `472,706` | `56952fa85b43` | Re-extracted clean single boom (replaced `2509x756` 2-boom sheet) |
| `crane_luffing_cylinder.png` | `888x160` | `173,645` | `ddc11ba07237` | Re-extracted clean full cylinder (replaced `650x344` fragment) |
| `crane_luffing_piston_rod.png` | `997x85` | `94,639` | `1288e0ad43f4` | Re-extracted clean full rod (replaced `680x365` fragment) |
| `crane_luffing_rod_clevis.png` | `180x139` | `33,449` | `a0b162fd6bc4` | Extracted clean single sprite |
| `crane_winch_drum.png` | `575x368` | `270,280` | `3d5407712ede` | Re-extracted clean winch drum (replaced `564x278` crop) |
| `crane_hook_block.png` | `323x559` | `227,218` | `ebe587692f0c` | Re-extracted true hook block (replaced `590x280` wrong gear/motor part) |

### 4.2 Spare Extracted Component (1 file in `components/`, not needed in assembled crane)
- `crane_outrigger_housing.png` (`631x267`, `128,946` bytes, SHA-256 prefix `b9f2e0eb9ec7`): clean standalone housing sprite extracted from sheet; omitted from overlay because `crane_carrier_chassis.png` already has integrated outrigger pockets.

---

## 5. Honest Disclosure of Remaining Visual Differences & Unresolved Details

Visual side-by-side comparison of `v4_16_6_FINAL_COMPLETE_CONNECTED_CRANE.png` against `full Mobile Crane for refernce.png` confirms ONE complete connected crane with zero floating parts and zero overlaps, with the following honest visual caveats documented rather than hidden:

1. **Wheels (5 axles vs 4 wheel files + rim styling):** `crane_carrier_chassis.png` has **5** axle hubs (`axles 1..5`), matching the 5-axle reference. Because only 4 wheel PNGs existed in `components/` (`crane_rear_wheel_01/02.png` and `crane_front_wheel.png`/`crane_front_wheel_02.png`, which reuse yellow-rim agricultural/backhoe tyres rather than dark-grey 8-lug crane wheels), `crane_front_wheel.png` was also placed on `axle 5` (all 5 scaled uniformly to `242 px` visible diameter) so no axle hanger sits empty. If dark-grey 8-lug crane wheel artwork is required to match the reference rim colour, a new dedicated wheel sprite should be generated/approved before Flutter integration.
2. **Boom extension length vs reference retracted collar:** `crane_telescopic_boom.png` depicts all 4 telescopic stages partially extended (`2510x261`, rendered at `scale=0.81` so head sheaves stay inside `[0..2688, 0..1512]`), whereas the reference depicts a shorter retracted boom with tight collar steps near the head.
3. **Rear outrigger beam pocket tuck:** At the rear station (`pocket_x=319`), `crane_outrigger_beam.png` was horizontally mirrored (`beam_points_right=True`) inside the rear pocket so the vertical sleeve sits at the rear pocket cleanly without poking an extra orange bar past the rear bumper.
4. **Superstructure underside base:** `crane_superstructure_base.png` (`scale=1.32`) has a slightly taller beveled underside tray than the flat slewing skirt shown in the reference, though it connects flush between `crane_slewing_ring.png` and `crane_superstructure_v4.png`.
5. **Hoist steel cables:** No separate continuous cable sprite fits every boom/hook elevation dynamically; hoist lines from winch -> boom mid-guide -> top head sheave -> hook block are rendered via antialiased 2D steel wire lines (`draw_steel_cable`).

---

## 6. Preservation & Stopping-Rule Verification

Verified via `scratch/finalize_crane_v4_16_6.py` and git status:
- **V2 & V3 Preserved:** `output/prepared_sprites/mobile_crane_v2/` (`27` files), `output/prepared_sprites/mobile_crane_v3/` (`43` files), and `output/prepared_sprites/mobile_crane/` (`1045` files) remain intact.
- **Pre-16.4.6 V4 Components Preserved:** `output/prepared_sprites/mobile_crane_v4/components_pre_16_4_6_backup/` (`16` files); 4 wheel PNGs match SHA-256 byte-for-byte.
- **Reference & Source Images Intact:** `C:\Users\sk\Downloads\construction vehicle\new Mobile Crane` (`9` files) and `output/prepared_sprites/mobile_crane_v4/source_images/` (`9` files) untouched.
- **Catalog Originals Intact:** `161/161` catalog original files in `data/assets.db` (`file_hash`) verified present and unmodified (`missing=0`, `mismatch=0`).
- **Flutter Project Untouched:** `git -C C:\Users\sk\Desktop\ashrafprojects\construction_simulator status -s` shows zero Mobile Crane V4 files modified or transferred. No asset transfer or device testing was performed.
