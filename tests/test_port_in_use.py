import errno
import io
import unittest
from contextlib import redirect_stderr
from unittest import mock

import server


class PortInUseTests(unittest.TestCase):
    def test_port_in_use_prints_message_and_returns_1(self):
        err = io.StringIO()
        with mock.patch.object(server, "make_server", side_effect=OSError(errno.EADDRINUSE, "in use")), redirect_stderr(err):
            self.assertEqual(server.run_server(8765), 1)
        text = err.getvalue()
        self.assertIn("Port 8765 is already in use", text)
        self.assertIn("--port", text)
        self.assertEqual(len(text.strip().splitlines()), 1)

    def test_other_oserror_is_raised(self):
        with mock.patch.object(server, "make_server", side_effect=OSError(errno.EACCES, "denied")):
            with self.assertRaises(OSError):
                server.run_server(80)


if __name__ == "__main__":
    unittest.main()
