"""Import daily shop metrics into SQLite and export a trend workbook."""
from datetime import date, datetime
from pathlib import Path
import argparse
import sqlite3
from contextlib import closing
from openpyxl import Workbook, load_workbook
from openpyxl.chart import LineChart, Reference
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from metrics import MetricDefinition, _normalize_value

HEADER = ['日期', '店铺', '成交额', '访客数', '转化率']
METRICS = [MetricDefinition(k, title, (), unit, 'higher', True)
           for k, title, unit in zip(['sales','visitors','conversion'], HEADER[2:], ['money','count','rate'])]


def style(sheet):
    sheet.freeze_panes = 'C2'
    for cell in sheet[1]:
        cell.fill = PatternFill('solid', fgColor='175651')
        cell.font = Font(bold=True, color='FFFFFF')
        sheet.column_dimensions[cell.column_letter].width = 22
    sheet.row_dimensions[1].height = 24
    sheet.auto_filter.ref = sheet.dimensions


def example(path):
    if path.exists():
        raise FileExistsError('示例文件已存在，请另选文件名')
    book = Workbook()
    sheet = book.active
    sheet.title = '日报'
    sheet.append(HEADER)
    for day in range(1, 8):
        for i, shop in enumerate(['示例甲', '示例乙', '示例丙']):
            sales = 1000 + day * (110 - 30 * i) + i * 150
            rate = '4%' if i == 0 else 0.03 + day * i / 1000
            sheet.append([date(2025, 1, day), shop, sales, 500 + day*10, rate])
    sheet['E2'] = 4
    sheet['D3'] = 510.6
    style(sheet)
    book.save(path)


def parse(path):
    book = load_workbook(path, read_only=True, data_only=False)
    try:
        sheet = book['日报']
        rows = sheet.iter_rows(values_only=True)
        if list(next(rows, ())) != HEADER:
            raise ValueError('表头应为 ' + '、'.join(HEADER))
        records, warnings = {}, []
        for n, row in enumerate(rows, 2):
            if all(v is None for v in row):
                continue
            day, shop, *values = row
            if isinstance(day, datetime):
                day = day.date()
            if isinstance(day, str):
                day = date.fromisoformat(day)
            if not isinstance(day, date) or not isinstance(shop, str) or not shop.strip():
                raise ValueError(f'第 {n} 行日期或店铺不完整')
            shop = shop.strip()
            if shop[0] in '=+-@' or len(shop)>80:
                raise ValueError(f'第 {n} 行店铺名无效')
            key = (day.isoformat(), shop)
            if key in records:
                raise ValueError(f'第 {n} 行日期与店铺重复')
            result = []
            for value, metric in zip(values, METRICS):
                if isinstance(value, bool):
                    raise ValueError(f'第 {n} 行不能使用布尔值')
                fixed, issues = _normalize_value(value, metric, shop, True)
                if fixed is None:
                    raise ValueError(f'第 {n} 行{metric.label}缺失或无效')
                result.append(fixed)
                for issue in issues:
                    warnings.append([n, shop, metric.label, str(value), fixed, issue.code])
            records[key] = (*key, *result)
        if not records:
            raise ValueError('没有有效记录')
        return list(records.values()), warnings
    finally:
        book.close()


def export(rows, alerts, path):
    book = Workbook()
    sheet = book.active
    sheet.title = '历史明细'
    sheet.append(HEADER)
    for row in rows:
        sheet.append(row)
        sheet.cell(sheet.max_row, 5).number_format = '0.00%'
    audit = book.create_sheet('本次校验')
    audit.append(['源行', '店铺', '指标', '原值', '标准值', '处理'])
    for item in alerts:
        audit.append(item)
    shops = sorted({r[1] for r in rows})
    days = sorted({r[0] for r in rows})
    lookup = {(r[0],r[1]):r[2:] for r in rows}
    for i, title in enumerate(HEADER[2:]):
        trend = book.create_sheet(title)
        trend.append(['日期', *shops])
        for day in days:
            trend.append([day] + [lookup.get((day,shop), [None]*3)[i] for shop in shops])
            if i == 2:
                for cell in trend[trend.max_row][1:]:
                    cell.number_format = '0.00%'
        chart = LineChart()
        chart.title = title + '趋势'
        chart.add_data(Reference(trend,min_col=2,max_col=len(shops)+1,min_row=1,max_row=len(days)+1),titles_from_data=True)
        chart.set_categories(Reference(trend,min_col=1,min_row=2,max_row=len(days)+1))
        trend.add_chart(chart, get_column_letter(len(shops)+3)+'2')
    for tab in book:
        style(tab)
    book.save(path)


def run(source, folder, accept=False):
    records, alerts = parse(source)
    if alerts and not accept:
        for row in alerts:
            print(*row)
        raise ValueError('请核对以上修正，确认后添加 --accept，或修改源表再导入')
    folder.mkdir(exist_ok=True, parents=True)
    target = folder/'趋势.xlsx'
    if target.resolve() == source.resolve():
        raise ValueError('请选择不同的输入和输出文件')
    with closing(sqlite3.connect(folder/'history.sqlite3')) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS daily(day TEXT,shop TEXT,sales REAL,visitors INTEGER,rate REAL,PRIMARY KEY(day,shop))')
        db.executemany('INSERT OR REPLACE INTO daily VALUES(?,?,?,?,?)',records)
        rows = db.execute('SELECT * FROM daily ORDER BY day,shop').fetchall()
        temp = folder/'趋势.partial.xlsx'
        if temp.resolve() == source.resolve() or temp.exists():
            raise ValueError('临时文件已存在，请检查输出目录')
        export(rows, alerts, temp)
        temp.replace(target)
    print(f'本次 {len(records)} 行，历史 {len(rows)} 行，修正 {len(alerts)} 项，报表 {target}')
    return len(rows)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('file', type=Path)
    parser.add_argument('--sample', action='store_true', help='生成虚构日报')
    parser.add_argument('--accept', action='store_true', help='接受百分比和人数修正')
    parser.add_argument('--output', type=Path, default=Path('data'))
    args = parser.parse_args()
    try:
        if args.sample:
            example(args.file)
        else:
            run(args.file, args.output, args.accept)
    except (KeyError, ValueError, OSError) as exc:
        parser.exit(1, str(exc)+'\n')
