import argparse
import os
import threading
import webbrowser
import shutil
import subprocess
import re
from pathlib import Path
from rich.console import Console
from rich.table import Table
from .server import create_app
from .storage import init_db, stats, export_events, delete_events, campaign_list, create_campaign
from .qr import make_qr

console = Console()

BANNER = r"""
   ____  ____            __
  / __ \/ __ \________ _/ /_____  ____
 / / / / /_/ / ___/ __ `/ //_/ _ \/ __/
/ /_/ / _, _/ /  / /_/ / ,< /  __/ /
\____/_/ |_/_/   \__,_/_/|_|\___/_/
       QR SECURITY AWARENESS LAB
"""

TEMPLATES = {
    "1": ("meeting", "Online meeting invitation"),
    "2": ("certificate", "Certificate download"),
    "3": ("training", "Cyber wellness training"),
    "4": ("policy", "Policy update"),
    "5": ("registration", "Event registration"),
    "99": ("main_menu", "Return to Main Menu")
}



def menu_choice(prompt, valid_choices):
    """Read a menu choice; 99 returns to the main menu."""
    while True:
        choice = input(prompt).strip()

        if choice == "99":
            return "99"

        if choice in {str(c) for c in valid_choices}:
            return choice

        console.print(
            "[red]Invalid choice. Enter a listed option or 99 to return.[/red]"
        )


def _default_data_dir():
    return Path(os.environ.get("QRACKEN_HOME", Path.home() / ".qracken")).expanduser()

def _base_url(host, port):
    shown_host = "127.0.0.1" if host in ("0.0.0.0", "::") else host
    return f"http://{shown_host}:{port}"


def _choose_template(value=None):
    # Allow a template to be provided through CLI arguments.
    if value:
        return value

    console.print("\n[bold cyan]Choose an awareness module[/bold cyan]")
    console.print("  [bold green]1[/bold green]. QR security awareness campaign")
    console.print("  [bold green]2[/bold green]. Camera permission & consent demo")
    console.print("  [bold green]3[/bold green]. Social-media awareness mock page")
    console.print("  [bold green]99[/bold green]. Return to Main Menu")

    while True:
        choice = input(
            "\nQRacken > Select module [1-3/99]: "
        ).strip()

        # Return to the caller when 99 is selected.
        if choice == "99":
            return "main_menu"

        if choice == "1":
            console.print(
                "\n[bold cyan]Choose a QR campaign template[/bold cyan]"
            )

            for key, (_, label) in TEMPLATES.items():
                console.print(
                    f"  [bold green]{key}[/bold green]. {label}"
                )

            console.print(
                "  [bold green]99[/bold green]. Return to module menu"
            )

            while True:
                sub = input(
                    "\nQRacken > Select QR template [1-5/99]: "
                ).strip()

                if sub == "99":
                    # Return to the module-selection menu.
                    break

                if sub in {"1", "2", "3", "4", "5"}:
                    return TEMPLATES[sub][0]

                console.print(
                    "[red]Enter a number from 1 to 5, or 99 to return.[/red]"
                )

            # Redisplay the module menu.
            console.print("\n[bold cyan]Choose an awareness module[/bold cyan]")
            console.print("  [bold green]1[/bold green]. QR security awareness campaign")
            console.print("  [bold green]2[/bold green]. Camera permission & consent demo")
            console.print("  [bold green]3[/bold green]. Social-media awareness mock page")
            console.print("  [bold green]99[/bold green]. Return to Main Menu")
            continue

        if choice == "2":
            return "camera"

        if choice == "3":
            return "socialmock"

        console.print(
            "[red]Enter 1, 2, 3, or 99.[/red]"
        )



ACCESS_METHODS = {
    "1": ("local", "Local only (this computer)"),
    "2": ("lan", "Same Wi-Fi / trusted LAN"),
    "3": ("ngrok", "ngrok public HTTPS tunnel"),
    "4": ("cloudflared", "Cloudflare Quick Tunnel (temporary HTTPS URL)"),
    "99": ("main_menu", "Return to Main Menu")
}


