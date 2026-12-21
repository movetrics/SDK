# Web example

Use this web page to try a Movetrics FDT from your browser: connect over USB or Bluetooth, start the stream and watch the last 20 frames.

The FDT (Force Data Terminal) is the box the force plates connect to. The page connects, reads the firmware version and the status, starts the stream, shows the last 20 frames, and stops on request. It is a static page with no server code.

It uses the TypeScript client's browser transports, which are unit-tested against fake ports; with a real FDT in a
browser they are not yet measured (`../../docs/02-transports.md`, section 2.11 lists what a first run shows).

## Run it

Serve the SDK's root folder (the one that holds `ts/` and `examples/`), not this folder, because the page imports the built SDK from `../../ts/dist`. Run these commands:

```sh
cd ts && npm install && npm run build       # from the SDK's root folder, once, to create dist/
cd ..                                        # back to the SDK's root folder
python3 -m http.server 8080
```

Then open `http://localhost:8080/examples/web/` in Chrome or Edge. Browsers allow USB (Web Serial) and Bluetooth (Web Bluetooth) only on a page in a secure context, and `localhost` counts as one.

## What each control does

Click **Connect USB** or **Connect Bluetooth** to begin.

- **Connect USB** opens a port picker (Web Serial). It opens the port at 1,500,000 baud, 8N1, no flow
  control, then reads the version and the status, and starts the stream. Where the browser allows it,
  it clears the DTR and RTS serial lines after opening. The effect of this in a browser has not yet been measured (see the USB note in `../../ts/README.md`).
- **Connect Bluetooth** opens a device picker that lists only Movetrics FDTs (it filters on the service UUID of the FDT's Bluetooth bridge). The bridge
  advertises as `Movetrics-BLE`. The page subscribes to the TX characteristic (the data from the FDT) before writing anything.
- **Stop** sends STOP_STREAM (0x05). The link stays open.
- **Disconnect** closes the client and the link.

While a session is open, the page keeps the FDT awake: it sends KEEP_ALIVE with 600 s every 30 s, as the Android app does
(`../../docs/03-host-link-framing.md`, section 3.10).

The Status panel shows the general record and one record per plate (labelled Platform on the page). A battery value of 255 means
"not measured". The stream table shows the last 20 frames as the integers the FDT sends. They are newtons and newton-metres with the FDT's own signs, so `fy` and `mx` have the opposite sign to Movetrics Studio (`../../docs/05-measurement-stream.md`, section 3.3).

## Files

- `index.html`: the page and its styles. Text is set with `textContent`, so data from the FDT is never
  read as HTML.
- `app.js`: the page logic. It imports `../../ts/dist/index.js` and nothing else.
