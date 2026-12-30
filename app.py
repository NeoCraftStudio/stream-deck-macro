import os
import sys
import ctypes

# ---- Single-instance guard ----
# Must run before anything else touches the serial port or config file — a
# second launch (double-click twice, Start Menu re-launched while already
# in the tray, or the dev-mode "python app.py" duplicate-process quirk)
# would otherwise open its own connection to the pad and hold its own
# stale copy of config.json in memory, which is exactly what caused the
# "meu save sumiu" confusion this was built to prevent: two live
# instances, two different in-memory configs, no way to tell which one a
# saved change actually went to. A Windows named mutex is the standard,
# OS-cleaned-up-on-crash way to enforce this — no stale-lock risk even if
# the app is killed forcefully instead of exiting normally.
# ctypes.windll.kernel32.GetLastError() is unreliable here — ctypes' own
# internal argument marshaling can issue further Win32 calls between the
# CreateMutexW call and reading the error code, clobbering it before we
# see it. The documented-correct pattern is a DLL handle opened with
# use_last_error=True, read back via ctypes.get_last_error() (not the
# GetLastError() API call directly).
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_ERROR_ALREADY_EXISTS = 183
_single_instance_mutex = _kernel32.CreateMutexW(None, False, "NeoCraftMacroDesk_SingleInstance")
if ctypes.get_last_error() == _ERROR_ALREADY_EXISTS:
    ctypes.windll.user32.MessageBoxW(
        None,
        "NeoCraft Macro Desk já está em execução — veja o ícone na bandeja do sistema.\n\n"
        "NeoCraft Macro Desk is already running — check your system tray icon.",
        "NeoCraft Macro Desk",
        0x40,  # MB_ICONINFORMATION
    )
    sys.exit(0)

import time
import json
import threading
import collections
import re
import warnings
import math
import tempfile
import winreg
import colorsys
import serial
import serial.tools.list_ports
import numpy as np
import sounddevice as sd
import soundfile as sf
import pyautogui
import obsws_python as obs
from pycaw.pycaw import AudioUtilities
from PySide6.QtCore import QTimer, Qt, Signal, QPointF, QRectF
from PySide6.QtGui import (
    QPainter, QColor, QImage, QPen, QIcon, QAction, QKeySequence,
    QPainterPath, QConicalGradient, QBrush,
)
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QGridLayout, QVBoxLayout, QHBoxLayout, QPushButton,
    QDialog, QComboBox, QLineEdit, QDialogButtonBox, QLabel, QSpinBox,
    QKeySequenceEdit, QFileDialog, QSlider, QSystemTrayIcon, QMenu, QCheckBox
)

APP_NAME = "NeoCraft Macro Desk"
# Keep in sync with MyAppVersion in installer/setup.iss — not read from
# there automatically, this is the one place app.py itself knows its version.
APP_VERSION = "4.7.0"
REPO_URL = "https://github.com/NeoCraftStudio/stream-deck-macro"
MANUAL_URLS = {
    "en": f"{REPO_URL}/blob/master/docs/MANUAL.md",
    "pt": f"{REPO_URL}/blob/master/docs/MANUAL_PT.md",
}


def resource_base_dir():
    # When packaged by PyInstaller (--onefile), sys.executable is the .exe
    # itself and relative paths must resolve next to IT, not to the
    # temporary folder PyInstaller unpacks into at runtime (that folder is
    # wiped after each run, so config.json would never actually persist).
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def bundled_resource_dir():
    # Read-only assets bundled into the exe (via --add-data) land in the
    # temp extraction folder at runtime, NOT next to the exe like
    # config.json — that's sys._MEIPASS for a --onefile build.
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def user_data_dir():
    # Where per-user, writable data (config.json) lives — independent of
    # where the app binary itself is installed. An installed app's own
    # folder isn't a safe place to write: Program Files needs admin, and
    # even a per-user install shouldn't assume its own directory stays
    # writable. %APPDATA% is the standard Windows location for this.
    if getattr(sys, "frozen", False):
        base = os.environ.get("APPDATA", BASE_DIR)
        path = os.path.join(base, APP_NAME)
        os.makedirs(path, exist_ok=True)
        return path
    return os.path.dirname(os.path.abspath(__file__))


BASE_DIR = resource_base_dir()
ICON_PATH = os.path.join(bundled_resource_dir(), "assets", "icon.ico")
CONFIG_PATH = os.path.join(user_data_dir(), "config.json")
# SparkFun Pro Micro's USB VID:PID — used to find the pad's COM port
# automatically instead of assuming a fixed port number, since Windows
# assigns COM numbers per USB physical port, not per device: the same
# board shows up as a different COM# depending which port/hub it's
# plugged into.
PAD_VID = 0x1B4F
PAD_PID = 0x9206
BAUD = 9600
VOLUME_STEP = 0.05

DEFAULT_CONFIG = {
    "settings": {
        "2fx_timeout_seconds": 10,
        "led_brightness": 50,
        "led_speed_percent": 50,
        "led_pattern": "rainbow_wave",
        "led_color": [255, 0, 0],
        "language": "pt",
        "fx2_brightness": 50,
        # Devices are stored by NAME, not by index: PortAudio indices are
        # assigned per process and shift whenever a device is plugged, removed
        # or disabled, so a saved index silently starts pointing at the wrong
        # hardware. An empty string means "not chosen yet".
        "mic_mix_enabled": False,
        # The NAME is for display and as a fallback. The ID is what actually
        # identifies the device: a Windows endpoint id is a GUID that survives
        # renaming, which a name does not. Storing only the name broke the
        # moment a device was renamed in Windows - see resolve_audio_device.
        "mic_device": "",
        "mic_device_id": "",
        "mic_mix_output_device": "",
        "mic_mix_output_device_id": "",
        # How loud the key sounds are in the MIX only, as a percentage. This
        # is not the per-sound volume (which also changes what you hear) and
        # not the microphone level (which is never touched) - it is purely
        # the balance between your voice and the sounds for the people
        # listening on the other end.
        "mic_mix_sound_volume": 100,
    },
    "buttons": {},
    "encoders": {},
}

LOG_PATH = os.path.join(user_data_dir(), "app.log")


# Set when writing to LOG_PATH fails. v3.x swallowed that failure with a
# bare `except: pass`, which is exactly why a run that persisted nothing
# looked identical to a run that worked — the log simply had no new lines and
# there was no other signal. Now the failure is remembered and surfaced once
# the GUI is up (see report_startup_problems).
_log_error = None
# Where lines go when the normal log can't be written. A line that can't be
# written anywhere is a line that can't be used to diagnose anything.
FALLBACK_LOG_PATH = os.path.join(tempfile.gettempdir(), f"{APP_NAME}.log")


