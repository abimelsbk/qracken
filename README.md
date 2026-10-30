# QRacken

QRacken is a **consent-based QR quishing awareness simulator** for authorized Cyber Awareness Month sessions. It creates QR codes for scenario templates, hosts a landing page, logs scan/submission events, shows basic terminal metrics, and exports or deletes local event data.

## Included features

- Terminal command named `qracken`
- Templates: online meeting, certificate, training, policy update, event registration
- Unique campaign IDs and QR PNG generation
- Local Flask landing page and dashboard
- Name/email form with explicit consent
- Optional public-IP storage only after a separate opt-in checkbox
- Browser/OS family detection from the User-Agent header
- Optional GPS sharing after an explicit checkbox, browser permission, and form submission
- Google Maps link for coordinates the participant chose to share
- SQLite event store, CSV/TXT export, and event deletion command
- No password, OTP, payment data, SIM identifiers, or silent GPS collection

## Install

Python 3.10+ is required.

### Windows PowerShell

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e .
qracken --help
```

If PowerShell blocks activation, use the venv executable directly:

```powershell
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\qracken.exe --help
```

### Linux / macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -e .
qracken --help
```

## Start a campaign

```bash
qracken run --open
```

On launch, QRacken displays an ASCII banner and an interactive menu with options 1–5. Choose a template and enter a campaign name. To skip the menu, you can still specify a template:

```bash
qracken run --template certificate --name "Certificate Download Demo"
```

The QR PNG is saved under `~/.qracken/` by default. The landing page URL and image path are printed in the terminal. The default bind address is `127.0.0.1`, so it is only reachable from the same computer.

### For an authorized classroom network

If participants need to scan from their phones, host the app on a machine reachable on the trusted classroom network:

```bash
qracken run --template meeting --host 0.0.0.0 --port 8787
```

Use the host computer's **LAN IP address** in the QR URL. The simple CLI currently generates a localhost QR by default, so for phones you should generate a QR for the reachable URL separately:

```bash
qracken qr http://YOUR-LAN-IP:8787/c/YOUR-CAMPAIGN-SLUG -o classroom-qr.png
```

Find the campaign slug in the terminal output or dashboard. For browser geolocation, browsers generally require HTTPS or a trusted localhost context; use a properly configured HTTPS reverse proxy for a real classroom deployment. Do not expose the development server directly to the public internet.

## Observe and export

In another terminal:

```bash
qracken stats
qracken export --format csv --output qracken-events.csv
qracken export --format txt --output qracken-events.txt
```

## Delete event records in front of participants

```bash
qracken delete-events
```

Type `DELETE` at the prompt to confirm. Or use `qracken delete-events --yes` to skip confirmation. This deletes event records, not campaign definitions or QR images. To remove everything, stop the server and delete the `~/.qracken` directory after verifying the path.

## Data and privacy behavior

- A scan event records timestamp, campaign, and browser/OS family; it does **not** store the visitor's raw IP address.
- Name and email are saved only after the participant checks the data-consent box and submits the form.
- Public IP is saved only if the participant checks the separate IP consent box.
- GPS coordinates are only submitted if the participant checks the location option, grants browser permission, and submits the form with valid coordinates.
- A Google Maps link is generated from coordinates the participant explicitly shared.
- Browser/OS detection is approximate and may be inaccurate.
- Ordinary websites cannot reliably read SIM carrier, SIM identifiers, or phone number.
- The app does not send emails; the result page explicitly says so.

## Safe-use checklist

1. Get written authorization from the college/management and agree on scope.
2. Tell participants that this is an awareness exercise and explain what data is collected.
3. Do not collect passwords, OTPs, session cookies, payment data, or unrelated personal information.
4. Keep the server on a controlled network, restrict access to exported files, and delete records after the demonstration.
5. Test with dummy data before the session.

## Limitations

This is an educational starter project, not a hardened production service. It has no authentication, TLS termination, email delivery, or role-based access control. Do not expose it to the internet as-is.


## Participant access menu

`qracken run` asks for a template (1–5), then an access method:

1. Local only
2. Same Wi-Fi / trusted LAN
3. ngrok HTTPS tunnel
4. Cloudflare Quick Tunnel (`cloudflared`)

### Install the tunnel clients

- ngrok for Windows: https://ngrok.com/download/windows
- Cloudflare Tunnel docs: https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/

For ngrok, install the agent and configure it with your own token using `ngrok config add-authtoken YOUR_TOKEN`. QRacken never asks for or stores tunnel tokens.

For cloudflared, install the official client and ensure `cloudflared` is available in your PATH. Quick Tunnels use a temporary `trycloudflare.com` URL and are intended for testing/development.

In tunnel mode, QRacken starts the chosen client, displays its output, detects the public URL, and regenerates the campaign QR with that URL. The public URL can be accessed by anyone who gets it. Stop QRacken with Ctrl+C after the session; QRacken terminates the tunnel process it started.

### LAN mode

The PC and phone must be on the same trusted Wi-Fi. Find the PC's LAN IPv4 address using `ipconfig`, then regenerate the QR with:

```powershell
qracken qr http://YOUR-LAN-IP:8787/c/YOUR-CAMPAIGN-SLUG -o participant-qr.png
```

Replace `YOUR-LAN-IP` and the campaign slug with actual values. Windows Firewall may need a private-network inbound rule for the chosen port. Do not open the port to public networks.

### Privacy and authorization

Public tunnels expose the simulation page to the internet. Only use for a documented, authorized awareness session with clear participant notice. The landing page identifies itself as an awareness simulation, and it must not collect passwords, OTPs, cookies, payment details, or SIM identifiers. Stop the tunnel and delete event records after the demonstration.


## Multi-module awareness toolkit

The interactive `qracken run` menu now offers three modules:

1. QR security awareness templates (meeting, certificate, training, policy, registration).
2. Camera permission & consent demo. The camera starts only after a participant presses **Start camera**. A photo is uploaded only after explicit capture, preview, a consent checkbox, and submission. Images are stored under `~/.qracken/camera-consent-demo/` (or your configured data directory). Delete them after the exercise.
3. Brand-neutral social-media awareness mock. It uses a fictional feed and records only the participant's choice; it never asks for or collects platform credentials.

Use public tunnels only for approved, disclosed exercises. Do not create real-service login clones, collect passwords/OTPs, capture images covertly, or test people without authorization. Camera access requires HTTPS on remote devices and browser permission.
