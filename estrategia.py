"""Reversión en los extremos de la envolvente (EMA ± ATR).

Adaptado de "Reversal Trap Probability Bands" © BigBeluga, licencia CC BY-NC-SA 4.0
(https://creativecommons.org/licenses/by-nc-sa/4.0/). Uso no comercial.
Cambios: portado a Python y añadidos filtros de desviación, RSI, color de vela,
volumen y riesgo/beneficio.
"""
from dataclasses import dataclass


@dataclass
class Config:
    ema_len: int = 55
    multiplicador: float = 4.0       # anchura de las bandas (x ATR)
    desviacion_min: float = 4.0      # la mecha debe alejarse al menos estos ATR de la base
    ventana_trampa: int = 10         # máximo de velas seguidas fuera de la banda
    separacion: int = 10             # velas mínimas entre señales
    rsi_len: int = 20
    rsi_long: float = 30.0
    rsi_short: float = 70.0
    stop_atr: float = 0.5            # margen del stop (x ATR 100)
    min_rb: float = 1.0              # beneficio/riesgo mínimo hasta la línea base
    vol_min: float = 0.0             # volumen vs media 20 (0 = sin filtro)
    filtro_volumen: str = "ninguno"  # ninguno | pico | patron | pico_o_patron
    pico_volumen: float = 1.5
    velas_patron: int = 3
    mult_super: float = 6.0
    solo_super: bool = False


def ema(v, n):
    out = [None] * len(v)
    if len(v) < n:
        return out
    prev = sum(v[:n]) / n
    out[n - 1] = prev
    a = 2 / (n + 1)
    for i in range(n, len(v)):
        prev = a * v[i] + (1 - a) * prev
        out[i] = prev
    return out


def rma(v, n):
    out = [None] * len(v)
    if len(v) < n:
        return out
    prev = sum(v[:n]) / n
    out[n - 1] = prev
    for i in range(n, len(v)):
        prev = (prev * (n - 1) + v[i]) / n
        out[i] = prev
    return out


def rsi(c, n):
    sube = [max(c[i] - c[i - 1], 0) for i in range(1, len(c))]
    baja = [max(c[i - 1] - c[i], 0) for i in range(1, len(c))]
    out = [None]
    for u, d in zip(rma(sube, n), rma(baja, n)):
        if u is None:
            out.append(None)
        elif d == 0:
            out.append(100.0 if u > 0 else 50.0)
        else:
            out.append(100 - 100 / (1 + u / d))
    return out


def niveles(velas, cfg: Config):
    """Base, bandas, ATR y RSI de la última vela cerrada (para gestionar la salida)."""
    o, h, l, c = ([x[k] for x in velas] for k in ("open", "high", "low", "close"))
    tr = [h[0] - l[0]] + [max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])) for i in range(1, len(c))]
    base, atr, r = ema(c, cfg.ema_len)[-1], rma(tr, cfg.ema_len)[-1], rsi(c, cfg.rsi_len)
    if base is None or atr is None:
        return None
    return dict(base=base, atr=atr, sup=base + cfg.multiplicador * atr, inf=base - cfg.multiplicador * atr,
                rsi_max=max(x for x in r[-3:] if x is not None), rsi_min=min(x for x in r[-3:] if x is not None))


def patron_volumen(o, c, v, i, lado, n):
    """n velas seguidas en contra y giro con menos volumen que la anterior pero más que dos atrás."""
    signo = 1 if lado == "LONG" else -1
    return ((c[i] - o[i]) * signo > 0
            and all((c[j] - o[j]) * signo < 0 for j in range(i - n, i))
            and v[i - 2] < v[i] < v[i - 1])


def analizar(velas, cfg: Config):
    """velas: lista de velas CERRADAS [{time, open, high, low, close, volume}], antiguas primero.
    Devuelve la señal de la última vela o None."""
    n = len(velas)
    if n < max(cfg.ema_len * 3, 150):
        return None
    o, h, l, c, v = ([x[k] for x in velas] for k in ("open", "high", "low", "close", "volume"))
    tr = [h[0] - l[0]] + [max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])) for i in range(1, n)]
    base, atr, atr100, r = ema(c, cfg.ema_len), rma(tr, cfg.ema_len), rma(tr, 100), rsi(c, cfg.rsi_len)

    arriba = abajo = 0
    ultima = -10**9
    senal = None
    for i in range(1, n):
        if base[i] is None or atr[i] is None or not atr[i]:
            continue
        sup = base[i] + cfg.multiplicador * atr[i]
        inf = base[i] - cfg.multiplicador * atr[i]
        prev_arriba, prev_abajo = arriba, abajo
        arriba = arriba + 1 if h[i] > sup else 0
        abajo = abajo + 1 if l[i] < inf else 0

        if atr100[i] is None or r[i - 2] is None or i - ultima < cfg.separacion:
            continue

        short = (c[i] < sup and c[i] < o[i] and prev_arriba <= cfg.ventana_trampa
                 and ((h[i] > sup and c[i - 1] < sup) or c[i - 1] > sup))
        long = (c[i] > inf and c[i] > o[i] and prev_abajo <= cfg.ventana_trampa
                and ((l[i] < inf and c[i - 1] > inf) or c[i - 1] < inf))

        for lado, activo, fuera in (("SHORT", short, prev_arriba), ("LONG", long, prev_abajo)):
            if not activo:
                continue
            tramo = range(max(i - max(fuera, 1), 0), i + 1)
            if lado == "SHORT":
                desv = max((h[j] - base[j]) / atr[j] for j in tramo if atr[j])
                rsi_ext = max(r[i - 2:i + 1])
                rsi_ok = rsi_ext >= cfg.rsi_short
                stop = max(h[i - 1], h[i]) + cfg.stop_atr * atr100[i]
                riesgo, premio = stop - c[i], c[i] - base[i]
            else:
                desv = max((base[j] - l[j]) / atr[j] for j in tramo if atr[j])
                rsi_ext = min(r[i - 2:i + 1])
                rsi_ok = rsi_ext <= cfg.rsi_long
                stop = min(l[i - 1], l[i]) - cfg.stop_atr * atr100[i]
                riesgo, premio = c[i] - stop, base[i] - c[i]

            media_vol = sum(v[i - 20:i]) / 20
            vol_x = max(v[i - 1], v[i]) / media_vol if media_vol > 0 else 0.0
            if desv < cfg.desviacion_min or not rsi_ok or vol_x < cfg.vol_min:
                continue
            es_super = desv >= cfg.mult_super
            pico = vol_x >= cfg.pico_volumen
            patron = patron_volumen(o, c, v, i, lado, cfg.velas_patron)
            vol_ok = {"pico": pico, "patron": patron, "pico_o_patron": pico or patron}.get(cfg.filtro_volumen, True)
            if not vol_ok or (cfg.solo_super and not es_super):
                continue
            if riesgo <= 0 or stop <= 0 or premio / riesgo < cfg.min_rb:
                continue
            ultima = i
            if i == n - 1:
                senal = dict(lado=lado, entrada=c[i], stop=stop, objetivo=base[i],
                             rb=premio / riesgo, desviacion=desv, rsi=rsi_ext,
                             vol_x=vol_x, es_super=es_super, patron=patron, time=velas[i]["time"])
    return senal
