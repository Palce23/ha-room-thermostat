# Honeywell TCC seasons for Home Assistant

An independent project, not made or supported by Honeywell or Resideo.

Keep a winter and a summer calendar for every room, and have the right one written into your Honeywell
account when you change season, instead of typing the schedules in again every year. Each room also gets
holiday dates and an Off mode.

## How it works

1. You keep each room's **winter** and **summer** calendars in Home Assistant.
2. When you change **Season**, the matching week is uploaded to your Honeywell account for every room, and
   read back to check that it arrived. Editing the current calendar uploads it again after about a minute.
3. The thermostats then follow it by themselves, also when Home Assistant is off.
4. For **Holiday** and **Off**, Home Assistant holds a fixed temperature, then returns the room to the calendar.

| Honeywell service | What happens |
|---|---|
| Total Connect Comfort / evohome (Europe) | Calendar is written to your account |
| Total Connect Comfort (US), Lyric, others | Not possible through Home Assistant: it sends each temperature change itself, so it must stay on |

The first time, the schedule already in your Honeywell account is **copied into both the winter and the summer
calendar**, and a backup is saved in `/config/honeywell_tcc_seasons_backup/`. The current season keeps your
exact temperatures. The other season gets the same days and times, with its own comfort and economy
temperatures, because winter temperatures would be far too cold for cooling. Calendars that already have events
are left alone.

**What triggers an upload:** editing the current season's calendar or temperatures (after about a minute, so that
several edits go together), and changing Season. Honeywell has room for one week only, so edits to the other
season are saved in Home Assistant and uploaded when you switch to it.

Honeywell stores one repeating week, with at most 6 changes a day, in steps of 10 minutes and 0.5 °C. Times
are rounded to fit. If a day has more changes, or an upload fails, Home Assistant controls that room
directly until it is solved, so the wrong season's schedule is not used. The room's **Honeywell calendar**
sensor shows *Sent*, *Sending*, *Problem* or *Not supported*. Make changes in Home Assistant: schedule edits
in the Honeywell app are not copied back, and the next upload replaces them.

It is made for homes where **heating/cooling changeover is a manual electrical switch**. The thermostats
work the same way all year; only the calendar, the target temperatures and the look change with the season.

| Starting temperatures | Winter | Summer |
|---|---|---|
| During a calendar event | 20 °C | 24 °C |
| Outside events | 16 °C | 27 °C |
| Holiday | 12 °C | 30 °C |
| Off | 5 °C | 35 °C |

> [!WARNING]
> **Change Season in Home Assistant whenever you flip the heating/cooling switch.** If Season says Summer
> while the system is heating, a room set to Off (35 °C) heats fully. If it says Winter while the system is
> cooling, Off (5 °C) cools fully.

## Install

You need [HACS](https://hacs.xyz/docs/use/) and Home Assistant 2026.10 or newer, using °C.

1. HACS > menu (three dots) > **Custom repositories**. Add `https://github.com/Palce23/ha-room-thermostat`, type **Integration**.
2. Find **Honeywell TCC seasons** in HACS, download it, and restart Home Assistant.
3. Settings > Devices & services > **Add integration** > Honeywell TCC seasons. Choose what the switch is set to now
   and which Honeywell service you use, then sign in with your Honeywell app login. If the thermostats are
   already in Home Assistant, choose that instead and no login is needed.
4. Pick the thermostats to control. Each becomes a room. Use **Add room** later for more.
5. Turn off other automations that control the same thermostats. Set each room's limits to 5 and 35 °C on
   the Honeywell side, so that Off works fully. Only if your service is not the European one, also clear the
   schedule in the Honeywell app.

Start with one room, check that it behaves, then add the others.

### Your Honeywell login

It is stored in your Home Assistant, like the logins of other integrations, and is sent only to Honeywell.
It is never part of this repository. Home Assistant asks again if Honeywell stops accepting it. To change it:
Honeywell TCC seasons page > menu (three dots) > **Reconfigure**.

- **Europe**: this starts Home Assistant's own evohome integration for you. If you have `evohome:` in
  `configuration.yaml`, that keeps working and is used instead.
- **US**: this adds Home Assistant's own Honeywell integration, which keeps the login.
- **Lyric / Resideo** does not accept a plain login. Add the Honeywell Lyric integration first, then choose
  *Already in Home Assistant*.

## Use

**Season** (`select.house_season`): one control for the whole house, Winter or Summer.

Each room gets:

- **Mode**: Schedule, Holiday or Off. Off wins over the holiday calendar.
- **Winter schedule** and **Summer schedule**: open Calendar in the sidebar and add events for the hours you
  want comfort temperature. Use *Repeat > Weekly* and pick the days. If the whole title is a number, such as
  `21.5`, that block uses that temperature. An empty calendar means the economy temperature all day.
- **Holidays**: add an event for the dates you are away. The room follows it by itself while Mode is Schedule.
- **Temperatures** for each season, on the room's device page.
- **Planned temperature**: what the room is aiming for now.
- **Undo manual changes**: off by default, so a change made on the thermostat lasts until the next change in
  the calendar. When on, it is put back within 30 minutes. Off mode is always put back.

Off sets a temperature; it does not cut power to the thermostat. Frost protection still depends on your
heating working.

## Dashboard

Orange in winter, blue in summer. Copy per room and replace `bedroom` and the thermostat name.

```yaml
type: vertical-stack
cards:
  - type: tile
    entity: climate.bedroom
    name: Bedroom - winter
    icon: mdi:snowflake-thermometer
    color: deep-orange
    features:
      - type: target-temperature
    visibility:
      - condition: state
        entity: select.house_season
        state: Winter
  - type: tile
    entity: climate.bedroom
    name: Bedroom - summer
    icon: mdi:sun-thermometer
    color: blue
    features:
      - type: target-temperature
    visibility:
      - condition: state
        entity: select.house_season
        state: Summer
  - type: entities
    entities:
      - select.bedroom_mode
      - sensor.bedroom_planned_temperature
      - sensor.bedroom_honeywell_calendar
      - calendar.bedroom_holidays
  - type: calendar
    initial_view: listWeek
    entities:
      - calendar.bedroom_winter_schedule
    visibility:
      - condition: state
        entity: select.house_season
        state: Winter
  - type: calendar
    initial_view: listWeek
    entities:
      - calendar.bedroom_summer_schedule
    visibility:
      - condition: state
        entity: select.house_season
        state: Summer
```

## Updates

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
