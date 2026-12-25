import unittest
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


if __name__ == '__main__':
    unittest.main()
