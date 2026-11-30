import math
import flet as ft
WALLS = {
    "Кирпич керамический": (0.56, 1800, 880),
    "Кирпич силикатный": (0.87, 1900, 880),
    "Газобетон": (0.14, 400, 1000),
    "Керамзитобетон": (0.50, 1200, 840),
    "Бетон / железобетон": (1.70, 2400, 840),
    "Деревянный брус": (0.15, 500, 2300),
    "Каркас с минватой": (0.05, 200, 1500),
}
ROOFS = {
    "Железобетонная плита": (1.92, 2500, 840),
    "Деревянное перекрытие": (0.18, 500, 2300),
    "Газобетонные плиты": (0.14, 400, 1000),
    "Минвата (утеплённая кровля)": (0.045, 100, 840),
    "Пенополистирол (утеплённая кровля)": (0.04, 25, 1340),
}
FLOORS = {
    "Бетонная плита / стяжка": (1.92, 2500, 840),
    "Деревянный пол": (0.18, 500, 2300),
    "Керамзитобетон": (0.50, 1200, 840),
    "Пенополистирол (утеплённый пол)": (0.04, 25, 1340),
}
WINDOWS = {
    "Одинарное стекло": 5.0,
    "Двойное стекло (деревянные рамы)": 2.7,
    "Однокамерный стеклопакет": 2.0,
    "Двухкамерный стеклопакет": 1.5,
    "Энергосберегающий двухкамерный": 1.0,
}
RHO_AIR = 1.2      # кг/м³
C_AIR = 1.005      # кДж/(кг·К)
R_SI = 0.13        # сопротивление теплообмену на внутренней поверхности, м²·К/Вт
R_SE = 0.04        # то же снаружи
def calc_A(vent_m3h: float, win_area: float, win_k: float) -> float:
    return vent_m3h * RHO_AIR * C_AIR / 3.6 + win_k * win_area


def calc_B(layers) -> float:
    return sum(a * math.sqrt(lam * c * rho) for a, lam, rho, c in layers)


def theta(tau_s: float, A: float, B: float, C: float, th0: float) -> float:
    z = math.sqrt(tau_s)
    k2 = B * B / (2.0 * A * A)
    return C * (z * z - (B / A) * z + k2) + (th0 - C * k2) * math.exp(-2.0 * A * z / B)


def dew_point(t_c: float, rh: float) -> float:
    a, b = 17.62, 243.12
    g = math.log(rh / 100.0) + a * t_c / (b + t_c)
    return b * g / (a - g)


def simulate(p: dict) -> dict:
    L, W, H = p["length"], p["width"], p["height"]
    floor_area = L * W
    walls_gross = 2 * (L + W) * H
    if p["win_area"] >= walls_gross:
        raise ValueError("Площадь окон больше площади стен")
    walls_net = walls_gross - p["win_area"]

    lam, rho, c = WALLS[p["wall_mat"]]
    d = p["wall_thick"] / 100.0

    A = max(calc_A(p["vent"], p["win_area"], WINDOWS[p["win_type"]]), 0.01)
    layers = [
        (walls_net, lam, rho, c),
        (floor_area, *ROOFS[p["roof_mat"]]),
        (floor_area, *FLOORS[p["floor_mat"]]),
    ]
    B = calc_B(layers)

    t_in0, t_out0 = p["t_in"], p["t_out"]
    th0 = t_in0 - t_out0
    C = (p["t_out_later"] - t_out0) / (p["hours_later"] * 3600.0)  # К/с

    td = dew_point(t_in0, p["rh"])
    u_wall = 1.0 / (R_SI + d / lam + R_SE)

    def t_air(tau, c_rate):
        return t_out0 + theta(tau, A, B, c_rate, th0)

    dt = 60.0
    n_max = int(72 * 3600 / dt)
    taus = [k * dt for k in range(n_max + 1)]
    air = [t_air(t, C) for t in taus]
    air_c0 = [t_air(t, 0.0) for t in taus]
    out = [t_out0 + C * t for t in taus]
    surf = [ta - (ta - to) * u_wall * R_SI for ta, to in zip(air, out)]

    def first_below(series, level):
        for t, v in zip(taus, series):
            if v <= level:
                return t / 3600.0
        return None

    hit_dew_air = first_below(air, td)
    hit_dew_wall = first_below(surf, td)
    hit_dew_c0 = first_below(air_c0, td)
    hit_zero = first_below(air, 0.0)
    hit_ten = first_below(air, 10.0)

    if hit_zero:
        horizon = 1.2 * hit_zero
    elif hit_dew_air:
        horizon = 2.0 * hit_dew_air
    else:
        horizon = 24.0
    horizon = min(72.0, max(6.0, math.ceil(horizon)))
    n = int(horizon * 3600 / dt) + 1

    a_wall = lam / (c * rho)
    tau_lim_h = d * d / (4.0 * a_wall) / 3600.0  # оценка применимости (полубесконечная стена)

    return dict(
        times=[t / 3600.0 for t in taus[:n]], t_air=air[:n], t_air_c0=air_c0[:n],
        t_ext=out[:n], t_surf=surf[:n], td=td, A=A, B=B, C=C, horizon=horizon,
        hit_dew_air=hit_dew_air, hit_dew_wall=hit_dew_wall, hit_dew_c0=hit_dew_c0,
        hit_zero=hit_zero, hit_ten=hit_ten, tau_lim_h=tau_lim_h,
    )


