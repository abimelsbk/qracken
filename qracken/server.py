import ipaddress
import re
import socket
import uuid
from pathlib import Path
from urllib.parse import urlparse

import requests
from flask import Flask, abort, jsonify, render_template, request
from werkzeug.utils import secure_filename

from .storage import init_db, log_event, campaign_list


TEMPLATES = {
    "meeting": (
        "Online meeting invitation",
        "A meeting invitation QR code can lead to a fake sign-in or unexpected page.",
    ),
    "certificate": (
        "Certificate download",
        "A certificate QR code can be used to lure people into sharing personal details.",
    ),
    "training": (
        "Cyber wellness training",
        "Training links should be checked before you submit information.",
    ),
    "policy": (
        "Policy update",
        "Unexpected policy-update QR codes should be verified with the organization.",
    ),
    "registration": (
        "Event registration",
        "Check the destination and the requested information before registering.",
    ),
}


def parse_agent(ua):
    u = (ua or "").lower()

    if "android" in u:
        os_family = "Android"
    elif "iphone" in u or "ipad" in u or "ios" in u:
        os_family = "iOS"
    elif "windows" in u:
        os_family = "Windows"
    elif "mac os" in u or "macintosh" in u:
        os_family = "macOS"
    elif "linux" in u:
        os_family = "Linux"
    else:
        os_family = "Unknown"

    if "edg/" in u:
        browser = "Edge"
    elif "opr/" in u or "opera" in u:
        browser = "Opera"
    elif "firefox/" in u:
        browser = "Firefox"
    elif "chrome/" in u and "chromium" not in u:
        browser = "Chrome"
    elif "safari/" in u and "chrome/" not in u:
        browser = "Safari"
    else:
        browser = "Unknown"

    return os_family, browser


