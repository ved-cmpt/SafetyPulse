"""Store calculated results beside the formulas: fill_values.py ORIGINAL.xlsx RECALCULATED.xlsx

The recalculated copy comes from LibreOffice. Only the results are copied, so tables and charts stay as written.
"""

import io
import re
import sys
import zipfile
from html import escape

from openpyxl import load_workbook

original, recalculated = sys.argv[1:3]
values = load_workbook(recalculated, data_only=True)
names = load_workbook(original).sheetnames
filled = 0
out = io.BytesIO()
with zipfile.ZipFile(original) as src, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
    for item in src.infolist():
        body = src.read(item)
        match = re.fullmatch(r"xl/worksheets/sheet(\d+)\.xml", item.filename)
        if match:
            sheet = values[names[int(match[1]) - 1]]

            def fill(m: re.Match[str], sheet=sheet) -> str:
                global filled
                ref, rest, formula = m.groups()
                value = sheet[ref].value
                rest = re.sub(r'\s+t="\w+"', "", rest)
                if value is None:
                    value = ""
                if isinstance(value, bool):
                    kind, text = ' t="b"', str(int(value))
                elif isinstance(value, int | float):
                    kind, text = "", repr(value)
                elif isinstance(value, str):
                    if value.startswith("#"):
                        raise SystemExit(f"{sheet.title}!{ref} holds an error: {value}")
                    kind, text = ' t="str"', escape(value)
                else:
                    raise SystemExit(f"{sheet.title}!{ref} has an unexpected type: {type(value)}")
                filled += 1
                return f'<c r="{ref}"{rest}{kind}>{formula}<v>{text}</v></c>'

            text = body.decode()
            text = re.sub(r'<c r="([A-Z]+\d+)"([^>]*)>(<f>.*?</f>)<v\s*/?>(?:</v>)?</c>', fill, text)
            body = text.encode()
        dst.writestr(item, body)
with open(original, "wb") as handle:
    handle.write(out.getvalue())
print(f"{filled} results stored")
