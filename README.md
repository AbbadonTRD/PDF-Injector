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

## How the injection works

The name is the giveaway: the tool injects a tracking beacon into a document. The catch is that you cannot reliably do that to a raw PDF. PDF readers sandbox or simply ignore the JavaScript and network requests a beacon needs, so a marker buried inside a `.pdf` usually never fires. So instead of fighting the format, the tool rebuilds the document as a web page.

Here is what happens when you inject a file:

1. **It reads the PDF.** The converter opens the file and pulls out its text, page by page (using PyMuPDF).
2. **It rebuilds it as HTML.** That text is laid back out as a standalone HTML copy that reads like the original document.
3. **It weaves in the beacon.** A 1x1 transparent image pointing at your server is dropped into the page, along with a few small event beacons: when the page opens, when the reader scrolls, how long they stay, and when they close the tab.
4. **You send the copy.** You share the resulting `report_tracked.html` instead of the original PDF.
5. **The reader opens it.** Their browser loads the page, the beacon fires, and your server records the open on the dashboard. In precise mode the page also makes the location ask and shows the debrief.

So the "injection" is really a conversion: the beacon lives in an HTML page built around the document, not inside the PDF itself. That is why the tracked file arrives as an `.html` rather than a `.pdf`.

There are three ways to do it, chosen with the batch tool's `-m` flag:

| Method | What it does | When to use it |
| --- | --- | --- |
| <code>html</code> | Converts the PDF to an HTML copy with the beacon built in | Default. Most reliable, because it needs nothing but a browser |
| <code>wrapper</code> | Keeps the original PDF and embeds it in an HTML page that carries the beacon | When the reader must see the exact original file |
| <code>both</code> | Produces both of the above | When you want a choice per recipient |

The end-to-end run is three steps: start the server, inject the PDF, send the tracked file.

```bash
python tracker.py                            # 1. start the server
python pdf_to_html_tracker.py report.pdf     # 2. inject -> report_tracked.html
# 3. send report_tracked.html, then watch the dashboard
```

As with everything here, only inject documents you own or are explicitly authorised to test.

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

## The consent trick

Precise mode cannot skip the browser's permission prompt, and neither can a real attacker. So attackers do not attack the prompt. They attack the person in front of it. The prompt is the same one every site uses. Only the story wrapped around it changes.

It usually looks like this. You open a page, and before the real prompt appears, the page shows its own friendly message:

> **Verify your region to continue**
> To show you results near you, we need to confirm your location. Please click Allow on the next prompt.

A second later the genuine browser prompt slides down. Because you were just told it is routine, you tap Allow, and that one tap hands over your exact coordinates. The same trick wears other costumes:

> **Confirm you are human**
> Quick location check to make sure you are a real visitor. Tap Allow to continue.

Nothing was hacked. You consented, because you were primed to. The defence is simple and worth repeating: a location prompt is only ever worth granting to a site you trust and that genuinely needs it. A news article, a shared document or a "verify you are human" box does not.

### Turning the trick into a lesson

This is where the project earns its place. Rather than quietly logging a reader who falls for the prompt, precise mode works the way security-awareness training does. Tools like [Hoxhunt](https://www.hoxhunt.com/) send harmless simulated phishing, and the moment someone takes the bait they see a short, friendly debrief explaining what just happened and how to spot it next time.

That is exactly what precise mode now does. A reader who taps Allow is shown, on the spot, exactly what they gave away:

> **This was a demonstration.**
> You just shared your exact location with a document someone sent you. Here is what it saw: Zurich, Switzerland, at 47.3769, 8.5417, accurate to about 18 metres. In a real attack that would now belong to a stranger. A location prompt is only ever worth granting to a site you trust and that truly needs it.

A reader who declines sees a shorter note instead, confirming they made the right call. No shame either way, and no trickery left running. Just the teachable moment. It turns an open into an understanding, which is the whole point of a Hack The Box exercise.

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
