<img src=".github/assets/banner.webp" alt="PDF Injector, a Hack The Box CTF solution" width="100%">

<br>

My solution to a Hack The Box challenge about document tracking: can you tell when a document is opened and roughly where, using a tracking beacon and a small logging server? It is a capture-the-flag exercise in web and document security.

> [!WARNING]
> This is security research for a CTF. Only use it on documents and systems you own or are explicitly authorised to test. Tracking people without their knowledge may be illegal where you live.

<br>

## Screenshots

<img src=".github/assets/screens.webp" alt="The project in a code editor" width="100%">

<br>

## The tools

| File | Job |
| --- | --- |
| <code>tracker.py</code> | A Flask logging server with a stats page and a health check |
| <code>simple_pdf_tracker.py</code> | Builds a test PDF for the challenge |
| <code>pdf_to_html_tracker.py</code> | Converts a PDF to a trackable HTML version |
| <code>batch_pdf_tracker.py</code> | Processes several files at once |
| <code>PDF_Tracker_Interface.ipynb</code> | A Jupyter interface for running it without the command line |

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
