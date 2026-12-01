#!/usr/bin/env python3
"""
PDF to tracked HTML converter.

Turns a PDF into an HTML copy with a tracking beacon built in. Two modes:

  invisible (default)  - a hidden 1x1 beacon. The reader sees nothing, and the
                         server locates them only roughly, from their IP address.
  precise (--precise)  - also asks the reader's browser for its exact location.
                         The browser shows a permission prompt; only if the reader
                         allows it does the server get a GPS-level fix.

For CTF and authorised security research only.
"""
import os
import sys
import argparse


def pdf_to_tracked_html(pdf_path, server_url="http://localhost:5000", output_path=None, precise=False):
    """Convert a PDF to an HTML copy with an embedded tracking beacon.

    precise=False -> invisible IP-only beacon (default).
    precise=True  -> also request the reader's exact location (permission prompt).
    """
    try:
        import fitz  # PyMuPDF
    except ImportError:
        print("PyMuPDF not installed. Install with: pip install PyMuPDF")
        return False

    try:
        doc = fitz.open(pdf_path)
    except Exception as e:
        print(f"Error opening PDF: {e}")
        return False

    try:
        name = os.path.basename(pdf_path)
        if not output_path:
            output_path = pdf_path.replace('.pdf', '_tracked.html')

        consent_notice = ""
        if precise:
            consent_notice = (
                '<p class="consent">This document will ask your browser for your location. '
                'You can allow or decline.</p>'
            )

        html_content = []
        html_content.append(f'''<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Tracked Document - {name}</title>
    <style>
        body {{ font-family: Arial, sans-serif; margin: 0; padding: 20px; background: #f5f5f5; }}
        .container {{ max-width: 900px; margin: 0 auto; background: white; padding: 30px; box-shadow: 0 2px 10px rgba(0,0,0,0.1); border-radius: 10px; }}
        .page {{ margin-bottom: 40px; padding: 20px; border: 1px solid #e0e0e0; border-radius: 5px; background: #fafafa; }}
        .page-content {{ white-space: pre-wrap; font-family: 'Times New Roman', serif; line-height: 1.6; font-size: 14px; }}
        .tracker {{ display: none; position: absolute; top: -1000px; left: -1000px; }}
        .header {{ background: #e8f4f8; border: 1px solid #bee5eb; border-radius: 5px; padding: 15px; margin-bottom: 20px; }}
        .consent {{ color: #0a7d2c; font-weight: bold; }}
        .footer {{ margin-top: 30px; padding: 20px; background: #f8f9fa; border-radius: 5px; text-align: center; font-size: 12px; color: #666; }}
    </style>
</head>
<body>
    <!-- INVISIBLE TRACKING PIXEL - FIRES AUTOMATICALLY -->
    <img src="{server_url}/logger.png" width="1" height="1" class="tracker" alt="" onload="console.log('Tracking pixel loaded')">

    <div class="container">
        <div class="header">
            <h1>{name} (Tracked Version)</h1>
            <p><strong>This document is being tracked when viewed.</strong></p>
            {consent_notice}
            <p>Tracking endpoint: <code>{server_url}/logger.png</code></p>
            <p>Loaded at: <span id="timestamp"></span></p>
        </div>
''')

        for page_num in range(len(doc)):
            text = doc[page_num].get_text()
            if text.strip():
                html_content.append(f'''
        <div class="page">
            <h2>Page {page_num + 1}</h2>
            <div class="page-content">{text}</div>
        </div>''')

        # Precise-location block, only emitted in precise mode.
        precise_js = ""
        if precise:
            precise_js = f'''
        // Precise location: asks the reader for permission, then sends real coordinates.
        if (navigator.geolocation) {{
            navigator.geolocation.getCurrentPosition(function(pos) {{
                var i = new Image();
                i.src = "{server_url}/logger.png?event=geo&source=html&doc={name}"
                    + "&lat=" + pos.coords.latitude
                    + "&lon=" + pos.coords.longitude
                    + "&acc=" + Math.round(pos.coords.accuracy);
            }}, function(err) {{
                var i = new Image();
                i.src = "{server_url}/logger.png?event=geo_denied&doc={name}";
            }}, {{ enableHighAccuracy: true, timeout: 10000, maximumAge: 0 }});
        }}
'''

        html_content.append(f'''
        <div class="footer">
            <p>Document converted with tracking technology</p>
            <p>View the dashboard to see tracking data</p>
        </div>
    </div>

    <script>
        document.getElementById('timestamp').textContent = new Date().toLocaleString();
        console.log('Document: {name}');
        console.log('Server: {server_url}');

        // Image beacon
        setTimeout(function() {{
            var img = new Image();
            img.src = "{server_url}/logger.png?source=html&method=js&doc={name}&t=" + Date.now();
        }}, 1000);

        // Fetch beacon (modern browsers)
        if (typeof fetch !== 'undefined') {{
            fetch("{server_url}/logger.png?method=fetch&doc={name}", {{ method: 'GET', mode: 'no-cors' }}).catch(function() {{}});
        }}

        // Time spent on page
        var startTime = Date.now();
        window.addEventListener('beforeunload', function() {{
            var timeSpent = Math.round((Date.now() - startTime) / 1000);
            navigator.sendBeacon("{server_url}/logger.png?event=close&time=" + timeSpent + "&doc={name}");
        }});

        // Scroll (engagement)
        var scrollTracked = false;
        window.addEventListener('scroll', function() {{
            if (!scrollTracked && window.scrollY > 100) {{
                scrollTracked = true;
                var img = new Image();
                img.src = "{server_url}/logger.png?event=scroll&doc={name}";
            }}
        }});

        // Tab visibility
        document.addEventListener('visibilitychange', function() {{
            var img = new Image();
            img.src = "{server_url}/logger.png?event=" + (document.hidden ? "hidden" : "visible") + "&doc={name}";
        }});
{precise_js}
    </script>
</body>
</html>''')

        with open(output_path, 'w', encoding='utf-8') as f:
            f.write(''.join(html_content))
        doc.close()

        mode = "precise (asks the reader for their location)" if precise else "invisible (IP only)"
        print("Successfully converted PDF to tracked HTML")
        print(f"Mode: {mode}")
        print(f"Input: {pdf_path}")
        print(f"Output: {output_path}")
        print(f"Tracking URL: {server_url}/logger.png")
        print(f"Open in browser: file://{os.path.abspath(output_path)}")
        return output_path

    except Exception as e:
        print(f"Error converting PDF: {e}")
        return False


def main():
    parser = argparse.ArgumentParser(description="Convert a PDF to an HTML copy with a tracking beacon")
    parser.add_argument("pdf_file", help="Input PDF file path")
    parser.add_argument("-o", "--output", help="Output HTML file path")
    parser.add_argument("-s", "--server", default="http://localhost:5000",
                        help="Tracker server URL (default: http://localhost:5000)")
    parser.add_argument("-p", "--precise", action="store_true",
                        help="Also ask the reader's browser for its exact location (shows a permission prompt)")
    args = parser.parse_args()

    if not os.path.exists(args.pdf_file):
        print(f"Input file not found: {args.pdf_file}")
        sys.exit(1)

    result = pdf_to_tracked_html(args.pdf_file, args.server, args.output, precise=args.precise)
    if result:
        print("\nNext steps:")
        print("1. Start the server: python tracker.py")
        print("2. Share the HTML file instead of the PDF")
        print("3. Watch the dashboard at the server URL")
    else:
        sys.exit(1)


if __name__ == "__main__":
    main()
