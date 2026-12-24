"""Writes server/tests/fixtures/files/plan.xlsx, an invented workbook with everything the reader
draws on a sheet. It needs openpyxl, which isn't one of Aether's packages."""

from datetime import date, timedelta
from pathlib import Path

from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.comments import Comment
from openpyxl.formatting.rule import CellIsRule, DataBarRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.table import Table, TableStyleInfo

PEOPLE = ["Avery", "Blake", "Casey", "Drew"]
TASKS = ["Sort the seeds", "Sow in trays", "Water", "Plant out"]
STATES = ["Open", "Done", "Waiting for rain"]

book = Workbook()
plan = book.active
plan.title = "Plan"
plan.sheet_properties.tabColor = "2E7D32"
plan.append(["Week", "Task", "Who", "Start", "Hours", "Cost", "Status"])
for n in range(80):
    start = date(2027, 1, 4) + timedelta(7 * n)
    plan.append([n + 1, TASKS[n % 4], PEOPLE[n % 4], start, n % 7 + 1, None, STATES[n % 3]])
    plan.cell(n + 2, 4).number_format = "mmm d, yyyy"
    plan.cell(n + 2, 6, f"=E{n + 2}*18.5").number_format = '"$"#,##0.00'
for column, width in zip("ABCDEFG", (8, 18, 10, 14, 8, 12, 18), strict=True):
    plan.column_dimensions[column].width = width
table = Table(displayName="Plan", ref="A1:G81")
table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
plan.add_table(table)
plan.freeze_panes = "C2"
listed = DataValidation(type="list", formula1='"Open,Done,Waiting for rain,Not this year"')
listed.add("G2:G81")
plan.add_data_validation(listed)
plan["B3"].comment = Comment("Ask Avery which trays are clean.", "Blake")
plan["C2"].hyperlink = "#People!B2"
red = CellIsRule(operator="greaterThan", formula=["6"], fill=PatternFill(bgColor="FFC7CE"))
plan.conditional_formatting.add("E2:E81", red)
plan.conditional_formatting.add("F2:F81", DataBarRule("min", None, "max", None, "FF63C384"))

people = book.create_sheet("People")
people.append(["Who", "Hours"])
for name, hours in zip(PEOPLE, (12, 30, 21, 8), strict=True):
    people.append([name, hours])
side = Side("medium", "1F4E79")
people["A1"].border = people["B1"].border = Border(bottom=side)
people["A1"].font = people["B1"].font = Font(name="Georgia", size=14, bold=True, color="1F4E79")
people.merge_cells("A8:B9")
people["A8"] = "Everyone brings gloves"
people["A8"].alignment = Alignment("center", "center", wrap_text=True)
people["A8"].fill = PatternFill("solid", "FCE4D6")
chart = BarChart()
chart.title = "Hours by person"
chart.add_data(Reference(people, min_col=2, min_row=1, max_row=5), titles_from_data=True)
chart.set_categories(Reference(people, min_col=1, min_row=2, max_row=5))
people.add_chart(chart, "D2")

book.save(Path(__file__).parents[1] / "server/tests/fixtures/files/plan.xlsx")