def create_app(data_dir):
    data_dir = Path(data_dir)
    init_db(data_dir)

    app = Flask(__name__)
    app.config["DATA_DIR"] = str(data_dir)

    @app.get("/")
    def index():
        campaigns = campaign_list(data_dir)
        return render_template("index.html", campaigns=campaigns)

    @app.get("/c/<slug>")
    def landing(slug):
        from .storage import connect

        with connect(data_dir) as con:
            campaign = con.execute(
                "SELECT * FROM campaigns WHERE slug=?", (slug,)
            ).fetchone()

        if not campaign:
            abort(404)

        # Before consent, record only a timestamped scan count and campaign ID.
        log_event(data_dir, slug, "scan")
        template_key = campaign["template"]

        if template_key == "camera":
            return render_template("camera.html", campaign=dict(campaign))

        if template_key == "socialmock":
            return render_template("socialmock.html", campaign=dict(campaign))

        title, lesson = TEMPLATES.get(template_key, TEMPLATES["training"])
        return render_template(
            "landing.html",
            campaign=dict(campaign),
            title=title,
            lesson=lesson,
        )

    @app.post("/submit/<slug>")
    def submit(slug):
        from .storage import connect

        with connect(data_dir) as con:
            campaign = con.execute(
                "SELECT * FROM campaigns WHERE slug=?", (slug,)
            ).fetchone()

        if not campaign:
            abort(404)

        name = (request.form.get("name") or "").strip()[:120]
        email = (request.form.get("email") or "").strip()[:254]
        consent_data = request.form.get("consent_data") == "yes"
        consent_ip = request.form.get("consent_ip") == "yes"
        consent_location = request.form.get("consent_location") == "yes"
        lat = lon = None

        try:
            if consent_location:
                lat = float(request.form.get("latitude", ""))
                lon = float(request.form.get("longitude", ""))
                if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                    lat = lon = None
        except (TypeError, ValueError):
            lat = lon = None

        if not consent_data:
            return render_template(
                "result.html",
                saved=False,
                message="No data was saved because consent was not given.",
            ), 400

        if not name or not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
            title, lesson = TEMPLATES.get(
                campaign["template"], TEMPLATES["training"]
            )
            return render_template(
                "landing.html",
                campaign=dict(campaign),
                title=title,
                lesson=lesson,
                error="Enter a name and valid email address.",
            ), 400

        user_agent = request.headers.get("User-Agent", "")[:400]
        os_family, browser = parse_agent(user_agent)
        ip_address = request.remote_addr if consent_ip else None

        log_event(
            data_dir,
            slug,
            "submission",
            participant_name=name,
            participant_email=email,
            user_agent=user_agent,
            os_family=os_family,
            browser_family=browser,
            ip_address=ip_address,
            latitude=lat,
            longitude=lon,
            consent_ip=int(consent_ip),
            consent_location=int(consent_location and lat is not None),
            notes="participant consented to data collection",
        )

        maps_url = (
            f"https://www.google.com/maps?q={lat},{lon}"
            if lat is not None and lon is not None
            else None
        )
        return render_template(
            "result.html",
            saved=True,
            message=(
                "Your request has been recorded for this awareness demonstration. "
                "No email has been sent automatically."
            ),
            maps_url=maps_url,
        )

    @app.post("/camera-submit/<slug>")
    def camera_submit(slug):
        """Store an image only after the participant explicitly submits it."""
        from .storage import connect

        with connect(data_dir) as con:
            campaign = con.execute(
                "SELECT * FROM campaigns WHERE slug=?", (slug,)
            ).fetchone()

        if not campaign or campaign["template"] != "camera":
            abort(404)

        if request.form.get("consent_photo") != "yes":
            return render_template(
                "result.html",
                saved=False,
                message="No photo was saved because explicit consent was not given.",
            ), 400

        photo = request.files.get("photo")
        if not photo or not photo.filename:
            return render_template(
                "result.html",
                saved=False,
                message="No photo was uploaded. Nothing was saved.",
            ), 400

        if photo.mimetype not in ("image/jpeg", "image/png", "image/webp"):
            return render_template(
                "result.html",
                saved=False,
                message="Unsupported image type. Use JPEG, PNG, or WebP.",
            ), 400

        raw = photo.stream.read(5 * 1024 * 1024 + 1)
        if not raw or len(raw) > 5 * 1024 * 1024:
            return render_template(
                "result.html",
                saved=False,
                message="The image is empty or exceeds the 5 MiB limit.",
            ), 400

        extension = {
            "image/jpeg": ".jpg",
            "image/png": ".png",
            "image/webp": ".webp",
        }[photo.mimetype]
        capture_dir = data_dir / "camera-consent-demo"
        capture_dir.mkdir(parents=True, exist_ok=True)
        filename = f"{slug}-{uuid.uuid4().hex}{extension}"
        target = capture_dir / secure_filename(filename)
        target.write_bytes(raw)

        log_event(
            data_dir,
            slug,
            "camera_capture",
            notes=f"consented photo saved: {filename}",
        )
        return render_template(
            "result.html",
            saved=True,
            message=(
                "Your photo was saved for this explicitly consented "
                "camera-awareness demonstration. Contact the organizer for deletion."
            ),
        )

    @app.post("/social-demo/<slug>")
    def social_demo(slug):
        from .storage import connect

        with connect(data_dir) as con:
            campaign = con.execute(
                "SELECT * FROM campaigns WHERE slug=?", (slug,)
            ).fetchone()

        if not campaign or campaign["template"] != "socialmock":
            abort(404)

        # This mock records only the participant's choice, never credentials.
        action = request.form.get("action", "")
        if action not in ("inspect", "report"):
            abort(400)

        log_event(
            data_dir,
            slug,
            f"social_mock_{action}",
            notes="brand-neutral social media awareness mock; no credentials collected",
        )
        message = (
            "Good catch: you chose to inspect the mock social post."
            if action == "inspect"
            else "You reported the mock post. Verify suspicious posts using the platform's official app or website."
        )
        return render_template("result.html", saved=True, message=message)

    @app.route("/inspect")
    def inspect_site():
        target = (request.args.get("url") or "").strip()
        result = None

        if target:
            parsed = urlparse(target)
            if (
                parsed.scheme not in ("http", "https")
                or not parsed.hostname
                or parsed.username
                or parsed.password
            ):
                result = {"error": "Enter a complete http:// or https:// URL."}
            else:
                try:
                    # Basic public-host check; redirects are inspected after request.
                    ip = socket.gethostbyname(parsed.hostname)
                    if not ipaddress.ip_address(ip).is_global:
                        raise ValueError("Private or internal hosts are not allowed.")

                    response = requests.get(
                        target,
                        timeout=8,
                        allow_redirects=True,
                        stream=True,
                        headers={"User-Agent": "QRacken-Awareness-Inspector/1.0"},
                    )
                    result = {
                        "submitted_url": target,
                        "final_url": response.url,
                        "status_code": response.status_code,
                        "uses_https": urlparse(response.url).scheme == "https",
                        "redirect_count": len(response.history),
                        "server_header": response.headers.get("Server", "Not disclosed"),
                        "note": "Basic inspection only; no page cloning or credential collection.",
                    }
                    response.close()
                except Exception as exc:
                    result = {"error": str(exc)}

        return render_template("inspect.html", result=result, target=target)

    @app.get("/health")
    def health():
        return jsonify({"status": "ok", "app": "qracken"})

    @app.get("/embed-test")
    def embed_test():
        """Visible iframe test for a website the operator is authorized to embed."""
        target_url = (request.args.get("url") or "").strip()
        parsed = urlparse(target_url)

        if (
            parsed.scheme not in ("http", "https")
            or not parsed.hostname
            or parsed.username
            or parsed.password
        ):
            abort(400, "Provide a valid HTTP or HTTPS website URL.")

        # This route displays the target in an iframe; remote frame restrictions
        # such as X-Frame-Options and CSP frame-ancestors still apply.
        return render_template("embed_test.html", target_url=target_url)

    return app
