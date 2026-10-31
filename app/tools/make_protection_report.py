# -*- coding: utf-8 -*-
"""Отчёт: причины сбоя/защиты и дрейфа осей SCORP-Mini 2 -> DOCX."""
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

BASE = Path(r"G:\Проект_доработки_штатива\SCORP-Mini-2")
OUT = BASE / "WindowsApp" / "docs" / "Разбор_защиты_и_дрейфа.docx"
ACCENT = RGBColor(0x1F, 0x3B, 0x63)
GREY = RGBColor(0x55, 0x55, 0x55)
HDR = "1F3B63"
ALT = "EDF1F7"

doc = Document()
sec = doc.sections[0]
sec.page_width, sec.page_height = Cm(21), Cm(29.7)
sec.top_margin = sec.bottom_margin = Cm(1.6)
sec.left_margin = sec.right_margin = Cm(1.8)
st = doc.styles["Normal"]
st.font.name = "Calibri"
st.font.size = Pt(9.5)
st.paragraph_format.space_after = Pt(4)
for name, size in (("Heading 1", 13.0), ("Heading 2", 10.5)):
    h = doc.styles[name]
    h.font.name = "Calibri"
    h.font.size = Pt(size)
    h.font.bold = True
    h.font.color.rgb = ACCENT
    h.paragraph_format.space_before = Pt(8)
    h.paragraph_format.space_after = Pt(3)


def shade(cell, color):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), color)
    tcPr.append(shd)


def table(headers, rows, widths, font=8.2):
    t = doc.add_table(rows=1, cols=len(headers))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    for i, h in enumerate(headers):
        c = t.rows[0].cells[i]
        c.text = ""
        r = c.paragraphs[0].add_run(h)
        r.bold = True
        r.font.size = Pt(font)
        r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        shade(c, HDR)
    for ri, row in enumerate(rows):
        cells = t.add_row().cells
        for i, v in enumerate(row):
            cells[i].text = ""
            run = cells[i].paragraphs[0].add_run(str(v))
            run.font.size = Pt(font)
            if ri % 2:
                shade(cells[i], ALT)
    for row in t.rows:
        for i, w in enumerate(widths):
            row.cells[i].width = Cm(w)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def para(text, size=9.5, bold=False, color=None, after=4):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(after)
    r = p.add_run(text)
    r.bold = bold
    r.font.size = Pt(size)
    if color:
        r.font.color.rgb = color


def bullets(items):
    for text in items:
        p = doc.add_paragraph(style="List Bullet")
        p.paragraph_format.space_after = Pt(1.5)
        p.paragraph_format.left_indent = Cm(0.5)
        p.add_run(text).font.size = Pt(9.5)


p = doc.add_paragraph()
r = p.add_run("ТЕХНИЧЕСКИЙ РАЗБОР")
r.font.size = Pt(9)
r.bold = True
r.font.color.rgb = ACCENT
p = doc.add_paragraph()
r = p.add_run("SCORP-Mini 2: причины защиты и дрейфа осей")
r.font.size = Pt(18)
r.bold = True
r.font.color.rgb = ACCENT
p = doc.add_paragraph()
r = p.add_run("Измерения на живом устройстве после сброса к заводским настройкам · 31.10.2026")
r.font.size = Pt(10)
r.font.color.rgb = GREY

doc.add_heading("1. Итог коротко", level=1)
table(["Вопрос", "Ответ"], [
    ["Дрейф осей", "Аппарат не дрейфует: pan −0.026°/мин (LOCK) и +0.010°/мин (PF), tilt/roll ровно 0.000°/мин"],
    ["Причина сбоя в защите", "Мои записи поправки горизонтали (параметр 22) + разбалансированное/наклонное положение: "
                              "моторы уходили в борьбу и защита отключала приводы"],
    ["Почему «pan уползал»", "Скорость/нули джойстика не соответствовали прошивке: 25 Гц вместо 30 и 0.32 с нулей "
                            "вместо 1 с — после отпускания оставался «хвост» движения"],
    ["Что исправлено", "30 Гц, 1 с нулей, сторож 0.5 с, стоп при потере фокуса, непрерывный pan, коды защиты в журнале"],
], widths=[4.4, 13.2])

doc.add_heading("2. Дрейф по осям: методика и данные", level=1)
para("Замер: два режима по 120 с, телеметрия 10 Гц, без единой команды движения и без записи параметров. "
     "Всего 2402 кадра. Наклон (тренд) считался методом наименьших квадратов, шум — СКО.")
