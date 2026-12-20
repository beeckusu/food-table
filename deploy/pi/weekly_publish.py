#!/usr/bin/env python
"""
Weekly job on the PC: back up the Pi, publish local content to it, then back it up again.

Publishing is skipped if the first backup fails or sync_to_pi.py --auto finds it isn't clearly safe.
The result is sent to Discord through Abigail (~/repos/abigail) and logged.

Windows Task Scheduler runs an installed copy from ~/FoodTableBackups, next to backup_from_pi.py, so
it still runs and reports problems whatever branch the repo is on.
"""

import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = Path.home() / 'repos' / 'Food Table'
ABIGAIL = Path.home() / 'repos' / 'abigail' / 'abigail.py'
LOG = HERE / 'backup.log'
EXIT_SKIPPED = 3  # sync_to_pi.py --auto


def log(message):
    with open(LOG, 'a', encoding='utf-8') as f:
        f.write(f'{datetime.now():%Y-%m-%d %H:%M:%S} {message}\n')


def run(args, cwd, timeout):
    """Exit code and output. Never raises, so every problem ends up reported."""
    try:
        r = subprocess.run([str(a) for a in args], cwd=cwd, timeout=timeout, stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        return r.returncode, r.stdout.decode(errors='replace').strip()
    except Exception as e:
        return 1, f'{type(e).__name__}: {e}'


# The scheduled task uses pythonw.exe; children need the console version
PYTHON = Path(sys.executable).with_name('python.exe') if sys.platform == 'win32' else Path(sys.executable)


def notify(message):
    log(message)
    code, output = run([PYTHON, ABIGAIL, 'send', message, '--from', 'Food Table'], HERE, 300)
    if code != 0:
        log(f"[ERROR] Abigail couldn't send that: {output}")


def backup():
    code, output = run([PYTHON, HERE / 'backup_from_pi.py'], HERE, 2 * 3600)
    if code != 0 and output:
        log(output)
    return code == 0


def publish():
    python = REPO / 'venv' / 'Scripts' / 'python.exe'
    return run([python, REPO / 'sync_to_pi.py', '--auto'], REPO, 3600)


def summary(output):
    """What changed, from sync_to_pi.py's photo count and its local/Pi row comparison."""
    lines = []
    for table, name in (('review', 'Reviews'), ('restaurant', 'Restaurants'), ('encyclopedia', 'Encyclopedia entries')):
        m = re.search(rf'^\s*content_{table}\s+(\d+)\s+(\d+)', output, re.MULTILINE)
        if m and m[1] != m[2]:
            lines.append(f'- {name}: {m[2]} -> {m[1]}')
    m = re.search(r'^Photos to send: (\d+)', output, re.MULTILINE)
    if m and m[1] != '0':
        lines.append(f'- Photos sent: {m[1]}')
    return '\n'.join(lines) or 'No new reviews, restaurants, entries or photos; any edits are included.'


def main():
    if not backup():
        notify(f'Weekly backup failed, so I skipped publishing. Is the Pi on? Details: {LOG}')
        return 1
    code, output = publish()
    if code == EXIT_SKIPPED:
        notify(f'Skipped the weekly publish; the live site is unchanged and backed up.\n{output}')
        return 0
    if code != 0:
        notify(f'The weekly publish failed. Details: {LOG}\n{output[-500:]}')
        log(output)
        return 1
    if not backup():
        notify(f'Published local content to the live site, but the backup afterwards failed. Details: {LOG}\n{summary(output)}')
        return 1
    notify(f'Published local content to the live site and backed it up.\n{summary(output)}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
