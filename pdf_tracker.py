#!/usr/bin/env python3
"""
PDF Injector - one-stop launcher.

A friendly text menu over the whole toolkit, so you never have to remember
a single command-line flag. Run it with:

    python pdf_tracker.py

For CTF and authorised security research only.
"""

import os
import sys
import time
import subprocess
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable or "python"
DEFAULT_SERVER = "http://localhost:5000"

# One background server process started from this menu (if any).
_server = None


def clear():
    os.system("cls" if os.name == "nt" else "clear")


def rule(char="-", width=52):
    print(char * width)


def header(server_url):
    clear()
    rule("=")
    print("  PDF INJECTOR")
    print("  Document tracking toolkit")
    rule("=")
    running = _server is not None and _server.poll() is None
    print(f"  Server : {server_url}   [{'running' if running else 'stopped'}]")
    rule()


def ask(prompt, default=""):
    try:
        value = input(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        return default
    return value or default


def run_script(args, wait=True):
    """Run one of the bundled scripts and surface its output."""
    cmd = [PY] + args
    print(f"\n> {' '.join(cmd)}\n")
    try:
        if wait:
            subprocess.run(cmd, cwd=HERE, check=False)
            return None
        return subprocess.Popen(cmd, cwd=HERE)
    except FileNotFoundError as exc:
        print(f"  Could not run it: {exc}")
        return None


def start_server(server_url):
    global _server
    if _server is not None and _server.poll() is None:
        print("\n  The server is already running.")
    else:
        print("\n  Starting the tracking server in the background...")
        _server = run_script(["tracker.py"], wait=False)
        time.sleep(2)
        if _server and _server.poll() is None:
            print(f"  Running. Dashboard: {server_url}")
        else:
            print("  The server did not stay up. Try option 1 again,")
            print("  or run 'python tracker.py' in its own window to see why.")
    if _server and _server.poll() is None:
        if ask("  Open the dashboard now? [Y/n] ", "y").lower() != "n":
            webbrowser.open(server_url)
    pause()


def open_dashboard(server_url):
    print(f"\n  Opening {server_url}")
    webbrowser.open(server_url)
    print("  If nothing opens, make sure the server is started (option 1).")
    pause()


def track_single(server_url):
    print("\n  Track a single PDF")
    print("  This makes a tracked HTML copy you share instead of the PDF.")
    path = ask("  Path to the PDF: ")
    if not path:
        print("  Cancelled.")
        return pause()
    path = path.strip().strip('"').strip("'")
    if not os.path.exists(path):
        print(f"  File not found: {path}")
        return pause()
    run_script(["pdf_to_html_tracker.py", path, "-s", server_url])
    pause()


def track_folder(server_url):
    print("\n  Track every PDF in a folder")
    folder = ask(f"  Folder [current: {HERE}]: ", HERE).strip().strip('"').strip("'")
    if not os.path.isdir(folder):
        print(f"  Not a folder: {folder}")
        return pause()
    print("  Method:  1) HTML copy (recommended)   2) wrapper   3) both")
    choice = ask("  Pick [1]: ", "1")
    method = {"1": "html", "2": "wrapper", "3": "both"}.get(choice, "html")
    run_script(["batch_pdf_tracker.py", "-f", folder, "-s", server_url, "-m", method])
    pause()


def make_test_pdf(server_url):
    print("\n  Create a test tracked PDF")
    print("  Builds a small sample PDF wired to the tracker, for a quick test.")
    run_script(["simple_pdf_tracker.py"])
    pause()


def change_server(server_url):
    print(f"\n  Current server URL: {server_url}")
    new = ask("  New URL (blank to keep): ")
    if new:
        print(f"  Using {new}")
        return new
    return server_url


def pause():
    try:
        input("\n  Press Enter to return to the menu...")
    except (EOFError, KeyboardInterrupt):
        pass


def menu():
    server_url = DEFAULT_SERVER
    actions = {
        "1": ("Start the tracking server", start_server),
        "2": ("Open the dashboard", open_dashboard),
        "3": ("Track a single PDF", track_single),
        "4": ("Track every PDF in a folder", track_folder),
        "5": ("Create a test tracked PDF", make_test_pdf),
        "6": ("Change the server URL", None),
        "7": ("Quit", None),
    }
    while True:
        header(server_url)
        for key in sorted(actions):
            print(f"   {key}   {actions[key][0]}")
        rule()
        choice = ask("  Choose an option: ")

        if choice == "7":
            break
        if choice == "6":
            server_url = change_server(server_url)
            continue
        action = actions.get(choice)
        if not action or action[1] is None:
            print("\n  Please pick a number from the list.")
            pause()
            continue
        action[1](server_url)

    if _server is not None and _server.poll() is None:
        print("\n  The tracking server is still running in the background.")
        print("  Close its window, or stop it from your task manager, when you are done.")
    print("  Bye.")


if __name__ == "__main__":
    try:
        menu()
    except KeyboardInterrupt:
        print("\n  Bye.")
