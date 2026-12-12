"""Render the results as a macro-free Excel dashboard with native charts.

Every figure shown is a formula pointing at the "Datos" sheet, so the workbook can be audited.
"""
from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import xlsxwriter
from xlsxwriter.utility import xl_rowcol_to_cell

BLACK, WHITE, GRID = "#000000", "#FFFFFF", "#D4D4D8"
MAGENTA, ORANGE, TEAL, INDIGO = "#D6006E", "#F0501E", "#0090A8", "#5B2BD9"
DISPLAY, BODY = "Arial Black", "Arial"
PCT = '0 %'
MONTHS = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
          "septiembre", "octubre", "noviembre", "diciembre")
LABELS = (("worse", "Peor de lo esperado", ORANGE), ("as_expected", "Como se esperaba", WHITE),
          ("better", "Mejor de lo esperado", TEAL))
TERMS = {
    "For-profit": "Con fines de lucro (frente a sin fines de lucro)",
    "DaVita": "DaVita (frente a independiente)",
    "Fresenius Medical Care": "Fresenius Medical Care (frente a independiente)",
    "Other chain": "Otra cadena (frente a independiente)",
    "Home hemodialysis training": "Enseña hemodiálisis en casa",
    "Peritoneal dialysis": "Ofrece diálisis peritoneal",
    "Late shift": "Tiene turno a partir de las 17:00",
    "Per 50 patients": "Por cada 50 pacientes más",
}
STATES = {
    "AK": "Alaska", "AL": "Alabama", "AR": "Arkansas", "AZ": "Arizona", "CA": "California", "CO": "Colorado",
    "CT": "Connecticut", "DC": "Distrito de Columbia", "DE": "Delaware", "FL": "Florida", "GA": "Georgia",
    "HI": "Hawái", "IA": "Iowa", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Luisiana", "MA": "Massachusetts", "MD": "Maryland", "ME": "Maine",
    "MI": "Míchigan", "MN": "Minnesota", "MO": "Misuri", "MS": "Misisipi", "MT": "Montana",
    "NC": "Carolina del Norte", "ND": "Dakota del Norte", "NE": "Nebraska", "NH": "Nuevo Hampshire",
    "NJ": "Nueva Jersey", "NM": "Nuevo México", "NV": "Nevada", "NY": "Nueva York", "OH": "Ohio",
    "OK": "Oklahoma", "OR": "Oregón", "PA": "Pensilvania", "RI": "Rhode Island", "SC": "Carolina del Sur",
    "SD": "Dakota del Sur", "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VA": "Virginia",
    "VT": "Vermont", "WA": "Washington", "WI": "Wisconsin", "WV": "Virginia Occidental", "WY": "Wyoming",
}


def whole(share: float) -> int:
    """Percentage rounded half up, matching how Excel displays it."""
    return int(share * 100 + 0.5)


def decimal(value: float, places: int = 2) -> str:
    return f"{value:.{places}f}".replace(".", ",")


def thousands(value: int) -> str:
    return f"{value:,}".replace(",", " ") if value >= 10_000 else str(value)


