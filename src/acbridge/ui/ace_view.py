"""How an ACE slot is described in the UI. Unknown data is said to be unknown – never filled in."""

from ..i18n import tr


def source_text(slot):
    if slot.source == "rfid":
        return tr("ace_src_rfid", sku=slot.sku) if slot.sku else tr("ace_src_rfid_nosku")
    if slot.source == "manual":
        return tr("ace_src_manual")
    return tr("ace_src_unknown")


def state_text(slot):
    if not slot.reported:
        return tr("ace_slot_not_reported")
    if slot.reading:
        return tr("ace_slot_reading")
    if slot.empty:
        return tr("slot_empty")
    if not slot.ready:
        return tr("ace_slot_not_ready", status=slot.status if slot.status is not None else "?")
    return tr("ace_slot_ready")


def short(slot):
    """One line, e.g. "PLA · #7C4D3A" or "tom"."""
    if slot.empty:
        return tr("slot_empty") if slot.reported else tr("unknown")
    material = slot.type or tr("unknown")
    colour = slot.hex or tr("colour_unknown_short")
    if slot.multicolour:
        colour = " / ".join(c for c in ("#%02X%02X%02X" % tuple(x[:3]) for x in slot.colors))
    return "%s · %s" % (material, colour)


def combo_text(slot):
    """Text for the slot choice in Set & Send."""
    parts = ["%s — %s" % (slot.label, short(slot))]
    if not slot.empty:
        parts.append(source_text(slot))
        if slot.percent is not None:
            parts.append("%d %%" % slot.percent)
        if not slot.ready:
            parts.append(state_text(slot))
    return "  ·  ".join(parts)


def tooltip(slot, loaded=False):
    rows = [slot.label,
            "%s: %s" % (tr("ace_material"), slot.type or tr("unknown")),
            "%s: %s" % (tr("ace_colour"), (" / ".join("#%02X%02X%02X" % tuple(c[:3]) for c in slot.colors)
                                           if slot.colors else (slot.hex or tr("unknown")))),
            "RGB: %s" % (", ".join(str(v) for v in slot.color) if slot.color else tr("unknown")),
            "%s: %s" % (tr("ace_source"), source_text(slot)),
            "%s: %s" % (tr("ace_remaining"), ("%d %%" % slot.percent) if slot.percent is not None else tr("unknown")),
            "%s: %s" % (tr("ace_state"), state_text(slot))]
    if slot.brand:
        rows.insert(2, "%s: %s" % (tr("ace_brand"), slot.brand))
    if loaded:
        rows.append(tr("ace_loaded"))
    return "\n".join(rows)
