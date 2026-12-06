"""Regression tests for inferred headphone routing and uncertain intervals."""

import unittest

import numpy as np

from cw_replay.routing import BLOCK_SIZE, Route, display_route, infer_routing, route_at


class RoutingTests(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(8)
        self.left = rng.normal(0, 0.1, 50 * BLOCK_SIZE).astype(np.float32)
        self.right = rng.normal(0, 0.1, 50 * BLOCK_SIZE).astype(np.float32)

    def test_separate_receive(self):
        audio = np.column_stack((self.left, self.right))
        self.assertTrue(np.all(infer_routing(audio) == Route.RX_BOTH))

    def test_transmit_one(self):
        mono = np.column_stack((self.right, self.right))
        anchor = np.column_stack((np.zeros(BLOCK_SIZE), self.right[:BLOCK_SIZE]))
        states = infer_routing(np.vstack((mono, anchor)))
        self.assertTrue(np.all(states[:-1] == Route.TX1))
        self.assertEqual(states[-1], Route.UNKNOWN)

    def test_transmit_two(self):
        mono = np.column_stack((self.left, self.left))
        anchor = np.column_stack((self.left[:BLOCK_SIZE], np.zeros(BLOCK_SIZE)))
        states = infer_routing(np.vstack((mono, anchor)))
        self.assertTrue(np.all(states[:-1] == Route.TX2))

    def test_mono_without_anchor_is_unknown(self):
        states = infer_routing(np.column_stack((self.left, self.left)))
        self.assertTrue(np.all(states == Route.TX_UNKNOWN))
        self.assertEqual(route_at(states, 1.0), Route.UNKNOWN)

    def test_ambiguous_end_and_silence(self):
        mono = np.column_stack((self.left, self.left))
        anchors = np.vstack((
            np.column_stack((self.left[:BLOCK_SIZE], np.zeros(BLOCK_SIZE))),
            np.column_stack((np.zeros(BLOCK_SIZE), self.right[:BLOCK_SIZE])),
        ))
        states = infer_routing(np.vstack((mono, anchors)))
        self.assertTrue(np.all(states[:-2] == Route.TX_UNKNOWN))
        self.assertTrue(np.all(infer_routing(np.zeros((BLOCK_SIZE + 3, 2))) == Route.UNKNOWN))

    def test_swapping_channels_swaps_transmitter(self):
        mono = np.column_stack((self.left, self.left))
        anchor = np.column_stack((self.left[:BLOCK_SIZE], np.zeros(BLOCK_SIZE)))
        audio = np.vstack((mono, anchor))
        self.assertEqual(infer_routing(audio)[0], Route.TX2)
        self.assertEqual(infer_routing(audio[:, ::-1])[0], Route.TX1)

    def test_unknown_display_policy(self):
        for state in (Route.UNKNOWN, Route.TX_UNKNOWN):
            self.assertEqual(display_route(state), (state, False))
            self.assertEqual(display_route(state, True), (Route.RX_BOTH, True))

    def test_confirmed_display_policy_never_changes_state(self):
        for state in (Route.RX_BOTH, Route.TX1, Route.TX2):
            for assume_rx in (False, True):
                self.assertEqual(display_route(state, assume_rx), (state, False))


if __name__ == "__main__":
    unittest.main()