class Book:
    """Thin layer over xlsxwriter: cached formats, hard-shadow panels and linked cells."""

    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        # Text is never promoted to formulas or links, which blocks spreadsheet injection.
        self.wb = xlsxwriter.Workbook(path, {"strings_to_formulas": False, "strings_to_urls": False,
                                             "strings_to_numbers": False})
        self._formats = {}

    def fmt(self, **props):
        props = {"font_name": BODY, "font_size": 11, "valign": "vcenter"} | props
        key = tuple(sorted(props.items()))
        if key not in self._formats:
            self._formats[key] = self.wb.add_format(props)
        return self._formats[key]

    def sheet(self, name: str, columns: list[int], tab: str):
        ws = self.wb.add_worksheet(name)
        ws.hide_gridlines(2)
        ws.set_tab_color(tab)
        for i, width in enumerate(columns):
            ws.set_column_pixels(i, i, width)
        ws.set_landscape()
        ws.set_paper(9)
        ws.fit_to_pages(1, 1)
        ws.set_margins(0.3, 0.3, 0.3, 0.3)
        return ws

    def panel(self, ws, r0: int, c0: int, r1: int, c1: int, fill: str = WHITE) -> None:
        """Thick-bordered block with a flat offset shadow on column c1+1 and row r1+1."""
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                edges = {side: 5 for side, on in (("top", r == r0), ("bottom", r == r1),
                                                  ("left", c == c0), ("right", c == c1)) if on}
                ws.write_blank(r, c, None, self.fmt(bg_color=fill, **edges))
        shadow = self.fmt(bg_color=BLACK)
        for r in range(r0 + 1, r1 + 2):
            ws.write_blank(r, c1 + 1, None, shadow)
        for c in range(c0 + 1, c1 + 2):
            ws.write_blank(r1 + 1, c, None, shadow)

    def put(self, ws, r0: int, c0: int, r1: int, c1: int, value, *, link: tuple | None = None, **props):
        """Write text, or a formula to a Datos cell (link = (formula, cached value)), merging if needed."""
        fmt = self.fmt(**props)
        if (r0, c0) != (r1, c1):
            ws.merge_range(r0, c0, r1, c1, "", fmt)
        if link:
            ws.write_formula(r0, c0, link[0], fmt, link[1])
        elif isinstance(value, str):
            ws.write_string(r0, c0, value, fmt)
        else:
            ws.write_number(r0, c0, value, fmt)


class DataSheet:
    """The single place where numbers are stored; everything else links here."""

    def __init__(self, book: Book):
        self.book, self.row, self.cells, self.ranges = book, 0, {}, {}
        self.ws = None

    def create(self) -> None:
        self.ws = self.book.sheet("Datos", [430] + [120] * 10, BLACK)
        self.book.put(self.ws, 0, 0, 0, 9, "Datos que alimentan el dashboard. Porcentajes guardados como fracciones.",
                      bold=True, font_size=12)
        self.row = 2

    def table(self, name: str, headers: list[str], rows: list[list]) -> None:
        head = self.book.fmt(bold=True, font_color=WHITE, bg_color=BLACK, border=1, text_wrap=True)
        for c, text in enumerate(headers):
            self.ws.write_string(self.row, c, text, head)
        first = self.row + 1
        for r, row in enumerate(rows, start=first):
            for c, value in enumerate(row):
                number = isinstance(value, (int, float))
                cell = self.book.fmt(border=1, num_format="0.0000" if isinstance(value, float) else "#,##0")
                (self.ws.write_number if number else self.ws.write_string)(r, c, value, cell)
                self.cells[name, row[0], c] = (f"=Datos!{xl_rowcol_to_cell(r, c, True, True)}", value)
        self.ranges[name] = (first, first + len(rows) - 1)
        self.row = first + len(rows) + 1

    def link(self, name: str, key, column: int) -> tuple:
        return self.cells[name, key, column]

    def ref(self, name: str, column: int, first: int | None = None, last: int | None = None) -> list:
        start, end = self.ranges[name]
        return ["Datos", start if first is None else start + first, column,
                end if last is None else start + last, column]


def finish(chart, size: tuple[int, int]) -> None:
    chart.set_chartarea({"border": {"none": True}, "fill": {"color": WHITE}})
    chart.set_plotarea({"fill": {"none": True}})
    chart.set_size({"width": size[0], "height": size[1]})


def axis_font(size: int = 10, bold: bool = False) -> dict:
    return {"name": BODY, "size": size, "bold": bold, "color": BLACK}


def column_chart(book: Book, data: DataSheet, size: tuple[int, int]):
    """Centers by waitlist percentage, stacked by the label CMS gives them."""
    chart = book.wb.add_chart({"type": "column", "subtype": "stacked"})
    for i, (_, name, color) in enumerate(LABELS, start=1):
        chart.add_series({"name": name, "categories": data.ref("histograma", 0), "values": data.ref("histograma", i),
                          "fill": {"color": color}, "border": {"color": BLACK, "width": 2}, "gap": 25})
    chart.set_x_axis({"name": "Pacientes en lista de espera (%)", "name_font": axis_font(11), "num_font": axis_font(),
                      "line": {"color": BLACK, "width": 2.5}, "major_tick_mark": "none"})
    chart.set_y_axis({"name": "Centros", "name_font": axis_font(11), "num_font": axis_font(), "num_format": "#,##0",
                      "line": {"none": True}, "major_tick_mark": "none", "min": 0,
                      "major_gridlines": {"visible": True, "line": {"color": GRID, "width": 0.75}}})
    chart.set_legend({"position": "top", "font": axis_font(11, bold=True)})
    finish(chart, size)
    return chart


