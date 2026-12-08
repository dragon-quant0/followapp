"""Admin console: API client with local backup mirror, CLI and local web UI."""

# the console page's policy, the same served locally (admin/web.py) and by the server
# (server/routes/console.py): inline style attributes are in the markup; the QR code is
# read from a blob: URL of the picked file and kept as a data: URL
CONSOLE_CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
               "img-src 'self' data: blob:; connect-src 'self'; frame-ancestors 'none'; "
               "base-uri 'none'; form-action 'self'")
