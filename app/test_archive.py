import tempfile, unittest
from pathlib import Path
from archive import Library, parse

class Tests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)/'original'
        self.root.mkdir()
        self.lib=Library(self.root)
        self.file=self.lib.news/'一个网页.htm'
        self.file.write_text('<article>测试新闻内容</article>',encoding='utf8')
        self.lib.scan()
        self.key=next(iter(self.lib.rows))

    def action(self,a,**fields):
        return self.lib.execute(dict(action=a,id=self.key,rev=self.lib.rows[self.key]['rev'],**fields))

    def test_metadata(self):
        r=parse('<!-- saved from url=(0020)https://example.org/ --><title>标题</title><time datetime="2025-1-2"></time><article><p>原始文字</p><script>alert(1)</script></article>'.encode('gb18030'))
        self.assertEqual((r['source'],r['published'],r['body']),('example.org','2025-01-02','原始文字'))

    def test_move(self):
        self.action('update',patch=dict(notes=[dict(text='批注')]))
        dest=self.root.with_name('new')
        self.root.rename(dest)
        self.lib=Library(dest)
        self.assertEqual(self.action('search',q='批注')['ids'],[self.key])
        self.assertTrue(self.lib.path(self.lib.rows[self.key]).exists())

    def test_collision(self):
        self.action('trash')
        self.file.write_text('新文章')
        with self.assertRaises(ValueError):
            self.action('restore')
        self.assertEqual(self.file.read_text(),'新文章')
        self.file.unlink()
        self.action('restore')
        self.assertIn('测试',self.file.read_text('utf8'))

    def test_empty(self):
        with self.assertRaises(ValueError):
            self.action('purge')
        self.action('trash')
        self.lib=Library(self.root)
        self.action('empty',ids=[self.key])
        self.assertEqual(Library(self.root).rows,{})
        self.assertFalse(list(self.lib.bin.iterdir()))

    def test_stale(self):
        self.file.write_text('已更换网页',encoding='utf8')
        with self.assertRaises(ValueError):
            self.action('trash')
        with self.assertRaises(ValueError):
            self.action('update',patch={'file':'../bad'})

    def test_duplicate(self):
        (self.lib.news/'副本.html').write_bytes(self.file.read_bytes())
        self.lib.scan()
        self.assertEqual(len(self.lib.rows),2)
        self.action('trash')
        self.assertEqual(len(list(self.lib.news.glob('*.html'))),1)
