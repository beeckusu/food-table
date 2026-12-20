#!/usr/bin/env python
"""
Back up the Pi to this PC over SSH: a full database dump plus any new or changed photos.

Runs on the PC (standard library only). Photos deleted on the Pi are kept here, so a mistake
or a failing SD card can't propagate into the backup.

Usage:
    python backup_from_pi.py [--dest DIR] [--keep N]
"""

import argparse
import subprocess
import sys
import tarfile
import threading
from datetime import datetime
from pathlib import Path

SSH = ['ssh', '-i', str(Path.home() / '.ssh' / 'id_ed25519_raspberrypi'), '-o', 'BatchMode=yes',
       '-o', 'ConnectTimeout=20', '-o', 'ServerAliveInterval=15', 'beeckusu@raspberrypi.local']
MEDIA = '/var/lib/food-table/media'
DUMP = ('cd ~/food-table && pg_dump -Fc --no-owner --no-acl '
        '-d "$(grep ^DATABASE_URL= .env | cut -d= -f2-)"')
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def log(message):
    print(f'{datetime.now():%Y-%m-%d %H:%M:%S} {message}', flush=True)


def backup_db(dest, keep):
    folder = dest / 'db'
    folder.mkdir(parents=True, exist_ok=True)
    final = folder / f'foodtable_{datetime.now():%Y%m%d_%H%M%S}.dump'
    partial = final.with_suffix('.partial')
    with open(partial, 'wb') as f:
        subprocess.run(SSH + [DUMP], stdout=f, stdin=subprocess.DEVNULL, check=True, creationflags=NO_WINDOW)
    with open(partial, 'rb') as f:
        if f.read(5) != b'PGDMP':
            raise RuntimeError('database dump is not valid')
    partial.rename(final)
    for old in sorted(folder.glob('foodtable_*.dump'))[:-keep]:
        old.unlink()
    log(f'database: {final.name} ({final.stat().st_size / 1e6:.1f} MB)')


def backup_media(dest):
    folder = dest / 'media'
    folder.mkdir(parents=True, exist_ok=True)
    listing = subprocess.run(SSH + [f"find {MEDIA} -type f -printf '%s\\t%P\\0'"], stdin=subprocess.DEVNULL,
                             capture_output=True, check=True, creationflags=NO_WINDOW).stdout.decode()
    remote = {name: int(size) for size, name in (e.split('\t', 1) for e in listing.split('\0') if e)}

    def missing():
        return [n for n, size in remote.items()
                if not (folder / n).is_file() or (folder / n).stat().st_size != size]

    wanted = missing()
    if wanted:
        proc = subprocess.Popen(SSH + [f'tar -C {MEDIA} --null -T - -cf -'], stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, creationflags=NO_WINDOW)

        def send_names():
            with proc.stdin:
                proc.stdin.write('\0'.join(wanted).encode())

        # Separate thread: tar starts replying before it has read every name
        threading.Thread(target=send_names, daemon=True).start()
        with tarfile.open(fileobj=proc.stdout, mode='r|') as tar:
            tar.extractall(folder, filter='data')
        proc.stdout.close()
        if proc.wait() != 0:
            raise RuntimeError('photo copy failed')
    if missing():
        raise RuntimeError(f'{len(missing())} photos did not copy correctly')
    log(f'photos: {len(wanted)} copied, {len(remote)} on the Pi')


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--dest', type=Path, default=Path.home() / 'FoodTableBackups')
    p.add_argument('--keep', type=int, default=60, help='database dumps to keep')
    args = p.parse_args()
    if args.keep < 1:
        p.error('--keep must be at least 1')
    args.dest.mkdir(parents=True, exist_ok=True)
    if sys.stdout is None or not sys.stdout.isatty():
        # Scheduled runs have no console
        sys.stdout = sys.stderr = open(args.dest / 'backup.log', 'a', encoding='utf-8')

    failed = False
    for step in (lambda: backup_db(args.dest, args.keep), lambda: backup_media(args.dest)):
        try:
            step()
        except Exception as e:
            log(f'[ERROR] {e}')
            failed = True
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