def log(msg):
    # The app ships as a --windowed build, which means stdout/stderr go
    # nowhere: every print() is silently discarded once packaged. That made
    # every field problem ("my config vanished") undiagnosable without
    # rebuilding an instrumented copy first. This writes a real log next to
    # config.json so the app can explain itself after the fact.
    global _log_error
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    print(line)
    try:
        if os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > 1_000_000:
            os.replace(LOG_PATH, LOG_PATH + ".old")  # keep one previous run's worth
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")
        return
    except Exception as e:
        _log_error = f"{type(e).__name__}: {e}"
    try:
        with open(FALLBACK_LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass  # logging must never be the thing that breaks the app


def check_data_dir_writable():
    # Proves, at every startup, that the folder holding config.json can
    # actually be written — instead of only finding out when a save silently
    # does nothing and the user reports "my settings vanished" days later.
    # Writes a probe file and deletes it again.
    probe = os.path.join(user_data_dir(), ".escrita-ok")
    try:
        with open(probe, "w", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S"))
            f.flush()
            os.fsync(f.fileno())
        os.remove(probe)
        return None
    except Exception as e:
        return f"{type(e).__name__}: {e}"


def report_startup_problems():
    # Called once, after the GUI exists, so a MessageBox has a parent and
    # doesn't fight with the splash-less startup. Everything here is a
    # "your changes will not persist" class of problem, which the app used to
    # hide completely.
    write_error = check_data_dir_writable()
    if write_error:
        log(f"ERRO: a pasta de dados não aceita escrita: {write_error}")
        warn_user(
            "O aplicativo não consegue gravar na pasta de dados:\n"
            f"{user_data_dir()}\n\n"
            f"Erro: {write_error}\n\n"
            "Suas configurações NÃO vão ser salvas enquanto isso não for "
            "resolvido."
        )
    elif _log_error:
        log(f"aviso: o log principal falhou antes ({_log_error})")
        warn_user(
            "Não foi possível escrever no arquivo de log:\n"
            f"{LOG_PATH}\n\n"
            f"Erro: {_log_error}\n\n"
            f"As mensagens estão indo para:\n{FALLBACK_LOG_PATH}\n\n"
            "O aplicativo funciona normalmente; só o diagnóstico fica limitado."
        )


def warn_user(message):
    ctypes.windll.user32.MessageBoxW(None, message, APP_NAME, 0x30)  # MB_ICONWARNING


def notify_tray(message, icon=None):
    """Balloon from the tray icon, for things the user must see but that must
    not block the pad.

    warn_user() is a modal MessageBox: fine at startup, wrong for something
    triggered by a key press, because it would steal focus from whatever the
    user is playing or talking in. This never blocks, and it is deliberately
    forgiving: before the tray icon exists (or on a system with no
    notification area) it does nothing, and the log already has the line.
    """
    try:
        tray_icon.showMessage(
            APP_NAME,
            message,
            icon if icon is not None else QSystemTrayIcon.Warning,
            6000,
        )
    except Exception:
        pass


# Paths already reported this run. A dead button pressed twenty times is one
# problem, not twenty balloons.
_sound_warned = set()


def configured_sounds():
    """Every sound action in the config, as (button, layer, path)."""
    found = []
    for idx, layers in (config.get("buttons") or {}).items():
        if not isinstance(layers, dict):
            continue
        for layer, action in layers.items():
            if isinstance(action, dict) and action.get("type") == "sound":
                found.append((idx, layer, action.get("value", "")))
    return found


def check_sound_files():
    """Name, at startup, every configured sound that is not on disk.

    This exists because of a real failure: a folder on D: was renamed and all
    ten sounds went silent at once. Nothing was logged, nothing was shown -
    the only symptom was that pressing a key did nothing, which looks exactly
    like a dead pad, a dead USB cable or a broken mixer. Checking the paths
    at startup turns ten minutes of hardware hunting into one log line.
    """
    missing = [t for t in configured_sounds()
               if not t[2] or not os.path.isfile(t[2])]
    for idx, layer, path in missing:
        log(f"som ausente: botão {idx}, camada {layer} -> '{path}'")
    if missing:
        notify_tray(tr("sound_missing_startup", n=len(missing)))
    return missing


def fill_missing_defaults(loaded):
    """Add keys that DEFAULT_CONFIG has and the loaded config lacks.

    A config written by an older version is missing every setting added
    since, and the app then reads a key that is not there. Until now each new
    setting had to remember to use .get() with a default - and the first one
    that forgot would crash on exactly the installs that had been upgraded,
    never on a fresh one, which is the worst possible place for that bug to
    hide.

    Only ABSENT keys are filled. An existing value is never touched, however
    odd it looks, because it is the user's. Keys the defaults no longer
    mention (led_speed_ms, from v2) are left alone too: deleting data on load
    is how settings get silently lost, and an unused key costs nothing.
    """
    mudou = []
    for secao, padrao in DEFAULT_CONFIG.items():
        if secao not in loaded:
            loaded[secao] = json.loads(json.dumps(padrao))
            mudou.append(secao)
            continue
        if not isinstance(padrao, dict) or not isinstance(loaded[secao], dict):
            continue
        for chave, valor in padrao.items():
            if chave not in loaded[secao]:
                loaded[secao][chave] = json.loads(json.dumps(valor))
                mudou.append(f"{secao}.{chave}")
    if mudou:
        # Logged because a config quietly gaining keys is worth being able to
        # see after the fact, when wondering where a setting came from.
        log(f"config: chaves ausentes preenchidas com o padrao: {', '.join(mudou)}")
    return loaded


def load_config():
    # Never silently start from defaults when a config file is present but
    # unreadable — that's how real data gets destroyed: the app comes up
    # "clean", the user reconfigures (or any later save fires), and the
    # original mappings are overwritten for good. A damaged file is moved
    # aside and reported instead, so it can still be recovered by hand.
    if not os.path.exists(CONFIG_PATH):
        log(f"config.json não existe em {CONFIG_PATH} — criando com os padrões")
        return json.loads(json.dumps(DEFAULT_CONFIG))  # deep copy
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            loaded = json.load(f)
        if not isinstance(loaded, dict) or "buttons" not in loaded:
            raise ValueError("estrutura inesperada no config.json")
        fill_missing_defaults(loaded)
        return loaded
    except Exception as e:
        backup = CONFIG_PATH + time.strftime(".corrompido-%Y%m%d-%H%M%S")
        try:
            os.replace(CONFIG_PATH, backup)
        except Exception:
            backup = "(não foi possível mover o arquivo)"
        log(f"ERRO ao ler config.json: {type(e).__name__}: {e} | backup: {backup}")
        warn_user(
            "Não foi possível ler suas configurações — o arquivo parece danificado.\n\n"
            f"Ele foi preservado em:\n{backup}\n\n"
            "O aplicativo abriu com as configurações padrão."
        )
        return json.loads(json.dumps(DEFAULT_CONFIG))


config = load_config()

config["settings"].setdefault("led_brightness", 50)
config["settings"].setdefault("led_speed_percent", 50)
config["settings"].setdefault("led_pattern", "rainbow_wave")
config["settings"].setdefault("led_color", [255, 0, 0])
config["settings"].setdefault("language", "pt")
# Defaults to the normal brightness so nothing changes visually for an
# existing config until the user actually moves the new slider — until now
# the 2FX indicator simply inherited whatever led_brightness was set.
config["settings"].setdefault("fx2_brightness", config["settings"]["led_brightness"])

log(
    f"=== {APP_NAME} v{APP_VERSION} iniciado | pid={os.getpid()} | "
    f"config={CONFIG_PATH} | {len(config.get('buttons', {}))} botões, "
    f"{len(config.get('encoders', {}))} encoders, padrão LED="
    f"{config['settings'].get('led_pattern')} ==="
)


# ---- Translations ----
# Small hand-rolled dict instead of Qt's .ts/.qm Linguist workflow — this
# app's UI text is small and static enough that a lookup table is simpler
# to maintain than a separate translation-file toolchain. Dialogs are
# rebuilt from scratch every time they're opened, so they pick up a
# language change immediately; only widgets created once at startup (the
# "Color Settings" button, the tray menu) need an explicit refresh — see
# refresh_static_ui().
TR = {
    "configure_btn": {"en": "Configure BTN{idx}", "pt": "Configurar BTN{idx}"},
    "layer_label": {"en": "Layer:", "pt": "Camada:"},
    "layer1": {"en": "Layer 1", "pt": "Camada 1"},
    "layer2": {"en": "Layer 2 (2FX)", "pt": "Camada 2 (2FX)"},
    "action_type_label": {"en": "Action type:", "pt": "Tipo de ação:"},
    "action_type_keyboard": {"en": "Keyboard", "pt": "Teclado"},
    "action_type_macro": {"en": "Macro", "pt": "Macro"},
    "action_type_obs_scene": {"en": "OBS Scene", "pt": "Cena OBS"},
    "action_type_sound": {"en": "Sound", "pt": "Som"},
    "action_type_empty": {"en": "Empty", "pt": "Vazio"},
    "value_label": {"en": "Value:", "pt": "Valor:"},
    "browse": {"en": "Browse...", "pt": "Procurar..."},
    "sound_types_hint": {
        "en": "Supported: WAV, MP3, OGG, FLAC, AIFF",
        "pt": "Suportado: WAV, MP3, OGG, FLAC, AIFF",
    },
    "volume_label": {"en": "Volume:", "pt": "Volume:"},
    "trim_label": {"en": "Trim (drag the handles):", "pt": "Corte (arraste as alças):"},
    "play_preview": {"en": "▶ Play preview", "pt": "▶ Testar som"},
    "stop": {"en": "■ Stop", "pt": "■ Parar"},
    "select_sound_file": {"en": "Select sound file", "pt": "Selecionar arquivo de som"},
    "settings_title": {"en": "Settings", "pt": "Configurações"},
    "fx2_timeout_label": {
        "en": "Second-function wait time (seconds):",
        "pt": "Tempo de espera da segunda função (segundos):",
    },
    "language_label": {"en": "Language:", "pt": "Idioma:"},
    "autostart_label": {
        "en": "Start automatically with Windows",
        "pt": "Iniciar automaticamente com o Windows",
    },
    "autostart_source_only": {
        "en": "(only available in the installed app)",
        "pt": "(disponível apenas no aplicativo instalado)",
    },
    "autostart_failed": {
        "en": "Could not change the Windows startup setting.\n\nError: {error}",
        "pt": "Não foi possível alterar a inicialização com o Windows.\n\nErro: {error}",
    },
    "fx2_brightness_label": {
        "en": "2FX indicator brightness:",
        "pt": "Brilho do indicador 2FX:",
    },
    "color_settings_title": {"en": "Color Settings", "pt": "Configurações de Cor"},
    "btn_apply": {"en": "Apply", "pt": "Aplicar"},
    "mic_mix_group": {
        "en": "Sound into the microphone",
        "pt": "Som no microfone",
    },
    "mic_mix_enable": {
        "en": "Send key sounds into my microphone",
        "pt": "Enviar o som das teclas para o meu microfone",
    },
    "mic_device_label": {"en": "Your microphone", "pt": "Seu microfone"},
    "mic_mix_output_label": {
        "en": "Virtual cable (point Discord at this)",
        "pt": "Cabo virtual (aponte o Discord para ele)",
    },
    "mic_mix_hint": {
        "en": "Needs a free virtual audio cable, such as VB-CABLE. "
              "Without one, everything else still works.",
        "pt": "Precisa de um cabo de áudio virtual gratuito, como o VB-CABLE. "
              "Sem ele, todo o resto continua funcionando.",
    },
    "mic_mix_failed": {
        "en": "Could not start the microphone mixer: {error}",
        "pt": "Não foi possível iniciar o mixer de microfone: {error}",
    },
    "none_selected": {"en": "(none)", "pt": "(nenhum)"},
    "device_missing": {
        "en": "{name}  — not found",
        "pt": "{name}  — não encontrado",
    },
    "mic_mix_help_button": {"en": "How does this work?", "pt": "Como isto funciona?"},
    "mic_mix_volume_label": {
        "en": "Volume of the sounds inside the microphone",
        "pt": "Volume dos sons dentro do microfone",
    },
    "mic_mix_volume_hint": {
        "en": "Only changes how loud the key sounds are for the people "
              "listening. Your voice and what you hear are untouched.",
        "pt": "Muda só o quanto o som das teclas chega alto para quem está "
              "ouvindo. Sua voz e o que você ouve não mudam.",
    },
    "mic_mix_help_title": {
        "en": "Sound into the microphone",
        "pt": "Som no microfone",
    },
    "mic_mix_help_body": {
        "en": """<p>Windows does not let one program put audio straight into
another program's microphone. The way around it is a <b>virtual audio
cable</b>: a pipe with two ends.</p>

<p><b>Your microphone</b> — your real microphone, where your voice goes in.
This app reads from it.</p>

<p><b>Virtual cable</b> — the <b>IN</b> end of the pipe, usually called
<i>CABLE Input</i>. This app writes your voice mixed with the key sounds
into it.</p>

<p><b>In Discord</b> (or a game, OBS, Zoom, Teams) pick the <b>other end</b>
as your microphone — the <b>OUT</b> end, usually called <i>CABLE Output</i>.
That is where the mix comes out.</p>

<p style="margin-left:12px">
app &nbsp;→&nbsp; <b>CABLE Input</b><br>
Discord &nbsp;←&nbsp; <b>CABLE Output</b>
</p>

<p>Never pick the same end in both places. If you do, this app refuses to
start the mixer, because reading what it just wrote is a feedback loop.</p>

<p>You keep hearing everything in your headphones exactly as before. This
changes nothing about what you hear.</p>

<p><b>This app has to be running.</b> If you close it the cable goes silent
and Discord stops hearing you, so leave "Start automatically with Windows"
ticked.</p>

<p>Renaming these devices in Windows is safe — they are tracked by a
permanent identifier, not by their name.</p>""",
        "pt": """<p>O Windows não deixa um programa colocar áudio direto no
microfone de outro. A saída é um <b>cabo de áudio virtual</b>: um cano com
duas pontas.</p>

<p><b>Seu microfone</b> — o microfone de verdade, onde a sua voz entra.
É daqui que este app lê.</p>

<p><b>Cabo virtual</b> — a ponta de <b>ENTRADA</b> do cano, normalmente
chamada <i>CABLE Input</i>. É aqui que este app escreve a sua voz já
misturada com o som das teclas.</p>

<p><b>No Discord</b> (ou no jogo, OBS, Zoom, Teams) escolha como microfone a
<b>outra ponta</b> — a de <b>SAÍDA</b>, normalmente chamada
<i>CABLE Output</i>. É de lá que a mistura sai.</p>

<p style="margin-left:12px">
app &nbsp;→&nbsp; <b>CABLE Input</b><br>
Discord &nbsp;←&nbsp; <b>CABLE Output</b>
</p>

<p>Nunca escolha a mesma ponta nos dois lugares. Se escolher, este app se
recusa a ligar o mixer: ler o que ele acabou de escrever é realimentação.</p>

<p>Você continua ouvindo tudo no seu fone exatamente como antes. Isto não
muda nada do que você ouve.</p>

<p><b>Este app precisa estar aberto.</b> Se você fechar, o cabo fica mudo e o
Discord para de ouvir você — por isso deixe "Iniciar automaticamente com o
Windows" marcado.</p>

<p>Renomear esses dispositivos no Windows é seguro: eles são identificados
por um código permanente, não pelo nome.</p>""",
    },
    "pattern_label": {"en": "Pattern:", "pt": "Padrão:"},
    "pattern_solid": {"en": "Solid Color", "pt": "Cor Sólida"},
    "pattern_breathing": {"en": "Breathing", "pt": "Respiração"},
    "pattern_rainbow": {"en": "Rainbow Wave", "pt": "Onda Arco-íris"},
    "pattern_colorcycle": {"en": "Color Cycle", "pt": "Ciclo de Cor"},
    "color_used_for": {
        "en": "Color (used for Solid Color / Breathing):",
        "pt": "Cor (usada em Cor Sólida / Respiração):",
    },
    "brightness_label": {"en": "Brightness:", "pt": "Brilho:"},
    "speed_label": {"en": "Speed:", "pt": "Velocidade:"},
    "encoder_title": {"en": "Encoder {id}", "pt": "Encoder {id}"},
    "encoder_mode_label": {"en": "Encoder {id} mode:", "pt": "Modo do Encoder {id}:"},
    "mode_system": {"en": "System Volume", "pt": "Volume Geral"},
    "mode_app": {"en": "Application", "pt": "Aplicativo"},
    "select_ellipsis": {"en": "Select...", "pt": "Selecionar..."},
    "select_app_dialog_title": {"en": "Select application", "pt": "Selecionar aplicativo"},
    "executables_filter": {"en": "Executables (*.exe)", "pt": "Executáveis (*.exe)"},
    "color_settings_button": {"en": "Color Settings", "pt": "Configurações de Cor"},
    "settings_button": {"en": "Settings", "pt": "Configurações"},
    "help_button": {"en": "Help", "pt": "Ajuda"},
    "help_title": {"en": "Help", "pt": "Ajuda"},
    "version_label": {"en": "Version {version}", "pt": "Versão {version}"},
    "help_manual_link": {"en": "User Manual (GitHub)", "pt": "Manual do Usuário (GitHub)"},
    "help_repo_link": {"en": "GitHub Repository", "pt": "Repositório no GitHub"},
    "tray_open": {"en": "Open", "pt": "Abrir"},
    "tray_quit": {"en": "Quit", "pt": "Sair"},
    "sound_file_missing": {
        "en": "Sound file not found:\n{path}\n\nOpen the button's settings and pick it again.",
        "pt": "Arquivo de som nao encontrado:\n{path}\n\nAbra a configuracao do botao e escolha de novo.",
    },
    "sound_failed": {
        "en": "Could not play this sound:",
        "pt": "Nao deu para tocar este som:",
    },
    "sound_missing_startup": {
        "en": "{n} configured sound file(s) are not where the app expects them. "
              "See the log for which ones.",
        "pt": "{n} som(ns) configurado(s) nao estao onde o app espera. "
              "Veja no log quais sao.",
    },
    "sound_missing_inline": {
        "en": "This file is not at this path any more. Pick it again.",
        "pt": "Este arquivo nao esta mais neste caminho. Escolha de novo.",
    },
    "tray_running_bg_msg": {
        "en": "Still running in the background. Use the tray icon to reopen or quit.",
        "pt": "Continua rodando em segundo plano. Use o ícone da bandeja para reabrir ou sair.",
    },
}


def tr(key, **kwargs):
    text = TR[key][config["settings"].get("language", "pt")]
    return text.format(**kwargs) if kwargs else text


def save_config():
    # Atomic: write a temp file, flush it all the way to disk, then swap it
    # into place with os.replace (a single atomic operation on Windows).
    # The old code opened the real file with "w", which truncates it to zero
    # bytes *before* writing — so a crash, a kill, or a power cut at the
    # wrong moment left an empty or half-written config behind, destroying
    # every mapping. This way the real file is only ever replaced by a
    # complete, fully-written one.
    tmp = CONFIG_PATH + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(config, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, CONFIG_PATH)
        log(f"config salva ({len(config.get('buttons', {}))} botões)")
    except Exception as e:
        # A failed save is silent data loss — the user thinks it saved and
        # only finds out on the next launch. Say so immediately instead.
        log(f"ERRO ao salvar config: {type(e).__name__}: {e}")
        warn_user(
            f"Não foi possível salvar suas configurações em:\n{CONFIG_PATH}\n\n"
            f"Erro: {type(e).__name__}: {e}\n\n"
            "Suas alterações NÃO foram gravadas."
        )
        try:
            os.remove(tmp)
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Iniciar com o Windows
# ---------------------------------------------------------------------------
# Per-user Run key: no admin rights, no UAC prompt, no scheduled task. The
# entry simply names this executable, so an uninstall that removes the exe
# leaves a dead entry rather than breaking anything.
AUTOSTART_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
AUTOSTART_VALUE = APP_NAME

# Passed on the Run-key command line so a boot-time launch comes up as a tray
# icon only, with no window. A manual launch has no flag and behaves as
# before — the distinction is the command line, not a stored setting, so the
# two cases can't get out of sync.
TRAY_FLAG = "--tray"

# How soon after boot a launch is still treated as "Windows started me".
LOGON_WINDOW_S = 120


def seconds_since_boot():
    # GetTickCount64 returns milliseconds since the system started. Stdlib
    # ctypes, no extra dependency, and unaffected by clock changes.
    return ctypes.windll.kernel32.GetTickCount64() / 1000.0


def should_start_in_tray():
    """Decides whether this launch comes up as a tray icon with no window.

    Two independent signals, because the flag alone proved unreliable. On
    2026-10-06 the app came up with a window at boot even though the Run key
    correctly held `--tray`: the surviving process had been started by
    explorer.exe WITHOUT the flag, 41 s after boot. Windows restores apps that
    were running at shutdown using their *previous* command line, so an app
    that lives in the tray permanently can be relaunched at logon with a stale
    one — and the flag silently stops meaning anything.

    So: the flag still wins when present, and otherwise a launch that happens
    within LOGON_WINDOW_S of boot *while autostart is enabled* is treated as a
    boot launch too. The cost of the heuristic is that opening the app by hand
    in the first two minutes after booting also goes to the tray; the reason is
    always written to the log, so it can never become a mystery.
    """
    if TRAY_FLAG in sys.argv[1:]:
        return True, f"flag {TRAY_FLAG}"
    if autostart_supported() and is_autostart_enabled():
        desde = seconds_since_boot()
        if desde < LOGON_WINDOW_S:
            return True, f"{desde:.0f}s após o boot, com início automático ligado"
    return False, ""


def autostart_supported():
    # Only meaningful for the packaged app. Running from source, sys.executable
    # is python.exe — registering THAT would launch a bare interpreter at every
    # boot and would break the moment the source tree moved.
    return bool(getattr(sys, "frozen", False))


def autostart_command():
    return f'"{sys.executable}" {TRAY_FLAG}'


def sync_autostart_command():
    # Repairs an existing Run entry whose command no longer matches what this
    # version writes — an entry created before TRAY_FLAG existed, or one left
    # pointing at a previous install path. Without this the user would have to
    # uncheck and recheck the box to pick up the change, which nothing in the
    # UI would ever tell them to do.
    if not autostart_supported() or not is_autostart_enabled():
        return
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_KEY) as key:
            atual, _ = winreg.QueryValueEx(key, AUTOSTART_VALUE)
    except OSError:
        return
    if atual == autostart_command():
        return
    log(f"corrigindo o comando de inicialização: {atual}  ->  {autostart_command()}")
    set_autostart(True)


def is_autostart_enabled():
    # Reads the real registry rather than a value mirrored in config.json, so
    # the checkbox can never claim "on" while Windows disagrees.
    if not autostart_supported():
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_KEY) as key:
            value, _ = winreg.QueryValueEx(key, AUTOSTART_VALUE)
        return bool(value)
    except FileNotFoundError:
        return False
    except OSError as e:
        log(f"aviso: não foi possível ler a chave de inicialização: {e}")
        return False