def _choose_access(value=None):
    console.print("\n[bold cyan]Choose participant access method[/bold cyan]")

    for key, (_, label) in ACCESS_METHODS.items():
        console.print(f"  [bold green]{key}[/bold green]. {label}")

    console.print(
        "[yellow]Public tunnels are accessible to anyone with the URL. "
        "Use only for authorized testing.[/yellow]"
    )

    if value:
        return value

    while True:
        choice = input("\nQRacken > Access method [1-4/99]: ").strip()

        if choice == "99":
            return "main_menu"

        if choice in {"1", "2", "3", "4"}:
            return ACCESS_METHODS[choice][0]

        console.print("[red]Enter 1-4 or 99 to return.[/red]")


def _tunnel_command(access, port):
    if access == "ngrok":
        exe = shutil.which("ngrok")
        if not exe:
            console.print("[red]ngrok is not installed or not on PATH. Install it and configure your auth token first.[/red]")
            return None
        return [exe, "http", str(port)]
    if access == "cloudflared":
        exe = shutil.which("cloudflared")
        if not exe:
            console.print("[red]cloudflared is not installed or not on PATH.[/red]")
            return None
        return [exe, "tunnel", "--url", f"http://127.0.0.1:{port}"]
    return None

def _run_tunnel(access, port, slug, qr_path):
    import json
    import time
    import urllib.request
    import urllib.error
    from urllib.parse import urlparse

    command = _tunnel_command(access, port)
    if not command:
        return None
    console.print(f"\n[bold cyan]Starting {access} tunnel...[/bold cyan]")
    try:
        proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, bufsize=1)
    except OSError as exc:
        console.print(f"[red]Could not start tunnel: {exc}[/red]")
        return None

    def publish_qr(public_url):
        parsed = urlparse(public_url)
        hostname = (parsed.hostname or "").lower()
        if parsed.scheme != "https":
            return False
        if access == "ngrok":
            valid = hostname.endswith(".ngrok-free.app") or hostname.endswith(".ngrok.app")
        elif access == "cloudflared":
            valid = hostname.endswith(".trycloudflare.com")
        else:
            valid = False
        if not valid:
            return False
        full_url = f"{public_url.rstrip('/')}/c/{slug}"
        try:
            make_qr(full_url, qr_path)
            console.print(f"\n[bold green]Public participant URL:[/bold green] {full_url}")
            console.print(f"[bold green]Participant QR updated:[/bold green] {qr_path}")
            return True
        except Exception as exc:
            console.print(f"[red]Could not update public QR: {exc}[/red]")
            return False

    def pump_output():
        pattern = re.compile(r"https://[A-Za-z0-9.-]+")
        if proc.stdout is None:
            return
        for line in proc.stdout:
            line = line.rstrip()
            if line:
                console.print(f"[dim]{access}:[/dim] {line}")
            if access == "cloudflared":
                match = pattern.search(line)
                if match:
                    publish_qr(match.group(0).rstrip(".,)"))

    def detect_ngrok_api():
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline and proc.poll() is None:
            for api_port in range(4040, 4050):
                try:
                    with urllib.request.urlopen(
                        f"http://127.0.0.1:{api_port}/api/tunnels", timeout=1
                    ) as response:
                        data = json.loads(response.read().decode("utf-8"))
                except (OSError, ValueError, urllib.error.URLError):
                    continue
                for tunnel in data.get("tunnels", []):
                    public_url = tunnel.get("public_url", "")
                    parsed = urlparse(public_url)
                    hostname = (parsed.hostname or "").lower()
                    if parsed.scheme != "https" or not (
                        hostname.endswith(".ngrok-free.app") or hostname.endswith(".ngrok.app")
                    ):
                        continue
                    address = str(tunnel.get("config", {}).get("addr", ""))
                    if f":{port}" not in address:
                        continue
                    if publish_qr(public_url):
                        return
            time.sleep(1)
        if proc.poll() is None:
            console.print("[yellow]Could not detect the ngrok URL automatically. Check the ngrok local API and forwarding port.[/yellow]")

    threading.Thread(target=pump_output, daemon=True).start()
    if access == "ngrok":
        threading.Thread(target=detect_ngrok_api, daemon=True).start()
    return proc


