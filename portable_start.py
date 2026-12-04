"""Run the portable Windows package without relying on the system PATH."""

import argparse
import errno
import http.client
import json
import msvcrt
import os
import secrets
import sys
import threading
import time
import webbrowser
from contextlib import contextmanager
from pathlib import Path
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
INSTANCE_FILE = DATA / ".instance.json"
SEED_MARKER = DATA / ".seeded"
HOST = "127.0.0.1"
DEFAULT_PORT = 8765


class LocalServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True
    allow_reuse_address = False


class LocalRequests(WSGIRequestHandler):
    def address_string(self):
        return self.client_address[0]

    def log_message(self, format, *args):
        # Django logs request IDs, never the API's signed media URLs.
        return


def running_origin():
    try:
        instance = json.loads(INSTANCE_FILE.read_text(encoding="utf-8"))
        port = int(instance["port"])
        origin = f"http://{HOST}:{port}"
        connection = http.client.HTTPConnection(HOST, port, timeout=0.5)
        try:
            connection.request("GET", "/health/portable/")
            response = connection.getresponse()
            if response.status == 200 and json.loads(response.read(1024))["instance"] == instance["instance"]:
                return origin
        finally:
            connection.close()
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
        return None
    return None


@contextmanager
def instance_lock():
    with (DATA / ".lock").open("a+b") as lock:
        deadline = time.monotonic() + 120
        while True:
            lock.seek(0)
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as error:
                if error.errno != errno.EACCES or time.monotonic() > deadline:
                    raise
                if origin := running_origin():
                    yield origin
                    return
                time.sleep(0.3)
            else:
                break
        try:
            yield None
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


def bind_server(port):
    try:
        return make_server(HOST, port, None, LocalServer, LocalRequests)
    except OSError as error:
        if getattr(error, "winerror", None) not in {10013, 10048}:
            raise
        return make_server(HOST, 0, None, LocalServer, LocalRequests)


def write_state(file, value):
    temporary = file.with_name(file.name + ".tmp")
    temporary.write_text(value, encoding="utf-8")
    temporary.replace(file)


def prepare_application(origin, instance):
    if not (ROOT / "dist" / "index.html").is_file():
        raise FileNotFoundError("Frontend fayllari yetishmayapti. Butun paket papkasini ko'chiring.")
    secret_file = DATA / ".secret"
    if not secret_file.is_file():
        write_state(secret_file, secrets.token_urlsafe(64))
    os.environ.update(
        DJANGO_SETTINGS_MODULE="config.settings.portable",
        LINGUAVISION_PORTABLE_ORIGIN=origin,
        LINGUAVISION_PORTABLE_INSTANCE=instance,
    )
    sys.path.insert(0, str(ROOT / "backend"))

    from django.core.management import call_command
    from django.core.wsgi import get_wsgi_application
    from django.test.utils import override_settings

    application = get_wsgi_application()
    call_command("migrate", interactive=False, verbosity=0)
    call_command("collectstatic", interactive=False, verbosity=0)
    if not SEED_MARKER.exists():
        print("Demo videolari va mahalliy baza tayyorlanmoqda...")
        with override_settings(DEBUG=True):
            call_command("seed_demo", verbosity=0)
        write_state(SEED_MARKER, "1\n")
    return application


def filtered_application(application, port):
    def local_only(environ, start_response):
        if environ.get("HTTP_HOST") != f"{HOST}:{port}":
            start_response("400 Bad Request", [("Content-Type", "text/plain; charset=utf-8")])
            return [b"Invalid local host"]
        return application(environ, start_response)

    return local_only


def launch_browser(origin):
    try:
        if webbrowser.open(origin, new=2):
            return
    except OSError:
        pass
    print(f"Brauzerda quyidagi manzilni oching: {origin}")


def main():
    parser = argparse.ArgumentParser(description="LinguaVision AI")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("port must be between 0 and 65535")

    DATA.mkdir(exist_ok=True)
    with instance_lock() as existing:
        if existing:
            print(f"LinguaVision ishlayapti: {existing}")
            if not args.no_browser:
                launch_browser(existing)
            return

        with bind_server(args.port) as server:
            port = server.server_port
            origin = f"http://{HOST}:{port}"
            instance = secrets.token_hex(16)
            print("LinguaVision AI ishga tushmoqda...")
            application = prepare_application(origin, instance)
            server.set_app(filtered_application(application, port))
            write_state(INSTANCE_FILE, json.dumps({"origin": origin, "port": port, "instance": instance}))
            print(f"LinguaVision tayyor: {origin}")
            print("Ilovani yopish uchun ushbu oynani yoping yoki Ctrl+C bosing.")
            if not args.no_browser:
                threading.Thread(target=launch_browser, args=(origin,), daemon=True).start()
            try:
                server.serve_forever()
            finally:
                INSTANCE_FILE.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nLinguaVision to'xtatildi.")