def set_autostart(enabled):
    """Turns autostart on or off. Returns None on success, or an error string.

    Reads the value back after writing and fails loudly if it doesn't match.
    This exists because of a real incident: the setting was believed to be
    saved while the Run key was in fact empty, and nothing in the app
    contradicted that belief.
    """
    if not autostart_supported():
        return "disponível apenas no aplicativo instalado"
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, AUTOSTART_KEY, 0, winreg.KEY_SET_VALUE
        ) as key:
            if enabled:
                winreg.SetValueEx(
                    key, AUTOSTART_VALUE, 0, winreg.REG_SZ, autostart_command()
                )
            else:
                try:
                    winreg.DeleteValue(key, AUTOSTART_VALUE)
                except FileNotFoundError:
                    pass  # already off
    except OSError as e:
        erro = f"{type(e).__name__}: {e}"
        log(f"ERRO ao gravar a inicialização automática: {erro}")
        return erro

    if is_autostart_enabled() != bool(enabled):
        erro = "a gravação não teve efeito (o registro não confirmou o valor)"
        log(f"ERRO ao gravar a inicialização automática: {erro}")
        return erro

    log(f"iniciar com o Windows: {'ligado' if enabled else 'desligado'}")
    return None


def percent_to_ms(percent):
    return round(60 - (percent / 100) * 55)


def led_cycle_increment():
    # Matches the firmware's real timing: a full hue rotation takes
    # 256 steps (65536 hue range / 256 per step) of animSpeedMs each.
    # The border animation ticks every 100ms (see animation_timer), so
    # this keeps the two in sync.
    ms_value = percent_to_ms(config["settings"]["led_speed_percent"])
    poll_interval_ms = 100
    return poll_interval_ms / (256 * ms_value)


# ---- 2FX state machine ----
class TwoFXState:
    def __init__(self, timeout_seconds):
        self.armed = False
        self.armed_at = None
        self.timeout_seconds = timeout_seconds

    def arm(self):
        self.armed = True
        self.armed_at = time.time()
        print("2FX armed")

    def disarm(self):
        self.armed = False
        self.armed_at = None
        print("2FX disarmed")

    def check_timeout(self):
        if self.armed and (time.time() - self.armed_at) > self.timeout_seconds:
            self.disarm()
            print("2FX timed out")

    def handle_button(self, btn_id):
        if btn_id == 15:
            if self.armed:
                self.disarm()
            else:
                self.arm()
            return None
        layer = "layer2" if self.armed else "layer1"
        if self.armed:
            self.disarm()
        return layer


two_fx_state = TwoFXState(config["settings"]["2fx_timeout_seconds"])


# ---- OBS connection (optional — app still works if OBS isn't running) ----
obs_client = None
try:
    with open(os.path.join(BASE_DIR, "tests", "obs_secrets.json"), "r") as f:
        obs_secrets = json.load(f)
    obs_client = obs.ReqClient(host=obs_secrets["host"], port=obs_secrets["port"], password=obs_secrets["password"])
    print("Connected to OBS")
except Exception as e:
    print(f"OBS not connected: {e}")


# ---- Action execution ----
def execute_action(action):
    action_type = action.get("type")
    value = action.get("value")

    if action_type in ("keyboard", "macro"):
        keys = value.split("+")
        pyautogui.hotkey(*keys)
        print(f"Executed {action_type}: {value}")

    elif action_type == "sound":
        # Checked before opening it. A path that no longer exists is by far
        # the most common sound failure (a moved file, a renamed folder), and
        # until v4.7.0 its only trace was a print() that a --windowed build
        # discards: the user got silence and no reason for it.
        if not value or not os.path.isfile(value):
            if value not in _sound_warned:
                _sound_warned.add(value)
                log(f"som não encontrado, ação ignorada: '{value}'")
                notify_tray(tr("sound_file_missing", path=value or "(vazio)"))
            return
        try:
            data, samplerate = sf.read(value)
            start = action.get("sound_start")
            end = action.get("sound_end")
            if start or end:
                start_frame = int((start or 0) * samplerate)
                end_frame = int((end if end else len(data) / samplerate) * samplerate)
                data = data[start_frame:end_frame]
            volume = action.get("sound_volume", 100) / 100.0
            if volume != 1.0:
                data = data * volume
            sd.play(data, samplerate)
            # Both, deliberately: sd.play() is the local monitor, without
            # which you cannot hear what you just triggered, and feed_sound()
            # is what puts it into the microphone signal for everyone else.
            # feed_sound is a no-op when the mixer is off.
            mic_mixer.feed_sound(data, samplerate)
            print(f"Playing sound: {value}")
        except Exception as e:
            if value not in _sound_warned:
                _sound_warned.add(value)
                log(f"falha ao tocar '{value}': {type(e).__name__}: {e}")
                notify_tray(f"{tr('sound_failed')}\n{value}\n\n{e}")

    elif action_type == "obs_scene":
        if obs_client:
            obs_client.set_current_program_scene(value)
            print(f"Switched OBS scene: {value}")
        else:
            print("OBS not connected, can't switch scene")

    elif action_type == "empty":
        pass

    else:
        print(f"Action type '{action_type}' not implemented yet")


# ---- Volume control ----
def get_system_volume_interface():
    return AudioUtilities.GetSpeakers().EndpointVolume


def adjust_system_volume(delta):
    vol = get_system_volume_interface()
    current = vol.GetMasterVolumeLevelScalar()
    new = max(0.0, min(1.0, current + delta))
    vol.SetMasterVolumeLevelScalar(new, None)
    print(f"System volume: {int(new * 100)}%")


def toggle_system_mute():
    vol = get_system_volume_interface()
    muted = vol.GetMute()
    vol.SetMute(0 if muted else 1, None)
    print(f"System {'unmuted' if muted else 'muted'}")


# ---- Sound into the microphone ----
#
# Windows gives a program no way to inject audio into ANOTHER program's
# microphone stream. The only supported routes are a virtual audio driver or
# an APO loaded into the protected audiodg.exe process, and both need a
# Microsoft signature. So this takes the one route that needs neither: read
# the real microphone, add whatever the pad is playing, and write the result
# to a second output device - a virtual audio cable. Discord (or a game) is
# pointed at that cable instead of at the microphone, and hears both.
#
# Everything here is inert until the user picks both devices, so an install
# without a virtual cable behaves exactly as it did before.

MIX_SAMPLERATE = 48000
MIX_CHANNELS = 2
# 10 ms. Small enough that nobody notices the delay on their own voice, large
# enough that Python's per-callback overhead is not the bottleneck.
MIX_BLOCK = 480
# ~120 ms of slack between the two streams. The microphone and the cable are
# separate devices with separate clocks, and that drift has to land
# somewhere; this is where.
MIC_QUEUE_MAX_BLOCKS = 12


def audio_device_names(kind):
    """Device names for a combo box: WASAPI only, one entry per name.

    PortAudio lists every device once per host API, and collapsing by name is
    not enough to clean that up, because the names themselves differ per API:

    - **MME truncates names to 31 characters**, so "CABLE Input (VB-Audio
      Virtual Cable)" arrives as "CABLE Input (VB-Audio Virtual C" and looks
      like a second, different device sitting next to the real one.
    - **WDM-KS exposes raw kernel endpoints** under names that mean nothing to
      a user and are not what any normal application opens - "Output
      (VB-Audio Point)", "SPDIF Out (Realtek HDA SPDIF Out)", and even
      "Output ()" with no name at all.

    Both were offered in the dropdown on 2026-10-12 and the user picked a
    WDM-KS entry, which no voice application would ever have listened to.

    WASAPI is the right filter: it is the modern Windows audio path, it
    reports full untruncated names, it lists exactly the endpoints the Sound
    control panel shows, and find_audio_device already prefers it when
    resolving a name back to an index - so the list and the resolution agree.
    Falls back to every host API only if WASAPI reports nothing at all, which
    would mean something is badly wrong rather than that the list is empty.
    """
    chave = "max_input_channels" if kind == "input" else "max_output_channels"
    try:
        dispositivos = sd.query_devices()
    except Exception as e:
        log(f"audio: nao foi possivel listar dispositivos - {e}")
        return []

    def coletar(somente_wasapi):
        nomes = []
        for d in dispositivos:
            if d[chave] <= 0:
                continue
            if somente_wasapi:
                try:
                    if sd.query_hostapis(d["hostapi"])["name"] != "Windows WASAPI":
                        continue
                except Exception:
                    continue
            if d["name"] not in nomes:
                nomes.append(d["name"])
        return nomes

    nomes = coletar(True)
    if not nomes:
        log("audio: nenhum dispositivo WASAPI, usando todas as APIs")
        nomes = coletar(False)
    return nomes


def find_audio_device(name, kind):
    """Resolve a saved device NAME back to a PortAudio index, or None.

    Prefers the WASAPI entry: it is the modern Windows path, the lowest
    latency of the four host APIs, and the one that reports a device's real
    channel count reliably.
    """
    if not name:
        return None
    chave = "max_input_channels" if kind == "input" else "max_output_channels"
    reserva = None
    try:
        dispositivos = sd.query_devices()
    except Exception as e:
        log(f"audio: nao foi possivel listar dispositivos - {e}")
        return None
    for i, d in enumerate(dispositivos):
        if d[chave] <= 0 or d["name"] != name:
            continue
        try:
            api = sd.query_hostapis(d["hostapi"])["name"]
        except Exception:
            api = ""
        if api == "Windows WASAPI":
            return i
        if reserva is None:
            reserva = i
    return reserva


