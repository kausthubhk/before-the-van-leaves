import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import handover as h


class RepairDesk(unittest.TestCase):
    def test_correction(self):
        a = h.interpret('बोर्ड नहीं लगाया', 'unclear', 'unknown')
        self.assertEqual(a['action'], 'locate unused')
        b = h.interpret('Installed', a['installed'], 'with tech')
        self.assertEqual(b['action'], 'ask custody')
        self.assertEqual(h.interpret('Courier ko diya', 'yes', 'unknown')['action'], 'receipt pending')

    def test_same_van_different_parts(self):
        for installed, expected in [('yes', 'return pending'), ('no', 'unused van')]:
            self.assertEqual(h.interpret('In the van', installed, 'unknown')['action'], expected)

    def test_review_ambiguous(self):
        for msg in ['wrong job', 'शायद', 'not with me', 'van or courier', 'hello',
                    'uninstalled', 'will install', 'courier coming', 'nahi lagaya lagaya',
                    'replacement', 'installed?', 'कूरियर आ रहा है', 'कल लगाऊँगा']:
            self.assertEqual(h.interpret(msg, 'yes', 'unknown')['action'], 'clarify')

    def test_no_receipt_from_voice(self):
        with self.assertRaises(ValueError):
            h.decide('yes', 'received')
        self.assertEqual(h.interpret('warehouse received it', 'yes', 'unknown')['action'], 'clarify')

    @patch.object(h, 'sarvam')
    def test_voice_contract(self, service):
        service.return_value = {'transcript': 'installed'}
        self.assertEqual(h.transcribe(b'test'), 'installed')
        self.assertEqual(service.call_args.kwargs['data']['model'], 'saaras:v4')
        service.return_value = {'audios': ['test']}
        self.assertEqual(h.speak('ask custody'), 'test')
        self.assertEqual(service.call_args.kwargs['json']['text'], h.QUESTIONS['ask custody'])


class JobHistory(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        override = patch.object(h, 'DB_PATH', Path(folder.name) / 'jobs.db')
        override.start()
        self.addCleanup(override.stop)
        h.initialize()

    def report(self, version, text, job_id='042'):
        return h.handle_job('/report', dict(job_id=job_id, version=version,
                                            event_id=f'report-{job_id}-{version}', text=text))

    def scan(self, version, sku, receipt_job_id='042', job_id='042'):
        return h.handle_job('/receipt', dict(job_id=job_id, version=version,
                                            event_id=f'scan-{job_id}-{version}',
                                            receipt_job_id=receipt_job_id, sku=sku))

    def test_three_fixtures_and_waiver_only_for_removed_board(self):
        a, b, c = h.list_jobs()['jobs']
        self.assertEqual((a['action'], b['receipt'], c['receipt']), ('clarify', 'waived', 'mismatch'))
        with self.assertRaises(ValueError):
            self.scan(0, 'OLD-043', '043', '043')
        self.assertEqual(self.report(0, 'Not installed', '043')['expected_sku'], 'NEW-043')
        self.assertEqual(self.scan(0, 'OLD-044', '044', '044')['receipt'], 'matched')

    def test_correction_and_late_reversal(self):
        self.assertEqual(self.report(0, 'नया बोर्ड नहीं लगाया')['expected_sku'], 'NEW-042')
        self.assertEqual(self.report(1, 'गाड़ी में है')['action'], 'unused van')
        job = self.report(2, 'बोर्ड लगाया')
        self.assertEqual((job['expected_sku'], job['custody']), ('OLD-042', 'unknown'))
        self.assertEqual(self.report(3, 'कूरियर को दिया')['receipt'], 'pending')
        self.assertEqual(self.scan(4, 'OLD-042', '044')['receipt'], 'mismatch')
        self.assertEqual(self.scan(5, 'NEW-042')['receipt'], 'mismatch')
        self.assertEqual(self.scan(6, 'OLD-042')['receipt'], 'matched')
        reopened = self.report(7, 'Not installed')
        self.assertEqual((reopened['receipt'], reopened['expected_sku']), ('pending', 'NEW-042'))
        self.assertEqual(self.scan(8, 'NEW-042')['action'], 'review ready')

    def test_preview_is_read_only_and_cannot_create_receipts(self):
        self.report(0, 'Installed')
        fields = dict(job_id='042', version=1, text='Courier ko diya')
        self.assertEqual(h.handle_job('/preview', fields)['receipt'], 'pending')
        for extra in [dict(receipt='matched'), dict(policy='waived'), dict(bill=100)]:
            with self.assertRaises(ValueError):
                h.handle_job('/report', dict(fields, event_id='attempt', **extra))
        for text in ['installed but not installed', 'शायद', 'installed tomorrow',
                     'warehouse received', 'job 044 installed', 'not with me', 'van or courier']:
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.report(1, text)
        self.assertEqual(h.list_jobs()['jobs'][0]['action'], 'ask custody')

    def test_retry_is_idempotent_and_restart_preserves_history(self):
        first = self.report(0, 'Installed')
        self.assertEqual(first, self.report(0, 'Installed'))
        with self.assertRaises(h.Conflict):
            self.report(0, 'Not installed')
        h.initialize()
        self.assertEqual(h.list_jobs()['jobs'][0], first)
        restored = h.handle_job('/reset', dict(job_id='042', version=1, event_id='reset-1'))
        self.assertEqual((restored['version'], restored['action']), (2, 'clarify'))
        self.assertEqual(restored['history'][1:], first['history'])

    def test_repeating_installation_preserves_custody_and_receipt(self):
        self.report(0, 'Installed')
        self.report(1, 'Courier ko diya')
        self.scan(2, 'OLD-042')
        job = self.report(3, 'Installed')
        self.assertEqual((job['custody'], job['receipt']), ('courier', 'matched'))

    def test_two_sessions_cannot_overwrite_the_same_version(self):
        def save(text):
            try:
                h.handle_job('/report', dict(job_id='042', version=0,
                                             event_id=text.replace(' ', '-'), text=text))
                return 'saved'
            except h.Conflict:
                return 'conflict'

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(save, ['Installed', 'Not installed']), ['saved', 'conflict'])
        self.assertEqual(h.list_jobs()['jobs'][0]['version'], 1)
        with self.assertRaises(h.Conflict):
            h.handle_job('/preview', dict(job_id='042', version=0, text='courier'))

    def test_event_id_and_job_identity_are_required(self):
        for bad in [dict(job_id='999'), dict(version=False), dict(event_id=''), dict(event_id=None)]:
            with self.assertRaises(ValueError):
                h.handle_job('/reset', dict(dict(job_id='042', version=0, event_id='test'), **bad))


if __name__ == '__main__':
    unittest.main()
