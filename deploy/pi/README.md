# Hosting Food Table on the Raspberry Pi

```
Internet ──HTTPS──> Tailscale Funnel ──> nginx 127.0.0.1:8080 ─┬─> /media/  photos on disk
                                                               └─> gunicorn 127.0.0.1:8000 ──> Postgres 16 (localhost)
PC ──SSH, weekly──> back up, publish local content, back up again
```

No router ports are opened. Postgres, gunicorn and nginx listen on localhost only.

| File | Purpose |
|---|---|
| `setup.sh` | Provision the Pi (Postgres, nginx, Tailscale, venv, pm2). Re-runnable. |
| `nginx.conf` | Serves photos and proxies everything else to gunicorn. |
| `ecosystem.config.js` | pm2 definitions for the web app and, if its command exists, the Discord bot. |
| `post-receive` | Git hook on the Pi that runs `deploy.sh` when `main` is pushed. |
| `deploy.sh` | Pull `origin/main`, install, collectstatic, dump the DB, migrate, reload. |
| `backup_from_pi.py` | Runs on the PC: pulls a database dump and new photos. |
| `weekly_publish.py` | Runs on the PC every week: backup, publish, backup. Reports the result on Discord. |
| `env.example` | Template for the Pi's `.env`. |

## Provision

```bash
git clone https://github.com/beeckusu/food-table.git ~/food-table
bash ~/food-table/deploy/pi/setup.sh     # first run: creates the DB role and .env
nano ~/food-table/.env
bash ~/food-table/deploy/pi/setup.sh     # second run: migrate and start
sudo tailscale up --hostname=food-table
sudo tailscale funnel --bg 8080          # survives reboots
```

Put the `https://food-table.<tailnet>.ts.net` hostname in `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS`,
then `pm2 restart food-table-web`. If the Google Maps key is restricted by website, add it there too.

## Deploy

`git push` on `main` from the PC sends the code to GitHub and then to the Pi, which deploys it and prints
the result in the terminal. Other branches don't deploy. If the Pi was unreachable, the GitHub push still
goes through; run `git push` again when it's back. Merging on GitHub doesn't deploy by itself: pull, then push.

One-time setup in the PC's checkout:

```bash
git config core.sshCommand 'ssh -i ~/.ssh/id_ed25519_raspberrypi'
git remote set-url --push origin https://github.com/beeckusu/food-table.git
git remote set-url --add --push origin ssh://beeckusu@raspberrypi.local/home/beeckusu/food-table.git
```

To deploy by hand (always deploys what's on GitHub):

```bash
ssh -i ~/.ssh/id_ed25519_raspberrypi beeckusu@raspberrypi.local "bash ~/food-table/deploy/pi/deploy.sh"
```

Each deploy and content sync first saves a dump in `~/food-table-predeploy` on the Pi (last 10 kept).
Logs: `pm2 logs food-table-web`.

## Publish local content

`python sync_to_pi.py` on the PC replaces the live content with the local database's and sends new
photos. It shows a comparison and asks first; `--dry-run` only compares. The live site may stall for
about a minute while it loads. If there are new migrations, deploy first.

## Backups

The Pi runs from an SD card, so the PC copy is the safety net. On Sundays at 8 PM, Windows Task Scheduler
("Food Table Pi backup") runs `weekly_publish.py`: it backs up the Pi, publishes local content with
`sync_to_pi.py --auto`, and backs up again. Docker Desktop must be open for the publish.

The publish is skipped if the backup fails, the local database isn't running, migrations differ, or the live
content changed since the last publish. The result is sent to Discord through Abigail either way
(`~/repos/abigail`). If the live site changed, copy over what you need, then run `python sync_to_pi.py`.

Both scripts run as installed copies in `C:\Users\<you>\FoodTableBackups`, next to the backups and
`backup.log`; copy them there again after editing. The last 60 dumps are kept; photos are never deleted
from the backup.

Restore:

```bash
# From the PC
scp -i ~/.ssh/id_ed25519_raspberrypi ~/FoodTableBackups/db/<file>.dump beeckusu@raspberrypi.local:/tmp/restore.dump
scp -r -i ~/.ssh/id_ed25519_raspberrypi ~/FoodTableBackups/media/. beeckusu@raspberrypi.local:/var/lib/food-table/media/
# On the Pi
pm2 stop food-table-web
pg_restore --clean --if-exists --no-owner --no-acl -d "$(grep ^DATABASE_URL= ~/food-table/.env | cut -d= -f2-)" /tmp/restore.dump
pm2 start food-table-web
```

`pg_restore` reports "must be owner of extension" for `pg_trgm` and `unaccent`; those are harmless.
