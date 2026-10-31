# -*- coding: utf-8 -*-
"""Полный справочник возможностей SCORP-Mini 2 -> DOCX."""
import json
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

BASE = Path(r"G:\Проект_доработки_штатива\SCORP-Mini-2")
DOCS = BASE / "WindowsApp" / "docs"
OUT = DOCS / "SCORP-Mini-2_возможности_справочник.docx"
ACCENT = RGBColor(0x1F, 0x3B, 0x63)
GREY = RGBColor(0x55, 0x55, 0x55)
HDR = "1F3B63"
ALT = "EDF1F7"

speed_rows = json.loads((DOCS / "drift" / ".." / "probe" / "speed_curve.json").read_text(encoding="utf-8")) \
    if (DOCS / "probe" / "speed_curve.json").exists() else []

doc = Document()
sec = doc.sections[0]
sec.page_width, sec.page_height = Cm(21), Cm(29.7)
sec.top_margin = sec.bottom_margin = Cm(1.5)
sec.left_margin = sec.right_margin = Cm(1.7)
st = doc.styles["Normal"]
st.font.name = "Calibri"
st.font.size = Pt(9.2)
st.paragraph_format.space_after = Pt(3)
for name, size in (("Heading 1", 12.5), ("Heading 2", 10.0)):
    h = doc.styles[name]
    h.font.name = "Calibri"
    h.font.size = Pt(size)
    h.font.bold = True
    h.font.color.rgb = ACCENT
    h.paragraph_format.space_before = Pt(7)
    h.paragraph_format.space_after = Pt(2)


def shade(cell, color):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), color)
    tcPr.append(shd)


def table(headers, rows, widths, font=7.8):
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
        trPr = row._tr.get_or_add_trPr()
        el = OxmlElement("w:cantSplit")
        el.set(qn("w:val"), "true")
        trPr.append(el)
    doc.add_paragraph().paragraph_format.space_after = Pt(1)


def para(text, size=9.2, bold=False, color=None, after=3):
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
        p.paragraph_format.space_after = Pt(1)
        p.paragraph_format.left_indent = Cm(0.45)
        p.add_run(text).font.size = Pt(9.2)


p = doc.add_paragraph()
r = p.add_run("ТЕХНИЧЕСКИЙ СПРАВОЧНИК")
r.font.size = Pt(9)
r.bold = True
r.font.color.rgb = ACCENT
p = doc.add_paragraph()
r = p.add_run("FeiyuTech SCORP-Mini 2: все возможности")
r.font.size = Pt(19)
r.bold = True
r.font.color.rgb = ACCENT
p = doc.add_paragraph()
r = p.add_run("Скорости · лимиты · режимы · калибровки · подключения · питание. "
              "Источники: прошивочные конфиги APK и измерения на живом устройстве, 31.10.2026")
r.font.size = Pt(9.5)
r.font.color.rgb = GREY

doc.add_heading("1. Идентификация и состав", level=1)
table(["Параметр", "Значение"], [
    ["Модель / код", "SCORP_Mini2 · official «SCORP Mini2» · productCode DC02"],
    ["Категория / серия / протокол", "category 5 · series 10 · protocolType 2 (AK)"],
    ["BLE-имя", "FY_SCORP_Mini2_E1 (MAC FC:E8:C0:54:CC:E2)"],
    ["Прошивочные модули (6 шт.)", "тип 1 — гимбал, 6 — Bluetooth, 8 — клавиатура, 9 — ?, 13 — ?, 17 — AI/VCAM; "
                                   "все читаются, обновляются по BLE (updateMode 3 или 5)"],
    ["Оси", "3 (pan, tilt, roll), датчики: гироскоп + акселерометр + энкодеры"],
    ["Заявленная нагрузка", "до 1200 г (камера + объектив)"],
    ["Масса", "≈ 852 г"],
], widths=[5.0, 12.6])

doc.add_heading("2. Скорости: измеренная кривая", level=1)
rows = []
for item in speed_rows:
    if abs(item.get("value", 0)) > 0:
        rows.append([item["axis"], abs(item["value"]), abs(item["delta"]), item["deg_per_s"],
                     abs(item["coast_deg"])])
table(["Ось", "Джойстик", "Ход за 1 с, °", "Скорость, °/с", "Выбег после стопа, °"], rows,
      widths=[2.4, 2.4, 3.2, 3.4, 4.4])
para("Важно: скорость насыщается. Pan выходит на плато ≈ 13 °/с уже при значении 300, tilt — ≈ 21 °/с при 300–500. "
     "Дальнейшее увеличение джойстика скорость не добавляет.", bold=True)
