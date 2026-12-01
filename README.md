<img src=".github/assets/banner.webp" alt="PDF Injector, a Hack The Box CTF solution" width="100%">

<br>

My solution to a Hack The Box challenge about document tracking: can you tell when a document is opened and roughly where, using a tracking beacon and a small logging server? It is a capture-the-flag exercise in web and document security.

> [!WARNING]
> This is security research for a CTF. Only use it on documents and systems you own or are explicitly authorised to test. Tracking people without their knowledge may be illegal where you live.

<br>

## In plain terms

It is a read receipt for a document, like the "Seen" tick on a message, but for a PDF you send someone.

Normally, once you send a PDF, you have no idea whether the other person opened it. This hides a tiny invisible marker inside the file, a 1x1 transparent dot. When the document is opened, the reader's device quietly pings a small server you run, and that ping tells you when it was opened, roughly where from (city and country, worked out from the internet address), and on what kind of device and browser.

You run the server, drop a PDF in to make a tracked copy, send that copy instead of the original, and watch the dashboard. Each time someone opens it, a new row appears.

A couple of honest notes. By default the location is approximate, a city rather than a street, because it comes from the internet connection and not from GPS. And this was built for a Hack The Box challenge, so it is a tool for learning how document tracking works, not for tracking people without their knowledge.

<br>

## Two modes

You can switch between two tracking modes, in the launcher menu or with a flag.

**Invisible (default).** The hidden beacon only. The reader sees nothing, and the location is worked out from their internet address, so it is city-level, not a precise point.

**Precise.** On top of the beacon, the tracked file asks the reader's browser for its exact location. The browser shows a permission prompt, and only if the reader allows it does the dashboard get a real GPS-level pin (shown as a green `GPS` tag that links to a map). If the reader declines, you still get the city-level location from their IP. This mode cannot be silent: browsers always show the prompt, by design, which is why precise tracking is opt-in for the reader and not a hidden feature.

In the launcher, option 6 flips between the two. By hand, add `-p` to make a precise copy:

```bash
python pdf_to_html_tracker.py report.pdf -p    # precise (asks the reader)
python pdf_to_html_tracker.py report.pdf       # invisible (IP only)
```

<br>

## The dashboard

The server comes with a live dashboard. Every time a tracked document is opened it appears here, with the time, approximate location, device and browser.

<img src=".github/assets/dashboard.webp" alt="The tracking dashboard, showing opens by document, location and device" width="100%">

<br>

## Quick start

No flags to remember. Run the launcher and pick from the menu:

```bash
python pdf_tracker.py
```

It can start the server, open the dashboard, turn a PDF into a tracked copy, process a whole folder, or build a test PDF.

Prefer the steps by hand?

```bash
python tracker.py                         # start the server, then open http://localhost:5000/
python pdf_to_html_tracker.py report.pdf  # make report_tracked.html
```

Share the tracked HTML instead of the PDF, and watch the opens arrive on the dashboard.

<br>

## Screenshots

<img src=".github/assets/screens.webp" alt="The project in a code editor" width="100%">

<br>

## The tools

| File | Job |
| --- | --- |
| <code>pdf_tracker.py</code> | A menu that runs everything below, no command line flags needed |
| <code>tracker.py</code> | The Flask server, live dashboard, beacon and health check |
| <code>pdf_to_html_tracker.py</code> | Converts a PDF to a trackable HTML version |
| <code>batch_pdf_tracker.py</code> | Processes several files at once |
| <code>simple_pdf_tracker.py</code> | Builds a test PDF for the challenge |
| <code>PDF_Tracker_Interface.ipynb</code> | A Jupyter interface for running it step by step |

See `QUICK_START_GUIDE.md` and `PDF_TRACKING_GUIDE.md` for the full write-up.

<br>

## Built with

<table>
  <tr><td><sub>LANGUAGE</sub></td><td>Python</td></tr>
  <tr><td><sub>SERVER</sub></td><td>Flask</td></tr>
  <tr><td><sub>PDF</sub></td><td>ReportLab</td></tr>
  <tr><td><sub>INTERFACE</sub></td><td>Jupyter</td></tr>
</table>

<br>

<sub>Built by <a href="https://github.com/AbbadonTRD">Tiago Cevallos</a> for a Hack The Box challenge.</sub>
