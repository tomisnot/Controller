"""Connection intent must remain valid while a menu's nested loop is open."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import unittest
from unittest.mock import patch
from PyQt5 import QtWidgets as W
from ctrl.device_panel.widgets import ConnectionIndicator, DeviceEntry


class WidgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = W.QApplication.instance() or W.QApplication([])

    def test_menu_checks_latest_state_lock_and_enabled(self):
        indicator = ConnectionIndicator()
        emitted = []
        indicator.actionRequested.connect(emitted.append)
        try:
            for update in (lambda: indicator.set_actions_locked(True),
                           lambda: indicator.set_device_state("failed"),
                           lambda: indicator.setEnabled(False)):
                indicator.set_device_state("connected")
                indicator.set_actions_locked(False)
                indicator.setEnabled(True)
                def choose(menu, *args):
                    self.assertEqual([a.text() for a in menu.actions()], ["断连"])
                    update()
                    menu.actions()[0].trigger()
                with patch.object(W.QMenu, "exec_", choose):
                    indicator.click()
            self.assertEqual(emitted, [])
        finally:
            indicator.close()

    def test_entry_emits_identity_without_launching_program(self):
        for external in (True, False):
            entry = DeviceEntry("camera-1", external=external)
            emitted = []
            entry.openRequested.connect(emitted.append)
            entry.open_button.click()
            self.assertEqual(emitted, ["camera-1"])
            entry.close()


if __name__ == "__main__":
    unittest.main()
