import time
import unittest

from tools import screen


class ScreenSessionTest(unittest.TestCase):
    def setUp(self):
        screen.stop_session()

    def tearDown(self):
        screen.stop_session()

    def test_actions_refused_without_session(self):
        with self.assertRaises(PermissionError):
            screen.capture_screen()
        with self.assertRaises(PermissionError):
            screen.click(500, 500)
        with self.assertRaises(PermissionError):
            screen.type_text("ola")
        with self.assertRaises(PermissionError):
            screen.press_key("enter")

    def test_session_over_limit_rejected(self):
        with self.assertRaises(ValueError):
            screen.start_session(31)
        with self.assertRaises(ValueError):
            screen.start_session(0)
        self.assertFalse(screen.session_status()["active"])

    def test_start_status_stop(self):
        status = screen.start_session(30)
        self.assertTrue(status["active"])
        self.assertGreater(status["remaining_seconds"], 29 * 60)
        self.assertLessEqual(status["remaining_seconds"], 30 * 60)
        stopped = screen.stop_session()
        self.assertFalse(stopped["active"])
        self.assertEqual(stopped["remaining_seconds"], 0)

    def test_expired_session_refuses_actions(self):
        screen.start_session(1)
        screen._session["expires_at"] = time.monotonic() - 1
        self.assertFalse(screen.session_status()["active"])
        with self.assertRaises(PermissionError):
            screen.capture_screen()

    def test_invalid_arguments_inside_session(self):
        screen.start_session(5)
        with self.assertRaises(ValueError):
            screen.click(1001, 500)
        with self.assertRaises(ValueError):
            screen.click(500, 500, button="banana")
        with self.assertRaises(ValueError):
            screen.type_text("")
        with self.assertRaises(ValueError):
            screen.press_key("ctrl+alt+delete")
        with self.assertRaises(ValueError):
            screen.press_key("win")


if __name__ == "__main__":
    unittest.main()
