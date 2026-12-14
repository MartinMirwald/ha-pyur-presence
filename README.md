# PŸUR Cable Box for Home Assistant

Track the presence of selected devices with the PŸUR **Sagemcom F@st 3896-15** cable box. Home Assistant reads the router's device list over your local network every 30 seconds and creates one `device_tracker` entity for each device you select.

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

| State | What Home Assistant received |
| --- | --- |
| Home | The router reports the device as active. |
| Away | The router reports the device as inactive, or the device is missing from a successful poll. |
| Unavailable | The router poll failed. |

The router may take a while to detect a Wi-Fi disconnection. The 30-second polling interval controls how often Home Assistant reads the current state from the router.

Home Assistant stores the router password in the local integration entry. Remove credentials and private network details before sharing logs or opening a public issue.

The modem authentication protocol is also documented in [DOCSight's PŸUR modem notes](https://github.com/itsDNNS/docsight/wiki/Modem-PYUR-FAST3896-15).