def bar_chart(book: Book, data: DataSheet, name: str, column: int, colors: list[str], number: str, top: float,
              size: tuple[int, int], errors: tuple[list[float], list[float]] | None = None):
    """Horizontal bars, one color per row, with the value inside the base or at the end."""
    chart = book.wb.add_chart({"type": "bar"})
    series = {
        "name": name, "categories": data.ref(name, 0), "values": data.ref(name, column), "gap": 45,
        "fill": {"color": WHITE}, "border": {"color": BLACK, "width": 2.25},
        "points": [{"fill": {"color": c}, "border": {"color": BLACK, "width": 2.25}} for c in colors],
        "data_labels": {"value": True, "position": "inside_base" if errors else "outside_end",
                        "num_format": number, "font": axis_font(11, bold=True)},
    }
    if errors:
        series["data_labels"]["custom"] = [
            {"font": axis_font(11, bold=True) | {"color": WHITE if c in (MAGENTA, INDIGO) else BLACK}} for c in colors]
        series["x_error_bars"] = {"type": "custom", "end_style": 0, "line": {"color": BLACK, "width": 2.5},
                                  "minus_values": errors[0], "plus_values": errors[1]}
    chart.add_series(series)
    chart.set_y_axis({"reverse": True, "num_font": axis_font(11, bold=True),
                      "line": {"color": BLACK, "width": 2.5}, "major_tick_mark": "none"})
    chart.set_x_axis({"visible": False, "min": 0, "max": top, "major_gridlines": {"visible": False}})
    chart.set_legend({"none": True})
    finish(chart, size)
    return chart


def fill_data(data: DataSheet, res: dict) -> dict[str, list[list]]:
    data.create()
    cov, spread, part = res["coverage"], res["spread"], res["partition"]
    data.table("indicadores", ["Indicador", "Valor", "IC 95 % inf.", "IC 95 % sup."], [
        ["Centros con la etiqueta «como se esperaba»", res["as_expected_share"]],
        ["Promedio nacional en lista", res["national"]],
        ["Percentil 10 sin azar", spread["p10"], *spread["p10_ci"]],
        ["Percentil 90 sin azar", spread["p90"], *spread["p90_ci"]],
        ["Razón entre percentiles 90 y 10", spread["ratio"], *spread["ratio_ci"]],
        ["Variación entre centros del mismo condado", part["center"], *part["center_ci"]],
        ["Variación entre condados del mismo estado", part["county"],
         *(max(v, 0.0) for v in part["county_ci"])],  # a share of variance cannot be negative,
        ["Variación entre estados", part["state"], *part["state_ci"]],
        ["Parte de la variación que no es azar", part["signal"], *part["signal_ci"]],
        ["Ancho del intervalo oficial frente al azar simple", res["official_width"]],
        ["Diferencia media entre dos centros del mismo condado", res["county_pairs"]["mean_gap"]],
        ["Pares del mismo condado en que uno al menos duplica al otro", res["county_pairs"]["double_or_more"]],
        ["Centros en la fuente", cov["centers"]], ["Centros analizados", cov["with_pppw"]],
        ["Pacientes", int(cov["patients"])], ["Centros con ambos indicadores", cov["with_swr"]],
    ])
    tables = {
        "histograma": [[f"{r['bin']} a {r['bin'] + 5}" if r["bin"] < 50 else "50 o más",
                        *(r[k] for k, _, _ in LABELS)] for r in res["histogram"]],
        "quintos": [[f"{decimal(r['share_min'] * 100, 1)} a {decimal(r['share_max'] * 100, 1)} %", r["swr"],
                     r["swr_low"], r["swr_high"], r["centers"]] for r in res["label_check"]],
        "estrellas": [[f"{r['stars']} estrella" + ("s" if r["stars"] > 1 else ""), r["below_half"],
                       r["below_half_centers"], r["centers"], r["share"]] for r in res["stars"]],
        "estados": [[STATES[r["state"]], r["share"], r["q1"], r["q3"], r["centers"], int(r["patients"])]
                    for r in res["states"]],
        "modelo": [[TERMS[k], v["or"], v["low"], v["high"]] for k, v in res["odds"].items()],
        "supuestos": [[f"{whole(r['information'])} %", r["p10"], r["p90"], r["ratio"], r["center"], r["signal"],
                       r["hidden"]] for r in res["sensitivity"]],
    }
    headers = {
        "histograma": ["Pacientes en lista (%)", *(name for _, name, _ in LABELS)],
        "quintos": ["Pacientes en lista", "Razón de entrada", "IC 95 % inf.", "IC 95 % sup.", "Centros"],
        "estrellas": ["Calificación", "Bajo la mitad del promedio", "Centros bajo la mitad", "Centros",
                      "Pacientes en lista"],
        "estados": ["Estado", "Pacientes en lista", "Cuartil inferior", "Cuartil superior", "Centros", "Pacientes"],
        "modelo": ["Característica", "Razón de momios", "IC 95 % inf.", "IC 95 % sup."],
        "supuestos": ["Información por paciente", "Percentil 10", "Percentil 90", "Razón", "Mismo condado",
                      "No es azar", "Centros distintos del promedio con la etiqueta común"],
    }
    for name, rows in tables.items():
        data.table(name, headers[name], rows)
    return tables


