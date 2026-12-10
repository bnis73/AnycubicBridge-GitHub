from acbridge.core.gcode import metadata


def test_reads_filaments_and_job(gcode):
    info = metadata.read(gcode)
    assert [f.index for f in info.used_filaments] == [0, 1]
    f0, f1 = info.used_filaments
    assert (f0.type, f0.colour, f0.nozzle_first, f0.nozzle_other) == ("PLA", "#FF0000", 220, 210)
    assert (f1.nozzle_first, f1.nozzle_other) == (225, 215)
    assert f0.used_g == 3.0 and f0.range_low == 190 and f0.range_high == 230 and f0.max_volumetric == 21
    assert info.estimated_time_s == 3723
    assert info.total_layers == 4
    assert info.printer_model == "Anycubic Kobra S1"
    assert info.nozzle_diameter == 0.4
    assert info.has_config_block
    assert info.start_macro == {"bedTemp": 65.0, "extruderTemp": 220.0}
    assert info.best_thumbnail is not None and info.best_thumbnail.png.startswith(b"\x89PNG")
    assert info.initial_tool == 0
    assert info.filament_changes >= 1
    assert metadata.original_bed(info) == (65, 60)


def test_temperature_commands_have_layer_and_tool(gcode):
    info = metadata.read(gcode)
    t1 = [c for c in info.temp_commands if c.code == "M104" and c.tool == 1]
    assert t1 and {c.layer for c in t1} >= {1, 2}


def test_single_colour_without_tool_change(gcode_factory):
    info = metadata.read(gcode_factory(colours=("#FFFFFF",), types=("PETG",), first=(240,), other=(235,),
                                       with_tool_changes=False))
    assert len(info.used_filaments) == 1
    assert info.used_filaments[0].type == "PETG"


def test_g9111_is_not_relative_positioning(gcode):
    # G9111 starts with "G91"; it must not be read as G91 (relative XY), which would break the flow estimate
    info = metadata.read(gcode)
    assert info.peak_volumetric is not None


def test_helpers():
    assert metadata.parse_duration("1d 2h 3m 4s") == 86400 + 7200 + 180 + 4
    assert metadata.parse_duration("45m") == 2700
    assert metadata.hex_to_rgb("#0A0B0C") == [10, 11, 12]
