# Api-everything Chrome MV3 1-Click Recipe Recorder

Capture XHR/fetch endpoints directly from your existing Chrome tab (URL, method, and HTTP status metadata only — never cookies, headers, or response bodies) and send them to your local `api-everything serve --ui` daemon.

## Install (Load Unpacked)

1. Open `chrome://extensions` in Google Chrome and enable **Developer mode**.
2. Click **Load unpacked** and select this `extension/` folder.
3. Start the local daemon with the UI routes enabled:
   ```bash
   uvx api-everything serve --ui --watch
   ```
4. Browse any site, click the **Api-everything Recorder** toolbar icon, pick a captured XHR endpoint, and click **Send to Local Daemon** (or **Copy YAML**).
