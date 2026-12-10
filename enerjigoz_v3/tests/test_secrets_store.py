"""Açarların koda yazılması (enerjigoz/keys.py): düzgün oxuma/yazma, etibarlı Python faylı, pozulmuş fayl, silmə."""
import ast
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from enerjigoz import secrets_store as ss  # noqa: E402


class Store(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.file = os.path.join(self.dir.name, 'keys.py')
        self.env = mock.patch.dict(os.environ, {'ENERJIGOZ_SECRETS': self.file})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.dir.cleanup()

    def test_missing_file_is_empty(self):
        self.assertEqual(ss.load(), {})
        self.assertEqual(ss.get('gemini_key'), '')

    def test_roundtrip_and_other_values_kept(self):
        self.assertTrue(ss.save('gemini_key', '  AIza-test-1  '))
        self.assertTrue(ss.save('telegram_token', '123:abc'))
        self.assertEqual(ss.load(), {'gemini_key': 'AIza-test-1', 'telegram_token': '123:abc'})
        self.assertTrue(ss.save('gemini_key', 'AIza-test-2'))
        self.assertEqual(ss.get('gemini_key'), 'AIza-test-2')
        self.assertEqual(ss.get('telegram_token'), '123:abc')

    def test_written_file_is_valid_python_with_the_constants(self):
        ss.save('gemini_key', 'k-1')
        ss.save('telegram_chat', '111,222')
        with open(self.file, encoding='utf-8') as f:
            src = f.read()
        ns = {}
        exec(compile(ast.parse(src), self.file, 'exec'), ns)          # fayl idxal oluna bilən kod olmalıdır
        self.assertEqual(ns['GEMINI_API_KEY'], 'k-1')
        self.assertEqual(ns['TELEGRAM_CHAT_ID'], '111,222')
        self.assertEqual(ns['TELEGRAM_BOT_TOKEN'], '')

    def test_quotes_and_backslashes_cannot_break_or_inject_code(self):
        nasty = 'a"b\c\'d;import os'
        self.assertTrue(ss.save('gemini_key', nasty))
        self.assertEqual(ss.get('gemini_key'), nasty)
        with open(self.file, encoding='utf-8') as f:
            ast.parse(f.read())

    def test_unknown_name_and_bad_values_are_refused(self):
        self.assertFalse(ss.save('other', 'x'))
        for bad in ('', '   ', 'a\nb', 'x' * 1000, 'açar'):
            self.assertFalse(ss.save('gemini_key', bad))
        self.assertFalse(os.path.exists(self.file))

    def test_delete_empties_the_value_only(self):
        ss.save('gemini_key', 'k1')
        ss.save('telegram_chat', '111')
        self.assertTrue(ss.delete('gemini_key'))
        self.assertEqual(ss.load(), {'telegram_chat': '111'})
        self.assertTrue(ss.delete('gemini_key'))              # olmayanı silmək xəta deyil

    def test_corrupt_file_is_ignored(self):
        for body in ('GEMINI_API_KEY = (', 'GEMINI_API_KEY = 5', 'import os\n', ''):
            with open(self.file, 'w', encoding='utf-8') as f:
                f.write(body)
            self.assertEqual(ss.load(), {}, body)
        self.assertTrue(ss.save('gemini_key', 'k'))             # pozulmuş fayl düzgünü ilə əvəz olunur
        self.assertEqual(ss.get('gemini_key'), 'k')

    def test_unwritable_location_returns_false_not_exception(self):
        with mock.patch.object(ss, '_write', side_effect=OSError('read-only')):
            self.assertFalse(ss.save('gemini_key', 'k'))
        ss.save('gemini_key', 'k')
        with mock.patch.object(ss, '_write', side_effect=OSError('read-only')):
            self.assertFalse(ss.delete('gemini_key'))

    def test_no_stray_temp_files_and_tail_never_returns_whole_value(self):
        ss.save('gemini_key', 'ABCDEFGHIJKLMNOP')
        ss.save('telegram_chat', '111')
        self.assertEqual(os.listdir(self.dir.name), ['keys.py'])
        self.assertEqual(ss.tail('gemini_key'), 'MNOP')
        self.assertEqual(ss.tail('telegram_chat'), '')         # qısa dəyərin heç bir hissəsi göstərilmir


class DefaultLocation(unittest.TestCase):
    def test_default_is_keys_py_inside_the_package_not_home(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop('ENERJIGOZ_SECRETS', None)
            p = os.path.abspath(ss.path())
        self.assertEqual(p, os.path.join(ROOT, 'enerjigoz', 'keys.py'))
        self.assertFalse(p.startswith(os.path.expanduser('~/.enerjigoz')))


if __name__ == '__main__':
    unittest.main()
