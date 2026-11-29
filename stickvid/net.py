"""Make web requests trust the computer's own certificates too.

Python's `requests` only trusts its own built-in list of certificates. Antivirus programs that scan encrypted
web traffic (Bitdefender "Encrypted Web Scan", Kaspersky, Avast, ESET…) and company networks put their own
certificate in the middle, which Windows and browsers trust but Python doesn't, so every download fails with
"SSL: CERTIFICATE_VERIFY_FAILED". This adds the Windows (or macOS/Linux) certificate store on top of the
built-in list. Nothing is turned off: connections are still fully checked.
"""
import ssl

_done = False


def system_context():
    ctx = ssl.create_default_context()  # loads the operating system's trusted certificates
    try:
        import certifi
        ctx.load_verify_locations(certifi.where())
    except Exception:
        pass
    return ctx


def use_system_certificates():
    """Patch requests once so all its connections also trust the system certificate store."""
    global _done
    if _done:
        return True
    try:
        import truststore  # if it happens to be installed, it's the most complete way
        truststore.inject_into_ssl()
        _done = True
        return True
    except Exception:
        pass
    try:
        from requests.adapters import HTTPAdapter
    except Exception:
        return False
    orig_pool, orig_proxy = HTTPAdapter.init_poolmanager, HTTPAdapter.proxy_manager_for

    def init_poolmanager(self, *a, **kw):
        kw.setdefault("ssl_context", system_context())
        return orig_pool(self, *a, **kw)

    def proxy_manager_for(self, proxy, **kw):
        kw.setdefault("ssl_context", system_context())
        return orig_proxy(self, proxy, **kw)
    HTTPAdapter.init_poolmanager = init_poolmanager
    HTTPAdapter.proxy_manager_for = proxy_manager_for
    _done = True
    return True


def friendly(e):
    """A plain explanation for connection errors."""
    t = str(e)
    if "CERTIFICATE_VERIFY_FAILED" in t or "SSLError" in type(e).__name__ or "SSL" in t:
        return ("Secure connection blocked (SSL certificate error). This is usually an antivirus that scans "
                "encrypted web traffic (e.g. Bitdefender 'Encrypted Web Scan') or a company network. Try again "
                "after a restart of the app; if it keeps happening, add this app's folder (python.exe in .venv) "
                "as an exception in the antivirus, or download the newest version from the GitHub page.\n\n"
                f"Details: {t[:300]}")
    return t