def header(book: Book, ws, c1: int, title: str, text: str) -> None:
    for row, height in enumerate((18, 14, 54, 50, 14, 26)):
        ws.set_row_pixels(row, height)
    for r in (1, 4):
        book.put(ws, r, 1, r, c1, "", bg_color=BLACK)
    for r in (2, 3):
        ws.write_blank(r, 1, None, book.fmt(bg_color=BLACK))
    book.put(ws, 2, 2, 2, c1, title, font_name=DISPLAY, font_size=26, font_color=WHITE, bg_color=BLACK)
    book.put(ws, 3, 2, 3, c1, text, font_size=12, font_color=WHITE, bg_color=BLACK, text_wrap=True,
             valign="top")


def rows_px(ws, start: int, heights) -> None:
    for row, height in enumerate(heights, start=start):
        ws.set_row_pixels(row, height)


def summary_sheet(book: Book, ws, data: DataSheet, res: dict, tables: dict) -> None:
    last = 22
    cut = date.fromisoformat(res["release"])
    year = res["periods"]["pppw"][-4:]
    header(book, ws, last, "¿Importa dónde te dializas?",
           "Porcentaje de pacientes en diálisis que está en lista de espera para un trasplante de riñón, por centro."
           f"\nMedicare, datos de {year}, publicación del {cut.day} de {MONTHS[cut.month - 1]} de {cut.year}.")
    spread, cov = res["spread"], res["coverage"]
    half = res["sensitivity"][-1]
    cards = [
        (MAGENTA, WHITE, "Reciben la misma etiqueta", "Centros con la etiqueta «como se esperaba»", PCT,
         "Medicare los clasifica «como se esperaba»"),
        (ORANGE, BLACK, "Promedio nacional en lista", "Promedio nacional en lista", PCT,
         "De los pacientes menores de 75 años"),
        (INDIGO, WHITE, "Brecha entre centros, sin azar", "Razón entre percentiles 90 y 10", '0.0" veces"',
         f"Del {whole(spread['p10'])} % (percentil 10) al {whole(spread['p90'])} % (percentil 90)"),
        (TEAL, BLACK, "Ocurre en el mismo condado", "Variación entre centros del mismo condado", PCT,
         f"De la variación real. Con el supuesto más estricto, {whole(half['center'])} %"),
    ]
    rows_px(ws, 6, (10, 26, 62, 40, 10, 10, 24))
    for i, (fill, ink, label, key, number, note) in enumerate(cards):
        c0 = 1 + 6 * i
        book.panel(ws, 6, c0, 10, c0 + 3, fill)
        style = {"font_color": ink, "bg_color": fill, "right": 5}
        book.put(ws, 7, c0 + 1, 7, c0 + 3, label, bold=True, font_size=12, **style)
        book.put(ws, 8, c0 + 1, 8, c0 + 3, None, link=data.link("indicadores", key, 1), num_format=number,
                 font_name=DISPLAY, font_size=34 if number == PCT else 28, align="left", **style)
        book.put(ws, 9, c0 + 1, 9, c0 + 3, note, text_wrap=True, valign="top", **style)

    rows_px(ws, 13, (10, 36, 24, *[27] * 12, 10, 10, 24))
    low, high = res["as_expected_range"]
    book.panel(ws, 13, 1, 28, 16)
    book.put(ws, 14, 2, 14, 16, "Una sola etiqueta para realidades muy distintas", font_name=DISPLAY, font_size=16,
             right=5)
    book.put(ws, 15, 2, 15, 16, "Centros según su porcentaje de pacientes en lista y su etiqueta oficial", right=5)
    ws.insert_chart(16, 2, column_chart(book, data, (850, 322)), {
        "object_position": 1, "description": "Centros por porcentaje en lista: " + "; ".join(
            f"{r[0]} %: {sum(r[1:])}" for r in tables["histograma"])})
    style = {"font_color": WHITE, "bg_color": MAGENTA, "right": 5}
    book.panel(ws, 13, 19, 28, 22, MAGENTA)
    book.put(ws, 14, 20, 15, 22, "Cómo leerlo", font_name=DISPLAY, font_size=16, **style)
    book.put(ws, 16, 20, 17, 22, f"{decimal(low * 100, 1)} a {whole(high)} %", font_name=DISPLAY, font_size=24,
             align="left", **style)
    book.put(ws, 18, 20, 19, 22, "es el rango de centros con la etiqueta «como se esperaba».", font_size=12,
             text_wrap=True, valign="top", **style)
    book.put(ws, 20, 20, 23, 22, "En buena parte porque los intervalos oficiales son "
             f"{decimal(res['official_width'], 1)} veces tan anchos como el azar simple: casi ningún centro "
             "se sale de ellos.", text_wrap=True, valign="top", **style)
    book.put(ws, 24, 20, 27, 22, f"De los {cov['worse']} centros «peor de lo esperado», {cov['worse_at_zero']} "
             "tienen exactamente 0 % en lista.\nSon asociaciones: no prueban que el centro sea la causa.",
             text_wrap=True, valign="top", **style)

    rows_px(ws, 31, (10, 36, 40, *[32] * 8, 62, 10, 10, 24))
    fifths, stars, rated = tables["quintos"], tables["estrellas"], res["high_rated_low_access"]
    blocks = [
        (1, "La etiqueta oculta diferencias reales",
         "Solo centros «como se esperaba», en cinco grupos según su % en lista. Barra: entrada de pacientes nuevos "
         "(1 = promedio nacional)",
         bar_chart(book, data, "quintos", 1, [WHITE] * 4 + [INDIGO], "0.00", 1.6, (555, 254),
                   ([r[1] - r[2] for r in fifths], [r[3] - r[1] for r in fifths])),
         "Es otro indicador, con pacientes que empezaron diálisis entre 2022 y 2024. Si la etiqueta bastara, "
         "los cinco grupos se parecerían. Línea: IC 95 %.",
         ", ".join(f"{r[0]}: {decimal(r[1])}" for r in fifths)),
        (13, "Más estrellas no garantizan acceso",
         "Centros con menos de la mitad del promedio nacional en lista, según su calificación oficial",
         bar_chart(book, data, "estrellas", 1, [ORANGE] + [WHITE] * 4, PCT, 0.5, (555, 254)),
         f"{rated['centers']} de {thousands(rated['of'])} centros con 4 o 5 estrellas están en esa situación. "
         "La lista de espera ya cuenta 2/7 de la calificación, así que parte de la relación es por diseño.",
         ", ".join(f"{r[0]}: {whole(r[1])} %" for r in stars)),
    ]
    for c0, title, subtitle, chart, note, text in blocks:
        book.panel(ws, 31, c0, 43, c0 + 9)
        book.put(ws, 32, c0 + 1, 32, c0 + 9, title, font_name=DISPLAY, font_size=16, right=5)
        book.put(ws, 33, c0 + 1, 33, c0 + 9, subtitle, text_wrap=True, valign="top", right=5)
        book.put(ws, 42, c0 + 1, 42, c0 + 9, note, text_wrap=True, right=5)
        ws.insert_chart(34, c0 + 1, chart, {"object_position": 1, "description": f"{title}. {text}"})

    rows_px(ws, 46, (12, 38, 22, 18, 24, 12, 40))
    for c in range(1, last + 1):
        ws.write_blank(46, c, None, book.fmt(top=5))
    strip = [("Centros en la fuente", "centros en la fuente"), ("Centros analizados", "centros analizados"),
             ("Pacientes", "pacientes, sumando centros"), ("Centros con ambos indicadores", "con ambos indicadores")]
    for i, (key, label) in enumerate(strip):
        c0 = 1 + 6 * i
        book.put(ws, 47, c0, 47, c0 + 3, None, link=data.link("indicadores", key, 1), num_format="#,##0",
                 font_name=DISPLAY, font_size=18, align="left")
        book.put(ws, 48, c0, 48, c0 + 3, label, font_size=12)
    book.put(ws, 50, 1, 50, last, "Fuente: Centers for Medicare & Medicaid Services (CMS), Dialysis Facility Care "
             "Compare. No es consejo clínico ni un producto oficial de CMS.", font_size=10)
    for i, name in enumerate(("Estados", "Características", "Método", "Datos")):
        c0 = 1 + 6 * i
        fmt = book.fmt(bold=True, font_size=12, border=5, align="center", font_color=BLACK, underline=0)
        ws.merge_range(52, c0, 52, c0 + 3, "", fmt)
        ws.write_url(52, c0, f"internal:'{name}'!A1", fmt, f"Ver {name}")