def cmd_run(args):
    data_dir = Path(args.data_dir).expanduser()
    init_db(data_dir)
    template = _choose_template(args.template)

    if template == "main_menu":
        return

    access = _choose_access(args.access)

    if access == "main_menu":
        return

    if access == "main_menu":
        return

    module_names = {
        **{slug: label for slug, label in TEMPLATES.values()},
        "camera": "Camera permission and consent demo",
        "socialmock": "Social-media awareness mock",
    }
    default_name = module_names.get(template, "Security awareness demo")
    name = args.name or input(f"QRacken > Campaign name [{default_name}]: ").strip() or default_name
    campaign = create_campaign(data_dir, template, name)

    # Local-only uses loopback. LAN and tunnel modes bind the app to all interfaces;
    # tunnels connect to loopback, and LAN users need the host's LAN IP in their QR.
    host = "127.0.0.1" if access == "local" else "0.0.0.0"
    shown_host = "127.0.0.1" if access == "local" else "YOUR-LAN-IP"
    local_url = f"http://{shown_host}:{args.port}/c/{campaign['slug']}"
    qr_path = Path(args.output).expanduser() if args.output else data_dir / f"{campaign['slug']}.png"
    qr_path.parent.mkdir(parents=True, exist_ok=True)
    make_qr(local_url, qr_path)

    console.print("\n[bold green]Campaign created.[/bold green]")
    console.print(f"Campaign: [bold]{campaign['name']}[/bold] ({campaign['slug']})")
    console.print(f"Campaign ID: {campaign['slug']}")
    console.print(f"Initial QR: {qr_path}")
    console.print(f"Data directory: {data_dir}")
    if access == "local":
        console.print(f"Local page: http://127.0.0.1:{args.port}/c/{campaign['slug']}")
        console.print("[yellow]This URL works only on this computer.[/yellow]")
    elif access == "lan":
        console.print(f"On your phone, use: http://YOUR-LAN-IP:{args.port}/c/{campaign['slug']}")
        console.print(f"After finding your PC LAN IP, regenerate the QR: qracken qr http://YOUR-LAN-IP:{args.port}/c/{campaign['slug']} -o participant-qr.png")
        console.print("[yellow]Keep this on a trusted Wi-Fi network; firewall rules may need to allow the chosen port.[/yellow]")

    if args.open and access == "local":
        threading.Timer(1.0, lambda: webbrowser.open(f"http://127.0.0.1:{args.port}/c/{campaign['slug']}")).start()

    app = create_app(data_dir)
    tunnel_proc = None
    if access in ("ngrok", "cloudflared"):
        console.print("[yellow]The landing page explicitly identifies the authorized awareness simulation. Do not imitate a real login page or collect passwords/OTPs.[/yellow]")
        tunnel_proc = _run_tunnel(access, args.port, campaign["slug"], qr_path)
        if not tunnel_proc:
            console.print("[yellow]Tunnel did not start. Install/configure the selected tool, then rerun QRacken.[/yellow]")
    try:
        app.run(host=host, port=args.port, debug=False, threaded=True)
    finally:
        if tunnel_proc:
            tunnel_proc.terminate()

def cmd_qr(args):
    path = Path(args.output).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    make_qr(args.url, path)
    console.print(f"[green]QR saved:[/green] {path}")

def cmd_stats(args):
    data_dir = Path(args.data_dir).expanduser()
    init_db(data_dir)
    s = stats(data_dir)
    table = Table(title="QRacken campaign summary")
    table.add_column("Metric")
    table.add_column("Count", justify="right")
    for k, v in s.items():
        table.add_row(k.replace("_", " ").title(), str(v))
    console.print(table)
    campaigns = campaign_list(data_dir)
    if campaigns:
        table2 = Table(title="Campaigns")
        for c in ("slug", "name", "template", "created_at"):
            table2.add_column(c.replace("_", " ").title())
        for c in campaigns:
            table2.add_row(c["slug"], c["name"], c["template"], c["created_at"])
        console.print(table2)

def cmd_export(args):
    data_dir = Path(args.data_dir).expanduser()
    init_db(data_dir)
    out = Path(args.output).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    count = export_events(data_dir, out, args.format)
    console.print(f"[green]Exported {count} event(s) to[/green] {out}")

def cmd_delete(args):
    data_dir = Path(args.data_dir).expanduser()
    init_db(data_dir)
    if not args.yes:
        answer = input("Permanently delete all QRacken event records? Type DELETE to confirm: ")
        if answer != "DELETE":
            console.print("[yellow]Cancelled.[/yellow]")
            return
    count = delete_events(data_dir)
    console.print(f"[green]Deleted {count} event record(s). Campaign definitions and QR images were kept.[/green]")