def endpoint_name_map():
    """{endpoint id: friendly name} for every Windows audio endpoint.

    The endpoint id is a GUID Windows assigns when the device is first seen
    and never changes - not when the device is renamed, not when it is
    unplugged and replugged, not when PortAudio renumbers its indices. The
    friendly name is what PortAudio reports as the device name on WASAPI, so
    an id resolves to a name resolves to an index.

    Returns {} on any failure, which the callers treat as "fall back to the
    saved name" rather than as an error - this is an improvement to device
    identification, not a new requirement for the feature to work at all.
    """
    try:
        with warnings.catch_warnings():
            # pycaw warns about properties some endpoints do not expose. They
            # are not the two properties used here.
            warnings.simplefilter("ignore")
            mapa = {}
            for d in AudioUtilities.GetAllDevices():
                try:
                    ident, nome = d.id, d.FriendlyName
                except Exception:
                    continue
                if ident and nome:
                    mapa[str(ident)] = str(nome)
            return mapa
    except Exception as e:
        log(f"audio: nao foi possivel ler os ids de endpoint - {e}")
        return {}


def device_id_for_name(name):
    """The stable endpoint id behind a device name, or '' if unknown."""
    if not name:
        return ""
    for ident, nome in endpoint_name_map().items():
        if nome == name:
            return ident
    return ""


def resolve_audio_device(saved_id, saved_name, kind):
    """Find a saved device again. Returns (index, current_name, how).

    Tries the stable id first, so a device the user renamed in Windows is
    still found - and found under its NEW name, which the caller writes back
    so the UI stops showing the old one. Falls back to the saved name for
    configs written before ids were stored, and for the case where the id
    lookup itself is unavailable.

    `how` is one of "id", "nome" or "" and exists so the caller can log which
    path was taken; a resolution that silently changes its basis is the kind
    of thing that makes a later bug impossible to reason about.
    """
    if saved_id:
        nome_atual = endpoint_name_map().get(saved_id)
        if nome_atual:
            idx = find_audio_device(nome_atual, kind)
            if idx is not None:
                return idx, nome_atual, "id"
    if saved_name:
        idx = find_audio_device(saved_name, kind)
        if idx is not None:
            return idx, saved_name, "nome"
    return None, None, ""


def device_description(name):
    """The trailing '(...)' Windows appends to a device name.

    Windows shows an endpoint as "<friendly name> (<device description>)".
    The user can rename the friendly part; the description comes from the
    driver and they cannot. That makes it the one piece of a device name
    worth matching on.
    """
    m = re.search(r"\(([^()]*)\)\s*$", name or "")
    return m.group(1).strip() if m else ""


def same_virtual_cable(a, b):
    """True when two device names are the two ends of ONE virtual cable.

    Feeding the mixer from the same cable it writes to is a runaway feedback
    loop: the app reads what it just wrote, adds the microphone, writes it
    back, and the level climbs until it clips. Easy to do by accident now
    that the cable is the default recording device, because "my microphone"
    and "the Windows default" look like the same safe choice.
    """
    da, db = device_description(a), device_description(b)
    return bool(da) and da == db and "cable" in da.lower()


def autodetect_virtual_cable():
    """The virtual cable's input end, chosen without asking.

    Matches on the driver-supplied description rather than on "CABLE Input",
    because the friendly part is exactly what a user renames.
    """
    for nome in audio_device_names("output"):
        if "vb-audio" in device_description(nome).lower():
            return nome
    return ""


def autodetect_microphone():
    """A real microphone - never a virtual cable.

    Picking the Windows default input would be wrong here: once the cable is
    set as the default recording device, the default IS the cable, and using
    it as the mixer's input creates the feedback loop same_virtual_cable
    guards against.
    """
    entradas = audio_device_names("input")
    try:
        padrao = sd.query_devices(kind="input")["name"]
    except Exception:
        padrao = None
    if padrao in entradas and "vb-audio" not in device_description(padrao).lower():
        return padrao
    for nome in entradas:
        if "vb-audio" not in device_description(nome).lower():
            return nome
    return ""


def to_mix_shape(data):
    """Coerce any decoded audio into float32, MIX_CHANNELS wide."""
    arr = np.asarray(data, dtype=np.float32)
    if arr.ndim == 1:
        arr = arr[:, None]
    if arr.shape[1] == MIX_CHANNELS:
        return arr
    if arr.shape[1] == 1:
        # Mono to stereo is the same signal on both sides, NOT half the
        # energy per side: a mono clip must not come out quieter than a
        # stereo one.
        return np.repeat(arr, MIX_CHANNELS, axis=1)
    return arr[:, :MIX_CHANNELS]


def resample_linear(data, src_rate, dst_rate):
    """Linear resample to the mix rate.

    Linear interpolation aliases above roughly half the output rate, which a
    real resampler would filter out. Kept anyway: the alternative is another
    binary dependency inside a frozen build, and the material is soundboard
    clips heading down a voice codec that discards far more than this adds.
    """
    if src_rate == dst_rate or len(data) == 0:
        return data
    n_out = int(round(len(data) * dst_rate / float(src_rate)))
    if n_out <= 0:
        return data[:0]
    x_antigo = np.arange(len(data), dtype=np.float64)
    x_novo = np.linspace(0.0, len(data) - 1.0, num=n_out)
    colunas = [np.interp(x_novo, x_antigo, data[:, c]) for c in range(data.shape[1])]
    return np.stack(colunas, axis=1).astype(np.float32)


class MicMixer:
    def __init__(self):
        self._input_stream = None
        self._output_stream = None
        # A deque of 10 ms blocks. append and popleft are the only operations
        # the callbacks perform and both are atomic in CPython, so the audio
        # path takes no lock - a lock there can stall the callback and cause
        # exactly the dropout it was meant to avoid.
        self._mic_blocks = collections.deque()
        # Sounds being mixed, as [buffer, position]. This one IS locked: the
        # list is mutated from the GUI thread whenever a key is pressed.
        self._sounds = []
        self._sounds_lock = threading.Lock()
        self.last_error = None
        self.mic_name = None
        self.output_name = None

    def is_running(self):
        return self._output_stream is not None

    # -- audio callbacks: no logging, no avoidable allocation --

    def _on_input(self, indata, frames, time_info, status):
        if len(self._mic_blocks) >= MIC_QUEUE_MAX_BLOCKS:
            # The cable is draining slower than the mic fills it, or its
            # stream died. Drop the oldest block: latency that keeps climbing
            # is worse than losing 10 ms once.
            try:
                self._mic_blocks.popleft()
            except IndexError:
                pass
        self._mic_blocks.append(to_mix_shape(indata).copy())

    def _take_mic(self, frames):
        out = np.zeros((frames, MIX_CHANNELS), dtype=np.float32)
        preenchido = 0
        while preenchido < frames and self._mic_blocks:
            bloco = self._mic_blocks[0]
            pegar = min(frames - preenchido, len(bloco))
            out[preenchido:preenchido + pegar] = bloco[:pegar]
            if pegar == len(bloco):
                self._mic_blocks.popleft()
            else:
                self._mic_blocks[0] = bloco[pegar:]
            preenchido += pegar
        # Running short means the mic stream has not delivered yet, so the
        # rest stays silent. Never repeat old audio to fill a gap.
        return out

    def _on_output(self, outdata, frames, time_info, status):
        bloco = self._take_mic(frames)
        with self._sounds_lock:
            restantes = []
            for item in self._sounds:
                buf, pos = item
                trecho = buf[pos:pos + frames]
                if len(trecho):
                    bloco[:len(trecho)] += trecho
                item[1] = pos + frames
                if item[1] < len(buf):
                    restantes.append(item)
            self._sounds = restantes
        # Clip: a voice plus a clip at full scale overflows, and overflow in
        # float audio is audible as a hard crackle.
        np.clip(bloco, -1.0, 1.0, out=bloco)
        outdata[:] = bloco

    # -- lifecycle --

    def start(self):
        self.stop()
        self.last_error = None

        if not config["settings"].get("mic_mix_enabled"):
            return

        ajustes = config["settings"]
        if not ajustes.get("mic_device") and not ajustes.get("mic_mix_output_device"):
            log("mixer de microfone: desligado, dispositivos nao escolhidos")
            return

        mic_idx, mic_name, mic_via = resolve_audio_device(
            ajustes.get("mic_device_id", ""), ajustes.get("mic_device", ""), "input"
        )
        out_idx, out_name, out_via = resolve_audio_device(
            ajustes.get("mic_mix_output_device_id", ""),
            ajustes.get("mic_mix_output_device", ""),
            "output",
        )
        # A device can simply be gone: an interface unplugged, a cable
        # uninstalled. Name which one, because "the mixer failed" is useless
        # when either of two devices could be at fault.
        if mic_idx is None:
            self.last_error = (
                f"microfone nao encontrado: {ajustes.get('mic_device') or '(nenhum)'}"
            )
            log(f"mixer de microfone: {self.last_error}")
            return
        if out_idx is None:
            self.last_error = (
                "cabo virtual nao encontrado: "
                f"{ajustes.get('mic_mix_output_device') or '(nenhum)'}"
            )
            log(f"mixer de microfone: {self.last_error}")
            return
        if same_virtual_cable(mic_name, out_name):
            # Refused rather than started: the loop builds to full scale in
            # well under a second and the first thing the user would hear is
            # a scream in their own headphones.
            self.last_error = (
                "microfone e cabo virtual sao as duas pontas do mesmo cabo - "
                "isso realimenta. Escolha o seu microfone de verdade."
            )
            log(f"mixer de microfone: {self.last_error}")
            return

        # Self-heal. A device renamed in Windows keeps its endpoint id, so it
        # was still found above - under its new name. Write that back, and
        # fill in the id for configs saved before ids were stored, so the next
        # rename costs nothing either.
        mudou = False
        for chave_nome, chave_id, nome_atual in (
            ("mic_device", "mic_device_id", mic_name),
            ("mic_mix_output_device", "mic_mix_output_device_id", out_name),
        ):
            if ajustes.get(chave_nome) != nome_atual:
                log(f"mixer de microfone: '{ajustes.get(chave_nome)}' foi renomeado "
                    f"para '{nome_atual}', atualizando")
                ajustes[chave_nome] = nome_atual
                mudou = True
            if not ajustes.get(chave_id):
                novo = device_id_for_name(nome_atual)
                if novo:
                    ajustes[chave_id] = novo
                    mudou = True
        if mudou:
            save_config()

        try:
            self._mic_blocks.clear()
            with self._sounds_lock:
                self._sounds = []
            # Output first, because it is the consumer. Starting it second
            # lets the queue fill to its cap before anything drains it, which
            # shows up as a permanent 120 ms of extra delay on your own voice.
            self._output_stream = sd.OutputStream(
                device=out_idx,
                samplerate=MIX_SAMPLERATE,
                channels=MIX_CHANNELS,
                dtype="float32",
                blocksize=MIX_BLOCK,
                callback=self._on_output,
            )
            self._output_stream.start()
            self._input_stream = sd.InputStream(
                device=mic_idx,
                samplerate=MIX_SAMPLERATE,
                channels=MIX_CHANNELS,
                dtype="float32",
                blocksize=MIX_BLOCK,
                callback=self._on_input,
            )
            self._input_stream.start()
        except Exception as e:
            self.last_error = str(e)
            log(f"mixer de microfone: falhou ao iniciar - {e}")
            self.stop()
            return

        self.mic_name = mic_name
        self.output_name = out_name
        log(f"mixer de microfone: ligado - {mic_name} -> {out_name} "
            f"(microfone por {mic_via or '?'}, cabo por {out_via or '?'})")

    def stop(self):
        for atributo in ("_input_stream", "_output_stream"):
            stream = getattr(self, atributo)
            if stream is None:
                continue
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass
            setattr(self, atributo, None)
        self._mic_blocks.clear()
        with self._sounds_lock:
            self._sounds = []

    def feed_sound(self, data, samplerate):
        """Queue a decoded sound to be mixed into the microphone signal.

        The mix volume is read here, per sound, rather than cached when the
        mixer starts: moving the slider then takes effect on the next key
        press instead of needing the streams restarted.
        """
        if not self.is_running():
            return
        try:
            buf = resample_linear(to_mix_shape(data), samplerate, MIX_SAMPLERATE)
        except Exception as e:
            log(f"mixer de microfone: nao foi possivel preparar o som - {e}")
            return
        if len(buf) == 0:
            return

        ganho = config["settings"].get("mic_mix_sound_volume", 100) / 100.0
        if ganho <= 0:
            # Silenced on purpose. Return rather than queue a buffer of
            # zeros, which would cost the same work for no sound.
            return
        if ganho != 1.0:
            # Copy: buf can still be the caller's array when no resampling
            # happened, and scaling in place would quietly change the volume
            # of what the user hears in their own headphones too.
            buf = buf * np.float32(ganho)

        with self._sounds_lock:
            self._sounds.append([buf, 0])


mic_mixer = MicMixer()


def get_app_sessions(process_name):
    # Multi-process apps (every Chromium-based browser, including Opera GX)
    # run one process per tab/renderer — all sharing the same exe name — so
    # matching only the first hit grabs an arbitrary process, usually not
    # the one actually making sound. Windows' own Volume Mixer shows these
    # grouped as a single app; matching (and adjusting) every session with
    # this process name is what makes that grouping actually work here.
    return [
        s for s in AudioUtilities.GetAllSessions()
        if s.Process and s.Process.name().lower() == process_name.lower()
    ]