para("Выбег: после прекращения подачи джойстика гимбал проходит ещё 5–15° — инерция и плавное торможение привода. "
     "Поэтому точное позиционирование возможно только замкнутым контуром с упреждением (так работает наше приложение: "
     "ошибка ±0.3° на скоростях 3–7 °/с).")

doc.add_heading("3. Лимиты и защита", level=1)
table(["Ось", "Механический диапазон", "Примечание"], [
    ["Tilt", "−60° … +137°", "квантование телеметрии 1°"],
    ["Roll", "±40°", "командой не управляется: только FPV-наклон рукоятки / оснастка"],
    ["Pan", "360° без механического лимита", "в протоколе угол знаковый −180…+180, на границе «прыжок»"],
], widths=[2.2, 6.0, 9.4])
para("Коды защиты (из прошивочного конфига autoShutdownReason):")
table(["Код", "Причина", "Код", "Причина"], [
    ["0", "низкое питание", "5–7", "внутренняя ошибка"],
    ["1", "перегрев", "8", "ось tilt не разблокирована"],
    ["2", "нет нагрузки (пустой ход)", "9", "ось roll не разблокирована"],
    ["3", "перегрузка", "10", "ось pan не разблокирована"],
    ["4", "тряска/вибрация", "", ""],
], widths=[1.6, 6.6, 1.6, 6.8])

doc.add_heading("4. Режимы работы", level=1)
table(["Режим следования", "Код", "Поведение"], [
    ["Блокировка (LOCK)", "0", "все оси удерживают положение"],
    ["Панорама (PF)", "1", "pan следит за рукояткой, tilt/roll стабилизированы"],
    ["Панорама + наклон (PTF)", "2", "pan и tilt следуют за рукояткой"],
    ["FPV", "3", "все три оси следуют, включая крен"],
    ["Плавное следование", "4", "сглаженное следование (Breathe в приложении)"],
], widths=[5.2, 1.8, 10.6])
para("Проверено на устройстве: все пять значений принимаются и подтверждаются телеметрией (mode = отправленному). "
     "Дополнительно в протоколе есть: USE_MODE (0x33), Selfie (0x53), вертикальная съёмка (0x7C), "
     "панорамная съёмка (0x85), таймлапс (0x38/0x37/0x57), Inception (0x54), сценарии/пресеты (приложение).")

doc.add_heading("5. Калибровки и настройка осей", level=1)
table(["Что", "Команда / параметр", "Диапазон", "Статус"], [
    ["Калибровка гироскопа", "cmd 0x28 (40), payload 1", "—", "проверено"],
    ["Горизонтальная калибровка", "user param 22 (2 байта)", "смещение уровня", "чтение/запись работают, семантика уточняется"],
    ["Авто-подбор силы моторов", "cmd 0x82 (130), payload 1", "—", "команда есть, эффект не подтверждён"],
    ["Сила моторов", "user params 7 / 8 / 9", "0…19", "чтение/запись работают"],
    ["Скорость джойстика", "user params 12 / 13", "0…24 (факт 21/24)", "чтение работает"],
    ["Скорость следования", "user params 15 / 17 / 19", "0…600+ (факт 600)", "чтение работает"],
    ["Мёртвая зона следования", "user params 14 / 16 / 18", "0…19", "не проверялось"],
    ["Реверс джойстика", "user params 10 / 11", "0/1", "не проверялось"],
    ["Функции клавиш", "user params 36–45", "0…5", "не проверялось"],
], widths=[5.4, 5.6, 3.4, 4.2])

doc.add_heading("6. Подключения", level=1)
table(["Интерфейс", "Что даёт", "Ограничения"], [
    ["Bluetooth LE", "полное управление, телеметрия 10 Гц, прошивка, AI-модуль", "один клиент: телефон и ПК одновременно нельзя"],
    ["USB-C (питание)", "зарядка, работа от сети", "данных по USB нет — порт только для питания"],
    ["USB-камера (через гимбал)", "push 0x49: USB подключён, интерфейс Sony, GoPro", "на нашем стенде камера не подключена (000000)"],
    ["BLE-пульт", "сопряжение (экран Remote BLE Mate)", "требует пульта Feiyu"],
    ["Рукоятка / клавиши", "handle level, key events 0x50 (M-кнопка, триггер)", "события приходят как KeyFunction"],
    ["AI-модуль", "питание 0xA4 (серия кадров), бокс цели 0xA1", "включение только на устройстве, BLE — выключение"],
    ["Фокус-мотор / image transmission", "биты периферии 0x01/0x02/0x08/0x10", "на Mini2 физически нет"],
    ["Wi-Fi", "в протоколе есть команды", "у модели нет Wi-Fi модуля"],
], widths=[4.2, 8.4, 6.0])

