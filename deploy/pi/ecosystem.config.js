// pm2 process definitions for Food Table on the Pi (alongside royal-raid).
//   pm2 startOrReload deploy/pi/ecosystem.config.js && pm2 save
const fs = require('fs');
const path = require('path');

const root = path.resolve(__dirname, '..', '..');
const venvBin = path.join(root, 'venv', 'bin');

const apps = [
  {
    name: 'food-table-web',
    cwd: root,
    script: path.join(venvBin, 'gunicorn'),
    // Bound to localhost only: nginx (fed by Tailscale Funnel) is the sole way in (see BEHIND_HTTPS_PROXY in settings).
    args: 'config.wsgi:application --bind 127.0.0.1:8000 --workers 2 --timeout 120 --access-logfile -',
    interpreter: 'none',
    max_memory_restart: '400M',
  },
];

// The bot's command module isn't committed yet; skip it rather than crash-loop.
if (fs.existsSync(path.join(root, 'content', 'management', 'commands', 'discord_bot.py'))) {
  apps.push({
    name: 'food-table-bot',
    cwd: root,
    script: path.join(venvBin, 'python'),
    args: 'manage.py discord_bot',
    interpreter: 'none',
    max_memory_restart: '250M',
  });
}

module.exports = { apps };