DETAIL_COLUMNS = [28, 12, 340, *[110] * 6, 12, 10]


def linked_table(book: Book, ws, data: DataSheet, name: str, rows: list[list], row: int, title: str, text: str,
                 headers: list[str], formats: list[str], strong=lambda r: False) -> int:
    """Titled table inside a shadow panel; returns the first free row below it."""
    end = row + len(rows) + 4
    book.panel(ws, row, 1, end, 9)
    rows_px(ws, row, (10, 36, 44, 44, *[26] * len(rows), 10, 10, 22))
    book.put(ws, row + 1, 2, row + 1, 9, title, font_name=DISPLAY, font_size=16, right=5)
    book.put(ws, row + 2, 2, row + 2, 9, text, text_wrap=True, valign="top", right=5)
    for c, label in enumerate(headers):
        align = "left" if c == 0 else "right"
        book.put(ws, row + 3, 2 + c, row + 3, 2 + c, label, bold=True, text_wrap=True, bottom=5, align=align)
        for i, values in enumerate(rows):
            book.put(ws, row + 4 + i, 2 + c, row + 4 + i, 2 + c, None, link=data.link(name, values[0], c),
                     num_format=formats[c], bold=c == 0 or strong(values), align=align,
                     bottom=1 if i < len(rows) - 1 else 0)
    return end + 3


