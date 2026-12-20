# Hosting Food Table on the Raspberry Pi

Replaces Render (web), Neon (Postgres) and Cloudflare R2 (photos).

```
Internet ──HTTPS──> Tailscale Funnel ──> nginx 127.0.0.1:8080 ─┬─> /media/  photos on disk
                                                               └─> gunicorn 127.0.0.1:8000 ──> Postgres 16 (localhost)
PC ──SSH, daily──> database dump + new photos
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

The Pi runs from an SD card, so the PC copy is the safety net. Windows Task Scheduler runs an installed
copy of `backup_from_pi.py` daily ("Food Table Pi backup"), writing to `C:\Users\<you>\FoodTableBackups`.
Check `backup.log` there. The last 60 dumps are kept; photos are never deleted from the backup.
After editing the script, copy it to that folder again.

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
