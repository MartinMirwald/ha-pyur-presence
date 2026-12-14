# PŸUR Cable Box for Home Assistant

Track the presence of selected devices with the PŸUR **Sagemcom F@st 3896-15** cable box. Home Assistant reads the router's device list over your local network and creates one `device_tracker` entity for each device you select.

## Requirements

- Home Assistant 2026.12 or later.
- A PŸUR Sagemcom F@st 3896-15 that Home Assistant can reach at a private IPv4 address.
- The password for the router's web interface.

The API was tested on a PŸUR F@st 3896-15. Other models and ISP firmware are untested.

## Install from the Marketplace

[![Open in the Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=MartinMirwald&repository=ha-pyur-presence&category=integration)

1. In Home Assistant, go to **Settings → Marketplace → Add from link** and enter `MartinMirwald/ha-pyur-presence`. Connect GitHub if prompted. If the Marketplace asks for a type, select **Integration**.
2. Open **PŸUR Kabelbox** in the Marketplace and select **Install**. Restart Home Assistant if prompted.
3. Open the setup flow. You can also find **PŸUR Kabelbox** under **Settings → Devices & services → Add integration**.
4. Enter the router's local IPv4 address, usually `192.168.0.1`, and its web interface password.
5. Select the devices you want to track. You can change the selection later in the integration's options.

### Manual installation

Copy `custom_components/pyur_presence` from this repository to `/config/custom_components/pyur_presence`. Restart Home Assistant, then continue with step 3 above.

## Tracker states

Find your selected device trackers on the **PŸUR Kabelbox** device page or in the integration's entity list. Their entity IDs start with `device_tracker.`.

| State | What Home Assistant received |
| --- | --- |
| Home | The router reports the device as active. |
| Away | The router reports the device as inactive, or the device is missing from a successful poll. |
| Unavailable | The router poll failed. |

### Polling intervals

Open the integration's options, confirm your device selection, and set each tracker's interval from 5 to 3600 seconds. The default is 30 seconds, including for trackers created before this setting was available.

The router returns a single device list. The integration shares each request across the trackers that are due and keeps the previous state of slower trackers until their next refresh. The router may take a while to detect a Wi-Fi disconnection, even with a short interval.

## Diagnostics

The router device in Home Assistant shows active devices, the estimated last restart, the lowest downstream QAM signal-to-noise ratio, and the number of uncorrectable DOCSIS codewords since the previous poll by default. Device-list sensors use the shared tracker requests. Router uptime, Wi-Fi station counts, and DOCSIS diagnostics refresh separately every two minutes.

Enable additional sensors from the integration's entity list. Optional sensors include counts of known devices and associated Wi-Fi stations per band, uptime, boot count, model and hardware and firmware versions, channel counts, and upstream and downstream power ranges. Per-channel readings include frequency, power, modulation, downstream SNR and codeword counters, and the reported upstream symbol rate. Selected devices also have optional sensors for their IPv4 address, connection type, last-seen value, Wi-Fi band, and reported link rate per band.

The interval error sensor needs two successful, comparable DOCSIS samples. It is unavailable when counters reset, the downstream channels change, or a required value is missing. Wi-Fi link rates and last-seen values show the router's reported text. The link rate describes the local Wi-Fi connection and does not measure internet throughput.

Home Assistant stores the router password in the local integration entry. Remove credentials and private network details before sharing logs or opening a public issue.

The modem authentication protocol is also documented in [DOCSight's PŸUR modem notes](https://github.com/itsDNNS/docsight/wiki/Modem-PYUR-FAST3896-15).