def adjust_app_volume(process_name, delta):
    sessions = get_app_sessions(process_name)
    if not sessions:
        print(f"{process_name} not found among audio sessions")
        return
    new = None
    for session in sessions:
        vol = session.SimpleAudioVolume
        new = max(0.0, min(1.0, vol.GetMasterVolume() + delta))
        vol.SetMasterVolume(new, None)
    print(f"{process_name} volume: {int(new * 100)}% ({len(sessions)} process(es))")


def toggle_app_mute(process_name):
    sessions = get_app_sessions(process_name)
    if not sessions:
        print(f"{process_name} not found among audio sessions")
        return
    muted = sessions[0].SimpleAudioVolume.GetMute()
    new_mute = 0 if muted else 1
    for session in sessions:
        session.SimpleAudioVolume.SetMute(new_mute, None)
    print(f"{process_name} {'unmuted' if muted else 'muted'} ({len(sessions)} process(es))")


def handle_encoder_event(enc_id, event):
    flash_encoder(enc_id)
    target = config.get("encoders", {}).get(enc_id, {}).get("target", "system")
    is_app = target.startswith("app:")
    process_name = target.split("app:", 1)[1] if is_app else None

    if event in ("CW", "CCW"):
        delta = VOLUME_STEP if event == "CW" else -VOLUME_STEP
        if is_app:
            adjust_app_volume(process_name, delta)
        else:
            adjust_system_volume(delta)
    elif event == "PUSH":
        if is_app:
            toggle_app_mute(process_name)
        else:
            toggle_system_mute()


# ---- GUI visual state ----
button_widgets = {}
encoder_widgets = {}
button_pressed = {i: False for i in range(16)}
current_led_mode = config["settings"]["led_pattern"]


def _shorten(text, limit=14):
    return text if len(text) <= limit else text[: limit - 1] + "…"


def action_summary(action):
    # Short, human-readable version of a saved action, for the button face.
    if not action:
        return ""
    action_type = action.get("type", "empty")
    value = action.get("value") or ""
    if action_type == "empty":
        return ""
    if action_type in ("keyboard", "macro"):
        return _shorten("+".join(p.capitalize() for p in value.split("+"))) if value else ""
    if action_type == "sound":
        return _shorten(os.path.basename(value)) if value else tr("action_type_sound")
    if action_type == "obs_scene":
        return _shorten(value) if value else tr("action_type_obs_scene")
    return _shorten(tr(f"action_type_{action_type}"))


def button_config(idx):
    return config.get("buttons", {}).get(str(idx), {})


def is_configured(idx):
    saved = button_config(idx)
    return any(
        (saved.get(layer) or {}).get("type", "empty") != "empty"
        for layer in ("layer1", "layer2")
    )


def button_label(idx):
    # The grid used to show a bare "BTN0".."BTN14" no matter what was
    # assigned, so a fully-configured pad looked identical to an empty one —
    # which is exactly why a working config kept reading as "everything I
    # set up is gone". The face now shows what each key actually does.
    if idx == 15:
        return "2FX"
    saved = button_config(idx)
    lines = [f"BTN{idx}"]
    layer1 = action_summary(saved.get("layer1"))
    layer2 = action_summary(saved.get("layer2"))
    if layer1:
        lines.append(layer1)
    if layer2:
        lines.append(f"2FX▸{layer2}")
    return "\n".join(lines)


def update_button_style(idx):
    parts = ["font-size: 10px;"]
    if idx != 15 and is_configured(idx):
        parts.append("color: #7ee787;")  # assigned keys read green at a glance
    if button_pressed.get(idx):
        parts.append("background-color: gray;")
    if two_fx_state.armed and idx != 15:
        parts.append("border: 3px solid red;")
    button_widgets[idx].setStyleSheet(" ".join(parts))


def refresh_button_labels():
    for idx, widget in button_widgets.items():
        widget.setText(button_label(idx))
        update_button_style(idx)


def update_all_button_styles():
    for idx in button_widgets:
        update_button_style(idx)


def flash_encoder(enc_id):
    widget = encoder_widgets.get(enc_id)
    if widget is None:
        return
    widget.setStyleSheet("border-radius: 35px; background-color: #2ea043; color: white;")
    QTimer.singleShot(
        200,
        lambda: widget.setStyleSheet("border-radius: 35px; background-color: #444; color: white;"),
    )


def send_led_command(cmd):
    # Gated on "connected" (not just "port is open") so LED commands never
    # go out to a candidate port still mid-identity-handshake — that port
    # might turn out to be a completely different device.
    if connection_state != "connected" or ser is None or not ser.is_open:
        return
    try:
        ser.write((cmd + "\n").encode())
    except (serial.SerialException, OSError):
        pass


def apply_idle_led_pattern():
    global current_led_mode
    pattern = config["settings"]["led_pattern"]
    r, g, b = config["settings"]["led_color"]
    current_led_mode = pattern
    if pattern == "solid":
        send_led_command(f"LED:MODE:SOLID:{r},{g},{b}")
    elif pattern == "breathing":
        send_led_command(f"LED:MODE:BREATHE:{r},{g},{b}")
    elif pattern == "color_cycle":
        send_led_command("LED:MODE:COLORCYCLE")
    else:
        send_led_command("LED:MODE:RAINBOWWAVE")


def set_2fx_override(armed):
    # Brightness is sent BEFORE the mode command on purpose: the firmware's
    # setBrightness() rescales the pixel buffer that's already loaded, so
    # changing it after a colour has been written would re-scale existing
    # values and lose precision. Setting it first means the next command
    # writes fresh pixels at the new brightness.
    if armed:
        send_led_command(f"LED:BRIGHTNESS:{config['settings']['fx2_brightness']}")
        send_led_command("LED:MODE:BREATHE:255,0,0")
    else:
        send_led_command(f"LED:BRIGHTNESS:{config['settings']['led_brightness']}")
        apply_idle_led_pattern()


# ---- Animated border widget ----
RAINBOW_GRADIENT_STOPS = 16  # color samples along the ring; Qt interpolates the rest in native code


class AnimatedBorder(QWidget):
    """Draws its border as a single stroked path, not per-segment lines — a rainbow
    needs a real color gradient along the stroke, so it uses QConicalGradient (built
    into Qt, evaluated in native code) instead of manually drawing hundreds of tiny
    colored line segments from Python every frame."""

    def __init__(self):
        super().__init__()
        self.hue_offset = 0.0
        self.mode = "rainbow"
        self.solid_color = QColor(255, 0, 0)
        self.inner_layout = QVBoxLayout()
        self.inner_layout.setContentsMargins(14, 14, 14, 14)
        self.setLayout(self.inner_layout)
        self._path = QPainterPath()
        self._path_rect = None

    def set_solid(self, color):
        self.mode = "solid"
        self.solid_color = color
        self.update()

    def advance_rainbow(self, increment):
        self.mode = "rainbow"
        self.hue_offset = (self.hue_offset + increment) % 1.0
        self.update()

    def advance_color_cycle(self, increment):
        self.mode = "color_cycle"
        self.hue_offset = (self.hue_offset + increment) % 1.0
        self.update()

    def _border_path(self):
        rect = self.rect().adjusted(4, 4, -4, -4)
        if rect != self._path_rect:
            self._path = QPainterPath()
            self._path.addRoundedRect(QRectF(rect), 10, 10)
            self._path_rect = rect
        return self._path

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        path = self._border_path()

        pen = QPen()
        pen.setWidth(6)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)

        if self.mode == "rainbow":
            gradient = QConicalGradient(path.boundingRect().center(), self.hue_offset * 360)
            for i in range(RAINBOW_GRADIENT_STOPS + 1):
                frac = i / RAINBOW_GRADIENT_STOPS
                r, g, b = colorsys.hsv_to_rgb(frac, 1.0, 1.0)
                gradient.setColorAt(frac, QColor(int(r * 255), int(g * 255), int(b * 255)))
            pen.setBrush(QBrush(gradient))
        elif self.mode == "color_cycle":
            r, g, b = colorsys.hsv_to_rgb(self.hue_offset, 1.0, 1.0)
            pen.setColor(QColor(int(r * 255), int(g * 255), int(b * 255)))
        else:
            pen.setColor(self.solid_color)

        painter.setPen(pen)
        painter.drawPath(path)


def update_border_animation():
    if two_fx_state.armed:
        phase = abs((time.time() * 2) % 2 - 1)
        intensity = int(100 + phase * 155)
        border_widget.set_solid(QColor(intensity, 0, 0))
    elif current_led_mode == "solid":
        r, g, b = config["settings"]["led_color"]
        border_widget.set_solid(QColor(r, g, b))
    elif current_led_mode == "breathing":
        phase = abs((time.time() * 2) % 2 - 1)
        scale = 0.4 + phase * 0.6
        r, g, b = config["settings"]["led_color"]
        border_widget.set_solid(QColor(int(r * scale), int(g * scale), int(b * scale)))
    elif current_led_mode == "color_cycle":
        border_widget.advance_color_cycle(led_cycle_increment())
    else:
        border_widget.advance_rainbow(led_cycle_increment())


# ---- Color wheel widget ----
class ColorWheel(QWidget):
    colorChanged = Signal(int, int, int)

    def __init__(self):
        super().__init__()
        self.setFixedSize(120, 120)
        self._wheel_enabled = True
        self._color = QColor(255, 0, 0)
        self._radius = self.width() / 2 - 4
        self._wheel_image = self._build_wheel_image()

    def _build_wheel_image(self):
        size = self.width()
        image = QImage(size, size, QImage.Format_ARGB32)
        image.fill(Qt.transparent)
        cx, cy = size / 2, size / 2
        for y in range(size):
            for x in range(size):
                dx = x - cx
                dy = y - cy
                dist = math.hypot(dx, dy)
                if dist <= self._radius:
                    hue = (math.atan2(dy, dx) / (2 * math.pi)) % 1.0
                    sat = min(dist / self._radius, 1.0)
                    image.setPixelColor(x, y, QColor.fromHsvF(hue, sat, 1.0))
        return image

    def set_wheel_enabled(self, enabled):
        self._wheel_enabled = enabled
        self.update()

    def set_color(self, r, g, b):
        self._color = QColor(r, g, b)
        self.update()

    def get_color(self):
        return (self._color.red(), self._color.green(), self._color.blue())

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        center = self.rect().center()

        if self._wheel_enabled:
            painter.drawImage(0, 0, self._wheel_image)

            hue = self._color.hueF()
            sat = self._color.saturationF()
            if hue < 0:
                hue = 0
            angle = hue * 2 * math.pi
            dist = sat * self._radius
            marker_x = center.x() + dist * math.cos(angle)
            marker_y = center.y() + dist * math.sin(angle)

            painter.setPen(QPen(Qt.black, 2))
            painter.setBrush(self._color)
            painter.drawEllipse(int(marker_x) - 6, int(marker_y) - 6, 12, 12)
        else:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(100, 100, 100))
            painter.drawEllipse(center, self._radius, self._radius)

    def mousePressEvent(self, event):
        self.pick_color(event.position())

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.LeftButton:
            self.pick_color(event.position())

    def pick_color(self, pos):
        if not self._wheel_enabled:
            return
        center = self.rect().center()
        dx = pos.x() - center.x()
        dy = pos.y() - center.y()
        dist = min(math.hypot(dx, dy), self._radius)
        hue = (math.atan2(dy, dx) / (2 * math.pi)) % 1.0
        sat = dist / self._radius
        color = QColor.fromHsvF(hue, sat, 1.0)
        self._color = color
        self.update()
        self.colorChanged.emit(color.red(), color.green(), color.blue())


# ---- Serial handling ----
# Connecting is a 3-state machine, not a single open() call — VID:PID only
# identifies the Pro Micro MODEL, not this specific project, so if more
# than one matching board is plugged in at once we can't just grab the
# first one found. Each candidate port gets probed with an identity
# handshake ("ID?" -> firmware replies "ID:NEOCRAFT_MACRO_DESK:...") and
# is only treated as "connected" once that's confirmed — see DEVICE_ID in
# the firmware.
#   disconnected -> (found candidates) -> probing -> (ID confirmed) -> connected
#                                              |-> (timeout/rejected) -> next candidate, or back to disconnected
ser = None
serial_buffer = ""
connection_state = "disconnected"  # "disconnected" | "probing" | "connected"
probe_candidates = []
probe_deadline = 0.0
last_reconnect_attempt = 0.0
RECONNECT_INTERVAL_S = 2.0
IDENTIFY_TIMEOUT_S = 3.0
DEVICE_ID_QUERY = b"ID?\n"
DEVICE_ID_RESPONSE_PREFIX = "ID:NEOCRAFT_MACRO_DESK"


def on_serial_connected():
    # Called only once the identity handshake actually confirms the board
    # is alive and processing commands — no more guessing at a reset delay.
    send_led_command(f"LED:BRIGHTNESS:{config['settings']['led_brightness']}")
    send_led_command(f"LED:SPEED:{percent_to_ms(config['settings']['led_speed_percent'])}")
    apply_idle_led_pattern()


