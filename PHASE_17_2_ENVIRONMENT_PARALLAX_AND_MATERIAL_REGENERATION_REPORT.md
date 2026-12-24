# PHASE 17.2 — CONSTRUCTION SIMULATOR ENVIRONMENT V2: PARALLAX BACKGROUNDS & SIDE-VIEW MATERIAL REGENERATION REPORT

**Package Path:** `C:\Users\sk\Desktop\construction_asset_processor\output\prepared_sprites\environment_assets_v2\`  
**Phase 17.0 Preserved Baseline:** `C:\Users\sk\Desktop\construction_asset_processor\output\prepared_sprites\environment_assets_v1\`  
**Original Source Folder (Untouched):** `C:\Users\sk\Downloads\construction vehicle\background , environment,other materials and soil,`  
**Flutter Project Status (`C:\Users\sk\Desktop\ashrafprojects\construction_simulator`):** `STRICT READ-ONLY` (`git status --porcelain` = empty)

---

## 1. Executive Summary

Phase 17.2 created a dedicated `environment_assets_v2` package (`163` production PNGs across 8 asset folders + `10` composite/comparison previews = `173` total PNGs) while keeping Phase 17.0 (`environment_assets_v1`), all `116` original source files, approved vehicle packages, and the Flutter codebase 100% untouched.

- **Created 7 Seamless 2D Orthographic Parallax Background Layers (`3840x1080`, RGBA):** Sky/atmosphere (`A`), distant hills/mountains (`B`), far industrial skyline (`C`), distant concrete cores & tower cranes (`D`), middle-distance industrial warehouses & batching silos (`E`), near construction-site perimeter containers/utility poles/fence (`F`), and ground horizon transition (`G`).
- **Regenerated All 13 `needs_regeneration` Assets (`2720x1530`, RGBA, 0 Clipped):** Replaced all 13 isometric, three-quarter, and converging perspective material piles and building/site prop sheets listed verbatim in `environment_assets_v1/metadata/needs_regeneration_report.json` with strict 90-degree orthographic 2D side-view sprites matching the original material color palettes.
- **Inherited Clean Phase 17.0 Baseline:** Preserved V1's clean ground cross-sections, soil piles, rocks, 49 extracted side-view vegetation/trench sprites, and compatible site materials inside V2.

---

## 2. Parallax Background Architecture (`7 Layers`, `3840x1080`, RGBA)

All 7 parallax layers live in `output/prepared_sprites/environment_assets_v2/backgrounds/` and are recorded in `metadata/parallax_backgrounds_manifest.json`. Each layer uses strict horizontal 2D elevation with no perspective convergence and periodic seam wrapping across `x = 0` and `x = 3839`:

| Layer | Filename | Dimensions | Mode | Horizontal Wrap MAE | SHA-256 |
| --- | --- | --- | --- | --- | --- |
| A: Distant sky and atmospheric layer | `bg_layer_a_sky_atmosphere.png` | 3840x1080 | RGBA | `0.0` (`0.0000`) | `fd67ac5d7f0a357756027a69f9c3776cbe4cab817e2d8626147641f8af8b3aa4` |
| B: Distant hills and mountains | `bg_layer_b_distant_hills_mountains.png` | 3840x1080 | RGBA | `1.214` (`1.2139`) | `766bcb0c746f8949d80e0a9547ce8aaad1d08be3da6602ff692b04595512f10c` |
| C: Far industrial skyline | `bg_layer_c_far_industrial_skyline.png` | 3840x1080 | RGBA | `0.44` (`0.4403`) | `dc04e6c60022926d4ba82981cdf4e1335013e6ed9cff3d2922b62811f0bdafe4` |
| D: Distant construction-site buildings and cranes | `bg_layer_d_distant_buildings_and_cranes.png` | 3840x1080 | RGBA | `0.0` (`0.0000`) | `134bb0e7a484be5c455c84fb1674d94fd8de60a2980eb5493734c68208997fcb` |
| E: Middle-distance industrial structures | `bg_layer_e_midground_industrial_structures.png` | 3840x1080 | RGBA | `0.0` (`0.0000`) | `53ba8a26c476e2eb646a59ae47ef0ad21b9366d51ef4611abb27a533a4119d4f` |
| F: Near-distance construction-site environment | `bg_layer_f_near_construction_environment.png` | 3840x1080 | RGBA | `0.118` (`0.1178`) | `6d5f385786fbce3cf38fe46c733247d3aef987f242fc504362dc889dcf015b2a` |
| G: Separate ground horizon transition | `bg_layer_g_ground_horizon_transition.png` | 3840x1080 | RGBA | `0.637` (`0.6368`) | `8451ae4541c78f47028024eeb7221bbb21b5c422fcf0317c72da40943abc684e` |

*Note on Wrap MAE:* Layers `A`, `D`, and `E` have exact `0.0` boundary difference; Layers `B`, `C`, `F`, and `G` have `<= 1.214 / 255` (`< 0.48%`) boundary difference due to single-step periodic noise/grain between column `3839` and column `0`, with visually seamless horizontal tiling confirmed in Previews 01, 02, and 03.

---

## 3. Regenerated Material & Construction Site Assets (`13 / 13`)

Every entry listed in Phase 17.0 `needs_regeneration_report.json` (plus `<MISSING_LANDSCAPE_BACKGROUNDS>` resolved via the 7 parallax layers above) was regenerated as a `2720x1530` RGBA sprite in strict 90-degree orthographic side view, with zero border clipping (`clipped: false` for all `13/13`):

| # | Filename | V2 Bucket | Correction Applied | V1 SHA-256 (Untouched) | V2 SHA-256 |
| --- | --- | --- | --- | --- | --- |
| 1 | `Steel beam pile.png` | `construction_materials` | Replaced 3/4 converging stack with 90-deg side-view I-beam rack | `c119d50eaadaf195a8c990a88f0a242f29051f303e0bd66af3b105ad756b996f` | `4053d5ab8e79c7b4c5d1136ca5190f06ef8599f0cde482feedaee2095d473a1a` |
| 2 | `Individual steel pieces.png` | `construction_materials` | Replaced isometric steel pieces with 90-deg side/section profiles | `d5250082812459bfdce00b2d32a1453c4959bc6040e050b773aff0b72562841d` | `cf8c2e8fbc3525d2ace77292d1c03c9e2aea7eb76a0ff9cb73365bde9e8383bd` |
| 3 | `Individual bricks.png` | `construction_materials` | Replaced isometric bricks with flat 2D side-elevation clay bricks | `f2bf1820612cb0ebe58184d3dc099801491422016f3d440f638ef10ef605c269` | `61763a93746f131514cc4ff6539c2d05844e7367b1828fc068aaa25098e15e08` |
| 4 | `Individual marble pieces.png` | `rocks` | Replaced 3/4 marble prisms with flat 2D side-view marble slabs | `813dbc6d443f6a66d580897112a0101453ed62b570c94dec606a6ef61d1567b7` | `271f25646fee4f80f973604cdf5bb05f1a94dda8276d91e2a046b2cbeccf0f1f` |
| 5 | `Individual timber pieces.png` | `construction_materials` | Replaced isometric timber beams with flat 2D side-view planks & timbers | `65bbe083eb6369c246e28800f1528e003d06f02cfb12d71d31593656d9b58694` | `2b3f9f2208582218a85baef4fb3b63cb50bcf1e372ff9dd392bc00a86a8e4b16` |
| 6 | `Individual asphalt pieces.png` | `construction_materials` | Replaced isometric asphalt pieces with flat 2D side pavement slabs | `042201ad36e63f788a32b481bbb5c52323869d63121524fd94064ad2e85bafe3` | `a13954be3679ed9acd9c70bdc82588736edb9448bf1859dca1a924961fc5d130` |
| 7 | `individual pieces.png` | `construction_materials` | Replaced isometric slabs with flat 2D side-view reinforced concrete + rebar | `86f34d914576abfd7fd699852cce7dee5c286332f06aefb886ea0f614b67c515` | `d38320930051d2d8d9c88ca28cab528c0200c6761c568f6ab84c3c2e210caef8` |
| 8 | `Construction Debris & Waste.png` | `construction_materials` | Regenerated 20 flat 2D side-view debris mounds & rubble piles | `740bf3d45f08c8147a749da64304de5309a9b5f0fd16f9a3ddc022a1a6ba8be2` | `7f8d284114af1d6647e7f087f8466adb8ebaa12251aab28425adc3b3624a0760` |
| 9 | `DRAINAGE & UNDERGROUND UTILITIES.png` | `construction_materials` | Replaced isometric catch basins/manholes with strict 2D side cross-sections | `08ca0a1abb4776802ecbd72231b92efcba69bb4104ba959d5caf05ec1aa32600` | `4815697eb48d7674456c7a108cca062d0e0f890b74fa3c1b27d87864e402612b` |
| 10 | `CONSTRUCTION SITE DECORATION & BACKGROUND OBJECTS.png` | `environment` | Replaced isometric site props with strict 2D side-view pallets, drums & racks | `fc251b0ac30f7e0bcc395ab2975a7e6fc5a06d001d6f7ee527443a8c24fd0e5c` | `310276713837c39be867c27eb4d8c5ca46dd4d0a414aee74e98e31e8c74f1893` |
| 11 | `INDIVIDUAL BUILDING STRUCTURES.png` | `environment` | Replaced 3/4 buildings/stairs with strict 2D side-view structural bays & stairs | `b201d19bd50a5a1b2417f838fee851dd4cdf1d217c3a4de777190b27918049bc` | `0ea798f30966d8944eb9dac8a418d21600c9c8bfadb628d9bfdeab516d5f237d` |
| 12 | `INDUSTRIAL BUILDING DETAILS.png` | `environment` | Replaced isometric details with strict 2D flat shutter doors, fans, windows & HVAC | `587c1f89fc14259d213a652655394135a110cdb1fb2258f75d4c1a0f95e56320` | `1cbe1c1b6cf08b2a630f2e72821fb5684ad1e3fdcd37035934d3f3d8080ae10f` |
| 13 | `LADDERS, RAMPS & ACCESS EQUIPMENT.png` | `environment` | Replaced isometric ramps/towers with strict 2D wedged side ramps & ladders | `ad6fe35ebd7185fea3e1ec80d53a61372aeb96e3b18b2e0e7bc4ac3f8f3b8960` | `f38432bbbc2c2b77a9c678f1a153b808ced6c5eae9128d496b8b0d793fd05be0` |

---

## 4. Visual Inspection Previews (`10 / 10` Inspected)

All 10 required previews were generated in `output/prepared_sprites/environment_assets_v2/previews/` and inspected visually at high resolution:

1. `prev_01_full_distant_landscape.png` — Layers `A + B + C` composited cleanly; connected fluffy clouds over soft layered distant mountains and industrial silhouette.
2. `prev_02_complete_parallax_layer_composition.png` — Stacked inspector strip for all 7 independent `3840x1080` parallax layers with labeled wrap seam MAEs.
3. `prev_03_industrial_construction_site_background.png` — Full `A..G` background composition showing balanced depth separation, open concrete cores, tower cranes, warehouses, batching silos, containers, overhead power cables, perimeter fence, and earth/gravel berm.
4. `prev_04_side_view_ground_and_soil_composite.png` — Stacked seamless 2D side-view cross-sections (`Asphalt`, `Soil`, `Clay`, `Topsoil`).
5. `prev_05_regenerated_steel_beam_pile.png` — Before vs After comparison for `Steel beam pile.png`.
6. `prev_06_regenerated_brick_and_marble_piles.png` — Before vs After comparison for `Individual bricks.png` and `Individual marble pieces.png`.
7. `prev_07_regenerated_timber_and_asphalt_materials.png` — Before vs After comparison for `Individual timber pieces.png` and `Individual asphalt pieces.png`.
8. `prev_08_construction_material_comparison_sheet.png` — Before vs After comparison for `Individual steel pieces.png`, `individual pieces.png`, `Construction Debris & Waste.png`, `DRAINAGE & UNDERGROUND UTILITIES.png`, `CONSTRUCTION SITE DECORATION & BACKGROUND OBJECTS.png`, `INDIVIDUAL BUILDING STRUCTURES.png`, `INDUSTRIAL BUILDING DETAILS.png`, and `LADDERS, RAMPS & ACCESS EQUIPMENT.png` (all 13 regenerated items covered across Previews 05–08).
9. `prev_09_vegetation_and_terrain_composite.png` — Sky `A` + seamless `Topsoil terrain texture.png` + grounded side-view foliage and bare trees from `vegetation/extracted_side_view/`.
10. `prev_10_full_unified_side_view_construction_environment.png` — Unified side-view game scene combining all 7 parallax layers, asphalt and soil ground tiles, approved `cement_mixer_truck_v1` reference, trees, `Steel beam pile.png`, and material piles.

---

## 5. Technical Validation & Preservation Audit (`v2_technical_validation_report.json`)

| Validation Check | Measured Result | Notes / Exceptions |
| --- | --- | --- |
| V2 asset PNG count (8 folders + previews) | `163` assets + `10` previews (`173` total) | Recorded in `metadata/v2_sha256_integrity_manifest.json` |
| RGBA color mode | `163 / 163` (`non_rgba = []`) | 100% RGBA compliance |
| White halo suspects | `0` (`halo_suspects = []`) | Threshold: semi-transparent border bright ratio |
| Regenerated border clipping | `0 / 13` (`clipped_regenerated = []`) | All isolated sprites fit inside canvas |
| Duplicate SHA-256 check | `162` unique / `163` files | **1 inherited source duplicate pair**: `rocks/Granite pile.png` and `rocks/Granite terrain texture.png` share identical SHA-256 `aea48e52249b58089c0b9a438376085664a3bc4b504869ab80969be7e16ac23a` from the original `6,739,475`-byte source files |
| Ground & terrain wrap continuity | `22 / 23` files `Wrap MAE = 0.0` | `Four ice asset variations.png` = `0.0023` |
| Phase 17.0 (`environment_assets_v1`) integrity | `107 / 107` matched (`100%` untouched) | Verified against V1 `sha256_integrity_manifest.json` |
| Original source folder integrity | `116 / 116` matched (`100%` untouched) | Verified against V1 `original_inventory.json` |
| Flutter project (`construction_simulator`) | Strictly untouched | `git status --porcelain` = `""` |

---

## 6. Known Limitations / Visual Notes

1. **Inherited Granite Duplicate:** `Granite pile.png` and `Granite terrain texture.png` are byte-identical in the user's original source folder (`sha256 = aea48e52...`); both were carried over into `rocks/` in V1/V2 without altering source originals.
2. **Foreground Pile Continuity in Preview 10:** While all 13 `needs_regeneration` sheets and all terrain cross-sections were converted to strict 2D side elevation, some V1 pile assets (`Brick pile.png`, rubble mounds in Preview 10 right side) were kept verbatim from V1 per preservation rules and retain mild shaded rock/brick stacking volume.
3. **Sprite-Sheet Layout on Multi-Item Sheets:** Individual tiles on the regenerated sprite sheets (`Individual bricks.png`, `DRAINAGE & UNDERGROUND UTILITIES.png`, etc.) are arranged on clean transparent grids so downstream slicer tools can extract independent sprites without touching borders.

---

## 7. Generated Artifacts & Scripts

- **Package Root:** `output/prepared_sprites/environment_assets_v2/`
- **Metadata Manifests:**
  - `output/prepared_sprites/environment_assets_v2/metadata/parallax_backgrounds_manifest.json`
  - `output/prepared_sprites/environment_assets_v2/metadata/regeneration_manifest.json`
  - `output/prepared_sprites/environment_assets_v2/metadata/v2_sha256_integrity_manifest.json`
  - `output/prepared_sprites/environment_assets_v2/metadata/v2_technical_validation_report.json`
- **Build & Validation Scripts:**
  - `scratch/build_phase17_2_backgrounds.py`
  - `scratch/build_phase17_2_materials_and_previews.py`
  - `scratch/validate_phase17_2_v2.py`
