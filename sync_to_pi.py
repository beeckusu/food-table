#!/usr/bin/env python
"""
Publish local content and photos to the live site on the Raspberry Pi, over SSH.

REPLACES all content on the Pi with the local database's content; anything added only on the
live site is lost. User accounts are not touched. The Pi's database is dumped first
(~/food-table-predeploy on the Pi), and the replacement is a single transaction, so a failed
sync leaves the live site as it was. Photos are only ever added.

The Pi must be running the same migrations as the local database (deploy first).

Usage:
    python sync_to_pi.py              # Photos and database
    python sync_to_pi.py --db-only    # Database only
    python sync_to_pi.py --media-only # Photos only
    python sync_to_pi.py --dry-run    # Show what would change
    python sync_to_pi.py --yes        # Don't ask for confirmation
"""

import argparse
import json
import os
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
MEDIA_DIR = BASE_DIR / 'media'
PI_MEDIA = '/var/lib/food-table/media'
SSH = ['ssh', '-i', str(Path.home() / '.ssh' / 'id_ed25519_raspberrypi'), '-o', 'BatchMode=yes',
       '-o', 'ConnectTimeout=20', '-o', 'ServerAliveInterval=15', 'beeckusu@raspberrypi.local']

DJANGO_SETUP = """\
import json, os, sys
os.environ['DJANGO_SETTINGS_MODULE'] = 'config.settings'
sys.path.insert(0, os.getcwd())
import django
django.setup()
from django.apps import apps
models = apps.get_app_config('content').get_models(include_auto_created=True)
"""

COUNT_SCRIPT = DJANGO_SETUP + """\
print(json.dumps({m._meta.db_table: m._base_manager.count() for m in models}))
"""

# TRUNCATE without CASCADE: refuses to run if a table outside `content` ever points into it
LOAD_SCRIPT = DJANGO_SETUP + """\
from django.core.management import call_command
from django.db import connection, transaction
tables = ', '.join(connection.ops.quote_name(m._meta.db_table) for m in models)
with transaction.atomic():
    with connection.cursor() as cursor:
        cursor.execute(f'TRUNCATE {tables}')
    call_command('loaddata', DUMP_PATH)
"""


def ssh(command, **kwargs):
    if 'input' not in kwargs:
        kwargs.setdefault('stdin', subprocess.DEVNULL)
    return subprocess.run(SSH + [command], check=True, **kwargs)


def pi_python(script, **kwargs):
    return ssh('cd ~/food-table && venv/bin/python -', input=script.encode(), **kwargs)


def local_env():
    # An empty DATABASE_URL makes settings.py use the local DB_* values
    return {**os.environ, 'DATABASE_URL': '', 'PYTHONUTF8': '1'}


def compare_counts():
    local = json.loads(subprocess.run([sys.executable, '-c', COUNT_SCRIPT], cwd=BASE_DIR, env=local_env(),
                                      stdout=subprocess.PIPE, check=True).stdout)
    pi = json.loads(pi_python(COUNT_SCRIPT, stdout=subprocess.PIPE).stdout)
    print(f"  {'table':<45}{'local':>8}{'Pi now':>8}")
    for table in sorted(local.keys() | pi.keys()):
        mine, theirs = local.get(table, 0), pi.get(table, 0)
        note = '  <- Pi has more; the extra rows will be lost' if theirs > mine else ''
        if mine or theirs:
            print(f'  {table:<45}{mine:>8}{theirs:>8}{note}')


def sync_db():
    with tempfile.TemporaryDirectory() as tmp:
        dump = Path(tmp) / 'content.json'
        subprocess.run([sys.executable, 'manage.py', 'dumpdata', 'content', '--natural-foreign',
                        '--natural-primary', '--output', str(dump)], cwd=BASE_DIR, env=local_env(), check=True)
        print(f'  Sending {dump.stat().st_size / 1e6:.1f} MB...')
        with open(dump, 'rb') as f:
            remote = ssh('umask 077; f=$(mktemp --suffix=.json); cat > "$f"; echo "$f"', stdin=f,
                         stdout=subprocess.PIPE).stdout.decode().strip()
    try:
        ssh('umask 077; mkdir -p ~/food-table-predeploy && cd ~/food-table && pg_dump -Fc --no-owner --no-acl '
            '-d "$(grep ^DATABASE_URL= .env | cut -d= -f2-)" '
            '-f ~/food-table-predeploy/$(date -u +%Y%m%d_%H%M%S).dump '
            '&& ls -1t ~/food-table-predeploy/*.dump | tail -n +11 | xargs -r rm --')
        print('  Replacing content on the Pi...')
        pi_python(LOAD_SCRIPT.replace('DUMP_PATH', repr(remote)))
    finally:
        ssh(f"rm -f '{remote}'")


def missing_media():
    if not MEDIA_DIR.exists():
        return []
    listing = ssh(f"find {PI_MEDIA} -type f -printf '%s\\t%P\\0'", stdout=subprocess.PIPE).stdout.decode()
    on_pi = {name: int(size) for size, name in (e.split('\t', 1) for e in listing.split('\0') if e)}
    local = {p.relative_to(MEDIA_DIR).as_posix(): p.stat().st_size for p in MEDIA_DIR.rglob('*') if p.is_file()}
    return [name for name, size in local.items() if on_pi.get(name) != size]


def send_media(names):
    proc = subprocess.Popen(SSH + [f'umask 022; tar -C {PI_MEDIA} -xf -'], stdin=subprocess.PIPE)
    with proc.stdin, tarfile.open(fileobj=proc.stdin, mode='w|') as tar:
        for name in names:
            info = tar.gettarinfo(str(MEDIA_DIR / name), arcname=name)
            info.mode = 0o644  # nginx must be able to read it
            with open(MEDIA_DIR / name, 'rb') as f:
                tar.addfile(info, f)
    if proc.wait() != 0:
        raise RuntimeError('sending photos failed')


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    only = p.add_mutually_exclusive_group()
    only.add_argument('--db-only', action='store_true')
    only.add_argument('--media-only', action='store_true')
    p.add_argument('--dry-run', action='store_true')
    p.add_argument('--yes', action='store_true', help='skip the confirmation')
    args = p.parse_args()

    names = [] if args.db_only else missing_media()
    if not args.db_only:
        print(f'Photos to send: {len(names)}')
    if not args.media_only:
        print('Database: the Pi\'s content will be replaced with your local content')
        compare_counts()
    if args.dry_run:
        print('Dry run: nothing changed.')
        return
    if not args.media_only and not args.yes and input('Replace the live content? [y/N] ').strip().lower() != 'y':
        sys.exit('Cancelled; nothing changed.')

    # Photos first, so content never points at a photo that isn't there yet
    if names:
        send_media(names)
    if not args.media_only:
        sync_db()
    print('[OK] Sync complete')


if __name__ == '__main__':
    main()
