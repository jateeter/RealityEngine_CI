#!/usr/bin/env python3
"""Exercise actual CLI command dispatch with isolated Docker/host test doubles.

No real containers, host updates, LaunchAgents, network or shared state are used.
Run with system /bin/bash, including macOS Bash 3.2.
"""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
CLI = ROOT / 'release/realityengine'
OVERRIDES = r'''
preflight() { :; }
host_gate() { :; }
check_ollama() { :; }
check_ports() { :; }
host_ip() { echo 127.0.0.1; }
ensure_compose_volume() { :; }
provision_assets() { :; }
openclaw_usable() { return 1; }
gateway_down() { :; }
gateway_up() { :; }
front_down() { :; }
front_up() { :; }
sandbox_remove_all() { :; }
urls() { :; }
reembed_if_needed() { :; }
docker() {
  printf '%s\n' "$*" >> "$DIR/docker.calls"
  case "$*" in
    *'configure --help'*)
      case "$VERSION" in release-v0.0.2) echo --tls ;; *) echo '--tls --openclaw' ;; esac ;;
    *'configure --install'*)
      cat > "$DIR/.env" <<EOF
COMPOSE_PROJECT_NAME=rc2-test
RE_ENGINES=$ENGINES
RE_IMAGE_LIFECYCLE=fixture
RE_IMAGE_INIT=fixture
EOF
      case "$VERSION" in release-v0.0.2) touch "$DIR/browser.running" ;; esac ;;
    'compose --profile * rm -s -f browser') rm -f "$DIR/browser.running" ;;
    'compose --profile * down'*)
      [ "${FAIL_DOWN:-0}" = 0 ] || return 1
      rm -f "$DIR/browser.running" ;;
    'compose ps -a'*) echo 'engine-cpp-1|running|healthy|0' ;;
    *) : ;;
  esac
}
'''

class CleanMac(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='rc2-cli-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.install = self.root / 'install with spaces'
        self.install.mkdir()
        self.other = self.root / 'elsewhere'
        self.other.mkdir()
        self.cli = self.root / 'cli'
        source = CLI.read_text()
        marker = '# ── commands '
        pos = source.index(marker)
        self.cli.write_text(source[:pos] + OVERRIDES + source[pos:])
        self.catalog('v2.json', ['cpp','lsp','scala','rust'])
        self.catalog('v3.json', ['cpp','lsp','scala','rust','go'])

    def catalog(self, name, runtimes):
        import json
        (self.root / name).write_text(json.dumps({'images': [
            {'name': 're-' + rt} for rt in runtimes]}))

    def run_cli(self, *args, cwd=None, fail_down=False):
        env = dict(os.environ, HOME=str(self.root), REALITYENGINE_DIR=str(self.install),
                   RE_OPENCLAW='off', FAIL_DOWN=str(int(fail_down)))
        return subprocess.run(['/bin/bash', str(self.cli), *args], cwd=cwd or self.root,
                              env=env, text=True, capture_output=True)

    def ok(self, *args, **kwargs):
        result = self.run_cli(*args, **kwargs)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def conf(self, key):
        result = subprocess.run(['/bin/bash', '-c', '. "$1"; eval \'printf "%s" "${' + key + '}"\'',
                                 'test', str(self.install / 'cli.conf')],
                                text=True, capture_output=True, check=True)
        return result.stdout

    def install_v3(self, *args):
        self.ok('install', '--version', 'release-v0.0.3-rc2', '--images', 'v3.json', *args)

    def test_rollback_restores_requested_voters(self):
        self.install_v3()
        spec = 'cpp:1,lsp:1,scala:1,rust:1,go:1'
        self.ok('upgrade', '--to', 'release-v0.0.2', '--images', 'v2.json')
        self.assertEqual(self.conf('CONF_ENGINES_DROPPED'), 'go:1')
        self.assertEqual(self.conf('CONF_REQUESTED_ENGINES'), spec)
        self.assertNotIn('go:1', self.conf('CONF_ENGINES'))
        self.assertTrue((self.install / 'browser.running').exists())
        self.ok('upgrade', '--to', 'release-v0.0.3-rc2', '--images', 'v3.json')
        self.assertEqual(self.conf('CONF_ENGINES'), spec)
        self.assertEqual(self.conf('CONF_ENGINES_DROPPED'), '')
        self.assertFalse((self.install / 'browser.running').exists())
        self.ok('uninstall', cwd=self.other)
        self.assertIn('compose --profile * down --remove-orphans',
                      (self.install / 'docker.calls').read_text())

    def test_relative_catalog_survives_other_working_directory(self):
        self.install_v3()
        self.ok('upgrade', '--to', 'release-v0.0.3-rc2', '--images', 'v3.json')
        self.assertEqual(self.conf('CONF_IMAGES'), str(self.install / 'images.json'))
        (self.root / 'v3.json').unlink()
        self.ok('up', cwd=self.other)

    def test_explicit_spec_overrides_restoration(self):
        self.install_v3()
        self.ok('upgrade', '--to', 'release-v0.0.2', '--images', 'v2.json')
        result = self.ok('upgrade', '--to', 'release-v0.0.3-rc2', '--images', 'v3.json',
                         '--engines', 'cpp:2,lsp:1,scala:1,rust:1')
        self.assertEqual(self.conf('CONF_REQUESTED_ENGINES'), 'cpp:2,lsp:1,scala:1,rust:1')
        self.assertIn("lacks voter 'go'", result.stderr)

    def test_old_relative_config_is_resolved_from_install(self):
        self.install_v3()
        path = self.install / 'cli.conf'
        path.write_text(path.read_text().replace(
            next(line for line in path.read_text().splitlines() if line.startswith('CONF_IMAGES=')),
            'CONF_IMAGES=images.json'))
        self.ok('up', cwd=self.other)

    def test_down_includes_inactive_profile_and_preserves_data(self):
        self.install_v3()
        marker = self.install / 'browser.running'
        marker.touch()
        self.ok('down')
        self.assertFalse(marker.exists())
        self.assertTrue((self.install / 'cli.conf').exists())

    def test_candidate_build_preserves_existing_sha_aliases(self):
        result = subprocess.run(['python3', str(ROOT / 'release/build-images.py'),
                                 '--tag', 'release-v0.0.3-rc2', '--only', 're-mcp',
                                 '--candidate-only-tags', '--dry-run', '--allow-dirty'],
                                text=True, capture_output=True, check=True)
        self.assertIn('-t ghcr.io/jateeter/re-mcp:release-v0.0.3-rc2', result.stdout)
        self.assertNotIn('-t ghcr.io/jateeter/re-mcp:sha-', result.stdout)

    def test_failed_uninstall_does_not_claim_success(self):
        self.install_v3()
        result = self.run_cli('uninstall', fail_down=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('[ok]', result.stdout)
        self.assertTrue((self.install / 'cli.conf').exists())

if __name__ == '__main__':
    unittest.main(verbosity=2)
