# Panda Panda Panda

Prompt-to-print multi-color Bambu Lab 3D printing toolkit and AI agent skill.

Turn ideas, photos, and sketches into multi-color Bambu Lab 3D prints, including HueForge ("oil painting") optical filament reliefs, mechanical switch clicker plaques, and watertight multi-body CAD parts. The pipeline handles live AMS discovery, FDM physics linting, cross-section rendering, stepped fit-test coupons, local WebGL inspection, `.3mf` packing, zero-warning CLI slicing, background sending on macOS, and animated post-print assembly and disconnect guides.

> Wondering why it's called Panda Panda Panda? Listen to [this song](https://www.youtube.com/watch?v=E5ONTXHS2mM). 🐼

## The one rule

When my family got a 3D printer, I immediately made one rule: no printing anything basic and boring. Everything we print has to be creative, interesting, unique, and something no one else has ever printed before.

If we want to print Sonic the Hedgehog, it has to be in a creative way - so the first Sonic we printed was holding a lacrosse stick, which my son Kane plays.

Here is a real example we one-shotted using this skill: a 4-spool HueForge ("oil painting") wall plaque of our golden retriever Miso with a sculpted 3D nose button mounted on a clicky mechanical keyboard switch ("BOOP FOR GOOD LUCK"):

<p align="center">
  <img src="assets/boop-clicker-demo.gif" alt="One-shotted Miso Boop for Good Luck 3D-printed clicker plaque demo" width="360" />
</p>