def fmt_time(h):
    if h is None:
        return "не наступит за 72 ч"
    if h == 0:
        return "уже наступила"
    hh = int(h)
    mm = int(round((h - hh) * 60))
    if mm == 60:
        hh, mm = hh + 1, 0
    return f"через {hh} ч {mm:02d} мин"


import traceback


def build_chart(r):
    n = len(r["times"])
    step = max(1, n // 240)
    idx = list(range(0, n, step))
    end = r["horizon"]

    def hm(h):
        total = int(round(h * 60))
        return f"{total // 60} ч {total % 60:02d} мин"

    def pts(series, label):
        return [
            ft.LineChartDataPoint(
                r["times"][i], series[i],
                tooltip=f"{label}\n{hm(r['times'][i])}\n{series[i]:.1f} °C",
            )
            for i in idx
        ]

    def line(points, color, width=3):
        return ft.LineChartData(data_points=points, color=color, stroke_width=width)

    series = [
        line(pts(r["t_air"], "Внутри здания"), ft.Colors.RED_600),
        line(pts(r["t_ext"], "На улице"), ft.Colors.BLUE_600),
    ]
    if r["hit_dew_air"] is not None:
        try:
            dot = ft.ChartCirclePoint(radius=7, color=ft.Colors.GREEN_700)
        except Exception:
            dot = True
        series.append(ft.LineChartData(
            data_points=[ft.LineChartDataPoint(
                r["hit_dew_air"], r["td"],
                tooltip=f"Точка росы\n{hm(r['hit_dew_air'])}\n{r['td']:.1f} °C")],
            color=ft.Colors.GREEN_700, stroke_width=0, point=dot))

    vals = r["t_air"] + r["t_ext"] + [r["td"]]
    y_min = math.floor(min(vals) / 5) * 5 - 5
    y_max = math.ceil(max(vals) / 5) * 5 + 5
    x_step = 2 if end <= 24 else (6 if end <= 48 else 12)

    return ft.LineChart(
        data_series=series,
        min_x=0, max_x=end, min_y=y_min, max_y=y_max,
        left_axis=ft.ChartAxis(
            labels=[ft.ChartAxisLabel(value=v, label=ft.Text(str(v), size=11))
                    for v in range(int(y_min), int(y_max) + 1, 5)],
            labels_size=36),
        bottom_axis=ft.ChartAxis(
            labels=[ft.ChartAxisLabel(value=v, label=ft.Text(str(v), size=11))
                    for v in range(0, int(end) + 1, x_step)],
            labels_size=24),
        tooltip_bgcolor=ft.Colors.BLUE_GREY_900,
        height=320,
    )


def legend(color, text):
    return ft.Row(
        [ft.Container(width=14, height=4, bgcolor=color), ft.Text(text, size=12)],
        spacing=6,
    )


def table_rows(r):
    """Запасной вариант: таблица «время — температура» раз в час."""
    rows = []
    step = max(1, int(r["horizon"] // 12))
    for h in range(0, int(r["horizon"]) + 1, step):
        i = min(h * 60, len(r["times"]) - 1)
        rows.append(ft.Text(
            f"{h:>3} ч:  воздух {r['t_air'][i]:6.1f} °C   улица {r['t_ext'][i]:6.1f} °C"
            ))
    return rows


def main(page: ft.Page):
    page.title = "Остывание здания"
    page.scroll = ft.ScrollMode.AUTO
    page.padding = 14
    page.theme_mode = 'dark'

    Option = ft.dropdown.Option

    def num(label, value, suffix=""):
        return ft.TextField(label=label, value=str(value), suffix_text=suffix, expand=True)

    def drop(label, options, default):
        return ft.Dropdown(label=label, value=default, options=[Option(k) for k in options])

    f_tin = num("Температура внутри", 20, "°C")
    f_tout = num("Температура на улице", 0, "°C")
    f_len = num("Длина дома", 6, "м")
    f_wid = num("Ширина дома", 5, "м")
    f_hei = num("Высота дома", 2.7, "м")
    f_wall = drop("Материал стен", WALLS, "Газобетон")
    f_wthick = num("Толщина стен", 30, "см")
    f_roof = drop("Материал крыши (перекрытия)", ROOFS, "Минвата (утеплённая кровля)")
    f_floor = drop("Материал пола", FLOORS, "Деревянный пол")
    f_warea = num("Площадь окон", 6, "м²")
    f_wtype = drop("Тип окон", WINDOWS, "Однокамерный стеклопакет")
    f_vent = num("Расход вентиляции", 150, "м³/ч")
    f_tlater = num("Темп. на улице позже", -20, "°C")
    f_hlater = num("Через сколько часов", 12, "ч")
    f_rh = num("Влажность воздуха внутри", 55, "%")

    status = ft.Text("", color=ft.Colors.RED)
    results = ft.Column(spacing=4)
    chart_area = ft.Column(spacing=6)

    def read(field, name):
        try:
            return float(str(field.value).replace(",", ".").strip())
        except ValueError:
            raise ValueError(f"Поле «{name}»: введите число")

    def on_click(e):
        print("calculate вызвана")
        status.value = "Считаю..."
        results.controls = []
        chart_area.controls = []
        page.update()
        try:
            p = dict(
                t_in=read(f_tin, "Температура внутри"),
                t_out=read(f_tout, "Температура на улице"),
                length=read(f_len, "Длина"),
                width=read(f_wid, "Ширина"),
                height=read(f_hei, "Высота"),
                wall_mat=f_wall.value,
                wall_thick=read(f_wthick, "Толщина стен"),
                roof_mat=f_roof.value,
                floor_mat=f_floor.value,
                win_area=read(f_warea, "Площадь окон"),
                win_type=f_wtype.value,
                vent=read(f_vent, "Расход вентиляции"),
                t_out_later=read(f_tlater, "Температура позже"),
                hours_later=read(f_hlater, "Через сколько часов"),
                rh=read(f_rh, "Влажность"),
            )
            if min(p["length"], p["width"], p["height"], p["wall_thick"]) <= 0:
                raise ValueError("Размеры дома и толщина стен должны быть больше нуля")
            if p["vent"] < 0 or p["win_area"] < 0:
                raise ValueError("Вентиляция и площадь окон не могут быть отрицательными")
            if p["hours_later"] <= 0:
                raise ValueError("Число часов должно быть больше нуля")
            if not 1 <= p["rh"] <= 100:
                raise ValueError("Влажность должна быть от 1 до 100 %")
            if p["t_in"] <= p["t_out"]:
                raise ValueError("Внутри должно быть теплее, чем на улице")
            if p["t_out"] <= -100:
                raise ValueError("Температура не может быть ниже -100 °C")
            if p["t_in"] <= -100:
                raise ValueError("Температура не может быть ниже -100 °C")
            r = simulate(p)
        except ValueError as ex:
            status.value = str(ex)
            page.update()
            return
        except Exception:
            status.value = "Ошибка расчёта:\n" + traceback.format_exc()
            print(status.value)
            page.update()
            return

        status.value = ""
        results.controls = [
            ft.Text("Результат", size=18, weight=ft.FontWeight.BOLD),
            ft.Text(f"Точка росы внутри: {r['td']:.1f} °C"),
            ft.Text(f"Воздух достигнет точки росы: {fmt_time(r['hit_dew_air'])}"),
            ft.Text(f"Опустится до +10 °C: {fmt_time(r['hit_ten'])}"),
            ft.Text(f"Опустится до 0 °C: {fmt_time(r['hit_zero'])}"),
            ft.Text(
                f"A = {r['A']:.1f} Вт/К;  B = {r['B']:.0f} Вт·с½/К;  C = {r['C']:.2e} К/с",
                size=12, color=ft.Colors.GREY_700),
        ]
        page.update()

        try:
            if r["hit_dew_air"] is not None:
                dew_text = (f"Точка росы ({r['td']:.1f} °C): "
                            f"{fmt_time(r['hit_dew_air'])}")
            else:
                dew_text = f"Точка росы ({r['td']:.1f} °C): не достигается"
            chart_area.controls = [
                ft.Text("Температура, °C  /  время, ч", size=12),
                build_chart(r),
                ft.Row([legend(ft.Colors.RED_600, "Внутри здания"),
                        legend(ft.Colors.BLUE_600, "На улице"),
                        legend(ft.Colors.GREEN_700, dew_text)],
                       wrap=True, spacing=14),
            ]
            page.update()
        except Exception:
            err = traceback.format_exc()
            print(err)
            chart_area.controls = [
                ft.Text("График не построился (ошибка ниже), показываю таблицу:",
                        color=ft.Colors.RED),
                ft.Text(err, size=10, selectable=True),
            ] + table_rows(r)
            page.update()

    page.add(
        ft.Text("Время остывания здания", size=22, weight=ft.FontWeight.BOLD),
        ft.Row([f_tin, f_tout]),
        ft.Row([f_len, f_wid, f_hei]),
        f_wall, f_wthick, f_roof, f_floor,
        ft.Row([f_warea, f_vent]),
        f_wtype,
        ft.Row([f_tlater, f_hlater]),
        f_rh,
        ft.ElevatedButton("Рассчитать", on_click=on_click),
        status,
        results,
        chart_area,
    )


if __name__ == "__main__":
    ft.app(target=main)