def states_sheet(book: Book, ws, data: DataSheet, tables: dict) -> None:
    header(book, ws, 9, "Estados", "Porcentaje de pacientes en lista en los estados con al menos 10 centros. "
           "Los cuartiles muestran cuánto cambia de un centro a otro dentro del estado.")
    rows = tables["estados"]
    row = linked_table(book, ws, data, "estados", rows, 6, f"{rows[0][0]} encabeza; {rows[-1][0]} cierra",
                       "Promedio ponderado por pacientes. La mitad central de los centros queda entre los cuartiles.",
                       ["Estado", "Pacientes en lista", "Cuartil inferior", "Cuartil superior", "Centros", "Pacientes"],
                       ["@", PCT, PCT, PCT, "#,##0", "#,##0"])
    book.panel(ws, row, 1, row + 42, 9)
    rows_px(ws, row, (10, 36, *[28] * 40, 10, 10))
    book.put(ws, row + 1, 2, row + 1, 9, "Pacientes en lista, por estado", font_name=DISPLAY, font_size=16, right=5)
    ws.insert_chart(row + 2, 2, bar_chart(book, data, "estados", 1, [MAGENTA] + [WHITE] * (len(rows) - 1), PCT, 0.4,
                                          (980, 1110)),
                    {"object_position": 1, "description": "Porcentaje de pacientes en lista por estado"})


