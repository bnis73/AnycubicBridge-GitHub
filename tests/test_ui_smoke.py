"""Every window can be built and the Set & Send logic runs, offscreen (no printer, no network)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

QtWidgets = pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def wait_for(qapp, cond, ms=5000):
    from PySide6.QtCore import QElapsedTimer
    t = QElapsedTimer()
    t.start()
    while not cond() and t.elapsed() < ms:
        qapp.processEvents()
    return cond()


def test_windows_build(qapp, tmp_path, gcode):
    from acbridge import app as A, i18n
    from acbridge.ui import theme
    from acbridge.ui.dialogs import PrinterDialog, SettingsDialog
    from acbridge.ui.main_window import MainWindow
    from acbridge.ui.materials_dialog import MaterialsDialog
    from acbridge.ui.send_dialog import SendDialog
    for lang, th in (("da", "dark"), ("en", "light")):
        i18n.set_language(lang)
        theme.apply(qapp, th)
        ctx = A.Context()
        w = MainWindow(ctx)
        ctx.window = w
        SettingsDialog(ctx.settings, w)
        MaterialsDialog(ctx.materials, w)
        PrinterDialog(None, w)
        d = SendDialog(str(gcode), ctx, w)
        assert wait_for(qapp, lambda: d.info is not None)
        qapp.processEvents()
        d.recheck()
        assert d.can_send is False                       # no printer configured: must never be sendable
        d.temp_rows[0]["first"].setValue(340)            # over every printer limit
        d.recheck()
        assert d.can_send is False
        mods = d.modifications()
        assert mods.nozzle_first[0] == 340 and 1 in mods.nozzle_first
        d.close()
        w.tray and w.tray.hide()
        w.deleteLater()
        ctx.manager.shutdown()
