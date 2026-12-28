#!/usr/bin/env python3
"""Live Compose profile regression using ONLY an already-cached image.

Creates a unique project without ports or bind mounts. Removes only that
project's containers/network on exit. Does not pull/build images or start hosts.
"""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import uuid

parser = argparse.ArgumentParser()
parser.add_argument('--image', required=True, help='cached immutable image ID/digest with sh and sleep')
args = parser.parse_args()
if not args.image.startswith('sha256:') and '@sha256:' not in args.image:
    parser.error('use an immutable cached image ID or digest')
subprocess.run(['docker', 'image', 'inspect', args.image], check=True, stdout=subprocess.DEVNULL)
spec = importlib.util.spec_from_file_location('unit', Path(__file__).with_name('test-release-clean-mac.py'))
unit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(unit)
project = 'rc2-clean-mac-' + uuid.uuid4().hex[:12]
with tempfile.TemporaryDirectory(prefix=project) as tmp:
    root = Path(tmp)
    install = root / 'install'
    install.mkdir()
    compose = install / 'compose.yml'
    compose.write_text(json.dumps({'services': {
        'engine': {'image': args.image, 'entrypoint': ['/bin/sh','-c','sleep 600']},
        'browser': {'image': args.image, 'entrypoint': ['/bin/sh','-c','sleep 600']}}}))
    (install / 'cli.conf').write_text('CONF_VERSION=release-v0.0.3-rc2\nCONF_LOCAL=true\n')
    (install / '.env').write_text(f'COMPOSE_PROJECT_NAME={project}\nRE_IMAGE_LIFECYCLE=fixture\n')
    (root / 'images.json').write_text(json.dumps({'images':[{'name':'re-'+x}
        for x in ['cpp','lsp','scala','rust','go']]}))
    source = unit.CLI.read_text()
    marker = source.index('# ── commands ')
    overrides = unit.OVERRIDES[:unit.OVERRIDES.index('docker() {')]
    overrides += '''
machines_run() { :; }
docker() {
  case "$1" in
    pull) return 0 ;;
    run) case "$*" in *'configure --help'*) echo '--tls --openclaw' ;; esac; return 0 ;;
  esac
  command docker "$@"
}
'''
    cli = root / 'cli'
    cli.write_text(source[:marker] + overrides + source[marker:])
    env = dict(os.environ, HOME=str(root), REALITYENGINE_DIR=str(install),
               REALITYENGINE_PROJECT=project, RE_OPENCLAW='off')
    def dc(*argv):
        return subprocess.run(['docker','compose','-p',project,'-f',str(compose),*argv],
                              cwd=install, env=env, check=True, capture_output=True, text=True)
    def cli_run(*argv):
        return subprocess.run(['/bin/bash',str(cli),*argv], env=env, cwd=root,
                              check=True, capture_output=True, text=True)
    def owned(kind):
        command = ['docker','ps','-aq'] if kind == 'containers' else ['docker','network','ls','-q']
        return subprocess.check_output(command + ['--filter',f'label=com.docker.compose.project={project}'], text=True).strip()
    try:
        dc('up','-d','--pull','never')
        dc('pull','--policy','missing')
        print('PASS: actual Compose missing policy reuses cached immutable fixture images')
        overlay = install / 'compose.no-openclaw.yml'
        overlay.write_text(json.dumps({'services':{'browser':{'profiles':['openclaw']}}}))
        compose.write_text(json.dumps({'services': {
            'engine': {'image':args.image,'entrypoint':['/bin/sh','-c','sleep 600']},
            'browser': {'image':args.image,'entrypoint':['/bin/sh','-c','sleep 600'], 'profiles':['openclaw']}}}))
        assert dc('--profile','*','ps','-q','browser').stdout.strip(), 'legacy browser missing before test'
        cli_run('up','--images',str(root / 'images.json'))
        assert not dc('--profile','*','ps','-aq','browser').stdout.strip(), 'disabled browser survived configure/up'
        print('PASS: actual configure/up retires the legacy browser with its profile disabled')
        dc('--profile','*','up','-d','--pull','never','browser')
        cli_run('down')
        assert not owned('containers') and not owned('networks'), 'down left owned resources'
        print('PASS: CLI down removes every profile container and network')
        dc('--profile','*','up','-d','--pull','never')
        cli_run('uninstall')
        assert not owned('containers') and not owned('networks'), 'uninstall left owned resources'
        assert (install / 'cli.conf').exists(), 'non-purge uninstall lost config'
        print('PASS: CLI uninstall removes every profile container/network and retains configuration')
    finally:
        dc('--profile','*','down','--remove-orphans')
        assert not owned('containers') and not owned('networks'), 'task project cleanup incomplete'
print('PASS: isolated live Compose qualification completed; no task containers/networks remain')
