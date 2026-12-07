"""One secret list for the process (change: shared-plumbing).

The upgrade job loads the live-data, repository and Telegram modules into
one process. A value any of them registers must be stripped by all of
them, and the Telegram send check must refuse it.
"""

import os
import sys
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_HERE))

import atlas_upgrade as au  # noqa: E402

VALUE = "fixture-provider-key-0001"


class SharedSecretTests(unittest.TestCase):
    def setUp(self):
        saved = list(au.al._SECRET_VALUES)
        self.addCleanup(lambda: au.al._SECRET_VALUES.__setitem__(
            slice(None), saved))

    def test_the_components_hold_one_list(self):
        self.assertIs(au.al._SECRET_VALUES, au.tg._SECRET_VALUES)

    def test_a_value_one_component_registers_is_stripped_by_all(self):
        au.al.register_secret(VALUE)
        text = "request failed with %s in the header" % VALUE
        for redact in (au.al.redact, au.tg.redact):
            self.assertEqual(redact(text),
                             "request failed with [REDACTED] in the header")

    def test_the_send_check_refuses_it(self):
        au.tg.assert_sendable("request failed")
        au.al.register_secret(VALUE)
        with self.assertRaises(au.tg.ScrubRefusal):
            au.tg.assert_sendable("request failed with %s" % VALUE)


if __name__ == "__main__":
    unittest.main()
