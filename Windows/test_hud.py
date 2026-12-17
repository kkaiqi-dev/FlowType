"""Synthetic, offscreen checks for the local transcript preview."""
from unittest import TestCase
from unittest.mock import patch

from PySide6.QtCore import QRect, Qt
from PySide6.QtWidgets import QApplication

from hud import Pill


class PreviewTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["test-hud", "-platform", "offscreen"])

    def setUp(self):
        self.pill = Pill()
        self.addCleanup(self.pill.close)
        self.pill.message("Recording", recording=True)
        self.app.processEvents()

    def test_preview_keeps_controls_fixed_and_never_takes_focus(self):
        pill = self.pill

        def positions():
            return [w.geometry() for w in (pill, pill.discard, pill.status, pill.meter, pill.done)]

        original = positions()
        self.assertFalse(pill.draft.isVisible())
        pill.preview("<b>test</b>\n   API")
        self.app.processEvents()
        self.assertTrue(pill.draft.isVisible())
        self.assertEqual(pill.draft.textFormat(), Qt.PlainText)
        self.assertEqual(pill.draft.text(), "<b>test</b> API")
        self.assertTrue(pill.draft.windowFlags() & Qt.WindowDoesNotAcceptFocus)
        self.assertTrue(pill.draft.windowFlags() & Qt.WindowTransparentForInput)
        self.assertTrue(pill.draft.testAttribute(Qt.WA_ShowWithoutActivating))
        self.assertLess(pill.draft.geometry().bottom(), pill.geometry().top())
        self.assertEqual(positions(), original)
        self.assertEqual(pill.status.text(), "Recording")
        small = QRect(0, 0, 360, 800)
        with patch.object(pill, "screen") as screen:
            screen.return_value.availableGeometry.return_value = small
            pill.preview("private context " + "很长的一句话 " * 800 + "latest")
            self.app.processEvents()
        self.assertLessEqual(pill.draft.width(), 328)
        self.assertTrue(small.contains(pill.draft.geometry()))
        self.assertNotIn("private", pill.draft.text())
        self.assertTrue(pill.draft.text().endswith("latest"))
        self.assertEqual(pill.draft.toolTip(), "")
        self.assertEqual(positions(), original)

    def test_preview_lifetime(self):
        pill = self.pill

        def cleared():
            self.assertTrue(pill.draft.isHidden())
            self.assertEqual(pill.draft.text(), "")

        pill.preview("old")
        pill.preview(" \t\n ")
        cleared()
        pill.preview("old")
        pill.message("译为英文", recording=True, zh=True)
        cleared()
        self.assertEqual(pill.done.accessibleName(), "完成并输入")
        pill.preview("草稿")
        pill.message("Finishing…")
        pill.preview("stale")
        cleared()
        pill.message("Recording", recording=True)
        pill.preview("draft")
        pill.hide()
        pill.preview("stale")
        cleared()
        pill.message("Recording", recording=True)
        pill.preview("draft")
        pill.message("Cancelled", transient=True)
        cleared()
        self.assertTrue(pill.timer.isActive())
