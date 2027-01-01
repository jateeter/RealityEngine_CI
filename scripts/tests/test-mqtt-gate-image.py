#!/usr/bin/env python3
"""Fail-closed image/loader evidence validators, no Docker or installation."""
import copy
import importlib.util
from pathlib import Path
import unittest

SPEC = importlib.util.spec_from_file_location('gate_image', Path(__file__).resolve().parents[1] / 'qualify-mqtt-gate-image.py')
m = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(m)


class Image(unittest.TestCase):
    def test_only_exact_loader_refusal_is_accepted(self):
        logs = 'Loading plugin: /usr/lib/mosquitto/session-gate.so\nError: Plugin returned 11 when initialising.\n'
        m.validate_loader(11, logs)
        for code in (0, 1, 124, 137):
            with self.assertRaises(ValueError):
                m.validate_loader(code, logs)

    def test_listener_or_started_broker_is_refused(self):
        logs = 'Loading plugin: session-gate.so\nPlugin returned 11 when initialising.\n'
        for extra in ('Opening ipv4 listen socket', 'mosquitto version 2.1.4 running'):
            with self.assertRaises(ValueError):
                m.validate_loader(11, logs + extra)

    def test_generic_failure_does_not_prove_plugin_load(self):
        with self.assertRaises(ValueError):
            m.validate_loader(11, 'Unable to open config file')

    def test_runtime_base_layers_and_default_user_are_required(self):
        base = {'RootFS': {'Layers': ['base1', 'base2']}}
        good = {'Architecture': 'arm64', 'Os': 'linux', 'Config': {'User': 'mosquitto:mosquitto'}, 'RootFS': {'Layers': ['base1', 'base2', 'plugin']}}
        m.validate_image(good, base)
        for key, value in (('Architecture', 'amd64'), ('Os', 'darwin'), ('Config', {'User': 'root'}), ('RootFS', {'Layers': ['foreign']})):
            bad = copy.deepcopy(good)
            bad[key] = value
            with self.assertRaises(ValueError):
                m.validate_image(bad, base)

    def test_only_arm64_musl_shared_object_shape_is_accepted(self):
        raw = bytearray(64)
        raw[:6] = b'\x7fELF\x02\x01'
        raw[16:18] = (3).to_bytes(2, 'little')
        raw[18:20] = (183).to_bytes(2, 'little')
        raw.extend(b'libc.musl-aarch64.so.1')
        m.validate_shape(raw)
        for bad in (b'not ELF', raw + b'libc.so.6', raw[:18] + b'\x3e\x00' + raw[20:]):
            with self.assertRaises(ValueError):
                m.validate_shape(bad)


if __name__ == '__main__':
    unittest.main()
