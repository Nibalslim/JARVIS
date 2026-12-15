import unittest

from jarvis_desktop import cancel_window_jobs


class Desktop(unittest.TestCase):
    def test_close_cancels_window_timers_without_removing_other_tcl_jobs(self):
        try:
            import tkinter as tk
            window = tk.Tcl()
        except (ImportError, tk.TclError):
            self.skipTest("Tkinter/display unavailable")
        calls = []
        window.after(0, calls.append, "queue")
        window.after_idle(calls.append, "overlay")
        window.tk.call("after", 0, "set untouched 1")
        cancel_window_jobs(window)
        cancel_window_jobs(window)
        window.eval("update")
        self.assertEqual(calls, [])
        self.assertEqual(window.eval("set untouched"), "1")