table(["Режим", "Кадров", "pan, °/мин", "tilt, °/мин", "roll, °/мин", "Шум pan, °"], [
    ["LOCK (все оси зафиксированы)", 1202, "−0.026", "0.000", "0.000", "0.088"],
    ["PF (слежение за панорамой)", 1200, "+0.010", "0.000", "0.000", "0.080"],
], widths=[5.4, 1.9, 2.6, 2.6, 2.6, 2.5])
para("Вывод: собственный дрейф прибора пренебрежим (< 0.03°/мин, это 0.05° за две минуты). "
     "Ни одного события защиты за 4 минуты не зафиксировано.", bold=True)

doc.add_heading("3. Почему тогда «уползал» pan", level=1)
para("В конфиге модели из APK (assets/config/devices/scorp_mini2.json) прямо заданы требования к джойстику:")
table(["Параметр прошивки", "Значение", "Что было у нас", "Следствие"], [
    ["joystickControl.transmitFrequency", "30 Гц", "25 Гц", "кадры реже, чем ждёт мотор"],
    ["joystickControl.keepZeroSendingDuration", "1000 мс", "320 мс (8 кадров)", "после отпускания оставался хвост движения"],
], widths=[6.2, 2.4, 3.6, 5.4])
para("Механизм: гимбал ждёт нулевой кадр как «тормоз» и держит последнюю скорость, пока не получит достаточно "
     "нулей. Мы отпускали джойстик, а устройство ещё ~0.5–1 с продолжало ехать. При нескольких перетаскиваниях "
     "это выглядело как «pan постоянно растёт».")

doc.add_heading("4. Причина ухода в защиту", level=1)
para("Коды защиты взяты из прошивочного конфига (assets/config/gimbal-core-common.json → autoShutdownReason) "
     "и теперь расшифровываются в приложении.")
table(["Код", "Причина"], [
    ["0", "низкое питание"], ["1", "перегрев"], ["2", "нет нагрузки (пустой ход)"],
    ["3", "перегрузка"], ["4", "тряска/вибрация"], ["5–7", "внутренняя ошибка"],
    ["8 / 9 / 10", "ось tilt / roll / pan не разблокирована"],
], widths=[2.6, 12.0])
para("Что произошло по шагам:", bold=True)
bullets([
    "Я записывал в параметр 22 (поправка горизонтали) значения 0, +10, −10, +50 — это скачки опорного уровня.",
    "Гимбал в это время стоял наклонённым (в логах tilt до +94°, roll до +62°), то есть в заведомо нерабочем положении.",
    "Моторы пытались удержать нулевой уровень при большой поправке и наклоне: силы упирались в предел, затем следовало отключение (перегрузка/нет нагрузки).",
    "После сброса к заводским настройкам и 4 минут покоя защита не повторялась ни разу.",
])
para("Вывод: это не дефект прибора и не дефект прошивки — это последствия моих экспериментов с поправкой. "
     "Запись параметра 22 в приложении теперь закрыта по умолчанию (галочка + предупреждение).", bold=True)

doc.add_heading("5. Исправления в коде", level=1)
table(["Что", "Было", "Стало"], [
    ["Частота джойстика", "25 Гц", "30 Гц (как в конфиге модели)"],
    ["Нулевые кадры после отпускания", "8 кадров ≈ 0.32 с", "30 кадров = 1 с (keepZeroSendingDuration)"],
    ["Сторож джойстика", "нет", "0.5 с без обновлений → авто-стоп + запись в журнал"],
    ["Потеря фокуса окна", "движение продолжалось", "мгновенный стоп"],
    ["Кнопка «Стоп»", "гасила оси, но не вектор", "сбрасывает и вектор, движение не возобновляется"],
    ["Прыжки pan ±180°", "показывался сырой угол", "непрерывная шкала + лог переходов"],
    ["Коды защиты", "не расшифровывались", "«ЗАЩИТА: код 3: перегрузка» в журнале"],
], widths=[5.2, 5.4, 6.8])

doc.add_heading("6. Как проверить самостоятельно", level=1)
bullets([
    "Поставьте гимбал ровно, включите, дождитесь захвата моторов (в приложении «Моторы» не 0/0/0).",
    "Не трогайте джойстик 2 минуты: pan должен стоять в пределах ±0.1°.",
    "Потяните джойстик и отпустите: движение должно прекращаться сразу, без «хвоста».",
    "Если появится защита — в журнале будет код и причина; пришлите строку, это сразу укажет виновника.",
    "Параметр 22 не трогайте: запись заблокирована, включайте только при явной необходимости.",
])

doc.save(OUT)
print("saved:", OUT, "tables:", len(doc.tables))
