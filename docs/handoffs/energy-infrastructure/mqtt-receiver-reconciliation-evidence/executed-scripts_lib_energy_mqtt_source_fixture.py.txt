"""Independent SQLite-backed synthetic Source API for owned TLS tests only.

Not a native RealityEngine PE. No control endpoints or production identities.
"""
import argparse
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import sqlite3
import ssl


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('database', 'cert', 'key', 'ca', 'port-file'):
        p.add_argument('--'+name, required=True, type=Path)
    a = p.parse_args()
    with sqlite3.connect(a.database) as db:
        db.execute('PRAGMA synchronous=FULL')
        db.execute('CREATE TABLE IF NOT EXISTS sources(id TEXT PRIMARY KEY, body TEXT NOT NULL)')
        db.execute('CREATE TABLE IF NOT EXISTS writes(id INTEGER PRIMARY KEY, source TEXT NOT NULL, body TEXT NOT NULL)')
    a.database.chmod(0o600)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def call(self):
            try:
                n = int(self.headers.get('Content-Length', '0'))
                if not 0 <= n <= 65536:
                    raise ValueError('Bounded fixture request required')
                body = json.loads(self.rfile.read(n)) if n else None
                with sqlite3.connect(a.database) as db:
                    db.execute('PRAGMA synchronous=FULL')
                    db.execute('BEGIN IMMEDIATE')
                    rows = {i: json.loads(raw) for i, raw in db.execute('SELECT * FROM sources')}
                    if self.command == 'GET' and self.path == '/api/sources':
                        result = {'sources': list(rows.values())}
                    elif self.command == 'GET' and self.path == '/fixture/status':
                        result = {'sensorWrites': db.execute('SELECT count(*) FROM writes').fetchone()[0]}
                    elif self.command == 'POST' and self.path == '/api/sources':
                        ident = body['id']
                        if ident in rows or body['active'] is not False:
                            raise ValueError('No existing identity adoption')
                        db.execute('INSERT INTO sources VALUES(?,?)', (ident, json.dumps(body)))
                        result = {'source': body}
                    elif self.command == 'PATCH' and self.path.startswith('/api/sources/'):
                        ident = self.path.removeprefix('/api/sources/')
                        if body != {'active': False}:
                            raise ValueError('Only inactive fixture patch allowed')
                        row = rows[ident]
                        row['active'] = False
                        db.execute('UPDATE sources SET body=? WHERE id=?', (json.dumps(row), ident))
                        result = {'source': row}
                    elif self.command == 'POST' and self.path.startswith('/api/sensors/'):
                        ident = self.path.removeprefix('/api/sensors/')
                        if set(body) != {'values'} or len(body['values']) != 1:
                            raise ValueError('Single observation required')
                        row = rows[ident]
                        row.update(active=True, lastValue=body['values'])
                        db.execute('INSERT INTO writes(source,body) VALUES(?,?)', (ident, json.dumps(body)))
                        db.execute('UPDATE sources SET body=? WHERE id=?', (json.dumps(row), ident))
                        result = {'source': row}
                    else:
                        raise ValueError('Unknown synthetic Source API')
                raw = json.dumps(result).encode()
                self.send_response(200)
            except Exception as exc:
                raw = json.dumps({'error': type(exc).__name__}).encode()
                self.send_response(409)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        do_GET = call
        do_POST = call
        do_PATCH = call

    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = context.maximum_version = ssl.TLSVersion.TLSv1_3
    context.load_cert_chain(a.cert, a.key)
    context.load_verify_locations(a.ca)
    context.verify_mode = ssl.CERT_REQUIRED
    server = HTTPServer(('127.0.0.1', 0), Handler)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    a.port_file.write_text(str(server.server_port))
    server.serve_forever()


if __name__ == '__main__':
    main()