def _terminal_module_menu():
    console.print("\\n[bold cyan]QRACKEN MULTI-MODULE TOOLKIT[/bold cyan]")
    console.print("  1. QR awareness campaign (original templates)")
    console.print("  2. Camera permission/photo demo")
    console.print("  3. Social-media awareness mock")
    console.print("  4. Website safety inspection (does not clone or re-host sites)")
    console.print("  5. Campaign statistics")
    console.print("  6. Export event records")
    console.print("  7. Delete event records")
    while True:
        choice = input("\\nQRacken > Select feature [1-7]: ").strip()
        if choice in {"1", "2", "3", "4", "5", "6", "7"}:
            return choice
        console.print("[red]Enter a number from 1 to 7.[/red]")

def cmd_inspect(args):
    from urllib.parse import quote
    data_dir = Path(args.data_dir).expanduser()
    init_db(data_dir)
    target = args.url or input("QRacken > Public website URL to inspect: ").strip()
    if not target.startswith(("https://", "http://")):
        console.print("[red]Enter a full http:// or https:// URL.[/red]")
        return
    # The URL is entered in the terminal; the browser only displays the report.
    host = args.host
    app = create_app(data_dir)
    console.print(f"Website inspection page: http://127.0.0.1:{args.port}/inspect?url={quote(target, safe='')}")
    console.print("[yellow]This checks basic HTTPS/redirect metadata; it does not clone or host the target website.[/yellow]")
    app.run(host=host, port=args.port, debug=False, threaded=True)

def main():
    # With no arguments, present the module choices in the terminal, not on a webpage.
    import sys
    if len(sys.argv) == 1:
        selected = _terminal_module_menu()
        if selected == "1":
            sys.argv.extend(["run"])
        elif selected == "2":
            sys.argv.extend(["run", "--template", "camera"])
        elif selected == "3":
            sys.argv.extend(["run", "--template", "socialmock"])
        elif selected == "4":
            sys.argv.extend(["embed-test"])
        elif selected == "5":
            sys.argv.extend(["stats"])
        elif selected == "6":
            sys.argv.extend(["export"])
        elif selected == "7":
            sys.argv.extend(["delete-events"])
    parser = argparse.ArgumentParser(prog="qracken", description="Consent-based QR security awareness toolkit")
    parser.add_argument("--data-dir", default=str(_default_data_dir()), help="Local data directory (default: ~/.qracken)")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="Launch interactive template menu and start a campaign")
    run.add_argument("--template", choices=["meeting", "certificate", "training", "policy", "registration", "camera", "socialmock"], help="Skip the interactive module menu")
    run.add_argument("--access", choices=["local", "lan", "ngrok", "cloudflared"], help="Skip the access-method menu")
    run.add_argument("--name", help="Friendly campaign name")
    run.add_argument("--host", default="127.0.0.1", help="Bind address; use 0.0.0.0 only on a trusted network")
    run.add_argument("--port", type=int, default=8787)
    run.add_argument("--output", help="QR image output path")
    run.add_argument("--open", action="store_true", help="Open landing page in your browser")
    run.set_defaults(func=cmd_run)

    qr = sub.add_parser("qr", help="Generate a QR image for an existing URL")
    qr.add_argument("url")
    qr.add_argument("-o", "--output", default="qracken.png")
    qr.set_defaults(func=cmd_qr)

    st = sub.add_parser("stats", help="Show campaign and event counts")
    st.set_defaults(func=cmd_stats)

    ex = sub.add_parser("export", help="Export event records as CSV or TXT")
    ex.add_argument("--format", choices=["csv", "txt"], default="csv")
    ex.add_argument("-o", "--output", default="qracken-export.csv")
    ex.set_defaults(func=cmd_export)

    de = sub.add_parser("delete-events", help="Permanently delete stored event records")
    de.add_argument("--yes", action="store_true", help="Skip confirmation prompt")
    de.set_defaults(func=cmd_delete)

    inspect_cmd = sub.add_parser("inspect", help="Inspect a public website URL (no cloning)")
    inspect_cmd.add_argument("--url", help="Public URL to inspect")
    inspect_cmd.add_argument("--host", default="127.0.0.1")
    inspect_cmd.add_argument("--port", type=int, default=8787)
    inspect_cmd.set_defaults(func=cmd_inspect)

    args = parser.parse_args()
    if args.command == "run":
        console.print(f"[bold green]{BANNER}[/bold green]")
        console.print("[dim]Consent-based security awareness simulation toolkit[/dim]")
    args.func(args)

if __name__ == "__main__":
    main()
