#!/usr/bin/env python3
"""Explicit V0.0.4 reconciliation and publication; source pinned, mTLS audit delivery.

A fresh GitHub approval must quote the printed marker on its own line. This
program does not sign approvals, choose review credentials or grant commands.
"""
import argparse
import hashlib
import importlib
import json
import os
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).parent / 'lib'))
import energy_operational_reconciliation as op
import energy_operational_publication as publication


def backend_lock(machines):
    repo = Path(machines).resolve(strict=True)
    root = repo / 'machine_factory/domains/energyInfrastructure'
    files = {}
    for path in sorted(root.rglob('*')):
        if '__pycache__' in path.parts or 'node_modules' in path.parts:
            continue
        if path.is_file() and path.suffix in ('.py', '.json', '.mjs', '.cpp', '.lisp', '.scala', '.rs', '.go'):
            if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
                raise ValueError('Backend source cannot escape domain')
            files[str(path.relative_to(root))] = hashlib.sha256(path.read_bytes()).hexdigest()
    if 'tools/nominal_reconciliation.py' not in files:
        raise ValueError('Existing nominal operating reconciler required')
    return {'kind': 'EI_OPERATIONAL_BACKEND_SOURCE_LOCK', 'filesSHA256': files}


def load_backend(machines, lock_path, lock_sha):
    raw = Path(lock_path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != lock_sha or op.read(lock_path) != backend_lock(machines):
        raise ValueError('Trusted backend source lock differs')
    tools = (Path(machines) / 'machine_factory/domains/energyInfrastructure/tools').resolve(strict=True)
    sys.path.insert(0, str(tools))
    backend = importlib.import_module('nominal_reconciliation')
    if Path(backend.__file__).resolve() != tools / 'nominal_reconciliation.py':
        raise ValueError('Backend import identity differs')
    return backend


def emit(path, value):
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    fd = os.open(path, flags, 0o600)
    with os.fdopen(fd, 'wb') as stream:
        stream.write(op.canonical(value) + b'\n'); stream.flush(); os.fsync(stream.fileno())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--machines', type=Path, required=True)
    sub = parser.add_subparsers(dest='mode', required=True)
    lock = sub.add_parser('source-lock'); lock.add_argument('--out', type=Path, required=True)
    for mode in ('prepare', 'apply', 'inspect', 'prepare-publication', 'publish', 'inspect-publication'):
        p = sub.add_parser(mode)
        for name in ('backend-lock', 'backend-lock-sha256', 'policy', 'policy-sha256', 'request', 'checkpoint', 'binding'):
            p.add_argument('--' + name, required=True)
        p.add_argument('--out', type=Path, required=True)
        if mode == 'prepare':
            p.add_argument('--review-pr', type=int, required=True); p.add_argument('--review-head', required=True)
        if mode == 'apply':
            p.add_argument('--proposal', required=True)
        if mode == 'prepare-publication':
            p.add_argument('--signer-principal', required=True)
        if mode == 'publish':
            p.add_argument('--signed-envelope', required=True)
            p.add_argument('--authority-public-key', required=True)
            p.add_argument('--authority-public-key-sha256', required=True)
    args = parser.parse_args()
    if args.out.exists() or args.out.is_symlink():
        parser.error('Fresh output file required; never overwrite evidence')
    if args.mode == 'source-lock':
        value = backend_lock(args.machines); emit(args.out, value)
        print(json.dumps({'sourceLockFileSHA256': hashlib.sha256(args.out.read_bytes()).hexdigest()})); return 0
    policy = op.load_policy(args.policy, args.policy_sha256)
    backend = load_backend(args.machines, args.backend_lock, args.backend_lock_sha256)
    target = backend.NominalTarget.from_checkpoint(args.request, args.checkpoint)
    binding = op.read(args.binding); op.check_binding(policy, binding)
    if args.mode == 'prepare-publication':
        value=publication.prepare(backend,target,policy,binding,args.signer_principal)
    elif args.mode == 'publish':
        value=publication.publish(backend,target,policy,binding,op.read(args.signed_envelope),args.authority_public_key,args.authority_public_key_sha256)
    elif args.mode == 'inspect-publication':
        value=publication.inspect(backend,target)
    elif args.mode == 'inspect':
        value = op.inspect(backend, target)
    else:
        audit = op.audit_snapshot(policy, binding)
        if args.mode == 'prepare':
            value = op.prepare(backend, target, binding, policy,
                {'repository': policy['repository'], 'pullRequest': args.review_pr, 'headCommit': args.review_head}, audit)
        else:
            value = op.reconcile(backend, target, binding, policy, op.read(args.proposal), op.GitHub(), audit)
    emit(args.out, value)
    print(json.dumps({'kind': args.mode, 'resultFileSHA256': hashlib.sha256(args.out.read_bytes()).hexdigest(),
                      'reviewMarker': op.review_marker(value) if args.mode == 'prepare' else None,
                      'commandRetried': False, 'permissionRestored': False, 'domainAdmission': False}))
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (ValueError, KeyError, OSError, publication.subprocess.SubprocessError) as exc:
        raise SystemExit('BLOCKED: ' + str(exc))
