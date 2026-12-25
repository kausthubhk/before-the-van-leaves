import unittest
from unittest.mock import patch

import handover as desk


class PromptTranslation(unittest.TestCase):
    @patch.object(desk, 'sarvam')
    def test_only_the_current_question_leaves_the_desk(self, service):
        service.return_value = {'translated_text': ' उत्तर '}
        for language in ('mr-IN', 'ta-IN', 'kn-IN'):
            for action in ('ask custody', 'locate unused'):
                self.assertEqual(desk.translate_prompt(action, language), 'उत्तर')
                service.assert_called_with('translate', json={
                    'input': desk.QUESTIONS[action].replace('बोर्ड', 'इलेक्ट्रॉनिक सर्किट बोर्ड'),
                    'source_language_code': 'hi-IN',
                    'target_language_code': language, 'model': 'sarvam-translate:v1',
                })

    @patch.object(desk, 'sarvam')
    def test_ambiguous_board_wording_falls_back_to_original(self, service):
        for lang, word in [('mr-IN', 'फळीचा'), ('kn-IN', 'ಹಲಗೆ'), ('ta-IN', 'பலகை')]:
            service.return_value = {'translated_text': word}
            with self.assertRaises(ValueError):
                desk.translate_prompt('ask custody', lang)

    @patch.object(desk, 'sarvam')
    def test_reject_unknown_input_before_calling_service(self, service):
        with self.assertRaises(KeyError):
            desk.translate_prompt('arbitrary transcript', 'mr-IN')
        with self.assertRaises(ValueError):
            desk.translate_prompt('ask custody', 'invalid')
        service.assert_not_called()

    @patch.object(desk, 'sarvam', return_value={'translated_text': ' '})
    def test_empty_output_is_an_error(self, service):
        with self.assertRaises(ValueError):
            desk.translate_prompt('ask custody', 'ta-IN')