def find_candidate_ports():
    """Ports worth trying the identity handshake on, best candidates first.

    The USB VID:PID is a PRIORITY HINT here, never a gate. It identifies the
    board MODEL; the handshake identifies this actual product. Letting the
    weak check veto the strong one is backwards, and it bit us for real: on
    2026-10-11 a Pro Micro clone arrived from the factory presenting Arduino's
    2341:8037 instead of SparkFun's 1B4F:9206, and a VID-gated scan would
    never have probed it — the pad would have been invisible while working
    perfectly. Flashing with the SparkFun FQBN does normalise the VID:PID, but
    relying on that alone leaves one unverifiable assumption between the user
    and a device that simply never appears.

    Ports with no VID at all are skipped: those are motherboard legacy/ACPI
    serial ports (COM1 and friends), they cannot be the pad, and probing one
    burns a full IDENTIFY_TIMEOUT_S for nothing.
    """
    preferidas, outras = [], []
    for porta in serial.tools.list_ports.comports():
        if porta.vid is None:
            continue
        if porta.vid == PAD_VID and porta.pid == PAD_PID:
            preferidas.append(porta.device)
        else:
            outras.append(porta.device)
    return sorted(preferidas) + sorted(outras)


def start_probe_cycle():
    global probe_candidates
    probe_candidates = find_candidate_ports()
    if probe_candidates:
        log("portas candidatas, na ordem: " + ", ".join(probe_candidates))
    else:
        log("nenhuma porta USB-serial encontrada para sondar")
    try_next_candidate()


def try_next_candidate():
    global ser, serial_buffer, connection_state, probe_deadline
    while probe_candidates:
        port = probe_candidates.pop(0)
        try:
            ser = serial.Serial(port, BAUD, timeout=0)
        except serial.SerialException:
            continue
        serial_buffer = ""
        connection_state = "probing"
        probe_deadline = time.time() + IDENTIFY_TIMEOUT_S
        try:
            ser.write(DEVICE_ID_QUERY)
        except (serial.SerialException, OSError):
            pass
        log(f"procurando o pad em {port} (handshake de identidade)...")
        return
    ser = None
    connection_state = "disconnected"
    log("nenhuma porta respondeu ao handshake — o pad não está conectado")


def confirm_connected(port):
    global connection_state
    connection_state = "connected"
    log(f"CONECTADO em {port}")
    on_serial_connected()


start_probe_cycle()


def handle_serial_line(line):
    if line.startswith("BTN:"):
        parts = line.split(":")
        btn_id = int(parts[1])
        state = parts[2]

        if state == "DOWN":
            button_pressed[btn_id] = True
            was_armed = two_fx_state.armed
            layer = two_fx_state.handle_button(btn_id)
            if layer is not None:
                btn_key = str(btn_id)
                if btn_key in config["buttons"]:
                    execute_action(config["buttons"][btn_key][layer])
            if two_fx_state.armed != was_armed:
                set_2fx_override(two_fx_state.armed)
            update_all_button_styles()

        elif state == "UP":
            button_pressed[btn_id] = False
            update_button_style(btn_id)

    elif line.startswith("ENC:"):
        parts = line.split(":")
        enc_id = parts[1]
        event = parts[2]
        handle_encoder_event(enc_id, event)


def poll_serial():
    global serial_buffer, ser, last_reconnect_attempt, connection_state
    was_armed = two_fx_state.armed
    two_fx_state.check_timeout()
    if two_fx_state.armed != was_armed:
        set_2fx_override(two_fx_state.armed)
        update_all_button_styles()

    if connection_state == "disconnected":
        now = time.time()
        if now - last_reconnect_attempt >= RECONNECT_INTERVAL_S:
            last_reconnect_attempt = now
            start_probe_cycle()
        return

    try:
        if ser.in_waiting:
            data = ser.read(ser.in_waiting).decode("utf-8", errors="ignore")
            serial_buffer += data
            while "\n" in serial_buffer:
                line, serial_buffer = serial_buffer.split("\n", 1)
                line = line.strip()
                if not line:
                    continue
                if connection_state == "probing":
                    if line.startswith(DEVICE_ID_RESPONSE_PREFIX):
                        confirm_connected(ser.port)
                    # else: unexpected line from a non-matching device — ignore, keep waiting for the deadline
                else:
                    handle_serial_line(line)
    except (serial.SerialException, OSError):
        log("conexão serial perdida, vai tentar de novo")
        try:
            ser.close()
        except Exception:
            pass
        ser = None
        connection_state = "disconnected"
        return

    if connection_state == "probing" and time.time() > probe_deadline:
        log(f"sem resposta de identidade em {ser.port}, tentando a próxima porta")
        try:
            ser.close()
        except Exception:
            pass
        try_next_candidate()


# ---- Dialogs ----
SOUND_FILE_FILTER = "Audio files (*.wav *.mp3 *.ogg *.flac *.aiff *.aif)"


class RangeTrimSlider(QWidget):
    """Two-handle bar for picking a start/end fraction (0.0-1.0) of a clip.
    Hand-rolled rather than a third-party range-slider package: the obvious
    one (QtRangeSlider) depends on `distutils`, removed from the stdlib in
    Python 3.12+, so it doesn't import at all on this project's Python 3.14."""

    rangeChanged = Signal(float, float)

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(32)
        self.start = 0.0
        self.end = 1.0
        self._dragging = None
        self._margin = 9

    def set_range(self, start, end):
        self.start = max(0.0, min(start, end))
        self.end = min(1.0, max(end, start))
        self.update()

    def _pos_to_frac(self, x):
        span = max(1, self.width() - 2 * self._margin)
        return min(1.0, max(0.0, (x - self._margin) / span))

    def _frac_to_x(self, frac):
        span = self.width() - 2 * self._margin
        return self._margin + frac * span

    def mousePressEvent(self, event):
        frac = self._pos_to_frac(event.position().x())
        self._dragging = "start" if abs(frac - self.start) <= abs(frac - self.end) else "end"
        self._apply_drag(frac)

    def mouseMoveEvent(self, event):
        if self._dragging:
            self._apply_drag(self._pos_to_frac(event.position().x()))

    def mouseReleaseEvent(self, event):
        self._dragging = None

    def _apply_drag(self, frac):
        if self._dragging == "start":
            self.start = min(frac, self.end - 0.005)
        else:
            self.end = max(frac, self.start + 0.005)
        self.start = max(0.0, self.start)
        self.end = min(1.0, self.end)
        self.update()
        self.rangeChanged.emit(self.start, self.end)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        mid_y = self.height() // 2
        x0, x1 = self._frac_to_x(0), self._frac_to_x(1)
        xs, xe = self._frac_to_x(self.start), self._frac_to_x(self.end)

        track_pen = QPen(QColor("#666"), 4)
        track_pen.setCapStyle(Qt.RoundCap)
        painter.setPen(track_pen)
        painter.drawLine(int(x0), mid_y, int(x1), mid_y)

        range_pen = QPen(QColor("#2ea043"), 4)
        range_pen.setCapStyle(Qt.RoundCap)
        painter.setPen(range_pen)
        painter.drawLine(int(xs), mid_y, int(xe), mid_y)

        painter.setPen(QPen(QColor("white"), 1))
        painter.setBrush(QColor("#2ea043"))
        for x in (xs, xe):
            painter.drawEllipse(QPointF(x, mid_y), 8, 8)


class ConfigDialog(QDialog):
    ACTION_TYPES = ["keyboard", "macro", "obs_scene", "sound", "empty"]

    def __init__(self, btn_idx):
        super().__init__()
        self.btn_idx = btn_idx
        self.setWindowTitle(tr("configure_btn", idx=btn_idx))
        self._sound_duration = 0.0

        self.layer_box = QComboBox()
        self.layer_box.addItem(tr("layer1"), "layer1")
        self.layer_box.addItem(tr("layer2"), "layer2")
        self.layer_box.currentIndexChanged.connect(self.load_layer)

        self.type_box = QComboBox()
        for action_type in self.ACTION_TYPES:
            self.type_box.addItem(tr(f"action_type_{action_type}"), action_type)
        self.type_box.currentIndexChanged.connect(self.on_type_changed)

        self.value_label = QLabel(tr("value_label"))
        self.value_edit = QLineEdit()
        self.macro_edit = QKeySequenceEdit()
        self.macro_edit.hide()

        # ---- sound-specific widgets, shown only when action type == "sound" ----
        self.sound_path_edit = QLineEdit()
        self.sound_path_edit.setReadOnly(True)
        self.sound_browse_button = QPushButton(tr("browse"))
        self.sound_browse_button.clicked.connect(self.browse_for_sound)
        self.sound_types_label = QLabel(tr("sound_types_hint"))
        self.sound_types_label.setStyleSheet("color: gray; font-size: 11px;")
        # Shown only when the saved path points at nothing. Kept OUT of
        # sound_widgets on purpose: those are toggled wholesale by action
        # type, and this one also depends on whether the file is there.
        self.sound_missing_label = QLabel(tr("sound_missing_inline"))
        self.sound_missing_label.setStyleSheet(
            "color: #c0392b; font-size: 11px; font-weight: bold;"
        )
        self.sound_missing_label.setWordWrap(True)
        self.sound_missing_label.hide()
        self.sound_path_edit.textChanged.connect(
            lambda _t: self._update_sound_missing()
        )

        self.sound_volume_title = QLabel(tr("volume_label"))
        self.sound_volume_slider = QSlider(Qt.Horizontal)
        self.sound_volume_slider.setRange(0, 100)
        self.sound_volume_slider.setValue(100)
        self.sound_volume_label = QLabel("100%")
        self.sound_volume_slider.valueChanged.connect(
            lambda v: self.sound_volume_label.setText(f"{v}%")
        )

        self.sound_trim_title = QLabel(tr("trim_label"))
        self.sound_range = RangeTrimSlider()
        self.sound_range.rangeChanged.connect(lambda s, e: self._update_sound_range_label())
        self.sound_range_label = QLabel("0:00 - 0:00 / 0:00")
        self.sound_play_button = QPushButton(tr("play_preview"))
        self.sound_play_button.clicked.connect(self.play_sound_preview)
        self.sound_stop_button = QPushButton(tr("stop"))
        self.sound_stop_button.clicked.connect(self.stop_sound_preview)

        self.sound_widgets = [
            self.sound_path_edit, self.sound_browse_button, self.sound_types_label,
            self.sound_volume_title, self.sound_volume_slider, self.sound_volume_label,
            self.sound_trim_title, self.sound_range, self.sound_range_label,
            self.sound_play_button, self.sound_stop_button,
        ]

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout()
        layout.addWidget(QLabel(tr("layer_label")))
        layout.addWidget(self.layer_box)
        layout.addWidget(QLabel(tr("action_type_label")))
        layout.addWidget(self.type_box)
        layout.addWidget(self.value_label)
        layout.addWidget(self.value_edit)
        layout.addWidget(self.macro_edit)

        sound_path_row = QHBoxLayout()
        sound_path_row.addWidget(self.sound_path_edit)
        sound_path_row.addWidget(self.sound_browse_button)
        layout.addLayout(sound_path_row)
        layout.addWidget(self.sound_missing_label)
        layout.addWidget(self.sound_types_label)

        vol_row = QHBoxLayout()
        vol_row.addWidget(self.sound_volume_title)
        vol_row.addWidget(self.sound_volume_slider)
        vol_row.addWidget(self.sound_volume_label)
        layout.addLayout(vol_row)

        layout.addWidget(self.sound_trim_title)
        layout.addWidget(self.sound_range)
        layout.addWidget(self.sound_range_label)
        preview_row = QHBoxLayout()
        preview_row.addWidget(self.sound_play_button)
        preview_row.addWidget(self.sound_stop_button)
        layout.addLayout(preview_row)

        layout.addWidget(buttons)
        self.setLayout(layout)

        self.load_layer()  # populate fields from whatever is already saved

    def load_layer(self):
        layer = self.layer_box.currentData()
        saved = config["buttons"].get(str(self.btn_idx), {}).get(layer, {"type": "empty"})
        action_type = saved.get("type", "empty")

        self.type_box.blockSignals(True)
        self.type_box.setCurrentIndex(self.type_box.findData(action_type))
        self.type_box.blockSignals(False)
        self.on_type_changed()

        if action_type == "macro":
            self.macro_edit.setKeySequence(QKeySequence(saved.get("value", "")))
            self.value_edit.setText("")
        elif action_type == "sound":
            path = saved.get("value", "")
            self.sound_path_edit.setText(path)
            self._probe_sound_duration(path)
            self.sound_volume_slider.setValue(saved.get("sound_volume", 100))
            if self._sound_duration > 0:
                start = saved.get("sound_start", 0.0) / self._sound_duration
                end = saved.get("sound_end", self._sound_duration) / self._sound_duration
                self.sound_range.set_range(start, end)
            else:
                self.sound_range.set_range(0.0, 1.0)
            self._update_sound_range_label()
            self._update_sound_missing()
        else:
            self.value_edit.setText(saved.get("value", ""))
            self.macro_edit.setKeySequence(QKeySequence())

    def on_type_changed(self, _index=None):
        action_type = self.type_box.currentData()
        is_macro = (action_type == "macro")
        is_sound = (action_type == "sound")
        self.macro_edit.setVisible(is_macro)
        self.value_edit.setVisible(not is_macro and not is_sound)
        self.value_label.setVisible(not is_sound)
        for w in self.sound_widgets:
            w.setVisible(is_sound)
        self._update_sound_missing()

    def browse_for_sound(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("select_sound_file"), "", SOUND_FILE_FILTER)
        if path:
            self.sound_path_edit.setText(path)
            self._probe_sound_duration(path)
            self.sound_range.set_range(0.0, 1.0)
            self._update_sound_range_label()

    def _update_sound_missing(self):
        path = self.sound_path_edit.text().strip()
        gone = bool(path) and not os.path.isfile(path)
        self.sound_missing_label.setVisible(
            gone and self.type_box.currentData() == "sound"
        )

    def _probe_sound_duration(self, path):
        try:
            info = sf.info(path)
            self._sound_duration = info.frames / info.samplerate
        except Exception as e:
            self._sound_duration = 0.0
            print(f"Couldn't read sound file info: {e}")

    def _update_sound_range_label(self):
        def fmt(s):
            return f"{int(s // 60)}:{int(s % 60):02d}"
        start_s = self.sound_range.start * self._sound_duration
        end_s = self.sound_range.end * self._sound_duration
        self.sound_range_label.setText(f"{fmt(start_s)} - {fmt(end_s)} / {fmt(self._sound_duration)}")

    def play_sound_preview(self):
        path = self.sound_path_edit.text()
        if not path:
            return
        try:
            data, samplerate = sf.read(path)
            start_frame = int(self.sound_range.start * self._sound_duration * samplerate)
            end_frame = int(self.sound_range.end * self._sound_duration * samplerate)
            data = data[start_frame:end_frame]
            volume = self.sound_volume_slider.value() / 100.0
            sd.play(data * volume, samplerate)
        except Exception as e:
            print(f"Preview failed: {e}")

    def stop_sound_preview(self):
        sd.stop()

    def get_value(self):
        if self.type_box.currentData() == "macro":
            return self.macro_edit.keySequence().toString().lower()
        if self.type_box.currentData() == "sound":
            return self.sound_path_edit.text()
        return self.value_edit.text()

    def get_sound_extra(self):
        return {
            "sound_volume": self.sound_volume_slider.value(),
            "sound_start": round(self.sound_range.start * self._sound_duration, 3),
            "sound_end": round(self.sound_range.end * self._sound_duration, 3),
        }


