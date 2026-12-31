#!/usr/bin/env python3
"""Guard tests independent of Docker availability or installed MQTT clients."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import sys

PATH=Path(__file__).resolve().parents[1]/'test-energy-mqtt-tls.py'
spec=importlib.util.spec_from_file_location('energy_mqtt_fixture',PATH)
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)


class GuardTests(unittest.TestCase):
    def test_full_transport_suite_cannot_silently_skip_missing_probe(self):
        f=module.Fixture(Path('/unused-fixture'),Path('/unused-machines'),require_probe_image=False)
        with self.assertRaisesRegex(ValueError,'requires its pinned probe image'):f.tests()

    def test_sqlite_security_revision_and_newer_versions(self):
        for value in ('3.54.1-r1', '3.54.1-r2', '3.54.2-r0'):
            self.assertEqual(module.fixed_sqlite_package('sqlite-libs-'+value+'\n'), {'sqlite-libs':value})

    def test_sqlite_missing_old_duplicate_and_unsupported_versions_refused(self):
        for inventory in ('', 'sqlite-libs-3.54.1-r0\n', 'sqlite-libs-3.53.4-r99\n',
                          'sqlite-libs-3.54.1_rc1-r1\n', 'sqlite-libs-3.54.1-r1\nsqlite-libs-3.54.1-r1\n'):
            with self.subTest(inventory=inventory), self.assertRaises(ValueError): module.fixed_sqlite_package(inventory)

    def test_old_sqlite_image_refused_before_pki_or_broker_start(self):
        import subprocess
        inventory='busybox-1.37.0-r35\nbusybox-binsh-1.37.0-r35\nssl_client-1.37.0-r35\nsqlite-libs-3.54.1-r0\n'
        with tempfile.TemporaryDirectory() as temp, patch.object(module,'IMAGE','sha256:'+'a'*64):
            f=module.Fixture(Path(temp),Path(temp))
            def command(name,args,**kwargs):
                self.assertIn(name,('probe-image-inspect','image-inspect','installed-package-inventory'))
                return subprocess.CompletedProcess(args,0,inventory,'')
            with patch.object(f,'command',side_effect=command), patch.object(f,'check'), patch.object(f,'pki') as pki:
                with self.assertRaisesRegex(ValueError,'sqlite-libs'): f.setup()
                pki.assert_not_called()

    def test_fixed_busybox_family_and_newer_numeric_versions(self):
        inventory='busybox-1.37.0-r35\nbusybox-binsh-1.37.0-r35\nssl_client-1.37.0-r35\n'
        self.assertEqual(set(module.fixed_busybox_packages(inventory).values()), {'1.37.0-r35'})
        self.assertEqual(set(module.fixed_busybox_packages(inventory.replace('1.37.0-r35','1.38.0-r0')).values()), {'1.38.0-r0'})

    def test_old_missing_duplicate_and_unsupported_busybox_packages_refused(self):
        good='busybox-1.37.0-r35\nbusybox-binsh-1.37.0-r35\nssl_client-1.37.0-r35\n'
        for bad in (good.replace('ssl_client-1.37.0-r35','ssl_client-1.37.0-r34'),
                    good.replace('busybox-binsh-1.37.0-r35\n',''),good+'busybox-1.37.0-r35\n',
                    good.replace('busybox-1.37.0-r35','busybox-1.37.0_rc1-r35')):
            with self.subTest(inventory=bad), self.assertRaises(ValueError): module.fixed_busybox_packages(bad)

    def test_no_image_selection_has_no_upstream_fallback(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(module,'IMAGE',None), patch.object(module,'run') as run:
            with self.assertRaisesRegex(ValueError,'no upstream fallback'): module.Fixture(Path(temp),Path(temp)).setup()
            run.assert_not_called()

    def test_old_package_image_refused_before_pki_or_broker_start(self):
        import subprocess
        with tempfile.TemporaryDirectory() as temp, patch.object(module,'IMAGE','sha256:'+'a'*64):
            f=module.Fixture(Path(temp),Path(temp))
            def command(name,args,**kwargs):
                self.assertIn(name,('probe-image-inspect','image-inspect','installed-package-inventory'))
                return subprocess.CompletedProcess(args,0,'busybox-1.37.0-r31\n','')
            with patch.object(f,'command',side_effect=command), patch.object(f,'pki') as pki:
                with self.assertRaisesRegex(ValueError,'Unpatched BusyBox'): f.setup()
                pki.assert_not_called()

    def test_reused_evidence_is_refused_before_any_docker_or_write(self):
        with tempfile.TemporaryDirectory() as temp:
            directory=Path(temp);summary=directory/'summary.json';summary.write_text('preserved')
            with patch.object(sys,'argv',[str(PATH),'--run-dir',temp,'--machines',temp]), patch.object(module,'run') as run:
                with self.assertRaises(SystemExit) as error: module.main()
                self.assertEqual(error.exception.code,2)
                self.assertEqual(summary.read_text(),'preserved')
                run.assert_not_called()

    def test_arbitrary_nonempty_directory_is_refused_before_writes(self):
        with tempfile.TemporaryDirectory() as temp:
            directory=Path(temp);marker=directory/'unrelated.txt';marker.write_text('preserved')
            with patch.object(sys,'argv',[str(PATH),'--run-dir',temp,'--machines',temp]), patch.object(module,'run') as run:
                with self.assertRaises(SystemExit): module.main()
                self.assertEqual(sorted(p.name for p in directory.iterdir()),['unrelated.txt'])
                self.assertEqual(marker.read_text(),'preserved')
                run.assert_not_called()

    def test_foreign_container_label_refuses_removal(self):
        import subprocess,json
        with tempfile.TemporaryDirectory() as temp:
            f=module.Fixture(Path(temp),Path(temp));f.resources=['foreign']
            def fake(args,**kwargs):
                if args[:2]==['docker','logs']: return subprocess.CompletedProcess(args,0,'','')
                if args[:2]==['docker','inspect']:
                    return subprocess.CompletedProcess(args,0,json.dumps([{'Config':{'Labels':{module.LABEL:'different-owner'}}}]),'')
                self.fail('Mutating Docker command attempted: '+str(args))
            with patch.object(module,'run',side_effect=fake):
                with self.assertRaisesRegex(RuntimeError,'foreign container'): f.cleanup()

    def test_foreign_network_label_refuses_removal(self):
        import subprocess,json
        with tempfile.TemporaryDirectory() as temp:
            f=module.Fixture(Path(temp),Path(temp))
            def fake(args,**kwargs):
                if args[:2]==['docker','logs']: return subprocess.CompletedProcess(args,1,'','')
                if args[:3]==['docker','network','inspect']:
                    return subprocess.CompletedProcess(args,0,json.dumps([{'Labels':{module.LABEL:'different-owner'}}]),'')
                self.fail('Mutating Docker command attempted: '+str(args))
            with patch.object(module,'run',side_effect=fake):
                with self.assertRaisesRegex(RuntimeError,'foreign network'): f.cleanup()


if __name__=='__main__': unittest.main()
