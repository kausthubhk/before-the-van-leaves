"""Local repair desk. A spoken report never creates a warehouse receipt."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json
import os
import re

import requests

from review_cases import Job, review

HOST = '127.0.0.1:8741'
KEY = os.environ.get('SARVAM_API_KEY', '')
QUESTIONS = {
    'clarify': 'क्या आपने नया बोर्ड लगाया था?',
    'locate unused': 'जो नया बोर्ड नहीं लगा, वह अभी कहाँ है?',
    'ask custody': 'पुराना खराब बोर्ड अभी कहाँ है?',
    'return pending': 'पुराना बोर्ड आपके पास है। स्टोर में वापसी बाकी है।',
    'receipt pending': 'कूरियर को देने की जानकारी मिली। स्टोर की रसीद अभी बाकी है।',
    'check evidence': 'स्टोर की रसीद और जॉब नंबर की जाँच करें।',
    'unused courier': 'नया बोर्ड कूरियर के पास है। स्टोर की रसीद अभी बाकी है।',
    'unused van': 'नया बोर्ड गाड़ी में है। स्टोर में वापसी बाकी है।',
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
            if self.path == '/preview':
                return self.reply(interpret(**fields))
            self.send_error(404)
        except (ValueError, TypeError, KeyError, AttributeError, IndexError, requests.RequestException):
            self.reply({'error': 'Turn failed. Check the input or use the typed demo.'}, 400)


if __name__ == '__main__':
    print('Open http://' + HOST)
    ThreadingHTTPServer(('127.0.0.1', 8741), Desk).serve_forever()
