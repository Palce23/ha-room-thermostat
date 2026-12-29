"""Constants for Honeywell TCC seasons."""

from homeassistant.const import Platform

DOMAIN = "honeywell_tcc_seasons"
PLATFORMS = [
    Platform.CALENDAR,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]

SUBENTRY_ROOM = "room"
CONF_SEASON = "season"
CONF_THERMOSTAT = "thermostat"
CONF_THERMOSTATS = "thermostats"
CONF_ACCOUNT = "account"

ACCOUNT_EUROPE = "europe"
ACCOUNT_US = "us"
ACCOUNT_EXISTING = "existing"
ACCOUNTS = [ACCOUNT_EUROPE, ACCOUNT_US, ACCOUNT_EXISTING]

WINTER = "Winter"
SUMMER = "Summer"
SEASONS = [WINTER, SUMMER]

SCHEDULE = "Schedule"
HOLIDAY = "Holiday"
OFF = "Off"
MANUAL = "Manual"
MODES = [SCHEDULE, MANUAL, HOLIDAY, OFF]

SERVICE_SET_MANUAL = "set_manual"
MANUAL_DEFAULT_HOURS = 2

COMFORT = "comfort"
ECONOMY = "economy"

# Stored under "<season>_<level>".
DEFAULT_TEMPS = {
    "winter_comfort": 20.0,
    "winter_economy": 16.0,
    "winter_holiday": 12.0,
    "winter_off": 5.0,
    "summer_comfort": 24.0,
    "summer_economy": 27.0,
    "summer_holiday": 30.0,
    "summer_off": 35.0,
}
MIN_TEMP = 5.0
MAX_TEMP = 35.0

CAL_WINTER = "winter"
CAL_SUMMER = "summer"
CAL_HOLIDAY = "holiday"
CALENDARS = {
    CAL_WINTER: "Winter schedule",
    CAL_SUMMER: "Summer schedule",
    CAL_HOLIDAY: "Holidays",
}
