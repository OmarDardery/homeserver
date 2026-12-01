#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Generate every HyperCube 300 OrcaSlicer profile from a few measured numbers.

Re-run after each calibration with the new result; nothing else needs editing:

  --accel       highest acceleration that still looks sharp on the ringing
                tower (RINGING_TEST in macros.cfg). Keep it equal to max_accel
                in printer.cfg: Klipper clamps slicer acceleration to that.
  --temp        nozzle temperature from the temperature tower
  --flow        max volumetric speed (mm^3/s) for inner walls and infill,
                0.4 nozzle: Orca max-flow test result minus 10-20 %
  --flow-outer  max volumetric speed for outer walls and top surfaces
                (where the max-flow test stops being glossy)
  --flow-ratio  OrcaSlicer flow-rate test result
  --retract     retraction test result (mm); also set [firmware_retraction]

    uv run orca/gen_profiles.py
    uv run orca/gen_profiles.py --accel 3000 --temp 245 --flow 18 --flow-ratio 0.97

Writes the JSON files next to this script, plus one bundle with all of
them: "HyperCube 300 V2 0.4 Volcano.orca_printer". Import that in OrcaSlicer
with File > Import > Import Configs.
"""

import argparse
import json
import time
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIL = "Patron PETG HS @HyperCube"
ORCA_PRESET_VERSION = "2.0.0.0"
# compatible_printers stays empty (= every printer): OrcaSlicer renames presets
# imported from a bundle to "_local/<bundle id>/<name>", so an entry holding the
# plain printer name never matches and the preset is hidden in the dropdowns.

START_GCODE = (
    "SET_PRINT_STATS_INFO TOTAL_LAYER=[total_layer_count]\n"
    "START_PRINT BED_TEMP=[bed_temperature_initial_layer_single] "
    "EXTRUDER_TEMP=[nozzle_temperature_initial_layer]\n"
    "; Add SOAK=10 for a 10 min heat soak, SMOOTH=1 for gentle motion"
)


def capped(speed, width, height, flow):
    """Lower a speed so width * height * speed stays under the flow limit."""
    return int(min(speed, flow / (width * height)))


def r50(x):
    return int(round(x / 50) * 50)


# ---------------------------------------------------------------- printers

def printer(nozzle, a):
    name = f"HyperCube 300 V2 {nozzle} Volcano"
    return {
        "type": "machine",
        "name": name,
        "from": "User",
        "inherits": "",
        "printer_settings_id": name,
        "printer_technology": "FFF",
        "gcode_flavor": "klipper",
        "printer_structure": "corexy",
        "printable_area": ["0x0", "300x0", "300x300", "0x300"],
        "printable_height": "300",
        "nozzle_diameter": [str(nozzle)],
        "nozzle_type": "brass",
        "printer_variant": str(nozzle),
        "extruder_type": ["Bowden"],
        "use_relative_e_distances": "1",
        "use_firmware_retraction": "0",
        "fan_speedup_time": "0.5",

        # Bowden PETG HS retraction/wipe; z-hop disabled for faster travels
        # (re-enable z_hop to 0.2 if tall thin parts need clearance)
        "retraction_length": [f"{a.retract:g}"],
        "retraction_speed": ["40"],
        "deretraction_speed": ["30"],
        "retraction_minimum_travel": ["1.5"],
        "retract_when_changing_layer": ["1"],
        "retract_before_wipe": ["70%"],
        "wipe": ["1"],
        "wipe_distance": ["2"],
        "z_hop": ["0"],
        "z_hop_types": ["Spiral Lift"],
        "retract_lift_above": ["0.3"],

        # Orca uses these for time estimates and clamps per-feature
        # accelerations to them; Klipper's max_accel is the real limit.
        "emit_machine_limits_to_gcode": "0",
        "machine_max_acceleration_x": [str(a.accel)],
        "machine_max_acceleration_y": [str(a.accel)],
        "machine_max_acceleration_z": ["150"],
        "machine_max_acceleration_e": ["2500"],
        "machine_max_acceleration_extruding": [str(a.accel)],
        "machine_max_acceleration_retracting": ["2500"],
        "machine_max_acceleration_travel": [str(a.accel)],
        "machine_max_speed_x": ["350"],
        "machine_max_speed_y": ["350"],
        "machine_max_speed_z": ["15"],
        "machine_max_speed_e": ["90"],
        "machine_max_jerk_x": ["5"],
        "machine_max_jerk_y": ["5"],
        "machine_max_jerk_z": ["0.4"],
        "machine_max_jerk_e": ["2.5"],
        "min_layer_height": ["0.08"],
        "max_layer_height": ["0.3"],

        "thumbnails": "32x32/PNG,300x300/PNG",
        "machine_start_gcode": START_GCODE,
        "machine_end_gcode": "END_PRINT",
        "change_filament_gcode": "M600",
        "machine_pause_gcode": "PAUSE",
        "before_layer_change_gcode": ";BEFORE_LAYER_CHANGE\n;[layer_z]\nG92 E0",
        "layer_change_gcode": ";AFTER_LAYER_CHANGE\n;[layer_z]\nSET_PRINT_STATS_INFO CURRENT_LAYER={layer_num + 1}",
        "default_print_profile": "0.16mm Quality @HyperCube",
        "default_filament_profile": [FIL],
        "bed_exclude_area": [],
        "extruder_offset": ["0x0"],
    }


# --------------------------------------------------------------- processes

def process(name, printer_name, layer, first_layer, widths, walls, top, bottom,
            speeds, infill, a, flow, flow_outer, accel_frac, max_print_accel=None, extra=None):
    w = widths
    fo = flow_outer
    s = {
        # outer wall and top surface use the lower "glossy" flow limit
        "outer": capped(speeds["outer"], w["outer"], layer, fo),
        "top": capped(speeds["top"], w["top"], layer, fo),
        "inner": capped(speeds["inner"], w["inner"], layer, flow),
        "infill": capped(speeds["infill"], w["infill"], layer, flow),
        "solid": capped(speeds["solid"], w["inner"], layer, flow),
        "gap": speeds["gap"],
    }
    acc = a.accel
    p_acc = min(acc, max_print_accel) if max_print_accel else acc
    p = {
        "type": "process",
        "name": name,
        "from": "User",
        "inherits": "",
        "print_settings_id": name,
        "compatible_printers": [],

        # Layers and widths (X1C pattern: thin outer/top, wider inner/infill)
        "layer_height": str(layer),
        "initial_layer_print_height": str(first_layer),
        "line_width": str(w["inner"]),
        "outer_wall_line_width": str(w["outer"]),
        "inner_wall_line_width": str(w["inner"]),
        "top_surface_line_width": str(w["top"]),
        "internal_solid_infill_line_width": str(w["inner"]),
        "sparse_infill_line_width": str(w["infill"]),
        "initial_layer_line_width": str(w["first"]),
        "support_line_width": str(w["inner"]),

        # Shells, precision, seams, and infill
        "wall_loops": str(walls),
        "top_shell_layers": str(top),
        "top_shell_thickness": "1.0",
        "bottom_shell_layers": str(bottom),
        "bottom_shell_thickness": "0.8",
        "ensure_vertical_shell_thickness": "ensure_moderate",
        "sparse_infill_density": "15%",
        "sparse_infill_pattern": infill,
        "top_surface_pattern": "monotonicline",
        "bottom_surface_pattern": "monotonic",
        "internal_solid_infill_pattern": "monotonic",
        "infill_wall_overlap": "15%",
        "only_one_wall_top": "1",
        "precise_outer_wall": "1",
        "precise_z_height": "1",
        "staggered_inner_seams": "1",
        "wipe_on_loops": "1",
        "reduce_infill_retraction": "1",
        "small_area_infill_flow_compensation": "1",
        "wall_sequence": "inner wall/outer wall",
        "wall_generator": "arachne",
        "seam_position": "aligned",
        # Conditional scarf seams hide Z-seams on smooth curves while keeping sharp corners crisp
        "seam_slope_type": "external",
        "seam_slope_conditional": "1",
        "seam_slope_start_height": "0%",
        "seam_slope_steps": "10",
        "seam_slope_min_length": "10",
        "scarf_joint_speed": "80%",
        "elefant_foot_compensation": "0.15",
        "reduce_crossing_wall": "1",          # fewer PETG strings
        "ironing_type": "no ironing",

        # Speeds (mm/s), already capped by the flow limits
        "outer_wall_speed": str(s["outer"]),
        "inner_wall_speed": str(s["inner"]),
        "sparse_infill_speed": str(s["infill"]),
        "internal_solid_infill_speed": str(s["solid"]),
        "top_surface_speed": str(s["top"]),
        "gap_infill_speed": str(s["gap"]),
        "small_perimeter_speed": "50%",
        "small_perimeter_threshold": "6.5",
        "bridge_speed": "35",
        "internal_bridge_speed": "200%",
        "bridge_flow": "0.95",
        "thick_bridges": "0",
        "initial_layer_speed": str(capped(35, w["first"], first_layer, fo)),
        "initial_layer_infill_speed": str(capped(60, w["first"], first_layer, flow)),
        "slow_down_layers": "1",
        "travel_speed": "350",                # = Klipper max_velocity
        "support_speed": str(s["solid"]),
        "support_interface_speed": "80",
        "detect_overhang_wall": "1",
        "overhang_reverse": "1",
        "enable_overhang_speed": "1",
        "overhang_1_4_speed": "70",
        "overhang_2_4_speed": "45",
        "overhang_3_4_speed": "30",
        "overhang_4_4_speed": "20",

        # Accelerations (mm/s^2): fractions of --accel, like the X1C profile;
        # p_acc caps thick-layer printing accel so Bowden PA stays under 90 mm/s E.
        "default_acceleration": str(p_acc),
        "outer_wall_acceleration": str(r50(p_acc * accel_frac["outer"])),
        "inner_wall_acceleration": str(p_acc),
        "sparse_infill_acceleration": str(p_acc),
        "internal_solid_infill_acceleration": str(p_acc),
        "top_surface_acceleration": str(r50(p_acc * accel_frac["top"])),
        "bridge_acceleration": str(r50(p_acc * 0.5)),
        "travel_acceleration": str(acc),
        "initial_layer_acceleration": str(min(acc, 800)),
        "initial_layer_travel_acceleration": str(min(acc, 2000)),
        "accel_to_decel_enable": "0",         # Klipper minimum_cruise_ratio does it
        "default_jerk": "0",                  # Klipper uses square_corner_velocity

        # Klipper / Mainsail + clean PETG-friendly brim & tree support defaults
        "exclude_object": "1",
        "gcode_label_objects": "1",
        "resolution": "0.012",
        "enable_arc_fitting": "1",
        "skirt_loops": "1",
        "skirt_distance": "3",
        "brim_type": "auto_brim",
        "brim_width": "5",
        "brim_object_gap": "0.1",
        "enable_support": "0",
        "support_type": "tree(auto)",
        "support_threshold_angle": "30",
        "support_top_z_distance": "0.24",
        "support_bottom_z_distance": "0.24",
        "support_interface_top_layers": "2",
        "support_interface_spacing": "0.2",
        "support_object_xy_distance": "0.4",
    }
    p.update(extra or {})
    return p


def ringing_tower(printer_name):
    """Klipper's manual input-shaper test (docs/Resonance_Compensation.md):
    constant 100 mm/s walls, no infill or top, no slicer acceleration
    (the RINGING_TEST tuning tower sets it)."""
    name = "Ringing Tower @HyperCube"
    zero = {k: "0" for k in (
        "default_acceleration", "outer_wall_acceleration", "inner_wall_acceleration",
        "sparse_infill_acceleration", "internal_solid_infill_acceleration",
        "top_surface_acceleration", "bridge_acceleration", "travel_acceleration",
        "initial_layer_acceleration", "initial_layer_travel_acceleration")}
    return {
        "type": "process",
        "name": name,
        "from": "User",
        "inherits": "",
        "print_settings_id": name,
        "compatible_printers": [],
        "layer_height": "0.2",
        "initial_layer_print_height": "0.2",
        "line_width": "0.45",
        "outer_wall_line_width": "0.42",
        "inner_wall_line_width": "0.45",
        "wall_loops": "2",
        "top_shell_layers": "0",
        "bottom_shell_layers": "2",
        "sparse_infill_density": "0%",
        "wall_generator": "classic",
        "outer_wall_speed": "100",
        "inner_wall_speed": "100",
        "small_perimeter_speed": "100",
        "enable_overhang_speed": "0",
        "initial_layer_speed": "35",
        "travel_speed": "350",
        "elefant_foot_compensation": "0.15",
        "accel_to_decel_enable": "0",
        "default_jerk": "0",
        "exclude_object": "1",
        "gcode_label_objects": "1",
        "enable_arc_fitting": "0",
        "skirt_loops": "0",
        "brim_type": "no_brim",
        "enable_support": "0",
        **zero,
    }


# --------------------------------------------------------------- filaments

def _all_plate_temps(bed, bed0):
    return {
        "hot_plate_temp": bed, "hot_plate_temp_initial_layer": bed0,
        "textured_plate_temp": bed, "textured_plate_temp_initial_layer": bed0,
        "cool_plate_temp": bed, "cool_plate_temp_initial_layer": bed0,
        "eng_plate_temp": bed, "eng_plate_temp_initial_layer": bed0,
        "supertack_plate_temp": bed, "supertack_plate_temp_initial_layer": bed0,
        "textured_cool_plate_temp": bed, "textured_cool_plate_temp_initial_layer": bed0,
    }


def petg(name, temp, flow_ratio, flow, vendor="Patron", ringing=False):
    t = str(temp)
    f = {
        "type": "filament",
        "name": name,
        "from": "User",
        "inherits": "",
        "filament_settings_id": [name],
        "compatible_printers": [],
        "filament_type": ["PETG"],
        "filament_vendor": [vendor],
        "filament_diameter": ["1.75"],
        "filament_density": ["1.27"],
        "filament_flow_ratio": [f"{flow_ratio:g}"],
        "filament_max_volumetric_speed": [f"{flow:g}"],
        "nozzle_temperature": [t],
        "nozzle_temperature_initial_layer": [t],
        "nozzle_temperature_range_low": ["220"],
        "nozzle_temperature_range_high": ["265"],
        "temperature_vitrification": ["75"],
        **_all_plate_temps(["75"], ["80"]),
        # Cooling: fan ramps from min (layer time 25 s) to max (7 s);
        # layers faster than 7 s are slowed down (small parts, pillars)
        "fan_min_speed": ["25"],
        "fan_max_speed": ["75"],
        "overhang_fan_speed": ["100"],
        "overhang_fan_threshold": ["25%"],
        "reduce_fan_stop_start_freq": ["1"],
        "close_fan_the_first_x_layers": ["3"],
        "full_fan_speed_layer": ["5"],
        "fan_cooling_layer_time": ["25"],
        "slow_down_layer_time": ["7"],
        "slow_down_min_speed": ["20"],
        "slow_down_for_layer_cooling": ["1"],
        "dont_slow_down_outer_wall": ["0"],
        # Pressure advance lives in printer.cfg [extruder]
        "enable_pressure_advance": ["0"],
        "filament_start_gcode": ["; filament start gcode\n"],
        "filament_end_gcode": ["; filament end gcode\n"],
    }
    if ringing:
        # The ringing tower needs constant wall speed: no layer-time slowdown
        f["slow_down_for_layer_cooling"] = ["0"]
    return f


def pla(name, temp=215, flow_ratio=0.98, flow=22.0, vendor="Generic"):
    t = str(temp)
    return {
        "type": "filament",
        "name": name,
        "from": "User",
        "inherits": "",
        "filament_settings_id": [name],
        "compatible_printers": [],
        "filament_type": ["PLA"],
        "filament_vendor": [vendor],
        "filament_diameter": ["1.75"],
        "filament_density": ["1.24"],
        "filament_flow_ratio": [f"{flow_ratio:g}"],
        "filament_max_volumetric_speed": [f"{flow:g}"],
        "nozzle_temperature": [t],
        "nozzle_temperature_initial_layer": [t],
        "nozzle_temperature_range_low": ["190"],
        "nozzle_temperature_range_high": ["235"],
        "temperature_vitrification": ["55"],
        **_all_plate_temps(["60"], ["60"]),
        "fan_min_speed": ["80"],
        "fan_max_speed": ["100"],
        "overhang_fan_speed": ["100"],
        "overhang_fan_threshold": ["25%"],
        "reduce_fan_stop_start_freq": ["1"],
        "close_fan_the_first_x_layers": ["1"],
        "full_fan_speed_layer": ["2"],
        "fan_cooling_layer_time": ["60"],
        "slow_down_layer_time": ["6"],
        "slow_down_min_speed": ["20"],
        "slow_down_for_layer_cooling": ["1"],
        "dont_slow_down_outer_wall": ["0"],
        "enable_pressure_advance": ["0"],
        "filament_start_gcode": ["; filament start gcode\n"],
        "filament_end_gcode": ["; filament end gcode\n"],
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--accel", type=int, default=3500)
    ap.add_argument("--temp", type=int, default=245)
    ap.add_argument("--flow", type=float, default=20.0)
    ap.add_argument("--flow-outer", type=float, default=13.0)
    ap.add_argument("--flow-ratio", type=float, default=1.03)
    ap.add_argument("--retract", type=float, default=3.5)
    a = ap.parse_args()

    p04 = printer(0.4, a)
    n04 = p04["name"]

    profiles = [
        p04,
        process(
            "0.12mm Fine @HyperCube", n04, layer=0.12, first_layer=0.20,
            widths={"outer": 0.42, "inner": 0.45, "infill": 0.45, "top": 0.40, "first": 0.48},
            walls=4, top=9, bottom=6, infill="gyroid",
            speeds={"outer": 110, "inner": 220, "infill": 260, "solid": 200, "top": 95, "gap": 90},
            a=a, flow=a.flow, flow_outer=a.flow_outer, accel_frac={"outer": 0.35, "top": 0.30},
        ),
        process(
            "0.16mm Quality @HyperCube", n04, layer=0.16, first_layer=0.24,
            widths={"outer": 0.42, "inner": 0.45, "infill": 0.45, "top": 0.40, "first": 0.50},
            walls=3, top=7, bottom=5, infill="cubic",
            speeds={"outer": 130, "inner": 240, "infill": 275, "solid": 220, "top": 110, "gap": 100},
            a=a, flow=a.flow, flow_outer=a.flow_outer, accel_frac={"outer": 0.40, "top": 0.35},
        ),
        process(
            "0.20mm Standard @HyperCube", n04, layer=0.20, first_layer=0.24,
            widths={"outer": 0.42, "inner": 0.45, "infill": 0.45, "top": 0.42, "first": 0.50},
            walls=3, top=5, bottom=4, infill="cubic",
            speeds={"outer": 145, "inner": 225, "infill": 250, "solid": 220, "top": 125, "gap": 110},
            a=a, flow=a.flow, flow_outer=a.flow_outer, accel_frac={"outer": 0.50, "top": 0.40},
        ),
        process(
            "0.28mm Fast @HyperCube", n04, layer=0.28, first_layer=0.28,
            widths={"outer": 0.45, "inner": 0.48, "infill": 0.48, "top": 0.42, "first": 0.50},
            walls=2, top=4, bottom=3, infill="adaptivecubic",
            speeds={"outer": 105, "inner": 150, "infill": 180, "solid": 150, "top": 115, "gap": 100},
            a=a, flow=a.flow, flow_outer=a.flow_outer, accel_frac={"outer": 0.60, "top": 0.50},
            max_print_accel=2000,  # Bowden PA=0.65 stays under 90 mm/s E velocity at 2000 mm/s^2 on 0.28mm
        ),
        ringing_tower(n04),
        petg(FIL, a.temp, a.flow_ratio, a.flow, vendor="Patron"),
        petg(f"{FIL} (ringing test)", a.temp, a.flow_ratio, a.flow, vendor="Patron", ringing=True),
        petg("Generic PETG HS @HyperCube", 250, 0.98, 22.0, vendor="Generic"),
        pla("Generic PLA @HyperCube"),
    ]

    for prof in profiles:
        # OrcaSlicer's importer silently skips presets without a version
        prof["version"] = ORCA_PRESET_VERSION
        path = HERE / f"{prof['name']}.json"
        path.write_text(json.dumps(prof, indent=4) + "\n")
        if prof["type"] == "process" and prof["default_acceleration"] != "0":
            print(f"{prof['name']}: outer {prof['outer_wall_speed']} / inner "
                  f"{prof['inner_wall_speed']} / infill {prof['sparse_infill_speed']} mm/s, "
                  f"accel {prof['default_acceleration']} (outer "
                  f"{prof['outer_wall_acceleration']}, top {prof['top_surface_acceleration']})")
        else:
            print(f"{prof['name']}")

    # One-file import: OrcaSlicer's printer config bundle (a zip with
    # bundle_structure.json, the same layout Orca's own export writes)
    folder = {"machine": "printer", "process": "process", "filament": "filament"}
    lists = {"printer": [], "process": [], "filament": []}
    bundle = HERE / f"{n04}.orca_printer"
    with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED) as z:
        for prof in profiles:
            arc = f"{folder[prof['type']]}/{prof['name']}.json"
            z.writestr(arc, json.dumps(prof, indent=4) + "\n")
            lists[folder[prof["type"]]].append(arc)
        z.writestr("bundle_structure.json", json.dumps({
            "bundle_id": "offline_hypercube300",
            "bundle_type": "printer config bundle",
            "printer_preset_name": n04,
            "version": "",
            "printer_config": lists["printer"],
            "filament_config": lists["filament"],
            "process_config": lists["process"],
        }))
    print(f"bundle: {bundle.name}")


if __name__ == "__main__":
    main()
