"""Local repair desk. A spoken report never creates a warehouse receipt."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from contextlib import closing
import hashlib
import json
import os
import re
import sqlite3

import requests

from review_cases import Job, review

HOST = '127.0.0.1:8741'
KEY = os.environ.get('SARVAM_API_KEY', '')
DB_PATH = os.environ.get('VAN_DB_PATH', Path.home() / '.before-van-leaves.sqlite3')
QUESTIONS = {
    'clarify': 'क्या आपने नया बोर्ड लगाया था?',
    'locate unused': 'जो नया बोर्ड नहीं लगा, वह अभी कहाँ है?',
    'ask custody': 'पुराना खराब बोर्ड अभी कहाँ है?',
    'return pending': 'पुराना बोर्ड आपके पास है। स्टोर में वापसी बाकी है।',
    'receipt pending': 'कूरियर को देने की जानकारी मिली। स्टोर की रसीद अभी बाकी है।',
    'check evidence': 'स्टोर की रसीद और जॉब नंबर की जाँच करें।',
    'unused courier': 'नया बोर्ड कूरियर के पास है। स्टोर की रसीद अभी बाकी है।',
    'unused van': 'नया बोर्ड गाड़ी में है। स्टोर में वापसी बाकी है।',
    'waived': 'इस जॉब में पुराना बोर्ड लौटाना ज़रूरी नहीं है।',
    'review ready': 'रसीद का मिलान हो गया। कृपया जॉब की समीक्षा करें।',
}


def decide(installed, custody):
    if installed not in ('unclear', 'yes', 'no') or custody not in ('unknown', 'courier', 'with tech'):
        raise ValueError('invalid state')
    job = Job(installed=installed, custody=custody, evidence='pending')
    action, = review(job)
    if installed == 'no':
        action = {'courier': 'unused courier', 'with tech': 'unused van'}.get(custody, action)
    return {'installed': installed, 'custody': custody, 'action': action,
            'question': QUESTIONS[action]}


def interpret(text, installed, custody):
    """Conservative suggestions for a small, explicit demo vocabulary."""
    decide(installed, custody)
    msg = re.sub(r'[.,!?।]', ' ', text.lower()).strip()
    if '?' in text or re.search(
            r'other job|wrong job|दूसर|दुसर|गलत|maybe|शायद| or | या |कल|बाद में|आ रहा|आएगा|दूँगा|लगाऊ'
            r'|\b(tomorrow|later|will|would|might|may|should|could|coming|waiting|pending|scheduled|'
            r'uninstalled|removed|unsure|probably|if|aayega|lagana|lagaunga|dunga)\b', msg):
        return decide('unclear', 'unknown')
    neg = re.search(r'\b(not|never|no|nahi|nahin|didn.t)\b|नहीं|नही', msg)
    install = re.findall(r'\b(?:installed|replaced|changed|lagaya)\b|लगाया|लगा(?![\u0900-\u097f])|बदला|चेंज|इंस्टॉल', msg)
    if neg and re.search(r'\b(?:install|replace|change)\b', msg):
        install.append('negative verb')
    courier = re.search(r'\bcourier\b|कूरियर|कोरियर', msg)
    van = re.search(r'\bvan\b|गाड़ी|वैन|मेरे पास|with me', msg)
    if (van and courier) or (neg and (van or courier)) or re.search(r' but |लेकिन|परंतु', msg):
        return decide('unclear', 'unknown')
    if len(install) > 1:
        return decide('unclear', 'unknown')
    if install:
        answer = 'no' if neg else 'yes'
        if answer != installed:
            installed, custody = answer, 'unknown'
    if courier or van:
        custody = 'courier' if courier else 'with tech'
    if not (install or courier or van) or installed == 'unclear':
        return decide('unclear', 'unknown')
    return decide(installed, custody)


class Conflict(ValueError):
    """The caller must refresh before editing again."""


def fixture(job_id):
    job = dict(job_id=job_id, new_sku='NEW-' + job_id, old_sku='OLD-' + job_id,
               policy='waived' if job_id == '043' else 'required',
               installed='unclear', custody='unknown', scan=None)
    if job_id == '043':
        job.update(installed='yes')
    if job_id == '044':
        job.update(installed='yes', custody='courier', scan={'job_id': '044', 'sku': 'NEW-044'})
    return job


def describe(job):
    installed = job['installed']
    expected = {'yes': job['old_sku'], 'no': job['new_sku']}.get(installed)
    action = decide(installed, job['custody'])['action']
    receipt, owner = 'pending', 'Technician'
    if installed == 'yes' and job['policy'] == 'waived':
        expected, receipt, action, owner = None, 'waived', 'waived', 'Supervisor'
    elif job['scan']:
        owner = 'Supervisor'
        if job['scan'] == {'job_id': job['job_id'], 'sku': expected}:
            receipt, action = 'matched', 'review ready'
        else:
            receipt, action = 'mismatch', 'check evidence'
    elif job['custody'] == 'courier':
        owner = 'Warehouse'
    return dict(job, expected_sku=expected, receipt=receipt, owner=owner,
                action=action, question=QUESTIONS[action])


def propose(job, text):
    if not isinstance(text, str) or not 0 < len(text.strip()) <= 250:
        raise ValueError('Enter a short report.')
    if any(number != job['job_id'] for number in re.findall(r'\d+', text)):
        raise ValueError('Check the job number before continuing.')
    turn = interpret(text, job['installed'], job['custody'])
    if turn['installed'] == 'unclear':
        return dict(describe(job), action='clarify', question=QUESTIONS['clarify'])
    if turn['installed'] != job['installed'] or turn['custody'] != job['custody']:
        job['scan'] = None  # Prior evidence remains in history, never inherit a match.
    job.update(installed=turn['installed'], custody=turn['custody'])
    return describe(job)


def record(db, job, version, event_id, fingerprint, actor, summary):
    db.execute('''INSERT INTO events(job_id, version, event_id, fingerprint, actor, summary, state)
                  VALUES (?, ?, ?, ?, ?, ?, ?)''',
               (job['job_id'], version, event_id, fingerprint, actor, summary, json.dumps(job)))


def initialize():
    with closing(sqlite3.connect(DB_PATH)) as db, db:
        db.execute('''CREATE TABLE IF NOT EXISTS events(
            job_id TEXT, version INTEGER, event_id TEXT UNIQUE, fingerprint TEXT,
            actor TEXT, summary TEXT, state TEXT,
            time TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
            PRIMARY KEY(job_id, version))''')
        db.execute('BEGIN IMMEDIATE')
        for job_id in ('042', '043', '044'):
            if not db.execute('SELECT 1 FROM events WHERE job_id=?', (job_id,)).fetchone():
                summary = 'Training job loaded'
                if job_id == '044':
                    summary += ' with scan 044 / NEW-044'
                record(db, fixture(job_id), 0, 'seed-' + job_id, '', 'Simulator', summary)


def read_job(db, job_id):
    rows = db.execute('''SELECT version, state, actor, summary, time FROM events
                         WHERE job_id=? ORDER BY version DESC''', (job_id,)).fetchall()
    if not rows:
        raise ValueError('Unknown training job.')
    version, state = rows[0][:2]
    history = [dict(actor=a, summary=s, time=t) for _, _, a, s, t in rows]
    return json.loads(state), version, history


def list_jobs():
    with closing(sqlite3.connect(DB_PATH)) as db:
        jobs = []
        for job_id, in db.execute('SELECT DISTINCT job_id FROM events ORDER BY job_id'):
            job, version, history = read_job(db, job_id)
            jobs.append(dict(describe(job), version=version, history=history))
        return {'jobs': jobs}


def handle_job(path, fields):
    keys = {'job_id', 'version'}
    if path != '/preview':
        keys.add('event_id')
    if path in ('/preview', '/report'):
        keys.add('text')
    elif path == '/receipt':
        keys.update(('receipt_job_id', 'sku'))
    elif path != '/reset':
        raise ValueError('Unknown operation.')
    if set(fields) != keys or type(fields['version']) is not int or any(
            not isinstance(fields[k], str) for k in keys - {'version'}):
        raise ValueError('Invalid job fields.')
    with closing(sqlite3.connect(DB_PATH)) as db, db:
        # Acquire the writer lock before comparing versions across browser tabs.
        if path != '/preview':
            db.execute('BEGIN IMMEDIATE')
        job_id = fields['job_id']
        job, version, history = read_job(db, job_id)
        if path != '/preview':
            event_id = fields['event_id']
            if not re.fullmatch(r'[\w-]{1,80}', event_id):
                raise ValueError('Invalid event ID.')
            payload = json.dumps([path, fields], sort_keys=True).encode()
            fingerprint = hashlib.sha256(payload).hexdigest()
            prior = db.execute('SELECT fingerprint FROM events WHERE event_id=?', (event_id,)).fetchone()
            if prior:
                if prior[0] != fingerprint:
                    raise Conflict('Event ID already used. Refresh the job.')
                return dict(describe(job), version=version, history=history)
        if version != fields['version']:
            raise Conflict('This job changed. Refresh and review the latest report.')
        if path in ('/preview', '/report'):
            proposal = propose(job, fields['text'])
            if path == '/preview':
                return dict(proposal, version=version, history=history)
            if proposal['action'] == 'clarify':
                raise ValueError('Clarify the report before confirming.')
            actor = 'Technician'
            summary = f"Installed: {job['installed']} · Custody: {job['custody']}"
        elif path == '/receipt':
            current = describe(job)
            if not current['expected_sku'] or current['receipt'] == 'matched':
                raise ValueError('No receipt is outstanding.')
            scan_id, sku = fields['receipt_job_id'].strip(), fields['sku'].strip().upper()
            if not re.fullmatch(r'[0-9]{3}', scan_id) or not re.fullmatch(r'[A-Z0-9-]{1,40}', sku):
                raise ValueError('Enter a three-digit job number and SKU.')
            job['scan'] = {'job_id': scan_id, 'sku': sku}
            actor = 'Warehouse simulator'
            summary = f"{scan_id} / {sku} · {describe(job)['receipt']}"
        else:
            job = fixture(job_id)
            actor, summary = 'Simulator', 'Restored training scenario'
        record(db, job, version + 1, event_id, fingerprint, actor, summary)
        job, version, history = read_job(db, job_id)
        return dict(describe(job), version=version, history=history)


def sarvam(path, **kwargs):
    if not KEY:
        raise ValueError('No API key')
    response = requests.post('https://api.sarvam.ai/' + path,
                             headers={'api-subscription-key': KEY},
                             timeout=(5, 25), allow_redirects=False, **kwargs)
    response.raise_for_status()
    return response.json()


def transcribe(audio):
    return sarvam('speech-to-text', files={'file': ('turn.webm', audio, 'audio/webm')},
                  data={'model': 'saaras:v4', 'mode': 'codemix', 'language_code': 'hi-IN'})['transcript']


def speak(action):
    return sarvam('text-to-speech', json={'text': QUESTIONS[action], 'language_code': 'hi-IN',
                                         'model': 'bulbul:v3', 'speaker': 'shubh'})['audios'][0]


def translate_prompt(action, language):
    """Translate a fixed question only. Never send identifiers or operator text."""
    if language not in ('mr-IN', 'ta-IN', 'kn-IN'):
        raise ValueError('Unsupported prompt language')
    # Bare बोर्ड produced words for a wooden plank in live translation.
    source = QUESTIONS[action].replace('बोर्ड', 'इलेक्ट्रॉनिक सर्किट बोर्ड')
    result = sarvam('translate', json={
        'input': source, 'source_language_code': 'hi-IN',
        'target_language_code': language, 'model': 'sarvam-translate:v1',
    })['translated_text']
    if not isinstance(result, str) or not result.strip():
        raise ValueError('Empty translation')
    if any(word in result for word in ('फळी', 'ಹಲಗೆ', 'பலகை')) and 'बोर्ड' in source:
        raise ValueError('Ambiguous part translation')
    return result.strip()


class Desk(BaseHTTPRequestHandler):
    def reply(self, body, status=200, html=False):
        raw = body if html else json.dumps(body).encode()
        self.send_response(status)
        self.send_header('Content-Type', ('text/html' if html else 'application/json') + '; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.headers.get('Host') != HOST:
            return self.send_error(403)
        if self.path == '/':
            return self.reply(Path(__file__).with_name('desk.html').read_bytes(), html=True)
        if self.path == '/status':
            return self.reply({'voice': bool(KEY)})
        if self.path == '/jobs':
            return self.reply(list_jobs())
        self.send_error(404)

    def do_POST(self):
        if self.headers.get('Host') != HOST or self.headers.get('Origin') != 'http://' + HOST:
            return self.send_error(403)
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 1500000:
                return self.send_error(413)
            data = self.rfile.read(size)
            if self.path == '/listen':
                return self.reply({'text': transcribe(data)})
            fields = json.loads(data)
            if not isinstance(fields, dict):
                raise ValueError
            if self.path == '/speak':
                return self.reply({'wav': speak(fields['action'])})
            if self.path == '/translate' and set(fields) == {'action', 'language'}:
                return self.reply({'text': translate_prompt(fields['action'], fields['language'])})
            if self.path in ('/preview', '/report', '/receipt', '/reset'):
                try:
                    return self.reply(handle_job(self.path, fields))
                except Conflict as e:
                    return self.reply({'error': str(e)}, 409)
                except ValueError as e:
                    return self.reply({'error': str(e)}, 400)
            self.send_error(404)
        except (ValueError, TypeError, KeyError, AttributeError, IndexError, requests.RequestException):
            self.reply({'error': 'Turn failed. Check the input or use the typed demo.'}, 400)


if __name__ == '__main__':
    initialize()
    print('Open http://' + HOST)
    ThreadingHTTPServer(('127.0.0.1', 8741), Desk).serve_forever()
