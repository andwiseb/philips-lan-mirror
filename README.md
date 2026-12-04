# Philips LAN Mirror

**Screen sharing for Philips Smart TVs with limited casting support.**

[![Status](https://img.shields.io/badge/status-beta-orange)](#compatibility) [![Python](https://img.shields.io/badge/Python-3.9%2B-blue)](#requirements) [![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

Philips LAN Mirror turns the built-in web browser of a compatible smart TV into a local WebRTC receiver. Share your Mac's screen, a window, or a Chrome tab, including tab audio, without installing a TV app, modifying firmware, buying a dongle, or using a cloud streaming server.

> **Beta / independent project.** Developed around a Philips 55PML9308/12 running Titan OS (firmware TPN238E_V238.006.165.001). The predecessor prototype was exercised on this model. This repackaged English release still needs an end-to-end device test; other models and operating systems are not yet verified. This is not an official Philips or Titan OS product.

## Quick start (macOS)

### Requirements

- A Mac with Python 3.9+ and Google Chrome installed. The development machine used Python 3.12 and Apple Silicon.
- A Philips TV with a built-in browser supporting WebRTC and H.264 video. WebGL is optional for color correction.
- Both devices on the same trusted IPv4 local network, with client isolation disabled. A wired TV connection may improve stability.

### 1. Get the app

Download the repository ZIP (GitHub: **Code → Download ZIP**) and extract it. No Python packages, account, or cloud service are required.

### 2. Find the TV's IP address

Open the TV's network settings and look for **IP address** or **IPv4 address**. Exact menu names differ between models. You can also find it in your router's connected-devices list.

### 3. Start the app

Double-click **`Start.command`** in Finder. If Finder blocks it or does not execute it, open Terminal, go to the extracted folder, and run:

```bash
python3 mirror.py
```

Enter the **TV's** IPv4 address when prompted. The program detects the computer's IPv4 address automatically and tries to open Google Chrome. Keep the Terminal window running. If Chrome does not open, copy the displayed **Sender** URL into Chrome. Allow local network access or incoming connections if macOS asks.

For repeated use, you can skip the prompt:

```bash
python3 mirror.py --tv-ip 192.168.1.50
```

Replace the example address with your TV's actual address.

### 4. Connect the TV

Open the TV's built-in Internet browser. Enter the **TV** URL printed in Terminal (not the `127.0.0.1` sender URL). Example: `http://192.168.1.20:8765`.

Leave the receiver page open. It will wait for a stream.

### 5. Share and watch

On Chrome's sender page, click **Start sharing** and choose a screen, window, or tab. To share sound, choose a Chrome tab and check Chrome's **Share tab audio** option. Click **Enable sound** on the TV. Use **Full screen** or **Hide controls** for viewing; select/click the video or reload the page to restore controls. To change sources, use **Stop sharing** and then **Start sharing** again. Press Ctrl+C in Terminal when finished.

## Picture quality

The default capture target is 1920×1080 at up to 30 fps, preserving the source aspect ratio. The sender prefers H.264 High Profile to encourage hardware encoding where supported, with a 6 Mbps maximum video bitrate and separate audio/video tracks. Actual resolution, frame rate, codec, bitrate and latency depend on the browser, TV and network. On the development model the predecessor achieved roughly 30 decoded fps at these settings. There is no guaranteed latency or quality level.

### Optional color calibration

Some TV browsers display WebRTC video with raised blacks and muted whites. On our development TV, RGB measurements showed 0–255 content being read as approximately 16–235. The optional WebGL renderer expands this range using `clamp((RGB - 16) / 219, 0, 1)` for normalized output, then applies user-controlled shadow gamma, saturation and black threshold.

Once the picture is playing, select **Color calibration** on the TV. This enables the corrected WebGL renderer manually, avoiding the early-initialization failure observed in an earlier prototype. Leave WebGL off if the normal picture already looks correct. If the TV cannot initialize WebGL, the app falls back to normal video; retry after the picture is playing.

The included **Philips 9308 preset** reproduces the development user's preferred visual settings:

| Parameter | Value |
|---|---:|
| Shadow gamma | 1.30 |
| Saturation | 0.95 |
| Black threshold | 11 |

These are subjective compensation settings, not instrument-calibrated color profiles. Other TVs may not need range expansion, or may need different values. **Reset neutral** sets gamma 1.00, saturation 1.00 and threshold 0 while retaining the range expansion. Cycle **WebGL** to Off for unmodified video or Raw for uncorrected canvas rendering. Calibration changes are not saved between receiver page reloads. The black threshold can hide near-black detail; reduce it if necessary.

## Compatibility

| Device / platform | Status |
|---|---|
| Philips 55PML9308/12, Titan OS, TPN238E_V238.006.165.001 | Original prototype tested; packaged beta pending device retest |
| Apple Silicon Mac + Chrome | Original prototype tested |
| Other Titan OS / SAPHI / Philips Smart TVs | Unknown — reports welcome |
| Windows / Linux + Chrome | Experimental; use `python mirror.py` or `python3 mirror.py`, manually open Chrome if necessary |
| DRM-protected video / subscription streaming | Not guaranteed; protected content may appear black |

TVs without WebRTC or compatible codecs may not work. This app is not AirPlay, Miracast, Google Cast, a firmware replacement or a way to bypass DRM. A browser that can display a web page is not sufficient by itself.

## Troubleshooting

| Symptom | What to try |
|---|---|
| TV page won't load / 403 | Confirm the TV IP is correct and the TV uses the printed LAN URL. Restart if its IP changes. Check firewall, guest Wi-Fi and VPN. |
| No picture / no ICE candidates | Reload the TV page; stop and restart sharing. Verify both devices can reach one another and UDP 3478 is allowed on the LAN. |
| No sound | Share a Chrome tab with tab audio checked; enable sound on TV. Screen/window audio is browser/OS-dependent. |
| Pale blacks | Try WebGL 16–235 via Color calibration; compare neutral settings and the normal video. |
| WebGL unavailable | Wait for the picture before enabling it, or turn it off and use the normal renderer. |
| Stutter | Try a wired connection, close heavy apps and test normal video without WebGL. Capture FPS may drop on static content or under load. |
| Port already in use | Stop any old instance or select alternate ports with `--port` and `--stun-port`. |

For detailed receiver statistics run:

```bash
python3 mirror.py --tv-ip 192.168.1.50 --verbose
```

Use **Diagnostics** on both pages to access the RGB test pattern, pixel sampling, PNG reference capture and original CSS test modes. PNG references are held in memory until a stream is replaced or stopped. Avoid sharing logs or screenshots containing private material.

### Advanced options

```text
--tv-ip ADDRESS      Skip the interactive TV IP prompt
--host-ip ADDRESS    Override automatic LAN address selection
--port PORT          HTTP signaling port (default 8765)
--stun-port PORT     Local UDP STUN port (default 3478)
--verbose            Print receiver statistics every two seconds
--no-browser         Do not open a browser automatically
--version            Print the application version
--help               Display options
```

## How it works

```mermaid
flowchart LR
  C[Chrome sender] <-->|HTTP signaling on localhost| P[Python server]
  T[TV browser] <-->|HTTP signaling on LAN| P
  C <-->|Local STUN UDP| S[STUN service]
  T <-->|Local STUN UDP| S
  C -->|Direct WebRTC video and audio| T
  T --> W[Optional WebGL color correction]
```

The Python standard-library server exchanges WebRTC offers and answers and runs a small IPv4 STUN Binding responder so that devices can discover usable local candidates. Media travels directly between the browsers rather than through the HTTP server. There is no TURN relay, external signaling service, dependency installation or app telemetry in the implementation. Chrome and the TV's own operating system may have their own network activity.

### Security and privacy

Run on a **trusted local network only**. HTTP endpoints are IP-restricted to localhost and the single TV IP entered at startup. The server checks expected Host and available request-origin headers. The STUN responder accepts only the selected host and TV addresses. This is not strong authentication, and the HTTP signaling and diagnostic PNG are not TLS protected. WebRTC media uses the browser's built-in encryption, but this does not make the signaling service safe to expose. Do not port-forward, tunnel, or expose either port publicly. Stop the server when finished. There is no remote-access mode.

## Development and contributing

The app is intentionally a single Python file containing the browser interface. Run the local tests with:

```bash
python3 -m unittest discover -s tests -v
python3 -m py_compile mirror.py
```

If Node.js is installed, the tests also check JavaScript syntax. The tests verify signaling and STUN locally, not actual video playback on a TV. Network tests use Linux loopback addresses; GitHub Actions runs them on Ubuntu. Some other operating systems may need additional loopback configuration. Contributions and compatibility reports are welcome. Please include the exact TV model, OS/firmware, sender OS/browser, what works, and whether audio and color correction work. Do not post private IP addresses, SDP dumps or screenshots of confidential content.

See [CONTRIBUTING.md](CONTRIBUTING.md) and [CHANGELOG.md](CHANGELOG.md).

## License

MIT — see [LICENSE](LICENSE). Philips and Titan OS are used descriptively; the project is independent and is not affiliated with their respective owners.
