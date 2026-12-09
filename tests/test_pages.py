from html.parser import HTMLParser
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('pages_build',ROOT/'scripts/build_pages.py')
pages=importlib.util.module_from_spec(spec)
spec.loader.exec_module(pages)


class Assets(HTMLParser):
    def __init__(self):super().__init__();self.files=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='script' and a.get('src'):self.files.append(a['src'])
        if tag=='link' and a.get('rel')=='stylesheet':self.files.append(a['href'])


class StaticPages(unittest.TestCase):
    def test_demo_build_is_current_relative_and_explicitly_synthetic(self):
        with tempfile.TemporaryDirectory() as temporary:
            out=Path(temporary)
            with patch.object(pages,'OUT',out):pages.build()
            self.assertEqual({p.name for p in out.iterdir()}, {'index.html','simple.css','simple.js','simple_model.js','pages-demo.js','.nojekyll'})
            for file in out.iterdir():self.assertEqual(file.read_bytes(),(ROOT/'docs'/file.name).read_bytes(),file.name+' needs rebuilding')
            html=(out/'index.html').read_text(encoding='utf-8')
            self.assertIn('synthetic signals only',html)
            self.assertIn('connect-src \'none\'',html)
            self.assertNotIn('href="/"',html)
            assets=Assets();assets.feed(html)
            self.assertEqual(assets.files[1],'pages-demo.js')
            for name in assets.files:
                self.assertNotIn('://',name)
                self.assertFalse(name.startswith('/'))
                self.assertTrue((out/name).is_file())


if __name__=='__main__':unittest.main()
