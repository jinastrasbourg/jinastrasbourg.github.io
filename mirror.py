#!/usr/bin/env python3
"""Make a copy of the public files of jinastrasbourg.fr in ./out, ready for GitHub Pages.

    python3 mirror.py                              reads https://jinastrasbourg.fr
    ORIGIN=http://localhost:8080 python3 mirror.py     (test against another address)

The list of the files comes from the site itself (/files.txt: one "sha256 path" a line, written by its build);
while the site has no such list, from paths.txt beside this script (one path a line). Only what the site shows to
everyone is copied: what is closed there never gets here, what is removed there disappears here at the next run.
The editing panel is left out.

Differences with the original, and no others:
  - GitHub Pages cannot send the site's security headers, so those that a page may carry itself are written in it
    (Content-Security-Policy, referrer), with noindex and the address of the original page (canonical);
  - HOST_LINE below: the line that names the host, once it is approved;
  - a page beside a folder of the same name (/journal and /journal/...) is saved under both names;
  - an address that does not exist leads to the home page.

If one file cannot be read, or is not the one the list names, the run stops and nothing is published: the copy that
is online stays as it is. Only Python's own library is used. No file of the site is kept in this repository (some of
its typefaces may not be redistributed).
"""
import concurrent.futures as cf, hashlib, html, os, re, shutil, sys, time, urllib.error, urllib.parse, urllib.request

ORIGIN = os.environ.get('ORIGIN', 'https://jinastrasbourg.fr').rstrip('/')
COPY = os.environ.get('COPY', '').rstrip('/')         # address of the copy: nothing is done when it is up to date
PUBLIC = 'https://jinastrasbourg.fr'
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.getcwd(), 'out')
# (old line, new line) of the legal notice; None until its wording is approved
HOST_LINE = None
DEFAULT_CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
               "font-src 'self'; media-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'self'; "
               "form-action 'none'; upgrade-insecure-requests")


def get(url, may_miss=False):
    for attempt in range(4):
        req = urllib.request.Request(url, headers={'User-Agent': 'jina-copy (+https://jinastrasbourg.fr)', 'Accept': '*/*'})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read(), r.headers
        except urllib.error.HTTPError as e:
            if may_miss and e.code in (404, 410):
                return None, None
            error = e
        except Exception as e:
            error = e
        time.sleep(3 * (attempt + 1))
    if may_miss:
        return None, None
    sys.exit('stopped: %s: %s' % (url, error))


def address(name):
    """The file of the build -> its clean address on the site (journal/satrapi.html -> /journal/satrapi)."""
    if name == 'index.html' or name.endswith('/index.html'):
        return '/' + name[:-len('index.html')]
    return '/' + (name[:-5] if name.endswith('.html') else name)


def mail(code):
    b = bytes.fromhex(code)
    return ''.join(chr(c ^ b[0]) for c in b[1:])


def page(name, headers, body):
    text = body.decode('utf-8')
    # what Cloudflare may add on the way (visit counter, hidden mail addresses) has no meaning here
    text = re.sub(r'<script[^>]*(?:cloudflareinsights|/cdn-cgi/)[^>]*>\s*</script>', '', text)
    text = re.sub(r'<a href="/cdn-cgi/l/email-protection" class="__cf_email__" data-cfemail="([0-9a-f]+)">.*?</a>',
                  lambda m: mail(m[1]), text)
    text = re.sub(r'<span class="__cf_email__" data-cfemail="([0-9a-f]+)">.*?</span>', lambda m: mail(m[1]), text)
    text = re.sub(r'/cdn-cgi/l/email-protection#([0-9a-f]+)', lambda m: 'mailto:' + mail(m[1]), text)
    if '/cdn-cgi/' in text:
        sys.exit('stopped: %s has an address of Cloudflare that this script does not know' % name)
    csp = headers.get('Content-Security-Policy') or DEFAULT_CSP
    rules = [re.sub(r'\s+https://(?:static\.)?cloudflareinsights\.com', '', r.strip()) for r in csp.split(';') if r.strip()]
    rules = [r for r in rules if not r.startswith(('frame-ancestors', 'report-', 'sandbox'))]
    head = '<meta http-equiv="Content-Security-Policy" content="%s">\n' % '; '.join(rules).replace('"', '&quot;')
    head += '<meta name="referrer" content="strict-origin-when-cross-origin">\n'
    if 'name="robots"' not in text:
        head += '<meta name="robots" content="noindex">\n'
    if 'rel="canonical"' not in text:
        head += '<link rel="canonical" href="%s%s">\n' % (PUBLIC, address(name))
    text, n = re.subn(r'<meta charset="utf-8">\n?', lambda m: m[0] + head, text, count=1, flags=re.I)
    if n != 1:
        sys.exit('stopped: no <meta charset> in %s' % name)
    return text.encode('utf-8')


def one(item):
    name, wanted = item
    for attempt in range(3):
        body, headers = get(ORIGIN + urllib.parse.quote(address(name)))
        if name.endswith('.html'):
            return name, page(name, headers, body)
        if not wanted or hashlib.sha256(body).hexdigest() == wanted:
            if HOST_LINE and name.endswith('.js'):
                body = body.replace(HOST_LINE[0].encode(), HOST_LINE[1].encode())
            return name, body
        time.sleep(5)
    sys.exit('stopped: %s is not the file that the list names' % name)


def tell(changed):
    print('changed' if changed else 'the copy is up to date')
    if os.environ.get('GITHUB_OUTPUT'):
        open(os.environ['GITHUB_OUTPUT'], 'a').write('changed=%s\n' % ('true' if changed else 'false'))


def main():
    listed, _ = get(ORIGIN + '/files.txt', may_miss=True)
    if listed is None or b'<' in listed:
        listed = open(os.path.join(HERE, 'paths.txt'), 'rb').read()
    items = []
    for line in listed.decode('utf-8').splitlines():
        m = re.fullmatch(r'(?:([0-9a-f]{64}) )?([\w\-./]+)', line.strip())
        if m and '..' not in m[2] and not m[2].startswith(('/', 'admin/', '_')):
            items.append((m[2], m[1]))
        elif line.strip() and not line.startswith('#'):
            sys.exit('stopped: a line of the list is not understood: %r' % line[:80])
    names = {n for n, _ in items}
    if 'index.html' not in names or len(names) < 30:
        sys.exit('stopped: the list is too short (%d)' % len(names))
    mark = hashlib.sha256(listed + open(os.path.abspath(__file__), 'rb').read()).hexdigest()
    if COPY and items[0][1]:                              # a list with sha256: compare before downloading anything
        online, _ = get(COPY + '/copy.txt', may_miss=True)
        if online and online.decode('ascii', 'replace').strip() == mark:
            return tell(False)

    with cf.ThreadPoolExecutor(6) as pool:
        files = dict(pool.map(one, items))
    for name in list(files):                              # /journal beside /journal/<piece>
        if name.endswith('.html') and any(f.startswith(name[:-5] + '/') for f in names):
            files.setdefault(name[:-5] + '/index.html', files[name])
    files['404.html'] = (b'<!doctype html><meta charset="utf-8"><meta name="robots" content="noindex">'
                         b'<meta http-equiv="refresh" content="0; url=/">\n')
    files['copy.txt'] = (mark + '\n').encode()
    shutil.rmtree(OUT, ignore_errors=True)
    for name, body in files.items():
        p = os.path.join(OUT, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, 'wb').write(body)
    print('%d files, %.1f MB' % (len(files), sum(map(len, files.values())) / 1e6))
    tell(True)


if __name__ == '__main__':
    main()
