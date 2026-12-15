from tempfile import TemporaryDirectory
from pathlib import Path
from openpyxl import load_workbook
from report import example, run
from unittest import TestCase

class ReportTest(TestCase):
    def test_flow(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            src = folder/'demo.xlsx'
            example(src)
            with self.assertRaisesRegex(ValueError,'核对'):
                run(src,folder)
            self.assertFalse((folder/'history.sqlite3').exists())
            for _ in range(2):
                self.assertEqual(run(src,folder,True),21)
            report = load_workbook(folder/'趋势.xlsx')
            self.assertEqual(len(report.worksheets),5)
            self.assertEqual(sum(len(s._charts) for s in report),3)
            self.assertEqual(report['本次校验']['E2'].value,0.04)
            self.assertEqual(report['本次校验']['E3'].value,511)
            report.close()
            book = load_workbook(src)
            for cell,value in [('C2',-1),('C2',None),('E2','200'),('B2','=1'),('C2','=1+1')]:
                original = book.active[cell].value
                book.active[cell].value=value
                book.save(src)
                with self.assertRaises(ValueError):
                    run(src,folder,True)
                book.active[cell].value=original
            book.close()
