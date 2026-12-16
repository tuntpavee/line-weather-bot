# Family Morning Weather Bot (LINE)

Every morning at about 6:00 (Bangkok time), the bot posts two messages to your family LINE group:

1. **A weather card in Thai** showing: current conditions, low and high temperature, feels-like temperature, chance of rain (% and mm), an IQAir-style colour-coded air quality box (US AQI + PM2.5), UV index, humidity, sunrise and sunset. It also adds tips such as ☂️ bring an umbrella, 😷 wear a mask or 🧴 wear sunscreen, plus a button that opens a live rain radar.
2. **A rain radar map** centred on Lat Phrao, Bang Kapi, with a 50 km ring.

It runs for free on GitHub Actions, so you don't need a server or a computer left switched on. The weather data needs no API keys: it comes from Open-Meteo (forecast and PM2.5) and RainViewer (radar), with map tiles from OpenStreetMap.

```
bot.py            fetch data, build the LINE message, push it
radar.py          draw the radar map image
get_group_id.py   one-time helper to find the family group's ID
.github/workflows/daily-weather.yml   the 6 AM schedule
```

---

## Step 1: Create the LINE bot

1. In the LINE Developers console, open your provider → **Create a Messaging API channel** → **Create a LINE Official Account**. Messaging API channels can no longer be created directly in the console.
2. Fill in the form. The account name and icon are what your family sees, e.g. "อากาศวันนี้". Then open the account in **LINE Official Account Manager** → **Settings → Messaging API** → **Enable Messaging API** → choose the same provider.
3. Still in LINE Official Account Manager → **Settings → Response settings**:
   - Turn **Allow bot to join group chats** on (it's under *Account settings* on some versions)
   - Turn **Auto-response messages** and **Greeting message** off
   - Turn **Webhooks** on
4. Back in the Developers console, open your channel:
   - **Basic settings** → copy the **Channel secret**
   - **Messaging API** → **Channel access token (long-lived)** → click **Issue** and copy it
5. On a computer with Python 3.10 or later, in this folder:
   ```bash
   cp .env.example .env
   pip install -r requirements.txt
   ```
   Put the secret and the token into `.env`. Never share this file or commit it to git.

## Step 2: Get the family group ID

LINE doesn't show group IDs in the app, so this helper catches it for you.

1. Run `python get_group_id.py`
2. In a second terminal, open a public tunnel to it. Install `cloudflared` first: `brew install cloudflared`
   ```bash
   cloudflared tunnel --url http://localhost:8000
   ```
   Copy the `https://….trycloudflare.com` address it prints.
3. Developers console → **Messaging API** → **Webhook URL**: paste the address → **Update** → turn **Use webhook** on.
4. In LINE, **invite the bot to your family group**. It says hello, and the first terminal prints `✅ GROUP ID: C…`.
5. Copy that ID into `.env` as `LINE_GROUP_ID`, then stop both terminals with Ctrl+C. The bot doesn't need the webhook after this, so you can turn **Use webhook** off again.

**Test it now:**
```bash
python bot.py build
```
This writes `out/payload.json`, plus the radar map image to look at. To preview the card, paste `out/flex-card.json` into https://developers.line.biz/flex-simulator/.

To send a real message to the group without the map:
```bash
python bot.py send
```

> Tip: to test without disturbing the family, set `LINE_GROUP_ID` to **your own user ID**. You'll find it under *Basic settings → Your user ID* in the console.

## Step 3: Make it run every morning (GitHub)

1. Create a **public** GitHub repository and push this folder to it. It must be public so LINE can load the radar image. Your token stays private in Secrets, and `.env` is git-ignored.
2. Go to repository **Settings → Secrets and variables → Actions → New repository secret** and add:
   - `LINE_CHANNEL_ACCESS_TOKEN`
   - `LINE_GROUP_ID`
3. **Actions** tab → enable workflows → **Daily weather to LINE** → **Run workflow** to test it once.

After that, it runs every day at 05:40 Bangkok time and usually lands around 6:00. GitHub's free scheduler sometimes starts runs late or skips them, so there are backup runs at 06:05, 06:30 and 07:00. Whichever run gets through first sends the report and saves a `sent/<date>` marker on the `radar-images` branch; the later runs see it and stop, so the family gets one message a day. Manual **Run workflow** clicks always send. To change the times, edit the `cron` lines in `.github/workflows/daily-weather.yml`. They use UTC, which is Bangkok time minus 7 hours.

The radar images are saved to a separate `radar-images` branch, which keeps about 2 weeks of images and deletes older ones.

### Step 4: On-time trigger (cron-job.org)

GitHub's own timer is "best effort", so an outside timer starts the run at 05:55. GitHub's schedule stays on as a backup, and the once-a-day marker stops duplicates.

1. **Create a GitHub access key** that can only start runs in this repository. Go to https://github.com/settings/personal-access-tokens/new:
   - **Token name:** `cron-job weather bot`
   - **Expiration:** the longest available. Add a calendar reminder to renew it.
   - **Repository access:** *Only select repositories* → `line-weather-bot`
   - **Permissions → Repository permissions → Actions:** *Read and write*. Leave everything else as it is.
   - **Generate token** and copy it.
2. **Create a free account** at https://cron-job.org, then **Create cronjob**:
   - **URL:** `https://api.github.com/repos/tuntpavee/line-weather-bot/actions/workflows/daily-weather.yml/dispatches`
   - **Schedule:** custom, every day at **05:55**, time zone **Asia/Bangkok**
   - **Advanced:**
     - **Request method:** `POST`
     - **Headers:**
       - `Authorization: Bearer <your token>`
       - `Accept: application/vnd.github+json`
       - `X-GitHub-Api-Version: 2022-11-28`
       - `Content-Type: application/json`
     - **Request body:** `{"ref":"main","inputs":{"automatic":"true"}}`
   - **Notifications:** turn on *notify on failure*
3. **Test run** in cron-job.org should get the response **204**. If today's report has already gone out, that run just logs "already sent" and sends nothing.

### Optional settings (Settings → Variables → Actions)
| Variable | Default |
|---|---|
| `LOCATION_NAME` | ลาดพร้าว · บางกะปิ |
| `LATITUDE` / `LONGITUDE` | 13.7800 / 100.6350 (Lat Phrao Rd, Khlong Chan, Bang Kapi) |
| `LANGUAGE` | `th` (or `en`) |

---

## Good to know
- **Message quota.** LINE's free plan in Thailand includes 300 messages a month. A push to a group counts once per member, so one message a day suits a group of up to about 9 people. The weather card and the map count as one send. Check your usage in LINE Official Account Manager → *Insight*.
- **GitHub pauses schedules** in repositories with no activity for 60 days. If the messages stop, open the Actions tab and re-enable the workflow.
- **If anything fails** (e.g. the radar is down), the weather card still goes out without the map. A failed run shows a red ❌ in the Actions tab and GitHub emails you.
- **Air quality colours** match IQAir: the US AQI number (EPA 2024 formula from PM2.5), coloured green ≤50 good, yellow ≤100 moderate, orange ≤150 unhealthy for sensitive groups, red ≤200 unhealthy, purple ≤300 very unhealthy, maroon above 300 hazardous. PM2.5 comes from the CAMS model, so it can differ slightly from the nearest station.
- **Radar** comes from RainViewer's free tier, which goes up to zoom level 7, so the map shows the central region, about 650 km across.
