# Housegard Note for Home Assistant

Local Home Assistant integration for the **Housegard Note** smoke detector system (hub GW124NX, detectors SA424WS). It shows battery, signal, online status and fault state for every detector, and the Housegard Note app keeps working as before.

> **Unofficial.** This project has no connection to Housegard or Hekr. Smoke detectors are life-safety devices. Your detectors still alarm and interlink on their own, and nothing here changes that. Do not rely on Home Assistant as your only alarm path.

## How it works

The hub does not open any local port. It keeps one TCP connection to the Hekr cloud (`hub.hekreu.me:83`) and sends plain-text JSON over it. Your router redirects that connection to Home Assistant with a destination NAT (DNAT) rule. The integration then forwards everything, unchanged, to the real cloud and reads the messages as they pass:

```
Hub ──TCP:83──► Router (DNAT) ──► Home Assistant :8383 ──► hub.hekreu.me:83
                                        │
                                        └─► sensors in Home Assistant
```

- **The app keeps working.** All traffic is relayed in both directions.
- **When the cloud is down:** the integration answers the hub itself, so Home Assistant keeps getting data. The app gets nothing until the cloud is back.
- **When Home Assistant is down:** the hub cannot reach the cloud, so the app gets no alerts. The detectors still sound and interlink. If you disable the DNAT rule, the hub goes straight to the cloud again.

## Requirements

- A Housegard Note hub (the older system with the *Housegard Note* app). The newer **Luma** hub uses Tuya/Smart Life: use the built-in Tuya integration for that one instead.
- A router that can do destination NAT, such as UniFi, OPNsense, pfSense, OpenWrt or MikroTik.
- Home Assistant 2026.9 or newer.

## Installation

### HACS (recommended)
1. Go to HACS → ⋮ → **Custom repositories**. Add `https://github.com/JDolven/ha-housegard-note` with category **Integration**.
2. Install **Housegard Note** and restart Home Assistant.

### Manual
Copy `custom_components/housegard_note` into `config/custom_components/`, then restart Home Assistant.

## Setup

### 1. Add the integration
Go to **Settings → Devices & services → Add integration → Housegard Note**. The defaults usually work:

| Field | Default | Meaning |
|---|---|---|
| Listen port | `8383` | Port Home Assistant listens on for the hub |
| Cloud server | `hub.hekreu.me` | Where traffic is forwarded |
| Cloud port | `83` | |

### 2. Find the hub's IP address and the cloud IP
- **Hub IP:** look in your router's client list. The hub is an Espressif device, often with a hostname like `ESP_XXXXXX`. Give it a fixed IP.
- **Cloud IP:** run `nslookup hub.hekreu.me`. You can also look in your router's connection table for the hub's connection to port 83.

### 3. Create a DNAT rule in your router

| Setting | Value |
|---|---|
| Type | Destination NAT |
| Interface | the network the hub is on |
| Protocol | TCP |
| Source | hub IP |
| Destination | cloud IP, port `83` |
| Translate to | Home Assistant IP, port `8383` |

**UniFi (Network 9.4+):** Settings → Policy Table → Create New Policy → **NAT** → Dest. NAT.

### 4. Allow the traffic through your firewall
If the hub and Home Assistant are on different networks or VLANs, allow **hub IP → Home Assistant IP, TCP 8383**. The firewall sees the traffic *after* NAT, so use Home Assistant's IP here, not the cloud IP. Put this rule **above** any rule that blocks your IoT network.

**UniFi:** Policy Table → Create New Policy → **Firewall**. Set Action to *Allow*, then use *Reorder* to move the rule above the IoT block rule.

### 5. Make the hub reconnect
The hub only notices the change when it opens a new connection. Unplug the hub for 10 seconds. **Hub connected** should then switch on.

### 6. Open the Housegard Note app once
The detectors appear when the hub reports their status. Opening the app triggers that report. After that, the **Request status** button on the hub device works too.

## Entities

Hub device:

| Entity | Description |
|---|---|
| Hub tilkoblet | The hub is connected to Home Assistant |
| Sky tilkoblet | Home Assistant is connected to the Hekr cloud |
| Siste melding | Time of the last message (heartbeats not counted) |
| Hent status | Asks the hub for status of all detectors, the same way the app does |

Each detector (`Røykvarsler <id>`):

| Entity | Description |
|---|---|
| Batteri | Battery level in % |
| Signal | Radio signal, 0–4 |
| Tilkoblet | The detector is reachable by the hub |
| Avvik | On when the detector is offline or reports a state other than normal |
| Status | Raw 4-byte status, for diagnostics |
| Test alarm | Starts a test alarm on the detector, like the test in the app (diagnostic button). **Interconnected detectors may sound too.** |

Every message is also fired as a `housegard_note_message` event, except heartbeats and acknowledgements. Secrets are masked. You can use the event in automations.

Example: notify when a battery is below 20 %.

```yaml
triggers:
  - trigger: numeric_state
    entity_id:
      - sensor.roykvarsler_3_batteri
      - sensor.roykvarsler_4_batteri
    below: 20
actions:
  - action: notify.notify
    data:
      message: "{{ trigger.to_state.name }} is at {{ trigger.to_state.state }} %"
```

## Status format

Each detector reports `device_status` as 4 bytes in hex, for example `041BAAB4`:

| Byte | Example | Meaning |
|---|---|---|
| 1 | `04` | Signal strength (0–4) |
| 2 | `1B` | Battery in % (0x1B = 27) |
| 3 | `AA` | State. `AA` = normal |
| 4 | `B4` | Unknown |

`FFFFFFFF` means the detector is offline or missing.

## Commands

The app sends commands to the hub through the cloud as `appSend` messages. The relay passes them on, and the integration can send the same commands itself:

| Command | Data | Meaning |
|---|---|---|
| Request status | `{"cmdId": 29, "device_status": "0002"}` | The hub replies with `cmdId 19` for every detector |
| Test alarm | `{"cmdId": 1, "device_ID": <id>, "device_status": "17000000"}` | The hub replies `{"cmdId": 11, "answer_yes_or_no": 2}` within milliseconds. That reply comes from the hub, not from the detector over radio |

Commands need the `ctrlKey` the app uses. The integration learns it the first time the app sends a command while the relay is running. Until then, the buttons are unavailable.

**Help wanted:** we have not yet mapped the state codes for smoke alarm, test and low battery. When a detector reports a state other than `AA`, the integration writes a warning to the log. Please open an issue with the log line and tell us what happened (test button, real alarm, and so on).

## Troubleshooting

- **Hub connected stays off.** Check the DNAT rule, then the firewall rule and its order. Then restart the hub. On the router you can check with `conntrack -L -s <hub-ip>`. The reply part should show Home Assistant's IP and port 8383.
- **Cloud connected is off.** Check that Home Assistant can reach `hub.hekreu.me:83`.
- **No detectors appear.** Open the Housegard Note app, or press *Hent status*. The button only works after the app has been used once while the relay was running.
- **UniFi: packet capture shows nothing.** Hardware offload hides established flows from `tcpdump`. That only matters if you capture traffic yourself.

Debug logging:

```yaml
logger:
  logs:
    custom_components.housegard_note: debug
```

## Kort på norsk

Denne integrasjonen henter batteri, signal og status fra røykvarslere i Housegard Note-systemet inn i Home Assistant. Det skjer lokalt: ruteren sender hubens skytrafikk via Home Assistant med en DNAT-regel, og appen virker som før. Installer integrasjonen via HACS (custom repository), legg den til i HA, og følg steg 2–6 over: DNAT-regel, brannmurregel, start huben på nytt og åpne appen én gang.

## License

MIT