def features_sheet(book: Book, ws, data: DataSheet, tables: dict) -> None:
    header(book, ws, 9, "Características", "Qué rasgos del centro se asocian con tener más o menos pacientes en lista, "
           "comparando centros del mismo estado.")
    linked_table(book, ws, data, "modelo", tables["modelo"], 6, "Asociación ajustada",
                 "Regresión logística con efecto de estado y errores agrupados por condado. Por encima de 1, más "
                 "pacientes en lista. En negrita, los intervalos que no incluyen 1.",
                 ["Característica", "Razón de momios", "IC 95 % inf.", "IC 95 % sup."], ["@", "0.00", "0.00", "0.00"],
                 strong=lambda r: r[2] > 1 or r[3] < 1)


def method_sheet(book: Book, ws, data: DataSheet, tables: dict) -> None:
    header(book, ws, 9, "Método", "Cuánto dependen los resultados de los supuestos, y de dónde sale la variación.")
    row = linked_table(
        book, ws, data, "supuestos", tables["supuestos"], 6, "Si cada paciente aporta menos información",
        "CMS no publica cuántos meses se siguió a cada paciente. Con 100 % cuenta como un año completo; con 50 %, como "
        "medio año. La brecha se reduce sin desaparecer; el número de centros distintos del promedio no es robusto.",
        ["Información por paciente", "Percentil 10", "Percentil 90", "Razón", "Mismo condado", "No es azar",
         "Distintos del promedio*"], ["@", PCT, PCT, "0.0", PCT, PCT, "#,##0"])
    book.put(ws, row - 1, 2, row - 1, 8, "* Centros «como se esperaba» cuyo intervalo, ya sin azar, excluye el "
             "promedio nacional.", font_size=10)
    keys = [("Variación entre centros del mismo condado", PCT), ("Variación entre condados del mismo estado", PCT),
            ("Variación entre estados", PCT), ("Parte de la variación que no es azar", PCT),
            ("Razón entre percentiles 90 y 10", "0.0")]
    row += 1
    end = row + len(keys) + 4
    book.panel(ws, row, 1, end, 9)
    rows_px(ws, row, (10, 36, 44, 30, *[26] * len(keys), 10, 10, 22))
    book.put(ws, row + 1, 2, row + 1, 9, "De dónde sale la variación", font_name=DISPLAY, font_size=16, right=5)
    book.put(ws, row + 2, 2, row + 2, 9, "Estados y Distrito de Columbia, sin territorios. Intervalos por remuestreo "
             "de condados completos.", text_wrap=True, valign="top", right=5)
    for c, label in enumerate(("Componente", "Valor", "IC 95 % inf.", "IC 95 % sup.")):
        book.put(ws, row + 3, 2 + c, row + 3, 2 + c, label, bold=True, bottom=5, align="left" if c == 0 else "right")
    for i, (key, number) in enumerate(keys):
        for c in range(4):
            book.put(ws, row + 4 + i, 2 + c, row + 4 + i, 2 + c, None, link=data.link("indicadores", key, c),
                     num_format="@" if c == 0 else number, bold=c == 0, align="left" if c == 0 else "right", bottom=1)


def build(results: dict, path: Path) -> None:
    book = Book(path)
    summary = book.sheet("Resumen", [28] + [12, 88, 88, 88, 10, 18] * 4, MAGENTA)
    states = book.sheet("Estados", DETAIL_COLUMNS, ORANGE)
    features = book.sheet("Características", DETAIL_COLUMNS, INDIGO)
    method = book.sheet("Método", DETAIL_COLUMNS, TEAL)
    data = DataSheet(book)
    tables = fill_data(data, results)
    summary_sheet(book, summary, data, results, tables)
    states_sheet(book, states, data, tables)
    features_sheet(book, features, data, tables)
    method_sheet(book, method, data, tables)
    book.wb.set_properties({"title": "Acceso a la lista de trasplante por centro de diálisis",
                            "subject": "Datos de CMS Dialysis Facility Care Compare", "author": "", "company": "",
                            "created": datetime.fromisoformat(results["release"])})
    summary.activate()
    book.wb.close()
