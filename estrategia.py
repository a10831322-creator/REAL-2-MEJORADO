"""Reglas de entrada: extremo de Bollinger con RSI y volumen. Las usan main.py y operador.py.

Escrito de nuevo para encajar con el bot: NO es la versión que probó validar.py
y no tiene ventaja demostrada.

Extremo (vela cerrada):
  SHORT: cierre BB_MULT desviaciones o más sobre la media, RSI >= RSI_ALTO y
         volumen >= VOL_MIN veces la media de las 20 velas anteriores.
  LONG:  lo mismo por debajo de la media, con RSI <= RSI_BAJO.
Entrada (CONFIRMACION):
  actual: en la propia vela del extremo.
  suave:  la vela siguiente cierra en contra del movimiento.
  maximo: la siguiente no supera la punta del extremo y cierra con el color contrario.
Stop: punta del movimiento más MARGEN_ATR x ATR. Objetivo: RATIO x riesgo.
"""
import os
from statistics import fmean, pstdev


def env(nombre, defecto):
    """Variable de entorno, con el mismo tipo que el valor por defecto."""
    valor = os.getenv(nombre, "").strip()
    if not valor:
        return defecto
    if isinstance(defecto, float):
        valor = valor.replace(",", ".")
    return type(defecto)(valor)


CONFIRMACION = env("CONFIRMACION", "maximo").lower()
BB_LEN       = env("BB_LEN", 20)
BB_MULT      = env("BB_MULT", 2.5)
RSI_ALTO     = env("RSI_ALTO", 70.0)
RSI_BAJO     = env("RSI_BAJO", 30.0)
VOL_MIN      = env("VOL_MIN", 1.5)
MARGEN_ATR   = env("MARGEN_ATR", 0.5)
RATIO        = env("RATIO", 1.5)
MIN_VOL_24H  = env("MIN_VOL_24H", 5_000_000.0)
EXCLUIR      = {x.strip().upper().split("-")[0] for x in env("EXCLUIR", "").split(",") if x.strip()}
INICIO       = max(BB_LEN, 100)     # velas de calentamiento para RSI y ATR


async def monedas(ex):
    """Perpetuos USDT de cripto con volumen suficiente, los más líquidos primero."""
    await ex.load_markets()
    lista = []
    for simbolo, t in (await ex.fetch_tickers()).items():
        m = ex.markets.get(simbolo)
        volumen = t.get("quoteVolume") or 0
        if (m and m["swap"] and m["linear"] and m["quote"] == "USDT" and m.get("active") is not False
                and not m["base"].startswith("NC")          # acciones, divisas y materias primas
                and m["base"].upper() not in EXCLUIR and volumen >= MIN_VOL_24H):
            lista.append((volumen, simbolo))
    return [s for _, s in sorted(lista, reverse=True)]


def indicadores(velas):
    """(z, rsi, atr, volumen relativo) de cada vela [t, o, h, l, c, v]."""
    n = len(velas)
    z, rsi, atr, vol = [0.0] * n, [50.0] * n, [0.0] * n, [0.0] * n
    sube = baja = rango = 0.0
    for i in range(1, n):
        _, _, h, l, c, v = velas[i]
        previo = velas[i - 1][4]
        paso = min(i, 14)           # media simple las 14 primeras velas, luego la de Wilder
        sube += (max(c - previo, 0) - sube) / paso
        baja += (max(previo - c, 0) - baja) / paso
        rango += (max(h - l, abs(h - previo), abs(l - previo)) - rango) / paso
        atr[i] = rango
        if sube + baja:
            rsi[i] = 100 * sube / (sube + baja)
        if i >= BB_LEN - 1:
            cierres = [x[4] for x in velas[i - BB_LEN + 1:i + 1]]
            desv = pstdev(cierres)
            if desv:
                z[i] = (c - fmean(cierres)) / desv
        if i >= 20:
            media = fmean(x[5] for x in velas[i - 20:i])
            if media:
                vol[i] = v / media
    return z, rsi, atr, vol


def extremo(ind, t, margen=0.0):
    """+1 extremo por abajo (long), -1 extremo por arriba (short), 0 nada."""
    z, rsi, vol = ind[0][t], ind[1][t], ind[3][t]
    if abs(z) < BB_MULT + margen or vol < VOL_MIN:
        return 0
    if z > 0:
        return -1 if rsi >= RSI_ALTO else 0
    return 1 if rsi <= RSI_BAJO else 0


def entrada(velas, ind, t, modo):
    """(lado, vela del extremo) si la vela t confirma el giro de la anterior; si no, None."""
    k = t - 1
    lado = extremo(ind, k)
    if not lado:
        return None
    _, apertura, maximo, minimo, cierre, _ = velas[t]
    if modo == "suave":
        gira = lado * (cierre - velas[k][4]) > 0
    else:                           # "maximo": la punta ya quedó puesta
        aguanta = minimo >= velas[k][3] if lado == 1 else maximo <= velas[k][2]
        gira = aguanta and lado * (cierre - apertura) > 0
    return (lado, k) if gira else None


def niveles(velas, ind, k, t, lado):
    """Stop más allá de la punta del movimiento y objetivo a RATIO veces el riesgo."""
    tramo = velas[k:t + 1]
    punta = min(v[3] for v in tramo) if lado == 1 else max(v[2] for v in tramo)
    stop = punta - lado * MARGEN_ATR * ind[2][t]
    cierre = velas[t][4]
    return stop, cierre + lado * RATIO * abs(cierre - stop)
