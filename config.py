"""Variables de entorno."""
import os

from estrategia import Config


def env(nombre, defecto, tipo=float):
    valor = os.getenv(nombre, "").strip()
    if not valor:
        return defecto
    if tipo is bool:
        return valor.lower() in ("true", "1", "si", "sí")
    return tipo(valor)


TOKEN = env("TELEGRAM_BOT_TOKEN", "", str)
CHAT_ID = env("TELEGRAM_CHAT_ID", "", str)
API_KEY = env("BINGX_API_KEY", "", str)
API_SECRET = env("BINGX_API_SECRET", "", str)
BASE_URL = env("BINGX_URL", "https://open-api.bingx.com", str)

REAL = env("OPERAR_REAL", False, bool)        # false = papel (simulado)
TF = "5m"  # fija: entradas y salidas se deciden al cierre de la vela de 5 min
RPS = env("PETICIONES_POR_SEGUNDO", 5.0)
MIN_VOL_24H = env("MIN_VOLUMEN_24H_USDT", 5_000_000.0)
SOLO_CRIPTO = env("SOLO_CRIPTO", True, bool)
DATA_DIR = env("DATA_DIR", ".", str)
INTERVALO_VIGILANCIA = env("INTERVALO_VIGILANCIA", 10.0)

# Riesgo
APALANCAMIENTO = env("APALANCAMIENTO", 5, int)
RIESGO_PCT = env("RIESGO_PCT", 0.5)                  # % del capital que se pierde si salta el stop
MAX_NOCIONAL = env("MAX_NOCIONAL_USDT", 100.0)
MAX_POSICIONES = env("MAX_POSICIONES", 3, int)
MAX_MISMO_LADO = env("MAX_MISMO_LADO", 2, int)
MAX_PERDIDA_DIA_PCT = env("MAX_PERDIDA_DIA_PCT", 3.0)
MAX_DESLIZAMIENTO_PCT = env("MAX_DESLIZAMIENTO_PCT", 0.3)
ENFRIAMIENTO_MIN = env("ENFRIAMIENTO_MIN", 60.0)     # tras cerrar, por moneda
PAPEL_CAPITAL = env("PAPEL_CAPITAL", 1000.0)

# Salida
PARCIAL_PCT = env("PARCIAL_PCT", 50.0)       # % que se cierra en la línea base
TP1_MIN_R = env("TP1_MIN_R", 1.0)            # la parcial nunca antes de N veces el riesgo
TRAIL_ATR = env("TRAIL_ATR", 3.0)            # trailing del resto
TRAIL_ATR_EXTREMO = env("TRAIL_ATR_EXTREMO", 1.5)  # tras tocar la banda contraria
MAX_VELAS_SIN_TP = env("MAX_VELAS_SIN_TP", 48, int)

CFG = Config(
    ema_len=env("EMA_LEN", 55, int),
    multiplicador=env("MULTIPLICADOR_BANDA", 4.0),
    desviacion_min=env("DESVIACION_MIN", 4.0),
    ventana_trampa=env("VENTANA_TRAMPA", 10, int),
    separacion=env("SEPARACION_SENALES", 10, int),
    rsi_long=env("RSI_LONG", 30.0),
    rsi_short=env("RSI_SHORT", 70.0),
    stop_atr=env("STOP_ATR", 0.5),
    min_rb=env("MIN_RB", 1.0),
    vol_min=env("VOLUMEN_MIN_X", 0.0),
    filtro_volumen=env("FILTRO_VOLUMEN", "pico_o_patron", str).lower(),
    pico_volumen=env("PICO_VOLUMEN_X", 1.5),
    velas_patron=env("VELAS_PATRON", 3, int),
    mult_super=env("MULTIPLICADOR_SUPER", 6.0),
    solo_super=env("SOLO_SUPER", False, bool),
)
