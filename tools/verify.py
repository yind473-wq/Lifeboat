#!/usr/bin/env python3
"""Verify a Lifeboat v1 bundle; optionally run a fixed offline Docker profile."""
import argparse
import hashlib
import json
import re
import shutil
import stat
import subprocess
import tempfile
import uuid
import zlib
import zipfile
from pathlib import Path

MAX_ARCHIVE = 160 * 1024**2
MAX_CONTENT = 150 * 1024**2
MAX_META = 8 * 1024**2
MAX_FILES = 5000
PROFILES = {
    'python-compile': 'python -I -m compileall -q -f .',
    'python-test': "python -I -c 'import unittest,sys; s=unittest.defaultTestLoader.discover(\".\"); n=s.countTestCases(); r=unittest.TextTestRunner(verbosity=2).run(s); sys.exit(0 if n and r.wasSuccessful() else 1)'",
    'node-build': 'npm --offline --ignore-scripts run build',
    'node-test': 'npm --offline --ignore-scripts test',
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def safe_path(path):
    require(isinstance(path, str) and path and len(path.encode('utf-8')) <= 4096 and not path.startswith('\ufeff'),
            'invalid path')
    require(not any(c in path for c in '\\:') and not any(ord(c) < 32 for c in path),
            'unsafe path')
    parts = path.split('/')
    require(all(p not in ('', '.', '..') for p in parts), 'unsafe path')
    return path


def unique_json(pairs):
    obj = {}
    for k, v in pairs:
        require(k not in obj, 'duplicate JSON key')
        obj[k] = v
    return obj


def check_paths(paths):
    """Check full paths and directory prefixes for portable collisions."""
    all_paths, files = {}, set()
    for path in paths:
        safe_path(path)
        parts = path.split('/')
        for i in range(1, len(parts) + 1):
            prefix = '/'.join(parts[:i])
            key = prefix.upper().lower()
            is_file = i == len(parts)
            require(key not in all_paths or all_paths[key] == prefix,
                    'case-conflicting path')
            require(key not in files and (not is_file or key not in all_paths),
                    'duplicate or file/directory conflict')
            all_paths[key] = prefix
            if is_file:
                files.add(key)


def reject_constant(value):
    raise ValueError('non-JSON constant')


def inspect_bundle(archive, dest):
    require(archive.stat().st_size <= MAX_ARCHIVE, 'archive too large')
    with zipfile.ZipFile(archive) as z:
        infos = z.infolist()
        require(len(infos) <= MAX_FILES + 1, 'too many entries')
        names = {}
        folded = set()
        for i in infos:
            name = safe_path(i.orig_filename)
            mode = stat.S_IFMT(i.external_attr >> 16)
            require(not i.is_dir() and mode in (0, stat.S_IFREG), 'non-regular entry')
            require(not i.flag_bits & 1 and i.compress_type in (0, 8), 'unsupported ZIP entry')
            require(name.casefold() not in folded, 'duplicate or case-conflicting entry')
            folded.add(name.casefold())
            names[name] = i
        check_paths(names)
        require('lifeboat.json' in names, 'manifest missing')
        require(names['lifeboat.json'].file_size <= MAX_META, 'manifest too large')
        require(sum(i.file_size for n, i in names.items() if n != 'lifeboat.json') <= MAX_CONTENT,
                'content too large')
        manifest = json.loads(z.read('lifeboat.json').decode('utf-8'), object_pairs_hook=unique_json, parse_constant=reject_constant)
        require(isinstance(manifest, dict) and manifest.get('schema') == 'lifeboat.bundle.v1',
                'unsupported manifest')
        require('name' not in manifest or isinstance(manifest['name'], str), 'invalid name')
        rows = manifest.get('files')
        require(isinstance(rows, list) and len(rows) <= MAX_FILES and isinstance(manifest.get('omitted'), list),
                'invalid manifest lists')
        expected = {'lifeboat.json'}
        for row in rows:
            require(isinstance(row, dict), 'invalid manifest row')
            path = safe_path(row.get('path'))
            key = 'project/' + path
            size, digest = row.get('bytes'), row.get('sha256')
            require(key not in expected and key in names, 'missing or duplicate payload')
            require(type(size) is int and size >= 0 and size == names[key].file_size and
                    isinstance(digest, str) and re.fullmatch('[0-9a-f]{64}', digest), 'invalid size or hash')
            expected.add(key)
        require(set(names) == expected, 'undeclared payload')
        # Reject file/directory conflicts before writing any project files.
        for key in expected - {'lifeboat.json'}:
            parts = key.casefold().split('/')
            require(not any('/'.join(parts[:i]) in folded for i in range(1, len(parts))),
                    'file/directory conflict')
        for row in rows:
            path = row['path']
            data = z.read('project/' + path)
            require(len(data) == row['bytes'] and hashlib.sha256(data).hexdigest() == row['sha256'],
                    'SHA-256 mismatch: ' + path)
            target = dest / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            target.chmod(0o644)
        return {'files': len(rows), 'omitted': len(manifest['omitted']),
                'sensitive_files_included': manifest.get('sensitiveFilesIncluded') is not False}


def docker_args(source, image, profile, name):
    require(re.fullmatch(r'(?:[a-zA-Z0-9._:/-]+@)?sha256:[0-9a-f]{64}', image) is not None,
            'use a local image ID or repository@sha256:digest')
    require(',' not in str(source), 'unsupported workspace path')
    return ['docker', 'run', '--rm', '--name', name, '--pull=never', '--network=none',
            '--read-only', '--cap-drop=ALL', '--security-opt=no-new-privileges',
            '--pids-limit=128', '--memory=512m', '--cpus=1', '--user=65534:65534',
            '--tmpfs', '/work:rw,exec,nosuid,nodev,mode=1777,size=256m',
            '--tmpfs', '/tmp:rw,nosuid,nodev,mode=1777,size=64m',
            '--mount', f'type=bind,src={source},dst=/input,readonly',
            '--workdir=/work', '--env=HOME=/tmp', '--env=npm_config_cache=/tmp/npm',
            '--entrypoint=/bin/sh', image, '-c', 'cp -R /input/. /work/ && ' + PROFILES[profile]]


def execute(source, image, profile, timeout):
    name = 'lifeboat-' + uuid.uuid4().hex
    args = docker_args(source, image, profile, name)
    if not shutil.which('docker'):
        return {'status': 'blocked', 'reason': 'Docker CLI not available'}
    try:
        # No inherited project environment, host credentials, Docker socket or network.
        # Logs are intentionally not persisted; project output may contain secrets.
        p = subprocess.run(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeout)
        return {'status': 'passed' if p.returncode == 0 else ('blocked' if p.returncode in (125, 126, 127) else 'failed'),
                'exit_code': p.returncode}
    except subprocess.TimeoutExpired:
        return {'status': 'timeout'}
    except OSError as exc:
        return {'status': 'blocked', 'reason': type(exc).__name__}
    finally:
        try:
            subprocess.run(['docker', 'rm', '-f', name], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            pass


def verify(archive, profile=None, image=None, timeout=120):
    report = {'schema': 'lifeboat.verification.v1', 'integrity': {'status': 'not-run'},
              'execution': {'status': 'not-run'}, 'authenticity': 'not-established'}
    try:
        with tempfile.TemporaryDirectory(prefix='lifeboat-') as temp:
            source = Path(temp) / 'project'
            source.mkdir(mode=0o755)
            info = inspect_bundle(Path(archive), source)
            report['integrity'] = {'status': 'passed', **info}
            if profile:
                report['execution'] = {'profile': profile, 'image': image, 'status': 'blocked'}
                if profile == 'python-compile' and not any(source.rglob('*.py')):
                    report['execution']['reason'] = 'no Python source files'
                elif info['sensitive_files_included']:
                    report['execution']['reason'] = 'bundle did not explicitly exclude suspected sensitive files'
                else:
                    report['execution'].update(execute(source, image or '', profile, timeout))
    except (ValueError, OSError, RuntimeError, zipfile.BadZipFile, NotImplementedError, EOFError, zlib.error, RecursionError) as exc:
        if report['integrity']['status'] != 'passed':
            report['integrity'] = {'status': 'failed', 'reason': str(exc)}
        else:
            report['execution']['reason'] = str(exc)
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('bundle', type=Path)
    p.add_argument('--execute', choices=PROFILES, help='opt in to running untrusted project code; use a disposable Docker host')
    p.add_argument('--image', help='preloaded image ID or digest, no automatic pull')
    p.add_argument('--timeout', type=int, default=120)
    a = p.parse_args()
    if bool(a.execute) != bool(a.image) or not 1 <= a.timeout <= 600:
        p.error('--execute and --image must be paired; timeout must be 1–600 seconds')
    r = verify(a.bundle, a.execute, a.image, a.timeout)
    print(json.dumps(r, ensure_ascii=True, indent=2))
    return 0 if r['integrity']['status'] == 'passed' and r['execution']['status'] in ('not-run', 'passed') else 1


if __name__ == '__main__':
    raise SystemExit(main())
