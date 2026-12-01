import string
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.i18n import LANGUAGES, Literal, catalog, count, quantity, resolve, set_language, tr
from ui import theme


class TranslationTest(unittest.TestCase):
    def tearDown(self):
        set_language("en")

    def test_catalogs_match_english_and_preserve_parameters(self):
        english = catalog("en")
        self.assertIn("Language", english)
        parse = string.Formatter().parse
        for language in LANGUAGES:
            table = catalog(language)
            self.assertEqual(set(table), set(english))
            for key, source in english.items():
                with self.subTest(language=language, key=key):
                    parameters = [field for _, field, _, _ in parse(source) if field is not None]
                    translated = [field for _, field, _, _ in parse(table[key]) if field is not None]
                    self.assertCountEqual(translated, parameters)

    def test_existing_messages_change_language_without_translating_values(self):
        process = Literal("Settings")
        caption = tr("End {0}?\n\nPID: {1}\n\nUnsaved data may be lost.", process, 42)
        set_language("ru")
        self.assertIn("Завершить Settings", resolve(caption))
        self.assertEqual(resolve(process), "Settings")
        self.assertEqual(resolve(quantity(1.25, " GiB", 2)), "1,25 ГиБ")
        self.assertEqual(resolve(count(1200)), "1\u202f200")
        set_language("fr")
        self.assertIn("Terminer Settings", resolve(caption))
        self.assertEqual(resolve(quantity(1.25, " GiB", 2)), "1,25 Gio")
        self.assertEqual(str(caption), resolve(caption, "en"))

    def test_missing_translation_falls_back_to_english(self):
        with patch("core.i18n.catalog", side_effect=lambda code: {"sample": "English {0}"} if code == "en" else {}):
            self.assertEqual(resolve(tr("sample", "file.tmp"), "fr"), "English file.tmp")
        self.assertEqual(resolve("uncatalogued", "fr"), "uncatalogued")

    def test_theme_and_language_share_existing_configuration(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(theme, "CONFIG", Path(directory) / "settings.json"):
            theme.CONFIG.write_text('{"extra": true, "theme": "Ocean"}', encoding="utf-8")
            theme.save_settings("Ocean", language="ru")
            theme.save_settings("Lunar", "#102030")
            self.assertEqual(theme.load_settings(), ("Lunar", "#102030"))
            self.assertEqual(theme.read_settings()["language"], "ru")
            self.assertTrue(theme.read_settings()["extra"])


if __name__ == "__main__":
    unittest.main()
