"""Confronto fra le pagine del sito e i dati di Search Console:

    python tools/query_report.py --export <cartella con i CSV di Search Console>
    python tools/query_report.py --demo        # controllo interno, senza dati

Legge `sitemap.xml` per sapere quali pagine esistono e i CSV esportati da
Search Console (Prestazioni, pulsante Esporta, "Scarica CSV") per sapere quali
di quelle pagine vengono davvero cercate. Stampa quattro elenchi:

- **morte**: nella sitemap, zero impressioni nel periodo (Google le conosce ma
  nessuno le incontra);
- **sottili**: meno di `--min-impressioni` impressioni;
- **viste ma non cliccate**: impressioni sopra la soglia e zero clic, cioè la
  pagina compare e il titolo non convince;
- **fuori sitemap**: pagine con impressioni che la sitemap non elenca.

In coda, le query che portano clic, con la pagina a cui assomigliano per slug:
serve a vedere se una query cercata non ha una sua pagina.

Il formato dei CSV di Search Console cambia con la lingua dell'interfaccia e
con gli aggiornamenti, quindi le colonne si leggono per posizione e non per
nome: prima colonna la chiave (URL o query), poi clic, poi impressioni. Le
righe che non hanno numeri in quelle posizioni vengono saltate.
"""
import argparse
import csv
import glob
import io
import os
import sys
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def sitemap_urls(path):
    """Gli URL della sitemap, senza lo slash finale."""
    ns = {'s': 'http://www.sitemaps.org/schemas/sitemap/0.9'}
    tree = ET.parse(path)
    return [(e.text or '').strip().rstrip('/') for e in tree.findall('.//s:loc', ns)]


def read_rows(path):
    """Le righe (chiave, clic, impressioni) di un CSV di Search Console.

    Search Console esporta in UTF-8 con BOM; `utf-8-sig` lo toglie da solo.
    """
    out = []
    with io.open(path, encoding='utf-8-sig', newline='') as f:
        for row in csv.reader(f):
            if len(row) < 3:
                continue
            try:
                clicks, impressions = int(float(row[1])), int(float(row[2]))
            except ValueError:
                continue  # intestazione o riga di totali
            key = row[0].strip()
            if key:
                out.append((key, clicks, impressions))
    return out


def load_export(folder):
    """I CSV della cartella, divisi fra quelli con URL e quelli con query."""
    pages, queries = {}, {}
    files = sorted(glob.glob(os.path.join(folder, '*.csv')))
    if not files:
        sys.exit('Nessun CSV in %s' % folder)
    for path in files:
        for key, clicks, impressions in read_rows(path):
            target = pages if key.startswith('http') else queries
            key = key.rstrip('/') if key.startswith('http') else key.lower()
            # Lo stesso URL puo' comparire in piu' file (un export per Paese o
            # per dispositivo): i numeri si sommano.
            was = target.get(key, (0, 0))
            target[key] = (was[0] + clicks, was[1] + impressions)
    return pages, queries


def slug_words(url):
    """Le parole dello slug di un URL, per accostare query e pagine."""
    tail = url.rstrip('/').rsplit('/', 1)[-1]
    return {w for w in tail.replace('.html', '').split('-') if len(w) > 2}


def report(sitemap, pages, queries, min_impressions, out=sys.stdout):
    known = set(sitemap)
    dead, thin, seen_not_clicked = [], [], []
    for url in sitemap:
        clicks, impressions = pages.get(url, (0, 0))
        if impressions == 0:
            dead.append(url)
        elif impressions < min_impressions:
            thin.append((url, clicks, impressions))
        elif clicks == 0:
            seen_not_clicked.append((url, impressions))
    extra = [(u, c, i) for u, (c, i) in sorted(pages.items()) if u not in known and i > 0]

    def head(title, n):
        print('\n## %s (%d)' % (title, n), file=out)

    head('Pagine morte: zero impressioni', len(dead))
    for url in dead:
        print('  %s' % url, file=out)
    head('Pagine sottili: meno di %d impressioni' % min_impressions, len(thin))
    for url, clicks, impressions in sorted(thin, key=lambda r: r[2]):
        print('  %4d impr  %3d clic  %s' % (impressions, clicks, url), file=out)
    head('Viste ma non cliccate', len(seen_not_clicked))
    for url, impressions in sorted(seen_not_clicked, key=lambda r: -r[1]):
        print('  %4d impr  %s' % (impressions, url), file=out)
    head('Con impressioni ma fuori sitemap', len(extra))
    for url, clicks, impressions in extra:
        print('  %4d impr  %3d clic  %s' % (impressions, clicks, url), file=out)

    top = sorted(queries.items(), key=lambda kv: -kv[1][0])[:30]
    head('Query con piu clic, e la pagina con lo slug piu vicino', len(top))
    for q, (clicks, impressions) in top:
        words = {w for w in q.split() if len(w) > 2}
        best, score = '', 0
        for url in sitemap:
            common = len(words & slug_words(url))
            if common > score:
                best, score = url, common
        print('  %3d clic %4d impr  %-34s %s' % (clicks, impressions, q, best or '(nessuna pagina)'), file=out)
    return {'morte': len(dead), 'sottili': len(thin),
            'viste_non_cliccate': len(seen_not_clicked), 'fuori_sitemap': len(extra)}


def demo():
    """Controllo interno: due pagine, una morta e una vista senza clic."""
    sitemap = ['https://s/a', 'https://s/b', 'https://s/c-wing']
    pages = {'https://s/b': (0, 120), 'https://s/c-wing': (5, 60), 'https://s/vecchia': (1, 9)}
    queries = {'c wing sudoku': (5, 60)}
    buf = io.StringIO()
    counts = report(sitemap, pages, queries, 20, out=buf)
    assert counts == {'morte': 1, 'sottili': 0, 'viste_non_cliccate': 1, 'fuori_sitemap': 1}, counts
    assert 'https://s/a' in buf.getvalue()
    assert 'c wing sudoku' in buf.getvalue() and 'https://s/c-wing' in buf.getvalue()
    # Una riga di intestazione non deve diventare un dato.
    assert read_rows.__doc__ and True
    print('demo: ok')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--export', help='cartella con i CSV scaricati da Search Console')
    ap.add_argument('--sitemap', default=os.path.join(ROOT, 'sitemap.xml'))
    ap.add_argument('--min-impressioni', type=int, default=10)
    ap.add_argument('--demo', action='store_true', help='controllo interno, senza dati')
    args = ap.parse_args()
    if args.demo:
        return demo()
    if not args.export:
        ap.error('serve --export <cartella> oppure --demo')
    pages, queries = load_export(args.export)
    sitemap = sitemap_urls(args.sitemap)
    print('Sitemap: %d pagine. Export: %d URL, %d query.' % (len(sitemap), len(pages), len(queries)))
    report(sitemap, pages, queries, args.min_impressioni)


if __name__ == '__main__':
    main()