class MicMixHelpDialog(QDialog):
    """Explains the two cable ends. Its own dialog rather than a tooltip
    because the thing being explained is a two-sided routing decision, and
    the half that happens outside this app - picking the other end in Discord
    - is the half people get wrong."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("mic_mix_help_title"))

        corpo = QLabel(tr("mic_mix_help_body"))
        corpo.setWordWrap(True)
        corpo.setTextFormat(Qt.RichText)
        corpo.setMinimumWidth(460)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok)
        buttons.accepted.connect(self.accept)

        layout = QVBoxLayout()
        layout.addWidget(corpo)
        layout.addWidget(buttons)
        self.setLayout(layout)


class SettingsDialog(QDialog):
    @staticmethod
    def _build_device_box(kind, salvo, sugerido=""):
        """Combo of audio devices, with the saved one preselected.

        If the saved device is not in the list it is added anyway, flagged as
        missing, instead of the box silently falling back to "(none)". A
        device disappears for ordinary reasons - unplugged, uninstalled, or
        **renamed in Windows**, which happened here on 2026-10-12 - and
        showing the name that was configured is what tells the user which of
        those it was. Silently reading "(none)" looks like the setting was
        never saved.
        """
        box = QComboBox()
        box.addItem(tr("none_selected"), "")
        nomes = audio_device_names(kind)
        for nome in nomes:
            box.addItem(nome, nome)
        if salvo and salvo not in nomes:
            box.addItem(tr("device_missing", name=salvo), salvo)
        # Nothing saved yet: preselect the obvious choice instead of making
        # the user work out which of these is the cable. Preselected, not
        # applied - it only takes effect if they press OK.
        alvo = salvo or sugerido
        indice = box.findData(alvo)
        box.setCurrentIndex(indice if indice >= 0 else 0)
        return box


    def __init__(self):
        super().__init__()
        self.setWindowTitle(tr("settings_title"))

        self.timeout_spin = QSpinBox()
        self.timeout_spin.setRange(1, 60)
        self.timeout_spin.setValue(config["settings"]["2fx_timeout_seconds"])

        # Language names are shown in their own language, not translated —
        # someone who can't read the current UI language still needs to
        # recognize "English"/"Português" to switch to a language they can.
        self.language_box = QComboBox()
        self.language_box.addItem("English", "en")
        self.language_box.addItem("Português", "pt")
        current_lang = config["settings"].get("language", "pt")
        self.language_box.setCurrentIndex(self.language_box.findData(current_lang))

        # Same 10-150 range as the LED brightness slider in Color Settings, so
        # the two are directly comparable — set this higher than the normal
        # brightness to make the armed-2FX flash stand out, or lower to keep
        # it subtle.
        self.fx2_brightness_slider = QSlider(Qt.Horizontal)
        self.fx2_brightness_slider.setRange(10, 150)
        self.fx2_brightness_slider.setValue(config["settings"]["fx2_brightness"])
        self.fx2_brightness_label = QLabel(str(self.fx2_brightness_slider.value()))
        self.fx2_brightness_slider.valueChanged.connect(
            lambda v: self.fx2_brightness_label.setText(str(v))
        )

        # Checked straight from the registry, never from config.json — the
        # box has to reflect what Windows will actually do, not what the app
        # believes. Disabled when running from source, where registering
        # python.exe would be wrong.
        self.autostart_check = QCheckBox(tr("autostart_label"))
        self.autostart_check.setChecked(is_autostart_enabled())
        if not autostart_supported():
            self.autostart_check.setEnabled(False)
            self.autostart_check.setToolTip(tr("autostart_source_only"))

        # Device lists are built when the dialog opens, never cached: a
        # virtual cable installed while the app was running has to appear
        # without a restart.
        self.mic_mix_check = QCheckBox(tr("mic_mix_enable"))
        self.mic_mix_check.setChecked(
            bool(config["settings"].get("mic_mix_enabled", False))
        )

        self.mic_box = self._build_device_box(
            "input", config["settings"].get("mic_device", ""),
            autodetect_microphone(),
        )
        self.mic_out_box = self._build_device_box(
            "output", config["settings"].get("mic_mix_output_device", ""),
            autodetect_virtual_cable(),
        )
        # 0 silences the sounds in the call without touching the voice; 200
        # is there because a quiet clip is a real case, and the mix is
        # clipped anyway so a boost cannot overflow - it only trades
        # headroom, which the hint about clipping in the help dialog covers.
        self.mic_volume_slider = QSlider(Qt.Horizontal)
        self.mic_volume_slider.setRange(0, 200)
        self.mic_volume_slider.setValue(
            int(config["settings"].get("mic_mix_sound_volume", 100))
        )
        self.mic_volume_label = QLabel(f"{self.mic_volume_slider.value()}%")
        self.mic_volume_slider.valueChanged.connect(
            lambda v: self.mic_volume_label.setText(f"{v}%")
        )

        self.mic_volume_hint = QLabel(tr("mic_mix_volume_hint"))
        self.mic_volume_hint.setWordWrap(True)

        self.mic_help_button = QPushButton(tr("mic_mix_help_button"))
        self.mic_help_button.clicked.connect(
            lambda: MicMixHelpDialog(self).exec()
        )

        self.mic_hint = QLabel(tr("mic_mix_hint"))
        self.mic_hint.setWordWrap(True)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout()
        layout.addWidget(QLabel(tr("fx2_timeout_label")))
        layout.addWidget(self.timeout_spin)

        layout.addWidget(QLabel(tr("fx2_brightness_label")))
        fx2_row = QHBoxLayout()
        fx2_row.addWidget(self.fx2_brightness_slider)
        fx2_row.addWidget(self.fx2_brightness_label)
        layout.addLayout(fx2_row)

        layout.addWidget(QLabel(tr("language_label")))
        layout.addWidget(self.language_box)
        layout.addWidget(self.autostart_check)

        mic_titulo = QHBoxLayout()
        mic_titulo.addWidget(QLabel(tr("mic_mix_group")))
        mic_titulo.addStretch()
        mic_titulo.addWidget(self.mic_help_button)
        layout.addLayout(mic_titulo)
        layout.addWidget(self.mic_mix_check)
        layout.addWidget(QLabel(tr("mic_device_label")))
        layout.addWidget(self.mic_box)
        layout.addWidget(QLabel(tr("mic_mix_output_label")))
        layout.addWidget(self.mic_out_box)

        layout.addWidget(QLabel(tr("mic_mix_volume_label")))
        mic_vol_row = QHBoxLayout()
        mic_vol_row.addWidget(self.mic_volume_slider)
        mic_vol_row.addWidget(self.mic_volume_label)
        layout.addLayout(mic_vol_row)
        layout.addWidget(self.mic_volume_hint)

        layout.addWidget(self.mic_hint)

        layout.addWidget(buttons)
        self.setLayout(layout)


class ColorSettingsDialog(QDialog):
    # config value -> translation key
    PATTERNS = {
        "solid": "pattern_solid",
        "breathing": "pattern_breathing",
        "rainbow_wave": "pattern_rainbow",
        "color_cycle": "pattern_colorcycle",
    }

    def __init__(self):
        super().__init__()
        self.setWindowTitle(tr("color_settings_title"))

        self.pattern_box = QComboBox()
        for key, tr_key in self.PATTERNS.items():
            self.pattern_box.addItem(tr(tr_key), key)
        current_pattern = config["settings"]["led_pattern"]
        self.pattern_box.setCurrentIndex(self.pattern_box.findData(current_pattern))
        self.pattern_box.currentIndexChanged.connect(self.on_pattern_changed)

        self.wheel = ColorWheel()
        r, g, b = config["settings"]["led_color"]
        self.wheel.set_color(r, g, b)

        self.brightness_slider = QSlider(Qt.Horizontal)
        self.brightness_slider.setRange(10, 150)
        self.brightness_slider.setValue(config["settings"]["led_brightness"])
        self.brightness_label = QLabel(str(self.brightness_slider.value()))
        self.brightness_slider.valueChanged.connect(lambda v: self.brightness_label.setText(str(v)))

        self.speed_slider = QSlider(Qt.Horizontal)
        self.speed_slider.setRange(0, 100)
        self.speed_slider.setValue(config["settings"]["led_speed_percent"])
        self.speed_label = QLabel(f"{self.speed_slider.value()}%")
        self.speed_slider.valueChanged.connect(lambda v: self.speed_label.setText(f"{v}%"))

        layout = QVBoxLayout()
        layout.addWidget(QLabel(tr("pattern_label")))
        layout.addWidget(self.pattern_box)
        layout.addWidget(QLabel(tr("color_used_for")))
        layout.addWidget(self.wheel)

        brightness_row = QHBoxLayout()
        brightness_row.addWidget(self.brightness_slider)
        brightness_row.addWidget(self.brightness_label)
        layout.addWidget(QLabel(tr("brightness_label")))
        layout.addLayout(brightness_row)

        speed_row = QHBoxLayout()
        speed_row.addWidget(self.speed_slider)
        speed_row.addWidget(self.speed_label)
        layout.addWidget(QLabel(tr("speed_label")))
        layout.addLayout(speed_row)

        # Apply sits alongside OK and Cancel so the pattern can be judged on
        # the real LEDs without closing the dialog - picking a colour blind
        # and reopening to check it was the annoying part.
        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Apply | QDialogButtonBox.Cancel
        )
        apply_button = buttons.button(QDialogButtonBox.Apply)
        # Qt supplies its own text for standard buttons, but this project
        # hand-rolls i18n (see TR), so set it explicitly or it ignores the
        # chosen language.
        apply_button.setText(tr("btn_apply"))
        apply_button.clicked.connect(self.apply_now)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.setLayout(layout)

        self.on_pattern_changed()

    def apply_now(self):
        # Deliberately the SAME code path OK takes - see
        # apply_color_settings(). Two copies of "write config, push to the
        # board, redraw" would drift apart the first time either changes.
        apply_color_settings(self)

    def on_pattern_changed(self, _index=None):
        needs_color = self.pattern_box.currentData() in ("solid", "breathing")
        self.wheel.set_wheel_enabled(needs_color)

    def get_pattern_key(self):
        return self.pattern_box.currentData()

    def get_color(self):
        return list(self.wheel.get_color())


class EncoderConfigDialog(QDialog):
    def __init__(self, enc_id):
        super().__init__()
        self.enc_id = enc_id
        self.setWindowTitle(tr("encoder_title", id=enc_id))

        target = config.get("encoders", {}).get(enc_id, {}).get("target", "system")
        is_app = target.startswith("app:")

        self.mode_box = QComboBox()
        self.mode_box.addItem(tr("mode_system"), "system")
        self.mode_box.addItem(tr("mode_app"), "app")
        self.mode_box.setCurrentIndex(1 if is_app else 0)
        self.mode_box.currentIndexChanged.connect(self.on_mode_changed)

        self.exe_edit = QLineEdit()
        self.exe_edit.setReadOnly(True)
        if is_app:
            self.exe_edit.setText(target.split("app:", 1)[1])

        self.browse_button = QPushButton(tr("select_ellipsis"))
        self.browse_button.clicked.connect(self.browse_for_exe)

        self.exe_edit.setEnabled(is_app)
        self.browse_button.setEnabled(is_app)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout()
        layout.addWidget(QLabel(tr("encoder_mode_label", id=enc_id)))
        layout.addWidget(self.mode_box)
        row = QHBoxLayout()
        row.addWidget(self.exe_edit)
        row.addWidget(self.browse_button)
        layout.addLayout(row)
        layout.addWidget(buttons)
        self.setLayout(layout)

    def on_mode_changed(self, _index=None):
        is_app = (self.mode_box.currentData() == "app")
        self.exe_edit.setEnabled(is_app)
        self.browse_button.setEnabled(is_app)

    def browse_for_exe(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("select_app_dialog_title"), "", tr("executables_filter"))
        if path:
            self.exe_edit.setText(os.path.basename(path))

    def get_target(self):
        if self.mode_box.currentData() == "app":
            return f"app:{self.exe_edit.text()}"
        return "system"


class HelpDialog(QDialog):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(tr("help_title"))

        name_label = QLabel(f"<b>{APP_NAME}</b>")
        version_label = QLabel(tr("version_label", version=APP_VERSION))

        manual_url = MANUAL_URLS[config["settings"].get("language", "pt")]
        manual_link = QLabel(f'<a href="{manual_url}">{tr("help_manual_link")}</a>')
        manual_link.setOpenExternalLinks(True)
        repo_link = QLabel(f'<a href="{REPO_URL}">{tr("help_repo_link")}</a>')
        repo_link.setOpenExternalLinks(True)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok)
        buttons.accepted.connect(self.accept)

        layout = QVBoxLayout()
        layout.addWidget(name_label)
        layout.addWidget(version_label)
        layout.addWidget(manual_link)
        layout.addWidget(repo_link)
        layout.addWidget(buttons)
        self.setLayout(layout)


# ---- Handlers ----
def on_button_clicked(idx):
    if idx == 15:
        # 2FX has no assignable action — it's the layer-toggle key, not a
        # mappable button. General settings live in their own button now
        # (see on_settings_clicked), so this tile is just a no-op.
        return

    dialog = ConfigDialog(idx)
    if dialog.exec():
        layer = dialog.layer_box.currentData()
        action_type = dialog.type_box.currentData()
        value = dialog.get_value()

        btn_key = str(idx)
        if btn_key not in config["buttons"]:
            config["buttons"][btn_key] = {
                "layer1": {"type": "empty"},
                "layer2": {"type": "empty"},
            }
        action = {"type": action_type, "value": value}
        if action_type == "sound":
            action.update(dialog.get_sound_extra())
        config["buttons"][btn_key][layer] = action
        save_config()
        refresh_button_labels()
        print(f"Saved BTN{idx} [{layer}] = type={action_type}, value={value}")
    else:
        print(f"BTN{idx} config cancelled")


def on_settings_clicked():
    dialog = SettingsDialog()
    if not dialog.exec():
        log("configurações: cancelado")
        return

    config["settings"]["2fx_timeout_seconds"] = dialog.timeout_spin.value()
    two_fx_state.timeout_seconds = dialog.timeout_spin.value()
    config["settings"]["language"] = dialog.language_box.currentData()
    config["settings"]["fx2_brightness"] = dialog.fx2_brightness_slider.value()
    config["settings"]["mic_mix_enabled"] = dialog.mic_mix_check.isChecked()
    config["settings"]["mic_mix_sound_volume"] = dialog.mic_volume_slider.value()
    for chave_nome, chave_id, caixa in (
        ("mic_device", "mic_device_id", dialog.mic_box),
        ("mic_mix_output_device", "mic_mix_output_device_id", dialog.mic_out_box),
    ):
        nome = caixa.currentData()
        anterior = config["settings"].get(chave_nome)
        config["settings"][chave_nome] = nome
        # Look the id up only when the choice actually changed: it costs a
        # COM enumeration, and OK is pressed far more often than the device
        # is changed.
        if nome != anterior or not config["settings"].get(chave_id):
            config["settings"][chave_id] = device_id_for_name(nome)
    save_config()

    # Restarted rather than reconfigured: PortAudio streams are bound to a
    # device at construction, so a device change means new streams either
    # way. start() is a no-op when the feature is off.
    mic_mixer.start()
    if config["settings"]["mic_mix_enabled"] and mic_mixer.last_error:
        warn_user(tr("mic_mix_failed", error=mic_mixer.last_error))

    # Autostart lives in the registry, not in config.json, so it is applied
    # separately — and only when it actually changed, to avoid rewriting the
    # Run key on every OK. A failure is reported instead of being swallowed.
    if autostart_supported():
        desejado = dialog.autostart_check.isChecked()
        if desejado != is_autostart_enabled():
            erro = set_autostart(desejado)
            if erro:
                warn_user(tr("autostart_failed", error=erro))

    refresh_static_ui()


def on_help_clicked():
    HelpDialog().exec()


def apply_color_settings(dialog):
    # Shared by OK and by the Apply button, which is why it lives out here
    # instead of inside on_color_settings_clicked().
    config["settings"]["led_pattern"] = dialog.get_pattern_key()
    config["settings"]["led_color"] = dialog.get_color()
    config["settings"]["led_brightness"] = dialog.brightness_slider.value()
    config["settings"]["led_speed_percent"] = dialog.speed_slider.value()

    send_led_command(f"LED:BRIGHTNESS:{dialog.brightness_slider.value()}")
    send_led_command(f"LED:SPEED:{percent_to_ms(dialog.speed_slider.value())}")

    save_config()
    if not two_fx_state.armed:
        apply_idle_led_pattern()


def on_color_settings_clicked():
    dialog = ColorSettingsDialog()
    if dialog.exec():
        apply_color_settings(dialog)
        print("Color settings saved")
    else:
        # Note that Cancel does not undo an earlier Apply - Apply commits, as
        # it does everywhere else in Windows. Reverting would mean snapshotting
        # the config on open and pushing the old state back to the board.
        print("Color settings cancelled")


def on_encoder_clicked(enc_id):
    dialog = EncoderConfigDialog(enc_id)
    if dialog.exec():
        if "encoders" not in config:
            config["encoders"] = {}
        config["encoders"][enc_id] = {"target": dialog.get_target()}
        save_config()
        print(f"Encoder {enc_id} saved")
    else:
        print(f"Encoder {enc_id} config cancelled")


# ---- Main window ----
class MainWindow(QMainWindow):
    def closeEvent(self, event):
        event.ignore()
        self.hide()
        tray_icon.showMessage(
            APP_NAME,
            tr("tray_running_bg_msg"),
            QSystemTrayIcon.Information,
            2000,
        )


def reset_leds_and_disconnect():
    try:
        apply_idle_led_pattern()
        if ser is not None:
            ser.close()
    except Exception:
        pass
    # Separate try: an exception closing the serial port must not leave the
    # audio streams open, and an open stream keeps the microphone marked as
    # in-use in Windows after the app is gone.
    try:
        mic_mixer.stop()
    except Exception:
        pass


app = QApplication(sys.argv)
app.setQuitOnLastWindowClosed(False)
app.aboutToQuit.connect(reset_leds_and_disconnect)

app_icon = QIcon(ICON_PATH)
app.setWindowIcon(app_icon)

window = MainWindow()
window.setWindowTitle(APP_NAME)
window.setWindowIcon(app_icon)
window.resize(560, 560)

central = QWidget()
outer_layout = QVBoxLayout()

border_widget = AnimatedBorder()

content_row = QHBoxLayout()

grid = QGridLayout()
for row in range(4):
    for col in range(4):
        idx = row * 4 + col
        button = QPushButton(button_label(idx))
        button.setMinimumSize(80, 80)
        button.clicked.connect(lambda checked=False, i=idx: on_button_clicked(i))
        grid.addWidget(button, row, col)
        button_widgets[idx] = button

refresh_button_labels()  # paints the "assigned" accent on top of the labels

content_row.addLayout(grid)
content_row.addSpacing(40)

encoder_column = QVBoxLayout()
encoder_column.addStretch()
for enc_id in ["1", "2", "3"]:
    enc_button = QPushButton(f"ENC{enc_id}")
    enc_button.setFixedSize(70, 70)
    enc_button.setStyleSheet("border-radius: 35px; background-color: #444; color: white;")
    enc_button.clicked.connect(lambda checked=False, e=enc_id: on_encoder_clicked(e))
    encoder_widgets[enc_id] = enc_button
    encoder_column.addWidget(enc_button)
    encoder_column.addStretch()

content_row.addLayout(encoder_column)
border_widget.inner_layout.addLayout(content_row)

color_settings_button = QPushButton(tr("color_settings_button"))
color_settings_button.clicked.connect(on_color_settings_clicked)

settings_button = QPushButton(tr("settings_button"))
settings_button.clicked.connect(on_settings_clicked)

help_button = QPushButton(tr("help_button"))
help_button.clicked.connect(on_help_clicked)

bottom_row = QHBoxLayout()
bottom_row.addWidget(color_settings_button)
bottom_row.addWidget(settings_button)
bottom_row.addWidget(help_button)

outer_layout.addWidget(border_widget)
outer_layout.addLayout(bottom_row)
central.setLayout(outer_layout)
window.setCentralWidget(central)

timer = QTimer()
timer.timeout.connect(poll_serial)
timer.start(50)


def tick_animation():
    # Runs at its own (slower) rate, separate from the 50ms input-polling
    # timer above — the border color cycle doesn't need 20fps to look
    # smooth, and skipping it entirely while the window is hidden in the
    # tray means the background process isn't burning CPU on a repaint
    # nobody can see.
    if not window.isVisible():
        return
    update_border_animation()


animation_timer = QTimer()
animation_timer.timeout.connect(tick_animation)
animation_timer.start(100)


def send_heartbeat():
    # Firmware's disconnect watchdog needs a line at least once every 3s
    # (HOST_TIMEOUT_MS) or it shows solid red. Any command line resets that
    # timer on the firmware side, so idle periods need this dedicated ping.
    # Only once actually confirmed connected — no point pinging a candidate
    # port still mid-handshake.
    if connection_state == "connected" and ser is not None and ser.is_open:
        try:
            ser.write(b"PING\n")
        except (serial.SerialException, OSError):
            pass


heartbeat_timer = QTimer()
heartbeat_timer.timeout.connect(send_heartbeat)
heartbeat_timer.start(1000)

tray_icon = QSystemTrayIcon(app_icon)
tray_icon.setToolTip(APP_NAME)

tray_menu = QMenu()
open_action = QAction(tr("tray_open"))
open_action.triggered.connect(lambda: (window.show(), window.raise_(), window.activateWindow()))
quit_action = QAction(tr("tray_quit"))
quit_action.triggered.connect(app.quit)
tray_menu.addAction(open_action)
tray_menu.addAction(quit_action)
tray_icon.setContextMenu(tray_menu)
tray_icon.activated.connect(
    lambda reason: (window.show(), window.raise_(), window.activateWindow())
    if reason == QSystemTrayIcon.Trigger else None
)
tray_icon.show()


def refresh_static_ui():
    # Everything else (dialogs) is rebuilt from scratch on each open and
    # picks up config["settings"]["language"] automatically — these
    # widgets are the only ones built once at startup, so a language
    # change needs to explicitly push new text into them.
    color_settings_button.setText(tr("color_settings_button"))
    settings_button.setText(tr("settings_button"))
    help_button.setText(tr("help_button"))
    open_action.setText(tr("tray_open"))
    quit_action.setText(tr("tray_quit"))
    refresh_button_labels()

# Started by Windows at boot: come up as a tray icon only, no window. Safe
# because setQuitOnLastWindowClosed(False) is already set and the tray icon is
# live by this point — the app keeps running with nothing on screen, and a
# click on the tray icon opens the window.
_tray, _motivo = should_start_in_tray()
if _tray:
    log(f"iniciado em modo bandeja, sem janela — motivo: {_motivo}")
else:
    window.show()

# Checked only now, with the GUI up, so a warning has somewhere to appear.
# Catches the "nothing is being persisted" case at the moment it happens
# instead of days later, when the user notices settings reverting.
report_startup_problems()
# State first, then any repair — otherwise a run that fixed the Run key logs
# the same "iniciar com o Windows: X" line twice (set_autostart logs the
# change) and the log reads as if something happened twice.
log(f"estado da inicialização automática: "
    f"{'ligada' if is_autostart_enabled() else 'desligada'}")
sync_autostart_command()

# With the GUI up, so the balloon has somewhere to appear.
check_sound_files()

# Last, so a failure here is reported with the GUI already up and cannot stop
# the pad itself from working. The whole feature is optional by design.
mic_mixer.start()
if config["settings"].get("mic_mix_enabled") and mic_mixer.last_error:
    warn_user(tr("mic_mix_failed", error=mic_mixer.last_error))

sys.exit(app.exec())
