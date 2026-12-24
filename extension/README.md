# ModGent browser extension

Fills job applications in your own Chrome or Edge from your ModGent profile. It never submits: it fills the fields it knows, outlines the rest in purple, and you check the form and click Submit.

## Install (unpacked)

1. In ModGent, open **Profile → Browser extension → Download the extension**. Or run `npm run build` in `frontend/`, which writes `frontend/public/modgent-extension.zip`. You can also load this folder directly.
2. Unzip it into a folder you'll keep.
3. Open `chrome://extensions` (Edge: `edge://extensions`) and turn on **Developer mode**.
4. Click **Load unpacked** and choose the folder.
5. Reload ModGent and click **Connect extension**.

## Chrome Web Store

The store package and the listing text are in [docs/chrome-web-store](../docs/chrome-web-store/README.md). `npm run store-zip` in `frontend/` builds the package without the `localhost` addresses.

## How it works

| File | Role |
| --- | --- |
| `connect.js` | Runs on ModGent's own pages only. Receives the connection key through `window.postMessage`, from the same origin only, and stores it in `chrome.storage.local`. |
| `background.js` | Calls the API with the key: `GET /extension/fill-data`, `GET /extension/cv`, `POST /extension/learned-answers`. |
| `filler.js` | Injected into the application page (every frame) when you click **Fill this page**. A port of `src/Agent/form_filler.py`'s field rules. It only writes to empty fields, never clicks and never submits. |
| `popup.*` | The toolbar popup: **Fill this page**, **Save my answers**, **Open ModGent**. |

The key starts with `mgx_` and is stored server-side as a SHA-256 hash. It opens only the three `/extension/*` routes above; connecting again replaces it, and **Disconnect** revokes it. In local mode, the routes need no key, like the rest of the local API.

Protected questions (gender, ethnicity, disability, veteran status and similar) are never filled and never saved.

## Tests

- `filler.test.js` runs with the frontend's Vitest (`cd frontend && npm test`).
- `field-cases.json` is shared with `tests/test_field_parity.py`, so the Python filler and this port must agree on every case. Add a case there when you change a rule in either.