Built on a Bambu Lab P2S + AMS 2 Pro (`0.4 mm` nozzle), with bundled official Bambu Studio profiles for 11 Bambu Lab printers: P2S, X1 Carbon, X1E, P1S, P1P, A1, A1 mini, H2S, H2D, H2D Pro, and H2C (see [Printer support](#printer-support)). All core scripts under `scripts/` run on Python 3.9+ stdlib with zero pip dependencies.

## Panda Studio: talk, preview, print

Panda Studio is a simple page on top of the agent skill for people who don't want to live in a terminal.

1. Open it (double-click **Panda Studio** on your Desktop after `./install.sh`, or run `python3 ~/.panda-panda-panda/scripts/panda_studio.py --printer p1s`).
2. Hit the mic and describe what you want, for example "a paper towel holder with a removable duck on top that screws on with threads."
3. Watch the part show up in 3D. Spin it, ask for changes out loud ("make the duck bigger"), or drag the sliders when the part has them.
4. Hit **Print it**. Claude runs the full Panda print workflow (pack, checks, zero-warning slice, bed camera check, send) and stops to tell you if anything needs your hands.

Behind the page, Panda Studio runs Claude Code (`claude -p`) in `~/PandaStudio` with the panda-panda-panda skill, keeps one conversation per design, and never prints unless you press **Print it** and confirm. Designs are saved in `~/PandaStudio/current`, and **New design** moves the old one to `~/PandaStudio/history`. It needs Claude Code installed and signed in, and runs only on `localhost`.

## How the pipeline works

AI-generated 3D prints fail in predictable ways: tiny figurines smear into confetti, single-view 2D photo projections wreck faces, `0.24 mm` horizontal layers turn eyes into bullseye rings, thin white shells turn pink over red cores, missed-RFID AMS slots print the wrong color, and absolute CLI `--export-3mf` paths drop sliced archives.

Panda Panda Panda turns those failures into automated checks before filament leaves the spool:

```text
1. Live AMS, spools & drawer ->   2. Build (HueForge or CAD)
   bambu_preflight.py                examples/ & cad_lib/
   bambu_spools.py                   bambu_fit_test.py
   bambu_hardware.py + measurements
            |                                 |
            v                                 v
4. Send & animated guide     <-   3. Pack, lint, view & slice
   Bambu Studio + cua-driver         bambu_3mf_pack.py
   bambu_guide.py                    bambu_cad_preview.py + bambu_viewer.py
                                     bambu_slice_gate.py
```

### Live AMS discovery and missed-RFID protection

`bambu_preflight.py` reads loaded spool colors, remaining grams, and raw `tray_exist_bits` and `tray_is_bbl_bits` from the printer over LAN. Physically seated non-RFID or missed-RFID spools are flagged as `needs_manual_assignment` instead of treated as empty slots, so they do not get mapped onto the wrong color in the Send dialog.

### HueForge ("oil painting") reliefs and multi-body CAD

For portraits, animals, scenes, and plaques, the default workflow builds continuous `0.08 mm` heightfields (`0.40 mm` nozzle pitch, `UnsharpMask` micro-contrast, and Beer-Lambert optical Transmission Distance blending) and Z-staggered selective HueForge layers that render 7+ painterly shades from 4 AMS spools in about 14 swaps.

For functional parts and assemblies, `cad_lib/` provides composable `manifold3d` primitives built around real FDM constraints: sacrificial-bridge counterbores, hex nut pockets, roofed horizontal holes, press-fit and embedded magnet pockets, wall keyholes, Cherry MX switch cutouts, strain-checked snap arms, 45-degree corbels, tilted bed stances, raised/engraved/flush lettering, hex and slot grilles, and non-coplanar multi-color region splits.

### FDM physics linting, cross-sections, and local WebGL viewer

`bambu_cad_preview.py` inspects `.3mf`, `.stl`, and `.npz` meshes in pure stdlib across 12 geometric and printability checks: watertightness and non-manifold edges (`mesh`), disconnected stray solids (`solids`), build volume (`build_volume`), bed clipping (`bed_clip`), floating regions (`floating`), steep overhangs past 45 degrees (`overhang`), thin walls via spatial-grid raycasting (`min_wall`), unsupported counterbore roofs (`hole_ceiling`), material-scaled warp risk (`warp_risk`), tipping balance (`stability`), skinny vertical spikes (`pin`), and the `70 mm` detailed-character height floor (`character_scale`).

Every inspection renders depth-tested, crease-stroked PNGs (4-angle turnaround, operator views including underside, 6-panel full view, or `--cut AXIS=MM` cross-sections) and writes a SHA-256 `cad-preview-receipt.json` tied to the exact `.3mf` file. `bambu_viewer.py` serves an offline localhost WebGL2 workbench with real AMS filament colors, an interactive clipping-plane slider, clickable 3D finding pins, and auto-generated parameter controls that rebuild parametric Python scripts live.

### Measurement provenance and stepped tolerance coupons

`bambu_measurements.py` ships ISO metric fastener tables (`M2` through `M8`), printed fit clearances, and proven hardware specs (`cherry_mx`, `magnet_6x3`, wall keyholes). It tracks every project dimension in `measurements.json` with how it was obtained (caliper reading, datasheet, or fit test) and stores confirmed results in an empirical `(printer, material, nozzle)` history so later projects start from calibrated clearances.

When a tight fit matters, `bambu_fit_test.py` generates a pure-stdlib binary STL of a 5-step labeled bore, slot, or peg tolerance coupon. You print it in about 10 minutes, try the mating part across the five steps, and feed the winning clearance back into `bambu_measurements.py confirm`.

### Geometry-driven `.3mf` packing and zero-warning CLI slicing

`bambu_3mf_pack.py` packages STL and NPZ parts using official `@BBL P2S` presets, `--mode art|functional|hueforge`, automatic `5 mm` outer brim escalation when `warp_risk` or `stability` fires, repeatable `--pause-z` hardware pauses (`M400 U1` for embedded magnets or nuts), parent `<object>` extruder metadata, single-pass `paint_color` remapping, `flush_multiplier` defaulting to `0.80` with a `>= 0.75` audit floor (set `0.90` in the manifest when pure white borders red, blue, or yellow), `alignedrectilinear` 100% infill for HueForge slabs, `classic` walls at `>= 0.20 mm`, and `256 x 256 mm` plus Prime Tower clearances.

`bambu_slice_gate.py` normalizes `--export-3mf` to a bare relative filename so Bambu Studio CLI does not drop the output, checks `return_code == 0` and empty `warning_message`, verifies the SHA-256 CAD receipt, parses real print time and filament grams from `Metadata/slice_info.config`, extracts `plate_1.png`, and checks live AMS runway with a 15% safety buffer.

### Stealth background sending on macOS

The bundled agent skill reuses a single Bambu Studio window (`open -g -a BambuStudio`), verifies an empty build plate on the live printer camera, assigns any missed-RFID slots in the Device tab, checks exact 1-to-1 AMS mapping in the Send dialog, and confirms `state: RUNNING` with `print_error: 0` without stealing focus or moving your cursor.

### Animated post-print assembly and disconnect guides

Right after a print starts, `bambu_guide.py` inspects the sent `.3mf` for multi-part assembly steps, mid-print `--pause-z` hardware inserts, tree supports, outer brims, standing stabilizer fins, or print-in-place flexi joints.

- For multi-part assemblies, the standard workflow builds a high-density, locked-camera real-life stop-motion MP4 (`build-stopmotion`) from pure image-generated studio photos + `ffmpeg` (showing gravity-clamped tabletop orientations, spaced 2 mm centered gel CA glue dots vs flood lines, piece drops, and dry-fit checks) and wraps it in an interactive HTML5 `<video>` card (`render-html --embed-base64`) with `0.5x/1x/1.5x` speed, live synced step captions, clickable chapters, and technique cards.
- For disconnect-only prints (standing stabilizer fins, tree supports, brims), `animate-studio` turns a single studio render into a 24fps looping HD GIF.
- When running offline without image generation or `ffmpeg`, `render-webgl` builds a zero-dependency 60fps WebGL2 3D HTML fallback directly from the `.3mf`.

<p align="center">
  <img src="assets/doghouse-stopmotion-guide.gif" alt="Real-life locked-camera stop-motion assembly guide for a 5-piece 3D-printed doghouse and articulated puppy" width="680" />
</p>

<p align="center">
  <img src="assets/bcst-assembly-guide.gif" alt="Looping animated studio guide showing 5-part BCST Swim Fast clicker plaque assembly" width="680" />
</p>

<p align="center">
  <img src="assets/disconnect-supports-guide.gif" alt="Looping animated studio guide showing how to fold away standing stabilizer fins and tree supports without damaging thin parts" width="680" />
</p>

### Hardware drawer

Ask for car ideas and the skill checks your drawer. With 608 bearings it can suggest a ramp racer. With a pull-back motor it can suggest a reusable chassis with swappable shells.

`bambu_hardware.py` saves your inventory locally in `~/.panda-panda-panda/hardware_inventory.json`. Suggestions use parts on hand. Add `--include-ordered` to plan around deliveries. An expected delivery date alone never marks a part as received.

The catalog gives starting dimensions. Measure the parts you received and test the fit before a long print. Save measured overrides with `add --cad-spec`.

| Part | Concept illustration | Design notes |
|---|---|---|
| 6x3 and 8x3 mm disc magnets | <img src="assets/hardware/1-magnets.jpg" alt="Magnet pockets on the back of a fridge slider" width="420" /> | Use a 6.2 or 8.2 mm diameter pocket, 3.15 mm deep. For embedded magnets, leave a 0.60 mm cover and set `--pause-z` to the cavity's top in the model. Open pockets need no pause. |
| 25 mm NTAG215 NFC stickers | <img src="assets/hardware/2-nfc-tags.jpg" alt="Phone scanning a tag inside a figure base" width="420" /> | A 26 mm pocket, 0.8 mm deep, fits the example sticker. Test the phone shortcut before sealing the tag inside the base. |
| 608-2RS bearings | <img src="assets/hardware/3-bearings-608.jpg" alt="Bearings and a printed spinner" width="420" /> | Try a 22.15 mm bore and a 7.85 mm axle pin for a spinner or turntable. |
| USB LED pucks | <img src="assets/hardware/4-led-pucks.jpg" alt="USB light and a backlit dog portrait" width="420" /> | The example nightlight uses a 60.2 mm socket and a 6.5 mm cord notch. Check the puck diameter and cable exit first. |
| Motors and springs | <img src="assets/hardware/5-windup-springs.jpg" alt="Wind-up kart and a dog bobblehead" width="420" /> | Measure the motor housing and axle position before designing a car. For a bobblehead with a 25.4 mm spring base, try a 26 mm socket. |

```bash
# Browse parts and check your drawer
python3 scripts/bambu_hardware.py catalog
python3 scripts/bambu_hardware.py inventory

# Record the bearings you have and a motor on order
python3 scripts/bambu_hardware.py add --id 608 --qty 4
python3 scripts/bambu_hardware.py add --id pullback_motor_technic --qty 1 --status ordered
python3 scripts/bambu_hardware.py suggest --topic cars

# After the motor arrives, check the dimensions and try the same search
python3 scripts/bambu_hardware.py mark-arrived --id pullback_motor_technic
python3 scripts/bambu_hardware.py cad-spec --id pullback_motor_technic
python3 scripts/bambu_hardware.py suggest --topic cars
```

### Filament spool shelf inventory

Bambu Studio and Bambu Handy only know the 4 (or 8) spools currently seated in your AMS; once you unload a spool back to a shelf, the official apps stop tracking it. `bambu_spools.py` keeps your full owned filament stash locally in `~/.panda-panda-panda/spool_inventory.json` (never committed to git) with built-in official Bambu filament codes and hex values, live AMS sync, and a minimum-swap planner so creative concept ideation can use both loaded spools and spools waiting on your shelf.

```bash
# Add owned spools by Bambu 5-digit code (auto-fills color name, hex, material) or custom hex
python3 scripts/bambu_spools.py add --code 10501 --qty 1
python3 scripts/bambu_spools.py add --code 10301 --qty 1

# Sync currently loaded AMS spools (captures RFID colors and remaining grams without erasing shelf spools)
python3 scripts/bambu_spools.py sync-ams --live

# See your full creative palette (loaded AMS slots + shelf spools ready for a 30-second swap)
python3 scripts/bambu_spools.py palette --live

# Plan the minimum AMS swaps for a desired 4-color concept
python3 scripts/bambu_spools.py plan-swaps --live --colors "Jade White,Red,Bambu Green,Pumpkin Orange"

# Check low/critical/suspect-low/unknown spools and print a deduplicated reorder list
python3 scripts/bambu_spools.py low --live

# Emit actionable reorder, RFID/roller-dropout, and bay-mismatch alerts (add --notify for macOS notification)
python3 scripts/bambu_spools.py alerts --live

# Pin an AMS bay to the real physical spool if RFID drops out or touchscreen color is wrong (auto-clears on a new verified RFID tag)
python3 scripts/bambu_spools.py pin-slot --slot A4 --id 10301 --notes "Touchscreen mis-colored; physical spool is Pumpkin Orange"

# Reconcile historical Bambu snapshots for RFID UUIDs, repeated roller dropouts, and suspect-low alerts
python3 scripts/bambu_spools.py reconcile-history

# Deduct filament usage from a sliced .gcode.3mf (or manually with --id + --grams)
python3 scripts/bambu_spools.py log-usage --from-3mf out/slice/plate.gcode.3mf --ams-status out/status.json

# Decode Bambu HMS / print_error codes with recovery runbooks, or plan AMS/bed drying
python3 scripts/bambu_hms.py decode 0700-8006
python3 scripts/bambu_hms.py inspect-status --status-file out/status.json
python3 scripts/bambu_hms.py drying-plan --material petg --ams-type ams_2_pro --printer p2s

# Record a verified print, log outcomes/fixes, and query local print history
python3 scripts/bambu_log.py record --from-3mf out/slice/plate.gcode.3mf --slice-verdict out/slice/slice-gate-verdict.json
python3 scripts/bambu_log.py update-outcome --id <entry-id> --outcome failed --failure-mode adhesion_lift --fix "5mm outer brim"
python3 scripts/bambu_log.py stats
```

## Requirements

### Core requirements

| Dependency | Purpose | Where to get it |
|---|---|---|
| Bambu Lab Printer + AMS | Built on P2S + AMS 2 Pro; bundled official profiles for P2S, X1C, X1E, P1S, P1P, A1, A1 mini, H2S, H2D, H2D Pro, and H2C (`--printer <key>`) | [bambulab.com](https://bambulab.com) |
| Bambu CLI (from Printing Press) | Local LAN MQTT/FTPS printer telemetry, live AMS slot colors and grams, and runway checks | [mvanhorn/printing-press-library](https://github.com/mvanhorn/printing-press-library) (`bambu` / `bambu-pp-cli`) |
| Bambu Studio | Desktop slicer and headless CLI (`--slice 0 --export-3mf`) | [bambulab.com/en/download/studio](https://bambulab.com/en/download/studio) |
| Python 3.9+ | Runs all core scripts (`scripts/bambu_*.py`) with zero pip dependencies | System Python or Homebrew |
| `cua-driver` (macOS, optional for automated sending) | Background GUI automation for Bambu Studio camera check, AMS assignment, and Send | `cua-driver` CLI |

### Optional 3D CAD authoring libraries

Install these only if you run `cad_lib/`, `examples/`, or write custom parametric CAD and HueForge scripts in Python:

```bash
python3 -m venv .venv3d
source .venv3d/bin/activate
pip install -r requirements-cad.txt
```

See [requirements-cad.txt](requirements-cad.txt) (`numpy`, `Pillow`, `scipy`, `scikit-image`, `shapely`, `trimesh`, `manifold3d`).

## Quickstart

### 1. Clone and install

```bash
git clone https://github.com/mvanhorn/panda-panda-panda.git
cd panda-panda-panda
./install.sh
```

`install.sh` copies the pure-stdlib scripts, `cad_lib/`, and the printer templates into `~/.panda-panda-panda/` and installs the `panda-panda-panda` agent skill for Claude Code (`~/.claude/skills/panda-panda-panda`) and Codex (`~/.codex/skills/panda-panda-panda`, if present).

### 2. Verify your environment

```bash
python3 scripts/bambu_preflight.py doctor
```

Expected output is `"verdict": "OK"` with `bambu_cli`, `bambu_studio`, and `cua_driver` detected.

### 3. Inspect live printer and AMS spools

```bash
python3 scripts/bambu_preflight.py status
# Optional LAN IP fallback if local SSDP misses:
BAMBU_HOST=<your-printer-lan-ip> python3 scripts/bambu_preflight.py status
```

### 4. Pack, audit, inspect, and slice a `.3mf` plate

```bash
# 1. Pack from a JSON manifest (with optional mode, real material preset, auto-arrange, and hardware pause heights)
python3 scripts/bambu_3mf_pack.py pack \
  --manifest plate_manifest.json \
  --mode functional \
  --material petg-hf \
  --auto-arrange \
  --pause-z 6.4 \
  --output out/plate.3mf

# 1b. Or auto-arrange an existing .3mf in XY (audited before atomic replace)
python3 scripts/bambu_3mf_pack.py auto-layout --input out/plate.3mf --output out/plate.3mf

# 2. Audit presets, parent extruders, flush floor, Prime Tower, material safety gates, and >=6mm spacing
python3 scripts/bambu_3mf_pack.py audit --input out/plate.3mf

# 3. Score print orientations or run all FDM physics checks, render PNG preview, and bind a SHA-256 receipt
python3 scripts/bambu_cad_preview.py orient --input out/part.stl --printer p1s
python3 scripts/bambu_cad_preview.py inspect \
  --input out/plate.3mf \
  --profile standard \
  --material petg-hf \
  --views operator \
  --out-png out/cad_operator.png \
  --receipt out/cad-preview-receipt.json

# 4. Run zero-warning Bambu Studio CLI slice and live AMS runway check
python3 scripts/bambu_slice_gate.py slice \
  --input out/plate.3mf \
  --outputdir out/slice \
  --cad-receipt out/cad-preview-receipt.json \
  --check-runway
```

## Printer support

The scripts default to the P2S. Pick another printer with `--printer`, a `"printer"` key in the plate manifest, or `export PANDA_PRINTER=h2d`. `python3 scripts/bambu_printers.py` lists each profile's plate size, nozzle reach, and presets.

| Printer | Key | Plate | Nozzles | Nozzle sizes | AMS slots | Status |
|---|---|---|---|---|---|---|
| Bambu Lab P2S | `p2s` (default) | `256 x 256 x 256 mm` | 1 | 0.4 | up to 20 (4 AMS 2 Pro + 4 AMS HT) + 1 external | Print-tested |
| Bambu Lab X1 Carbon | `x1c` | `256 x 256 x 250 mm` (cutter keepout `X 0-18, Y 0-28`) | 1 | 0.4 | up to 20 (4 AMS / AMS 2 Pro + 4 AMS HT) + 1 external | Unit-tested and CLI-sliced with Bambu Studio 2.9.2.62 |
| Bambu Lab X1E | `x1e` | `256 x 256 x 250 mm` (cutter keepout `X 0-18, Y 0-28`) | 1 | 0.4 | up to 20 (4 AMS / AMS 2 Pro + 4 AMS HT) + 1 external | Unit-tested and CLI-sliced with Bambu Studio 2.9.2.62 |
| Bambu Lab P1S | `p1s` | `256 x 256 x 250 mm` (cutter keepout `X 0-18, Y 0-28`) | 1 | 0.4 | up to 20 (4 AMS / AMS 2 Pro + 4 AMS HT) + 1 external | Unit-tested and CLI-sliced with Bambu Studio 2.9.2.62 |
| Bambu Lab P1P | `p1p` | `256 x 256 x 250 mm` (cutter keepout `X 0-18, Y 0-28`) | 1 | 0.4 | up to 20 (4 AMS / AMS 2 Pro + 4 AMS HT) + 1 external | Unit-tested and CLI-sliced with Bambu Studio 2.9.2.62 |
| Bambu Lab A1 | `a1` | `256 x 256 x 256 mm` | 1 | 0.4 | 4 (one AMS lite) + 1 external | Unit-tested; CLI-sliced zero-warning and runway-checked against a live A1 (hand-assigned non-RFID spools) |
| Bambu Lab A1 mini | `a1_mini` (`a1mini`) | `180 x 180 x 180 mm` | 1 | 0.4 | 4 (one AMS lite) + 1 external | Unit-tested and CLI-sliced with Bambu Studio 2.9.2.62 |
| Bambu Lab H2S | `h2s` | `340 x 320 x 340 mm` | 1 | 0.4 | up to 20 (4 AMS 2 Pro + 4 AMS HT) + 1 external | Unit-tested and CLI-sliced with Bambu Studio 2.9.2.62 |
| Bambu Lab H2D | `h2d` | `350 x 320 x 325 mm` | 2 | 0.4 | up to 24 (4 AMS 2 Pro + 8 AMS HT) + 2 external | Unit-tested and sliced with the Bambu Studio 2.9.2.62 CLI; not yet printed on a physical H2D |
| Bambu Lab H2D Pro | `h2d_pro` (`h2dpro`) | `350 x 320 x 325 mm` | 2 | 0.4 | up to 24 (4 AMS 2 Pro + 8 AMS HT) + 2 external | Unit-tested and CLI-sliced with Bambu Studio 2.9.2.62 |
| Bambu Lab H2C | `h2c` | `330 x 320 x 325 mm` | 2 (right nozzle swaps between up to 6 Vortek hotends) | 0.2, 0.4, 0.6, 0.8 | up to 24 (4 AMS 2 Pro + 8 AMS HT) + 2 external | Unit-tested and sliced with the Bambu Studio 2.9.2.62 CLI (Linux and macOS); printed on a real H2C (2 x AMS 2 Pro on the right, external spool on the left, mixed Vortek rack) |

### X1 / P1 series, A1 mini, H2S, and H2D Pro

- **X1C, X1E, P1S, and P1P** (`x1c`, `x1e`, `p1s`, `p1p`): `256 x 256 x 250 mm` build volume with Bambu Studio's front-left filament cutter exclusion corner (`X 0-18 mm, Y 0-28 mm`) enforced in both `bambu_3mf_pack.py audit` and `bambu_cad_preview.py inspect`. X1C, X1E, and P1S use official `@BBL X1C` process presets; P1P uses `@BBL P1P`.
- **A1 mini** (`a1_mini` / `a1mini`): `180 x 180 x 180 mm` build volume, AMS lite (`4 + 1` external), `@BBL A1M` presets, default object center `(90, 90)`, and Prime Tower parked cleanly inside the plate at `(15, 130)`.
- **H2S** (`h2s`): large single-nozzle `340 x 320 x 340 mm` enclosed CoreXY with `@BBL H2S` presets.
- **H2D Pro** (`h2d_pro` / `h2dpro`): dual-nozzle enterprise H2D (`350 x 320 x 325 mm`, shared reach `X 25-325 mm, Z 320 mm`) with `@BBL H2DP` presets.
- **Cross-platform Bambu Studio discovery**: `bambu_preflight.py doctor` and `bambu_slice_gate.py` resolve Bambu Studio via `--bambu-studio`, `$BAMBU_STUDIO_BIN`, macOS `/Applications/BambuStudio.app`, `PATH`, Linux Flatpak, and standard Windows install locations.

**Several AMS units and external spools.** Slots are numbered across units in the order the printer reports them: four-slot units first (`A1-A4` = 1-4, `B1-B4` = 5-8, ...), then each AMS HT (`HT-A`, `HT-B`, ...), then external spools (`Ext-L`/`Ext-R` on dual-nozzle, `Ext` on single-nozzle). The firmware letters units by the order of the data-cable chain, not where they sit, so read the slots from `bambu_preflight.py status` rather than assuming. The bundled templates define 4 (P2S/A1) or 8 (H2D/H2C) filaments; `pack` adds rows for higher slots automatically (up to 5 on A1, 21 on P2S, 26 on H2D/H2C), copying filament 1's settings and taking loaded colors from `--ams-status` on both single-nozzle and multi-nozzle printers. With many filaments Bambu Studio grows the prime tower (about 19 mm x the square root of the filament count, larger for thin layers), so `pack` moves the tower back onto the plate when needed and `audit` checks parts against the larger footprint.

### Bambu Lab A1 (AMS lite)

The A1 is a single-nozzle bed-slinger with the same `256 mm` cube as the P2S, so the P2S workflow applies unchanged with `export PANDA_PRINTER=a1` (or `--printer a1`). HueForge mode defaults to `0.08mm High Quality @BBL A1` and art/functional to `0.24mm Draft @BBL A1`; P2S presets in a manifest are mapped to the A1 preset at the same layer height. The template (`data/bambu_a1_project_settings_template.json`) uses the Textured PEI Plate and parks the Prime Tower at the back-left (`X 15, Y 206`), clear of the default object position. A1s with an AMS lite report `state=3` (or no `state`) for seated non-RFID spools that were assigned a material in the Device tab, and set `tray_is_bbl_bits` for them although no tag was read. So on AMS lite units only, `bambu_preflight.py` treats a seated tray with an assigned material and valid color (outside dropout states `9`/`25`) as ready regardless of state, as Bambu Studio does, and an unassigned seated tray still needs manual assignment. RFID detection follows Bambu Studio: when `tag_uid` is supplied, a spool is RFID-read only when its `tag_uid` is non-zero. A tray with `tray_weight` `0` has unknown remaining grams (the A1 sends `remain=100` with it), so `--check-runway` asks you to check the spool by hand instead of assuming a full 1 kg. Not yet observed on an A1: an RFID-read Bambu spool (remaining grams then need A1 firmware 01.06.10.33+ with AMS remaining-capacity calibration on), and a seated spool before assignment. The template was generated from Bambu Studio 02.09.02.65's profiles. LAN auto-detection uses the `N2S` model code, which has not been confirmed on hardware (the tested A1 reported no model); set `PANDA_PRINTER=a1` or pass `--printer a1`.

### Bambu Lab H2D (dual nozzle)

On the H2D every filament prints from the nozzle its AMS is plumbed to, and neither nozzle reaches the whole plate (left: X `0-325 mm`, `320 mm` tall; right: X `25-350 mm`, `325 mm` tall). The pipeline handles both:

```bash
export PANDA_PRINTER=h2d

# 1. Read every AMS unit. Slots are numbered A1-A4 = 1-4, B1-B4 = 5-8, each with the nozzle it feeds.
python3 scripts/bambu_preflight.py status > out/status.json

# 2. Pack with the live AMS state so each filament is pinned to the nozzle its spool is on
python3 scripts/bambu_3mf_pack.py pack \
  --manifest plate_manifest.json \
  --ams-status out/status.json \
  --output out/plate.3mf

# 3. Audit: H2D presets, per-nozzle reach, Prime Tower, spacing (the printer is read from the .3mf)
python3 scripts/bambu_3mf_pack.py audit --input out/plate.3mf
```

- `bambu_preflight.py status` reads all AMS units (including single-slot AMS HT), decodes which nozzle each one feeds, and applies missed-RFID detection per unit.
- `pack --ams-status` writes a `Manual` filament-to-nozzle map into the plate, sets each filament to the color of the spool actually loaded, and recomputes the per-nozzle flush volumes for those colors (same color-distance formula Bambu Studio uses). Without a printer on the network, pass `--filament-nozzles "1:right,5:left"` instead. With neither, Bambu Studio assigns nozzles itself and `audit` warns.
- `audit` blocks objects outside the reach of the nozzles that print them; a plate that uses both nozzles must stay within X `25-325 mm`.
- `bambu_cad_preview.py inspect` uses the H2D build volume and warns when a part only fits a single nozzle.
- `bambu_slice_gate.py slice --check-runway` also blocks when a filament was sliced for a different nozzle than its AMS slot feeds.
- H2D presets (`0.08mm Extra Fine @BBL H2D` for HueForge, `0.24mm Standard @BBL H2D` otherwise) are applied with their official speeds. Manifests that name a P2S preset are mapped to the H2D preset at the same layer height.

The H2D project template (`data/bambu_h2d_project_settings_template.json`) is generated from Bambu Studio's official H2D machine, process, and filament presets by `tools/build_printer_template.py`.

### Bambu Lab H2C (dual nozzle + Vortek hotend changer)

The H2C is an H2D chassis whose right nozzle swaps between up to six induction-heated Vortek hotends. Everything in the H2D section applies (`export PANDA_PRINTER=h2c`, the printer also announces itself as `O1C2` on the LAN), with these differences:

- The hotend rack takes 20 mm of plate: `330 x 320 mm`. The right nozzle reaches X `25-330 mm` (`325 mm` tall), the left nozzle X `0-325 mm` (`320 mm` tall). Two-nozzle plates still stay within X `25-325 mm`.
- H2C presets: `0.08mm High Quality @BBL H2C` for HueForge, `0.24mm Standard @BBL H2C` otherwise. P2S and H2D presets in a manifest map to the H2C preset at the same layer height.
- `pack` refuses filament types Bambu Studio will not slice on a nozzle: TPU on the left nozzle, PPS-CF and PPA-CF on the right (Vortek) nozzle. It reads each slot's type from `--ams-status`, or uses `--material` otherwise. Bambu's manual also recommends the left hotend for PET-CF; Bambu Studio does not enforce that, so `pack` does not either.
- Other hotend sizes: `pack --nozzle 0.2|0.6|0.8` (or `"nozzle"` in the manifest, or `$PANDA_NOZZLE`) uses that size's official presets and template. Bambu Studio cannot mix diameters in one print, so every hotend the plate uses must be that size. HueForge needs 0.08 mm layers and runs on 0.2 or 0.4 only (the 0.6 and 0.8 mm nozzles start at 0.12 and 0.16 mm). `pack` refuses layer heights outside the nozzle's range, and `audit` reads the size from the plate.
- Tell `pack` how many Vortek hotends you have installed with `--hotends N` (or `"hotends": N` in the manifest). Each right-nozzle filament then gets its own hotend and its swaps need almost no purge: a 4-color test plate on the right nozzle sliced to `13.8 g` and `71 min` with `--hotends 4`, against `45.8 g` and `109 min` without it. The default is one hotend, so a plate never counts on hotends you have not installed. `--hotends` also takes flow types: `--hotends 2+1hf` means two Standard and one High Flow hotend on the right nozzle. Bambu Studio then picks the hotend type each filament needs; a plain number means that many Standard hotends.

- Ultimate combo layout (2 x AMS 2 Pro + 1 x AMS HT): Bambu recommends two AMS units on the right hotend and one on the left. With both AMS 2 Pros on the right (Vortek) nozzle and the HT on the left, `status` reports slots 1-8 on the right and slot 9 (`HT-A`) on the left. Pack with `--ams-status` and `--hotends N`: up to `N` right-side colors each get their own hotend, and when there are more colors than hotends Bambu Studio puts the two with the least purge between them on one hotend. A 9-color test plate in that layout sliced to `24 g` with 6 hotends, against `56 g` with 1.
- External spools count too. `status` adds each external spool as a slot after the AMS and AMS HT slots: on the H2D and H2C `Ext-L` (left nozzle) then `Ext-R` (right nozzle), on single-nozzle printers one `Ext`. An external spool reports no remaining weight, so `--check-runway` returns `UNKNOWN_RUNWAY` for it: confirm by hand that it holds enough.
- Not yet supported: the Filament Track Switch, which lets one AMS feed both nozzles (the printer then reports no fixed nozzle for that unit, and `pack` asks for `--filament-nozzles`).

The H2C project templates (`data/bambu_h2c_project_settings_template.json`, plus `bambu_h2c_0.2_`, `_0.6_` and `_0.8_` variants) are generated the same way from the `Bambu Lab H2C <size> nozzle` presets in Bambu Studio `v02.09.02.62`.

## CAD inspection, fit testing, and local viewer

### Cross-sections and baseline acceptance

Slice any `.3mf`, `.stl`, or `.npz` at an exact plane to inspect internal pockets, counterbore roofs, or magnet cavities, or accept known intentional findings with `--accept`:

```bash
python3 scripts/bambu_cad_preview.py inspect \
  --input out/plate.3mf \
  --cut z=5.0 \
  --out-png out/section_z5.png \
  --accept overhang=1
```

### Interactive offline WebGL2 viewer

Inspect any mesh alongside its findings receipt in a local browser tab, or attach a parametric Python script (`def build(out_path=..., ...):`) to rebuild on the fly from auto-generated sliders and dropdowns:

```bash
# Inspect a packed .3mf with AMS colors, clipping slider, and clickable finding pins
python3 scripts/bambu_viewer.py serve \
  --input out/plate.3mf \
  --findings out/cad-preview-receipt.json \
  --open

# Live parametric mode: edits parameters in the browser and re-runs build()
python3 scripts/bambu_viewer.py serve \
  --script my_part.py \
  --fn build \
  --open
```

### Measurement ledger and tolerance coupons

Look up standard hardware dimensions, record caliper measurements, print a 5-step labeled fit coupon, and store the winning tolerance for future prints:

```bash
# Look up ISO fasteners, printed fit clearances, or hardware specs
python3 scripts/bambu_measurements.py lookup --category fastener --key M3
python3 scripts/bambu_measurements.py lookup --category hardware --key magnet_6x3

# Record a provisional clearance in your project ledger
python3 scripts/bambu_measurements.py record \
  --file out/measurements.json \
  --name magnet_clearance \
  --mm 0.2 \
  --how "fit table" \
  --provisional

# Generate a 5-step labeled bore, slot, or peg tolerance coupon STL
python3 scripts/bambu_fit_test.py \
  --kind bore \
  --nominal-mm 6.0 \
  --start-clearance 0.2 \
  --step 0.1 \
  --output out/magnet_bore_coupon.stl

# After printing and testing, confirm the winning clearance into empirical history
python3 scripts/bambu_measurements.py confirm \
  --file out/measurements.json \
  --name magnet_clearance \
  --chosen-mm 0.3 \
  --printer P2S \
  --material pla \
  --nozzle 0.4
```

### Composable `cad_lib/` primitives

When authoring functional parts in Python (with `requirements-cad.txt` installed), `cad_lib/` exports print-ready `manifold3d` building blocks:

```python
from cad_lib import (
    counterbore,
    nut_pocket,
    horizontal_hole,
    magnet_pocket,
    keyhole_hanger,
    mx_switch_cutout,
    snap_arm,
    corbel,
    stand_tilted,
    render_text_solid,
    apply_color_region,
    grille_cutout,
    export_multicolor_manifest,
)
```

Counterbores add two sacrificial bridge layers (requiring `depth > head_depth + 2 * layer_height`) so screw pockets print clean without supports, horizontal holes wider than `16 mm` add a 30-degree self-supporting roof crown, magnet pockets support both press-fit and mid-print embedded cavities, snap arms check material strain limits, and `apply_color_region` applies non-coplanar boolean offsets so Bambu Studio never chokes on overlapping multi-color faces.

### Post-print assembly and disconnect guides

Inspect any `.3mf` for assembly or support-removal steps (including a structured `stopmotion_plan`), compile locked-camera real-life stop-motion photos into a 24fps H.264 MP4 + companion GIF, animate single-image support-disconnect renders, wrap MP4 videos and/or GIFs in an inline HTML card, or build a zero-dependency 60fps WebGL2 fallback directly from the `.3mf`:

```bash
# Detect assembly, support, brim, stabilizer fin, or pause-z steps + stopmotion_plan
python3 scripts/bambu_guide.py inspect-steps --input out/plate.3mf

# Standard multi-part assembly: compile locked-camera photos into a 24fps H.264 MP4 (+ optional GIF)
python3 scripts/bambu_guide.py build-stopmotion \
  --spec out/storyboard.json \
  --output out/assembly_guide.mp4 \
  --out-gif out/assembly_guide.gif

# Single-image support/fin disconnect: animate a studio render into a looping 24fps HD GIF
python3 scripts/bambu_guide.py animate-studio \
  --image out/studio_disconnect.jpg \
  --mode disconnect-supports \
  --output out/disconnect_guide.gif

# Wrap MP4 video(s) and/or GIFs, live chapters, speed controls, and technique cards in T3-native HTML
python3 scripts/bambu_guide.py render-html \
  --spec out/guide_bundle.json \
  --out-html out/guide.html \
  --embed-base64

# Offline zero-dependency fallback: live 60fps WebGL2 3D HTML directly from the .3mf
python3 scripts/bambu_guide.py render-webgl \
  --input out/plate.3mf \
  --out-html out/guide_webgl.html
```

## Starter examples

- [examples/hueforge_oil_painting_starter.py](examples/hueforge_oil_painting_starter.py): Turn any image into a `0.08 mm` 4-slab HueForge ("oil painting") relief tile with Beer-Lambert optical preview, watertight `.npz` meshes, and a ready-to-pack `.3mf` manifest.
- [examples/mx_clicker_plaque_starter.py](examples/mx_clicker_plaque_starter.py): Parametric Cherry/OUTEMU MX mechanical switch clicker wall plaque frame (`140 x 176 mm`, `14.10 x 14.10 mm` snap socket, top keyhole hanger, 4 Command-strip corner recesses, raised banner text, and matching sculpted MX keycap).

## Agent skill

Running `./install.sh` installs the `panda-panda-panda` skill for Claude Code and Codex. It routes natural-language requests through twelve verbs (`status`, `concept`, `build`, `pack`, `slice`, `print`, `guide`, `hardware`, `spools`, `log`, `troubleshoot`, `doctor`), wires each step to the scripts in `scripts/`, decodes live HMS alerts and AMS humidity telemetry, reports per-object skip-object pick maps and flush/prime-tower waste & cost in slice verdicts, checks both your local spool shelf and hardware drawer during ideation and CAD authoring, tracks local print outcomes and fixes in `~/.panda-panda-panda/print_log.json`, displays animated assembly and disconnect guides automatically after prints with post-print steps, and includes physical recovery runbooks for AMS feeder overloads (`0700-8006`, `0700-8007`, `0700-8010`), 30-second AMS 2 Pro spool swaps, and tight print-in-place flexi joints.

## Repository layout

```text
panda-panda-panda/
├── README.md
├── LICENSE
├── assets/
│   ├── boop-clicker-demo.gif                   # One-shotted Miso Boop clicker plaque demo
│   ├── doghouse-stopmotion-guide.gif           # Real-life locked-camera stop-motion guide for 5-piece doghouse + puppy assembly
│   ├── bcst-assembly-guide.gif                 # Looping studio macro guide for BCST Swim Fast assembly
│   ├── disconnect-supports-guide.gif           # Looping studio macro guide for removing standing fins & tree supports
│   └── hardware/                               # Part-to-result visuals for hardware drawer add-ons (magnets, NFC, 608, LED, motors/springs)
├── install.sh                                  # Installs scripts, cad_lib, template, and agent skill
├── requirements-cad.txt                        # Optional Python 3D CAD authoring deps
├── data/
│   ├── bambu_{p2s,x1c,x1e,p1s,p1p,a1,a1_mini,h2s,h2d,h2d_pro,h2c}_project_settings_template.json
│   └── bambu_h2c_{0.2,0.6,0.8}_project_settings_template.json
├── scripts/                                    # Pure Python 3.9+ stdlib (zero pip deps)
│   ├── bambu_preflight.py                      # doctor, live AMS status + HMS/humidity/missed-RFID decoding, runway
│   ├── bambu_3mf_pack.py                       # .3mf packager (auto-arrange, material presets, auto-brim, pause-z), paint remapper, auditor
│   ├── bambu_cad_preview.py                    # FDM physics linter (incl. cutter keepout), orientation scorer, multi-view PNG, SHA-256 receipt
│   ├── bambu_slice_gate.py                     # Bambu Studio CLI zero-warning gate + skip-object pick map + waste/cost breakdown
│   ├── bambu_hms.py                            # 16-hex HMS & 8-hex print_error decoder, recovery runbooks, AMS humidity/drying planner
│   ├── bambu_log.py                            # atomic local print history, outcome tracker, and failure-fix memory
│   ├── bambu_measurements.py                   # measurement provenance ledger, ISO/fit/hardware tables, empirical history
│   ├── bambu_fit_test.py                       # 5-step labeled bore/slot/peg tolerance coupon STL generator (--nozzle aware)
│   ├── bambu_viewer.py                         # offline localhost WebGL2 3D viewer (AMS colors, cut slider, finding pins)
│   ├── bambu_guide.py                          # post-print stop-motion MP4, studio GIF, & inline HTML assembly/disconnect guides
│   ├── bambu_hardware.py                       # maker hardware catalog, local drawer inventory, CAD pocket specs, build suggester
│   ├── bambu_spools.py                         # filament spool catalog, local shelf inventory, live AMS sync, minimum-swap planner
│   └── bambu_printers.py                       # 11 Bambu Lab printer profiles: plate, cutter keepout, reach, presets, templates
├── tools/
│   ├── build_printer_template.py               # maintainer tool: regenerate a printer template from Bambu Studio presets
│   └── check_with_bambu_studio.py              # maintainer tool: pack test plates and slice them with a real Bambu Studio CLI
├── cad_lib/                                    # Optional composable manifold3d CAD primitives (requirements-cad.txt)
│   ├── fasteners.py                            # sacrificial-bridge counterbores, hex nut pockets, roofed horizontal holes
│   ├── hardware.py                             # press-fit/embedded magnets, wall keyholes, Cherry MX cutouts, hardware-preserving scaling
│   ├── mechanisms.py                           # strain-checked snap arms, 45-deg corbels, tilted bed stances
│   ├── modular.py                              # Gridfinity 42mm/7mm baseplates & bins, Multiboard 25mm snaps & tile mounts
│   ├── text_and_color.py                       # raised/engraved/flush lettering, hex/slot grilles, non-coplanar color splits
│   └── exporters.py                            # manifold3d -> .stl / .npz / multi-color plate manifest
├── skills/
│   └── panda-panda-panda/                      # Portable AI coding agent skill (Claude Code / Codex / OpenCode)
│       ├── SKILL.md
│       └── references/
│           ├── design-and-cad-rules.md
│           ├── host-adapter.md
│           ├── printers.md
│           ├── slicing-and-ams.md
│           ├── troubleshooting.md
│           └── workflow.md
├── examples/
│   ├── hueforge_oil_painting_starter.py
│   └── mx_clicker_plaque_starter.py
└── tests/
    ├── test_a1_printer.py
    ├── test_bambu_hardware.py
    ├── test_bambu_hms.py
    ├── test_bambu_log.py
    ├── test_bambu_spools.py
    ├── test_bambu_tools.py
    ├── test_cad_lib.py
    ├── test_h2c_printer.py
    ├── test_h2d_printer.py
    ├── test_layout_and_materials.py
    ├── test_popular_printers.py
    └── test_repo_hygiene.py
```

## Running tests

```bash
python3 -m pytest -v
```

All core script tests run offline using pure Python stdlib fixtures (no printer or Bambu Studio installation required). The `cad_lib/` test suite runs automatically when `manifold3d` and the optional CAD libraries from `requirements-cad.txt` are installed.

To check the printer templates against a real Bambu Studio, `tools/check_with_bambu_studio.py` packs a set of test plates (all 11 printers, every H2C nozzle size, Vortek racks, several AMS units) and slices each one through `bambu_slice_gate.py`:

```bash
python3 tools/check_with_bambu_studio.py                                  # macOS Bambu Studio
python3 tools/check_with_bambu_studio.py --bambu-studio /path/to/bambu-studio --only h2c
```

## Contributors

Thank you to the community contributors who expanded printer support across the Bambu Lab lineup:

- [@drake](https://github.com/drake) (Jonathan Drake) - Bambu Lab H2D dual-nozzle profile, official H2D template, per-nozzle reach, and global multi-AMS numbering ([#5](https://github.com/mvanhorn/panda-panda-panda/pull/5), [#6](https://github.com/mvanhorn/panda-panda-panda/pull/6))
- [@bcanata](https://github.com/bcanata) (Buğra Canata) - Bambu Lab A1 profile, official A1 template, and live AMS lite readiness and zero-weight findings ([#9](https://github.com/mvanhorn/panda-panda-panda/pull/9), [#15](https://github.com/mvanhorn/panda-panda-panda/pull/15))
- [@mgalpert](https://github.com/mgalpert) (Michael Galpert) - Bambu Lab H2C profile, Vortek hotend rack support, `0.2`/`0.4`/`0.6`/`0.8` mm H2C nozzle templates, multi-AMS template growth, external spool support, H2D nozzle-slot fix, and Bambu Studio CLI test harness ([#18](https://github.com/mvanhorn/panda-panda-panda/pull/18), [#19](https://github.com/mvanhorn/panda-panda-panda/pull/19))

## License

The project code is [MIT licensed](LICENSE). The bundled printer templates include
settings and machine G-code from Bambu Studio. See the [source notice](data/BambuStudio-NOTICE.md)
and [upstream license](data/BambuStudio-LICENSE.txt).