doc.add_heading("7. Питание", level=1)
table(["Параметр", "Значение"], [
    ["Аккумулятор", "2500 мА·ч, встроенный, заряд по USB-C"],
    ["Время работы", "до 10 ч (заявлено), зависит от нагрузки и режима"],
    ["Индикация заряда", "4 сегмента (electricity.format 2, maxGrid 4)"],
    ["Заряд в телеметрии", "в кадре 0x1E поля заряда нет; отдельный источник — 0x9E (не отвечает на Mini2)"],
    ["Напряжение", "sys param 7 = 0 (модель не отдаёт)"],
    ["Защиты", "низкое питание (0), перегрев (1), перегрузка (3) — моторы отключаются"],
], widths=[4.6, 12.4])
para("Практический вывод: под нагрузкой при слабом заряде срабатывает защита «низкое питание» (код 0). "
     "Перед длинными прогонами заряжайте полностью и балансируйте камеру.")

doc.add_heading("8. Протокол (кратко)", level=1)
para("Кадр: A5 5A | src | dest | cmdId1 | cmdId2 | msgId | len(LE16) | data | CRC16(LE). "
     "cmdType = (cmdId2 & 0xE0) >> 5, cmdId = cmdId1 | ((cmdId2 & 0x1F) << 8). "
     "CRC-16/XMODEM (0x1021, init 0). Телеметрия — cmdId 0x1E, 10 Гц, углы int16/100.")
table(["Команда", "cmdId", "Адресат", "Назначение"], [
    ["CONTROL_JOYSTICK", "0x0E (14)", "0", "джойстик: [enableRoll, course int16, pitch int16]"],
    ["GIMBAL_STATE", "0x1E (30)", "—", "телеметрия (уведомление)"],
    ["USER_PARAMS", "0x20 (32)", "2", "параметры: [paramId, int16]"],
    ["SYS_PARAMS", "0x1F (31)", "2", "системные параметры: [paramId, int16]"],
    ["FOLLOW_MODE", "0x32 (50)", "2", "режим следования 0…4"],
    ["USE_MODE", "0x33 (51)", "2", "режим использования"],
    ["GYRO_CALIBRATION", "0x28 (40)", "2", "1 — гироскоп, 2 — горизонталь"],
    ["AI_MODULE_POWER_SETTING", "0xA4 (164)", "9", "питание AI-модуля: серия кадров"],
    ["TRACKING_TARGET_POINTS", "0xA1 (161)", "15", "бокс цели: type, typeValue, 4×int16"],
    ["KEY_FUNCTION_EVENT", "0x50 (80)", "—", "жесты/клавиши: типы 10, 17, 11, …"],
    ["ROTATE_SPECIFIED_ANGLE", "0x5D (93)", "2", "поворот на заданный угол (в протоколе есть)"],
    ["RESTORE_THE_DEFAULT_SETTINGS", "0x31 (49)", "2", "сброс к заводским настройкам"],
], widths=[5.8, 2.8, 1.8, 8.2])
para("Полный список — 90 команд (CmdId), 142 запроса (RequestId), 30 пользовательских и 4 системных параметра. "
     "Выгрузка декомпиляции: apk/src_full.")

doc.add_heading("9. Что умеет наше приложение и чего нет", level=1)
table(["Функция", "Статус"], [
    ["Подключение, телеметрия, режимы, джойстик, центрирование, стоп", "работает"],
    ["Запись траектории в CSV, журнал событий, расшифровка защит", "работает"],
    ["Питание AI-модуля, приём бокса цели, события жестов", "работает"],
    ["Калибровка гироскопа, чтение/запись силы моторов и скоростей", "работает"],
    ["Горизонтальная поправка (param 22)", "чтение/запись есть, единицы уточняются, запись заблокирована по умолчанию"],
    ["Скорость выше 7.5 °/с", "доступна (до 13 pan / 21 tilt), но точность падает — нужен другой профиль торможения"],
    ["Таймлапс, панорама, пресеты, инцепция, вертикальная съёмка", "не реализовано (команды в протоколе есть)"],
], widths=[11.6, 6.0])

doc.add_heading("10. Источники данных", level=1)
bullets([
    "Прошивочные конфиги: apk/config/devices/scorp_mini2.json, apk/config/gimbal-core-common.json",
    "Декомпиляция: apk/src_full (7068 Java-файлов, 1927 ресурсов)",
    "Замеры: WindowsApp/docs/drift/drift.csv (дрейф), WindowsApp/docs/probe/speed_curve.json (скорости), probe.json",
    "Приложение: WindowsApp (исходники + exe + установщик)",
])

doc.save(OUT)
print("saved:", OUT, "tables:", len(doc.tables))
