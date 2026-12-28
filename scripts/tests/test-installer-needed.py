#!/usr/bin/env python3
"""No network or real installs: exercise the release CLI and bootstrap policies."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]

class NeededInstaller(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='installer-needed-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.cli = ROOT / 'release/realityengine'

    def shell(self, body, *args, cmd="host-check"):
        source = self.cli.read_text().split('# ── commands ')[0]
        runner = self.root / 'runner'
        runner.write_text(source + '\n' + body)
        env = dict(os.environ, HOME=str(self.root), REALITYENGINE_DIR=str(self.root/'install'))
        for key in ['RE_OPENCLAW','RE_HOST_UPDATE_POLICY']:
            env.pop(key,None)
        result = subprocess.run(['/bin/bash',str(runner),cmd,*args],
                                env=env,text=True,capture_output=True)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        return result.stdout

    def test_help_exposes_optional_deployment_and_update_flags(self):
        env=dict(os.environ,HOME=str(self.root))
        for file,args in [(self.cli,['help']),(ROOT/'install.sh',['--help'])]:
            r=subprocess.run(['/bin/bash',str(file),*args],env=env,text=True,capture_output=True,check=True)
            for option in ['--with-openclaw','--without-openclaw','--update-host-services']:
                self.assertIn(option,r.stdout)

    def test_cached_init_image_never_pulls_and_missing_digest_pulls_once(self):
        out=self.shell(r'''
cache="$HOME/cache"; printf '%s\n' 'repo@sha256:old' > "$cache"
docker() {
  case "$1 $2" in
    'image inspect') grep -Fxq -- "$3" "$cache" ;;
    'pull -q') echo "PULLED $3"; printf '%s\n' "$3" >> "$cache" ;;
    *) return 91 ;;
  esac
}
ensure_image repo@sha256:old
ensure_image repo@sha256:new
ensure_image repo@sha256:new
''')
        # Pull output is redirected by ensure_image, so inspect the cache itself.
        self.assertEqual((self.root/'cache').read_text().splitlines(),
                         ['repo@sha256:old','repo@sha256:new'])
        self.assertIn('Using cached image repo@sha256:old',out)
        self.assertIn('Pulling missing image repo@sha256:new',out)

    def test_compose_pull_uses_missing_policy_for_requested_services(self):
        out=self.shell(r'''
docker() {
  case "$*" in
    'compose config --services') printf '%s\n' open-webui prometheus loki grafana ;;
    'compose pull --policy missing --quiet '*) echo "POLICY $*" ;;
    *) return 92 ;;
  esac
}
mkdir -p "$DIR"
pull_images
''')
        self.assertEqual(out.count('POLICY compose pull --policy missing --quiet'),4)

    def test_compose_fallback_and_start_cannot_force_repulls(self):
        out=self.shell(r'''
docker() {
  case "$*" in
    'compose config --services') return 0 ;;
    'compose pull --policy missing'|'compose up -d --pull missing --remove-orphans') echo "POLICY $*" ;;
    *) return 93 ;;
  esac
}
mkdir -p "$DIR"
front_up() { :; }; wait_healthy() { :; }; machines_run() { :; }
gateway_up() { :; }; reembed_if_needed() { :; }
pull_images
start
''')
        self.assertIn('compose pull --policy missing',out)
        self.assertIn('compose up -d --pull missing --remove-orphans',out)

    def update_policy(self, policy, status):
        return self.shell('''
HOST_UPDATE=true; HOST_UPDATE_POLICY='''+policy+'''
OLLAMA_STATUS='''+status+'''; OPENCLAW_STATUS='''+status+'''
OLLAMA_LATEST=99.0; OPENCLAW_LATEST=2099.1
update_ollama() { echo UPDATE_OLLAMA; }
update_openclaw() { echo UPDATE_OPENCLAW; }
host_check() { :; }
host_update
''')

    def test_compatible_ollama_and_openclaw_are_not_updated_by_default(self):
        out=self.update_policy('needed','behind')
        self.assertNotIn('UPDATE_OLLAMA',out)
        self.assertNotIn('UPDATE_OPENCLAW',out)

    def test_below_minimum_is_repaired_and_explicit_latest_updates(self):
        for policy,status in [('needed','below-min'),('latest','behind')]:
            out=self.update_policy(policy,status)
            self.assertIn('UPDATE_OLLAMA',out)
            self.assertIn('UPDATE_OPENCLAW',out)

    def test_disabled_openclaw_is_not_probed_or_looked_up(self):
        out=self.shell(r'''
RE_OPENCLAW=off
probe_ollama() { OLLAMA_VER=99.0; OLLAMA_NOTE=fixture; }
probe_openclaw() { exit 94; }
latest_ollama() { echo 99.0; }
latest_openclaw() { exit 95; }
host_record() { :; }
host_check
printf 'STATE %s %s\n' "$OPENCLAW_STATUS" "$NODE_STATUS"
''')
        self.assertIn('STATE disabled ok',out)

    def test_openclaw_activation_is_opt_in_and_sticky(self):
        out=self.shell('save_conf; echo "CHOICE=$RE_OPENCLAW"',cmd='install')
        self.assertIn('CHOICE=off',out)
        out=self.shell('save_conf; echo "CHOICE=$RE_OPENCLAW"','--with-openclaw',cmd='up')
        self.assertIn('CHOICE=on',out)
        self.assertIn('CHOICE=on',self.shell('echo "CHOICE=$RE_OPENCLAW"',cmd='up'))
        self.shell('save_conf','--without-openclaw',cmd='up')
        self.assertIn('CHOICE=off',self.shell('echo "CHOICE=$RE_OPENCLAW"',cmd='up'))

    def test_explicit_openclaw_selection_requires_a_usable_gateway(self):
        out=self.shell('HOST_FINDINGS=""; openclaw_unmet OpenClaw "" "minimum" "install"; echo "$HOST_FINDINGS"','--with-openclaw')
        self.assertIn('OpenClaw|fail|',out)

    def test_bootstrap_default_skip_and_explicit_opt_in(self):
        source=(ROOT/'install.sh').read_text()
        # Exercise the actual argument parser without running host preparation.
        parser=source[:source.index('# ── Output ')]
        parser+='\nprintf "CHOICE=%s POLICY=%s UPDATE=%s\\n" "$RE_OPENCLAW" "$RE_HOST_UPDATE_POLICY" "$RE_HOST_UPDATE"\n'
        p=self.root/'bootstrap-parser';p.write_text(parser)
        env=dict(os.environ,HOME=str(self.root));env.pop('RE_OPENCLAW',None)
        for args,want in [([], 'CHOICE=off POLICY=needed UPDATE=0'),
                          (['--with-openclaw'], 'CHOICE=on POLICY=needed UPDATE=0'),
                          (['--with-openclaw','--without-openclaw'], 'CHOICE=off POLICY=needed UPDATE=0'),
                          (['--update-host-services'], 'CHOICE=off POLICY=latest UPDATE=0')]:
            r=subprocess.run(['/bin/bash',str(p),*args],env=env,text=True,capture_output=True,check=True)
            self.assertIn(want,r.stdout)
        install=self.root/'.realityengine';install.mkdir()
        (install/'cli.conf').write_text('CONF_OPENCLAW=on\n')
        r=subprocess.run(['/bin/bash',str(p)],env=env,text=True,capture_output=True,check=True)
        self.assertIn('CHOICE=on',r.stdout)
        r=subprocess.run(['/bin/bash',str(p),'--without-openclaw'],env=env,text=True,capture_output=True,check=True)
        self.assertIn('CHOICE=off',r.stdout)

    def bootstrap_section(self, section, mode='off', latest=False, version='0.40.13'):
        source=(ROOT/'install.sh').read_text()
        start=source.index('# ── '+section)
        next_section='# ── 4.' if section=='3.' else '# ── 6.'
        end=source.index(next_section,start)
        helper=source[source.index('version_ge() {'):source.index('# json_get FILE')]
        fake=self.root/'bin';fake.mkdir(exist_ok=True)
        (fake/'ollama').write_text('#!/bin/bash\nif [ "$1" = list ]; then echo NAME; echo nemotron-3-nano:4b-mlx; echo embeddinggemma-2:270m; else echo "ollama version is '+version+'"; fi\n')
        (fake/'openclaw').write_text('#!/bin/bash\necho "OpenClaw 2026.10.8"\n')
        (fake/'npm').write_text('#!/bin/bash\necho called >> "$HOME/npm.calls"\necho 2099.1\n')
        for f in fake.iterdir():f.chmod(0o755)
        prelude='set -eu\n'+helper+"\n"+r'''
CHECK=true; UPDATE_HOST_SERVICES=LATEST; OPENCLAW_MODE=CHOICE
OLLAMA_MIN=0.40.13; OPENCLAW_MIN=2026.10.5
MODELS="nemotron-3-nano:4b-mlx embeddinggemma-2:270m"
WORK="$HOME"; LOG="$HOME/log"; NODE_DIR="$HOME/bin"; Y=""; N=""
step() { :; }; ok() { echo "OK $*"; }; todo() { echo "TODO $*"; }
curl() {
  case "$*" in
    *api/version*) echo '{"version":"VERSION"}' ;;
    *releases/latest*) echo '{"tag_name":"v99.0.0"}' ;;
    *) return 7 ;;
  esac
}
'''.replace('LATEST',str(latest).lower()).replace('CHOICE',mode).replace('VERSION',version)
        file=self.root/'section';file.write_text(prelude+source[start:end])
        env=dict(os.environ,HOME=str(self.root),PATH=str(fake)+os.pathsep+os.environ['PATH'])
        r=subprocess.run(['/bin/bash',str(file)],env=env,text=True,capture_output=True)
        self.assertEqual(r.returncode,0,r.stdout+r.stderr)
        return r.stdout

    def test_bootstrap_ollama_keeps_compatible_and_repairs_below_minimum(self):
        self.assertIn('Ollama 0.40.13 already installed',self.bootstrap_section('3.'))
        self.assertNotIn('TODO update Ollama',self.bootstrap_section('3.'))
        self.assertIn('TODO update Ollama',self.bootstrap_section('3.',latest=True))
        self.assertIn('TODO install Ollama',self.bootstrap_section('3.',version='0.1.0'))

    def test_bootstrap_openclaw_section_skips_npm_when_declined(self):
        self.assertIn('Skipped; enable with --with-openclaw',self.bootstrap_section('5.'))
        self.assertFalse((self.root/'npm.calls').exists())
        self.assertIn('OpenClaw 2026.10.8 already installed',self.bootstrap_section('5.',mode='on'))
        self.assertIn('TODO update OpenClaw',self.bootstrap_section('5.',mode='on',latest=True))

if __name__=='__main__':
    unittest.main(verbosity=2)
