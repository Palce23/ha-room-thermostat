# Honeywell TCC seasons for Home Assistant

An independent project, not made or supported by Honeywell or Resideo.

The Total Connect Comfort International app holds only one schedule per room. If your system heats in winter and
cools in summer, you have to retype every room's schedule at each change of season.

This integration keeps **both a winter and a summer calendar** for every room in Home Assistant. When you change
season, it writes the right one into your Honeywell account for all rooms. Each room also gets holiday dates, an
Off mode, and a manual temperature until a time you choose.

[Install guide](#install-guide) · [How it works](#how-it-works) · [Use](#use) · [Dashboard](#dashboard)

## Install guide

### Before you start

- Home Assistant **2026.10 or newer**, using °C.
- [HACS](https://hacs.xyz/docs/use/), the add-on store this integration is downloaded from. Follow its own guide if
  you do not have it yet.
- The email and password of your Honeywell app. The full version, with the calendar saved in your Honeywell
  account, needs the European service: the **Total Connect Comfort International** app.
- Turn off automations that control the same thermostats.

### 1. Download it

1. In Home Assistant, open **HACS** > menu (three dots, top right) > **Custom repositories**.
2. Repository: `https://github.com/Palce23/ha-room-thermostat`. Type: **Integration**. Select **Add**.
3. Search for **Honeywell TCC seasons** in HACS, open it and select **Download**.
4. Restart Home Assistant: Settings > menu (three dots) > **Restart Home Assistant**.

### 2. Connect your Honeywell account

1. Settings > **Devices & services** > **Add integration** > search for **Honeywell TCC seasons**.
2. **Season**: choose what your heating/cooling switch is set to **now**. The schedule in your Honeywell account
   is copied with its exact temperatures into this season.
3. **Thermostats**: choose *Honeywell Total Connect Comfort / evohome (Europe)*.
4. Enter the **Email** and **Password** of your Honeywell app.
5. **Rooms**: choose **one** thermostat to begin with, and submit. Control starts straight away.

### 3. Check the first room

1. Open **Calendar** in the sidebar. The room's *Winter schedule* and *Summer schedule* should both show your
   Honeywell days and times.
2. On the room's device page, wait until **Honeywell calendar** says *Sent*. This takes a few minutes.
3. Open the Honeywell app and check that the room's schedule is right.
4. Set the room's **Mode** to *Off*, check the temperature in the Honeywell app (5 °C in winter, 35 °C in summer), and set it
   back to *Schedule*. If it stops short of 5 or 35 °C, the room's minimum or maximum is limited on the Honeywell side.

### 4. Add the other rooms

Settings > Devices & services > Honeywell TCC seasons > **Add room**. Give it a name and choose its thermostat.

### 5. Set up the other season

The calendar of the season you did not choose has the same days and times, but one temperature for every period
(24 °C in summer, 20 °C in winter). To use different ones, open each event and type its temperature as the title, such
as `24`. You only do this once.

### 6. Add the cards

Open a dashboard > **Edit** > **Add card** > **Honeywell TCC seasons**. Choose the room and a size. See
[Dashboard](#dashboard).

### Every time you flip the heating/cooling switch

Change **Season** in Home Assistant as well. It changes every room and sends the right calendars to Honeywell.

> [!WARNING]
> If Season says Summer while the system is heating, a room set to Off (35 °C) heats fully. If it says Winter
> while the system is cooling, Off (5 °C) cools fully.

### If something goes wrong

| What you see | What to do |
|---|---|
| Not in HACS, or not under **Add integration** | Check the repository type is *Integration*, restart Home Assistant, and reload the page |
| *Honeywell did not accept this email or password* | Try the same login in the Honeywell app |
| *Honeywell could not be reached* | Wait a few minutes and try again; too many sign-ins can also cause it |
| **Honeywell calendar** says *Problem* | It tries again every 5 minutes. Meanwhile Home Assistant controls the room. Select the sensor to see the reason, under Attributes |
| An event is refused | That day would have more than 6 temperature changes. Remove or join periods |
| The card is not in the list | Restart Home Assistant once, then reload the page or restart the app |

Still stuck? [Open an issue](https://github.com/Palce23/ha-room-thermostat/issues). Never post your password.

### Update

New versions appear under Settings > Updates. Install, then restart Home Assistant. To have this done for you, see
[Automatic updates](#automatic-updates).

### Remove

1. Set every room's **Mode** to *Schedule* and wait a minute, so that no room stays held at a fixed temperature.
2. Settings > Devices & services > Honeywell TCC seasons > menu (three dots) > **Delete**. This also deletes its
   calendars.
3. Remove it in HACS and restart Home Assistant.

The thermostats keep the last schedule that was sent. The original one is in
`/config/honeywell_tcc_seasons_backup/`.

### Other Honeywell services

- **US (Total Connect Comfort)**: choose *Honeywell Total Connect Comfort (US)* in step 2. This adds Home
  Assistant's own Honeywell integration, which keeps the login.
- **Lyric / Resideo** does not accept a plain login. Add the Honeywell Lyric integration first, then choose
  *Already in Home Assistant*.
- With both, the calendar cannot be copied from or saved to your account. Clear the schedule in the Honeywell app, or it will
  compete with the calendar in Home Assistant.

### Your Honeywell login

It is stored in your Home Assistant, like the logins of other integrations, and is sent only to Honeywell.
It is never part of this repository. Home Assistant asks again if Honeywell stops accepting it. To change it:
Honeywell TCC seasons page > menu (three dots) > **Reconfigure**.

For Europe, this starts Home Assistant's own evohome integration for you. If you already have `evohome:` in
`configuration.yaml`, that keeps working and is used instead, and you are not asked for a login.

## How it works

1. You keep each room's **winter** and **summer** calendars in Home Assistant.
2. When you change **Season**, the matching week is uploaded to your Honeywell account for every room, and
   read back to check that it arrived. Editing the current calendar uploads it again after about a minute.
3. The thermostats then follow it by themselves, also when Home Assistant is off.
4. For **Manual**, **Holiday** and **Off**, Home Assistant holds a fixed temperature, then returns the room to the calendar.
   The end of a Manual period is sent to Honeywell too, so it ends on time even if Home Assistant is off.

| Honeywell service | What happens |
|---|---|
| Total Connect Comfort / evohome (Europe) | Calendar is written to your account |
| Total Connect Comfort (US), Lyric, others | Not possible through Home Assistant: it sends each temperature change itself, so it must stay on |

The first time, the schedule already in your Honeywell account is **copied into both the winter and the summer
calendar**, and a backup is saved in `/config/honeywell_tcc_seasons_backup/`. The current season keeps your
exact temperatures. The other season gets the same days and times, with its own comfort and economy
temperatures, because winter temperatures would be far too cold for cooling. If your days use several different
temperatures, give the events of the other season their own numbers once. Calendars that already have events
are left alone.

**What triggers an upload:** editing the current season's calendar or temperatures (after about a minute, so that
several edits go together), and changing Season. Honeywell has room for one week only, so edits to the other
season are saved in Home Assistant and uploaded when you switch to it.

Honeywell stores one repeating week, with at most 6 temperature changes a day, in steps of 10 minutes and
0.5 °C. The calendars keep to the same limit as the Honeywell app: an event that would give a day a seventh change
is refused, with a message. Going back to the economy temperature after an event also counts as a change. Times are
rounded to fit. If an upload fails, Home Assistant controls that room directly until it is solved, so the wrong
season's schedule is not used. The room's **Honeywell calendar** sensor shows *Sent*, *Sending*, *Problem* or *Not supported*. Make changes in Home Assistant: schedule edits
in the Honeywell app are not copied back, and the next upload replaces them.

It is made for homes where **heating/cooling changeover is a manual electrical switch**. The thermostats
work the same way all year; only the calendar, the target temperatures and the look change with the season.

| Starting temperatures | Winter | Summer |
|---|---|---|
| During a calendar event | 20 °C | 24 °C |
| Outside events | 16 °C | 27 °C |
| Holiday | 12 °C | 30 °C |
| Off | 5 °C | 35 °C |

## Use

**Season** (`select.house_season`): one control for the whole house, Winter or Summer.

Each room gets:

- **Mode**: Schedule, Manual, Holiday or Off. Manual and Off win over the holiday calendar.
- **Manual**: holds the temperature you choose until the time you choose, instead of the calendar. Then the room goes
  back to what it was doing before. A time that has already passed today means tomorrow. To end it early, choose
  Schedule. In automations, use the action *Set manual temperature*.
- **Winter schedule** and **Summer schedule**: open Calendar in the sidebar and add events for the hours you
  want comfort temperature. Use *Repeat > Weekly* and pick the days. If the whole title is a number, such as
  `21.5`, that block uses that temperature. An empty calendar means the economy temperature all day.
  Each period can have its own temperature. For 24° until 10:00, 18° until 12:00, 24° until 18:00 and 16°
  until midnight, add four events titled `24`, `18`, `24` and `16`, each repeating weekly on the days you want.
- **Holidays**: add an event for the dates you are away. The room follows it by itself while Mode is Schedule.
- **Temperatures** for each season, on the room's device page.
- **Planned temperature**: what the room is aiming for now.
- **Undo manual changes**: off by default, so a change made on the thermostat lasts until the next change in
  the calendar. When on, it is put back within 30 minutes. Off mode is always put back.

Off sets a temperature; it does not cut power to the thermostat. Frost protection still depends on your
heating working.

## Dashboard

The room card comes with the integration, in three sizes. Orange with a flame is winter, blue with a snowflake
is summer, grey is Off.

| Size | Shows |
|---|---|
| Small | Room, mode, current and set temperature |
| Medium | The same, plus Schedule / Manual / Holiday / Off buttons, a Season icon (orange flame in winter, blue snowflake in summer) and when the current period ends |
| Large | The same, plus the week's calendar and whether it reached Honeywell |

![Small, medium and large cards in winter](images/winter.png)

![The same cards in summer](images/summer.png)

**Manual** turns the row of buttons into the temperature and end time. Set them and select the tick, or the cross to
cancel.

![Choosing a manual temperature](images/manual.png)

To add one: open a dashboard > **Edit** > **Add card** > **Honeywell TCC seasons**. Choose the room (its *Mode*
entity) and the size. If the card is not in the list after an update, reload the page or restart the app.
Season is one setting for the whole house, on whichever room's card you change it. After a button press, the set temperature takes about 10 seconds to catch up.

```yaml
type: custom:tcc-seasons-card
entity: select.bedroom_mode
size: large   # small, medium or large
```

## Automatic updates

New versions appear under Settings > Updates. To install them automatically, add this automation
(check the entity name in Developer tools > States). It restarts Home Assistant at 03:12 when there is an update.

```yaml
alias: Update Honeywell TCC seasons
triggers:
  - trigger: time
    at: "03:12:00"
conditions:
  - condition: state
    entity_id: update.honeywell_tcc_seasons_update
    state: "on"
actions:
  - action: update.install
    target:
      entity_id: update.honeywell_tcc_seasons_update
  - action: homeassistant.restart
mode: single
```
