"""Zucchine (Edição Baymax) - overlay canivete suíço para Windows.

Funções: monitor (CPU/RAM/temp/ping/top RAM), visualizador de rede (IP, Gateway, DNS,
dispositivos na LAN com hostname e fabricante), conversor de arquivos (vídeo, áudio e imagem),
scanner de erros do Windows e drivers, replay de 2 min (tela + áudio do PC + mic) em Shift+F9
com seletor de qualidade, baixar áudio/vídeo por link, desligamento programado, limpar Temp seguro,
flush DNS. F9 esconde/mostra a janela.
"""
import concurrent.futures
import ctypes
import ipaddress
import json
import os
import random
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import urllib.request
import wave
from collections import deque
from datetime import datetime, timedelta
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from types import SimpleNamespace
from urllib.parse import unquote

import keyboard
import numpy as np

if not hasattr(np, "_zucchine_fromstring_ok"):
    _orig_fromstring = np.fromstring
    def _compat_fromstring(string, dtype=float, count=-1, sep="", **kw):
        if sep == "" and isinstance(string, (bytes, bytearray, memoryview)):
            return np.frombuffer(string, dtype=dtype, count=count).copy()
        return _orig_fromstring(string, dtype=dtype, count=count, sep=sep, **kw)
    np.fromstring = _compat_fromstring
    np._zucchine_fromstring_ok = True
import psutil

# ---------------------------------------------------------------- instância única
try:
    _trava_instancia = socket.socket()
    _trava_instancia.bind(("127.0.0.1", 47653))
except OSError:
    sys.exit(0)

# ---------------------------------------------------------------- configuração
PASTA_BASE = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
PASTA_DADOS = Path(os.environ.get("APPDATA") or Path.home()) / "Zucchine"
PASTA_DADOS.mkdir(parents=True, exist_ok=True)
ARQ_ATALHOS = PASTA_DADOS / "atalhos.json"
ATALHOS_PADRAO = {"Esconder / Mostrar": "f9", "Clipar 2m": "shift+f9"}

QUALIDADES = {
    "480p (Leve)": (480, 20, 68),
    "720p (Média)": (720, 24, 75),
    "1080p (Alta)": (1080, 30, 82),
}
FORMATOS_CONVERSAO = [
    ".pdf (Imagem / Texto / HTML)",
    ".mp4 (H.264 WhatsApp)",
    ".mp3 (Áudio)",
    ".wav (Áudio)",
    ".gif (Animado)",
    ".jpg (Imagem)",
    ".png (Imagem)",
    ".webp (Imagem)",
]
FPS_MAX, DURACAO, TAXA = 30, 120, 48000
PASTA_VIDEOS = Path.home() / "Videos" / "Zucchine_Clipes"
PASTA_MIDIAS = Path.home() / "Videos" / "Zucchine_Downloads"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

COR_FUNDO, COR_BORDA, COR_BTN = "#09090b", "#27272a", "#18181b"
VERDE, AMARELO, VERMELHO, ROXO, AZUL, LARANJA = "#4ade80", "#facc15", "#f87171", "#a855f7", "#3b82f6", "#f97316"

# Prefixos MAC (OUI) mais comuns em suporte de TI
OUI_FABRICANTES = {
    "00:50:56": "VMware", "00:0C:29": "VMware", "08:00:27": "VirtualBox", "00:15:5D": "Microsoft/Hyper-V",
    "B8:27:EB": "Raspberry Pi", "DC:A6:32": "Raspberry Pi", "E4:5F:01": "Raspberry Pi",
    "18:E8:29": "Ubiquiti", "74:83:C2": "Ubiquiti", "F0:9F:C2": "Ubiquiti", "FC:EC:DA": "Ubiquiti",
    "50:C7:BF": "TP-Link", "C0:25:E9": "TP-Link", "B0:BE:76": "TP-Link", "98:DA:C4": "TP-Link", "EC:08:6B": "TP-Link",
    "D8:0D:17": "TP-Link", "E8:DE:27": "TP-Link", "1C:3B:F3": "TP-Link",
    "4C:5E:0C": "MikroTik", "64:D1:54": "MikroTik", "CC:2D:E0": "MikroTik", "D4:CA:6D": "MikroTik", "B8:69:F4": "MikroTik",
    "00:1E:58": "D-Link", "1C:7E:E5": "D-Link", "C8:BE:19": "D-Link",
    "00:1A:2B": "Cisco", "00:25:45": "Cisco", "F4:CF:E2": "Cisco",
    "04:D4:C4": "ASUS", "2C:FD:A1": "ASUS", "AC:22:0B": "ASUS", "70:8B:CD": "ASUS",
    "00:1B:21": "Intel", "3C:97:0E": "Intel",
    "8C:EC:4B": "Dell", "D4:BE:D9": "Dell", "F8:B1:56": "Dell", "18:66:DA": "Dell", "00:BE:43": "Dell",
    "3C:D9:2B": "HP", "94:57:A5": "HP", "D8:9D:67": "HP", "00:21:5A": "HP", "10:60:4B": "HP",
    "98:FA:9B": "Lenovo", "54:EE:75": "Lenovo", "28:D2:44": "Lenovo", "C8:5B:76": "Lenovo",
    "00:E0:4C": "Realtek", "52:54:00": "QEMU/KVM", "D8:CB:8A": "MSI",
    "00:17:88": "Philips Hue", "00:80:77": "Brother", "30:05:5C": "Brother",
    "00:26:AB": "Epson", "A4:EE:57": "Epson", "18:0C:AC": "Canon", "00:00:85": "Canon", "9C:93:4E": "Xerox",
    "0C:38:3E": "Fanvil (Tel IP)", "00:0B:82": "Grandstream", "80:5E:C0": "Yealink",
    "B4:A3:82": "Hikvision", "3C:EF:8C": "Dahua", "00:12:12": "Intelbras",
    "28:6C:07": "Xiaomi", "64:CC:2E": "Xiaomi", "F8:A4:5F": "Xiaomi", "04:CF:8C": "Xiaomi",
    "34:23:BA": "Samsung", "BC:14:EF": "Samsung", "8C:77:12": "Samsung", "CC:07:AB": "Samsung",
    "AC:BC:32": "Apple", "F0:18:98": "Apple", "A4:83:E7": "Apple", "3C:22:FB": "Apple", "DC:A9:04": "Apple",
    "48:4B:AA": "Huawei", "00:E0:FC": "Huawei", "D0:7A:B5": "Huawei",
}

buffer_frames = deque(maxlen=FPS_MAX * DURACAO)
buffer_sys = deque(maxlen=10 * DURACAO)
buffer_mic = deque(maxlen=10 * DURACAO)
trava_buffer = threading.Lock()
janelas = {}
_ffmpeg = []

st = SimpleNamespace(
    buffer_on=True, mic=True, salvando=False, visivel=True, expandido=False,
    qualidade="720p (Média)",
    aviso_ate=0.0, anim_ate=0.0, anim_modo="idle", anim_cor=VERDE, mafioso_ate=0.0,
    convertendo=False, giro_ate=0.0, ultimo_audio_pc=time.time(),
    shut_modo=None, shut_arquivo=None, shut_alvo=None, rede_parada=0.0, viu_trafego=False, shut_feito=False,
    b_net=psutil.net_io_counters().bytes_recv, t_net=time.time(), kbps=0.0,
    cpu=0.0, ram_pct=0.0, ram_gb=(0.0, 0.0), alerta=False,
    ping=None, temp=None, top=[], nivel_mic=0.0,
)
acorda_worker = threading.Event()


def normalizar_caminho(p):
    if not p:
        return ""
    p = str(p).strip().replace("/", "\\")
    if p.startswith("file:///"):
        p = unquote(p[8:]).replace("/", "\\")
    elif p.startswith("file://"):
        p = "\\\\" + unquote(p[7:]).replace("/", "\\")
    return os.path.normcase(os.path.normpath(p)).rstrip("\\")


def cmd(*args, **kw):
    return subprocess.run(list(args), creationflags=NO_WINDOW, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, **kw)


def ffmpeg_exe():
    if not _ffmpeg:
        import imageio_ffmpeg
        _ffmpeg.append(imageio_ffmpeg.get_ffmpeg_exe())
    return _ffmpeg[0]


# ---------------------------------------------------------------- informações do sistema
def cor_uso(v, alerta=60, critico=85):
    return VERMELHO if v >= critico else AMARELO if v >= alerta else VERDE


def fmt_ram(mb):
    return f"{mb / 1024:.2f} GB" if mb >= 1024 else f"{mb:.0f} MB"


def nome_cpu():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
            return winreg.QueryValueEx(k, "ProcessorNameString")[0].strip()
    except Exception:
        return f"{psutil.cpu_count(logical=False)} núcleos"


_wmi_cache = {}


def ler_temperatura():
    try:
        import wmi
    except ImportError:
        return None
    for ns in ("root\\LibreHardwareMonitor", "root\\OpenHardwareMonitor"):
        try:
            hw = _wmi_cache.get(ns) or _wmi_cache.setdefault(ns, wmi.WMI(namespace=ns))
            for s in hw.Sensor():
                if s.SensorType == "Temperature" and "CPU" in s.Name:
                    return float(s.Value)
        except Exception:
            pass
    try:
        w = _wmi_cache.get("acpi") or _wmi_cache.setdefault("acpi", wmi.WMI(namespace="root\\wmi"))
        t = w.MSAcpi_ThermalZoneTemperature()
        if t:
            return t[0].CurrentTemperature / 10.0 - 273.15
    except Exception:
        pass
    return None


def top_ram(limite=5):
    consumo = {}
    for p in psutil.process_iter(["name", "memory_info"]):
        nome, mem = p.info["name"] or "", p.info["memory_info"]
        if mem and nome not in ("", "System", "Registry", "System Idle Process", "Memory Compression"):
            consumo[nome] = consumo.get(nome, 0) + mem.rss
    saida = []
    for nome, rss in sorted(consumo.items(), key=lambda x: -x[1])[:limite]:
        n = nome[:-4] if nome.lower().endswith(".exe") else nome
        saida.append((n[:18] + (".." if len(n) > 18 else ""), rss / 1048576))
    return saida


def worker_lento():
    try:
        import pythoncom
        pythoncom.CoInitialize()
    except Exception:
        pass
    while True:
        if st.expandido:
            try:
                t0 = time.perf_counter()
                with socket.create_connection(("8.8.8.8", 53), timeout=1.5):
                    pass
                st.ping = int((time.perf_counter() - t0) * 1000)
            except OSError:
                st.ping = -1
            st.temp = ler_temperatura()
            st.top = top_ram(5)
        acorda_worker.wait(3)
        acorda_worker.clear()


# ---------------------------------------------------------------- captura do replay
def captura_video():
    import cv2
    import mss
    try:
        ctypes.windll.winmm.timeBeginPeriod(1)
    except Exception:
        pass
    with (getattr(mss, "MSS", None) or mss.mss)() as sct:
        monitor = sct.monitors[1]
        prox = time.monotonic()
        while True:
            alvo_h, fps_alvo, jpeg_q = QUALIDADES.get(st.qualidade, (720, 24, 75))
            intervalo = 1.0 / fps_alvo
            if not st.buffer_on or st.salvando:
                time.sleep(0.2)
                prox = time.monotonic() + intervalo
                continue
            try:
                raw = np.asarray(sct.grab(monitor))
                h, w = raw.shape[:2]
                if h > alvo_h:
                    escala = alvo_h / h
                    nw = max(2, int(w * escala) // 2 * 2)
                    nh = max(2, int(h * escala) // 2 * 2)
                    frame = cv2.resize(raw[:, :, :3], (nw, nh), interpolation=cv2.INTER_LINEAR)
                else:
                    nw, nh = w // 2 * 2, h // 2 * 2
                    frame = raw[:nh, :nw, :3]
                ok, jpg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, jpeg_q])
                if ok:
                    with trava_buffer:
                        buffer_frames.append((time.monotonic(), jpg.tobytes()))
            except Exception:
                pass
            agora = time.monotonic()
            prox += intervalo
            if prox < agora - intervalo * 2:
                prox = agora + intervalo
            resto = prox - agora
            if resto > 0:
                time.sleep(resto)


def estereo(d):
    if d.ndim == 1 or d.shape[1] == 1:
        return np.repeat(d.reshape(len(d), -1), 2, axis=1)
    return d[:, :2]


def _com_init():
    try:
        import pythoncom
        pythoncom.CoInitialize()
    except Exception:
        try:
            ctypes.windll.ole32.CoInitialize(None)
        except Exception:
            pass


def _reamostrar(arr, sr_in, sr_out):
    if sr_in == sr_out or len(arr) == 0:
        return arr
    n_out = max(1, int(round(len(arr) * sr_out / sr_in)))
    x_old = np.linspace(0.0, 1.0, len(arr), endpoint=False)
    x_new = np.linspace(0.0, 1.0, n_out, endpoint=False)
    out = np.empty((n_out, arr.shape[1]), dtype=np.float32)
    for ch in range(arr.shape[1]):
        out[:, ch] = np.interp(x_new, x_old, arr[:, ch])
    return out


def _abrir_rec_compat(dev):
    ultimo_err = None
    for sr in (48000, 44100, 16000, 32000, 8000):
        try:
            ctx = dev.recorder(samplerate=sr)
            rec = ctx.__enter__()
            return ctx, rec, sr
        except Exception as e:
            ultimo_err = e
    raise ultimo_err or RuntimeError("Falha ao abrir dispositivo de áudio")


def captura_audio_sys():
    _com_init()
    import soundcard as sc
    while True:
        ctx = None
        try:
            loop = sc.get_microphone(id=str(sc.default_speaker().name), include_loopback=True)
            ctx, rec_sys, sr = _abrir_rec_compat(loop)
            bloco = max(256, sr // 10)
            while True:
                a = estereo(rec_sys.record(numframes=bloco))
                if float(np.max(np.abs(a))) > 0.003:
                    st.ultimo_audio_pc = time.time()
                if not st.buffer_on or st.salvando:
                    continue
                if sr != TAXA:
                    a = _reamostrar(a, sr, TAXA)
                pcm = (np.clip(a, -1.0, 1.0) * 32767).astype(np.int16)
                with trava_buffer:
                    buffer_sys.append((time.monotonic(), pcm))
        except Exception:
            time.sleep(1.0)
        finally:
            if ctx is not None:
                try:
                    ctx.__exit__(None, None, None)
                except Exception:
                    pass


def _listar_mics_dshow():
    try:
        res = subprocess.run(
            [ffmpeg_exe(), "-hide_banner", "-list_devices", "true", "-f", "dshow", "-i", "dummy"],
            capture_output=True, text=True, timeout=5, creationflags=NO_WINDOW,
        )
        mics = []
        for linha in (res.stderr or "").splitlines():
            if "(audio)" in linha:
                m = re.search(r'"([^"]+)"', linha)
                if m:
                    mics.append(m.group(1))
        return mics
    except Exception:
        return []


def _escolher_mic_dshow(nome_preferido=None):
    mics = _listar_mics_dshow()
    if not mics:
        return None
    if nome_preferido:
        np_low = nome_preferido.lower()
        for m in mics:
            if m.lower() == np_low or np_low in m.lower() or m.lower() in np_low:
                return m
    return mics[0]


def captura_audio_mic():
    _com_init()
    import soundcard as sc
    while True:
        ctx = None
        falhou_sc = False
        try:
            mic = sc.default_microphone()
            if not mic:
                falhou_sc = True
            else:
                ctx, rec_mic, sr = _abrir_rec_compat(mic)
                bloco = max(256, sr // 10)
                while True:
                    b = estereo(rec_mic.record(numframes=bloco))
                    st.nivel_mic = min(1.0, float(np.max(np.abs(b))) * 2.8)
                    if not st.buffer_on or st.salvando or not st.mic:
                        continue
                    if sr != TAXA:
                        b = _reamostrar(b, sr, TAXA)
                    pcm = (np.clip(b, -1.0, 1.0) * 32767).astype(np.int16)
                    with trava_buffer:
                        buffer_mic.append((time.monotonic(), pcm))
        except Exception:
            falhou_sc = True
        finally:
            if ctx is not None:
                try:
                    ctx.__exit__(None, None, None)
                except Exception:
                    pass

        if falhou_sc:
            nome_ds = _escolher_mic_dshow()
            if not nome_ds:
                time.sleep(2.0)
                continue
            p = None
            try:
                p = subprocess.Popen(
                    [ffmpeg_exe(), "-hide_banner", "-loglevel", "error",
                     "-f", "dshow", "-audio_buffer_size", "50", "-i", f"audio={nome_ds}",
                     "-ar", str(TAXA), "-ac", "2", "-f", "s16le", "-"],
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW,
                )
                bytes_bloco = (TAXA // 10) * 4
                while True:
                    raw = p.stdout.read(bytes_bloco)
                    if not raw or len(raw) < 4:
                        break
                    raw = raw[: len(raw) - (len(raw) % 4)]
                    pcm = np.frombuffer(raw, dtype=np.int16).reshape(-1, 2).copy()
                    st.nivel_mic = min(1.0, (float(np.max(np.abs(pcm))) / 32767.0) * 2.8)
                    if not st.buffer_on or st.salvando or not st.mic:
                        continue
                    with trava_buffer:
                        buffer_mic.append((time.monotonic(), pcm))
            except Exception:
                time.sleep(1.0)
            finally:
                if p is not None:
                    try:
                        p.terminate()
                    except Exception:
                        pass
        else:
            time.sleep(1.0)


def _montar_faixa_audio(blocos, t_ini, n_amostras):
    if not blocos or n_amostras <= 0:
        return np.zeros((n_amostras, 2), dtype=np.int32)
    partes = []
    t_cursor = t_ini
    for t_fim_b, pcm in blocos:
        dur_b = len(pcm) / TAXA
        t_ini_b = t_fim_b - dur_b
        if t_fim_b <= t_ini:
            continue
        if t_ini_b > t_cursor + 0.25:
            gap_n = int((t_ini_b - t_cursor) * TAXA)
            if gap_n > 0:
                partes.append(np.zeros((gap_n, 2), dtype=np.int16))
        elif t_ini_b < t_ini and not partes:
            corte = int((t_ini - t_ini_b) * TAXA)
            if 0 < corte < len(pcm):
                pcm = pcm[corte:]
        partes.append(pcm)
        t_cursor = max(t_cursor, t_fim_b)
    if not partes:
        return np.zeros((n_amostras, 2), dtype=np.int32)
    cat = np.concatenate(partes, axis=0)
    if len(cat) >= n_amostras:
        return cat[:n_amostras].astype(np.int32)
    pad = np.zeros((n_amostras - len(cat), 2), dtype=np.int32)
    return np.concatenate([cat.astype(np.int32), pad], axis=0)


def tarefa_clipe():
    tmp = None
    try:
        with trava_buffer:
            frames = list(buffer_frames)
            blocos_sys = list(buffer_sys)
            blocos_mic = list(buffer_mic) if st.mic else []
        if len(frames) < 2:
            janela.after(0, lambda: mostrar_aviso("Buffer vazio ainda!", AMARELO))
            return
        PASTA_VIDEOS.mkdir(parents=True, exist_ok=True)
        nome = f"clipe_{datetime.now():%Y-%m-%d_%H-%M-%S}.mp4"
        t_ini, t_fim = frames[0][0], frames[-1][0]
        dur = max(0.5, t_fim - t_ini)
        _, fps_cfg, _ = QUALIDADES.get(st.qualidade, (720, 24, 75))
        fps_out = float(fps_cfg)
        n_frames_out = max(2, int(round(dur * fps_out)))
        n_amostras = int(round((n_frames_out / fps_out) * TAXA))

        tem_audio = bool(blocos_sys or blocos_mic)
        c = [ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", f"{fps_out:.3f}",
             "-c:v", "mjpeg", "-i", "-"]
        if tem_audio:
            mix = _montar_faixa_audio(blocos_sys, t_ini, n_amostras)
            if blocos_mic:
                mix = mix + _montar_faixa_audio(blocos_mic, t_ini, n_amostras)
            mix_i16 = np.clip(mix, -32768, 32767).astype(np.int16)
            tmp = Path(tempfile.mkdtemp(prefix="zucchine_"))
            with wave.open(str(tmp / "a.wav"), "wb") as wf:
                wf.setnchannels(2)
                wf.setsampwidth(2)
                wf.setframerate(TAXA)
                wf.writeframes(mix_i16.tobytes())
            c += ["-i", str(tmp / "a.wav")]
        c += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
              "-movflags", "+faststart"]
        if tem_audio:
            c += ["-c:a", "aac", "-b:a", "192k", "-shortest"]
        c.append(str(PASTA_VIDEOS / nome))

        p = subprocess.Popen(c, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             creationflags=NO_WINDOW)
        try:
            idx_f = 0
            n_f = len(frames)
            for k in range(n_frames_out):
                t_alvo = t_ini + (k / fps_out)
                while idx_f + 1 < n_f and frames[idx_f + 1][0] <= t_alvo:
                    idx_f += 1
                p.stdin.write(frames[idx_f][1])
            p.stdin.close()
        except OSError:
            pass
        if p.wait() != 0:
            raise RuntimeError("ffmpeg falhou")
        janela.after(0, lambda: mostrar_aviso(f"Clipe salvo em Vídeos ({nome})!", ROXO, modo="clipe"))
    except Exception:
        janela.after(0, lambda: mostrar_aviso("Falha ao salvar o clipe.", VERMELHO))
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
        st.salvando = False


def acionar_clipe():
    if st.salvando:
        return
    st.salvando = True
    mostrar_aviso("Salvando clipe (call + mic)...", ROXO, modo="clipe", dur=3.5)
    threading.Thread(target=tarefa_clipe, daemon=True).start()


def alternar_buffer():
    st.buffer_on = not st.buffer_on
    if st.buffer_on:
        btn_buffer.config(text="Replay: ON", fg="#a78bfa")
        mostrar_aviso("Buffer de 2 min ativado.", "#a78bfa", modo="clipe")
    else:
        with trava_buffer:
            buffer_frames.clear()
            buffer_sys.clear()
            buffer_mic.clear()
        btn_buffer.config(text="Replay: OFF", fg="#71717a")
        mostrar_aviso("Buffer pausado (RAM liberada).", "#f59e0b", modo="limpeza")


def alternar_mic():
    st.mic = not st.mic
    btn_mic.config(text="Mic: ON" if st.mic else "Mic: OFF", fg=VERDE if st.mic else "#71717a")
    mostrar_aviso("Microfone incluído nos clipes." if st.mic else "Gravando apenas áudio do PC.",
                  VERDE if st.mic else "#f59e0b", modo="clipe")


def mudar_qualidade(_=None):
    st.qualidade = var_qualidade.get()
    with trava_buffer:
        buffer_frames.clear()
    mostrar_aviso(f"Qualidade dos clipes: {st.qualidade}.", ROXO, modo="clipe")


# ---------------------------------------------------------------- utilidades de janela e botões animados
def nova_janela(titulo, geo, pai=None):
    w = tk.Toplevel(pai or janela)
    w.title(titulo)
    w.geometry(geo)
    w.configure(bg=COR_FUNDO)
    w.attributes("-topmost", True)
    return w


def abrir_unica(chave, titulo, geo):
    w = janelas.get(chave)
    if w and w.winfo_exists():
        w.lift()
        return None
    janelas[chave] = nova_janela(titulo, geo)
    return janelas[chave]


def botao(pai, texto, comando, fg="#e4e4e7", bg=COR_BTN, **pack):
    hover_bg = "#27272a" if bg == COR_BTN else bg
    b = tk.Button(
        pai, text=texto, command=comando, bg=bg, fg=fg,
        activebackground="#09090b", activeforeground="#ffffff",
        font=("Segoe UI", 8, "bold"), bd=0, pady=5, cursor="hand2",
        highlightthickness=1, highlightbackground=COR_BTN,
    )

    def ao_entrar(_):
        b.config(bg=hover_bg, highlightbackground=str(b.cget("fg")))

    def ao_sair(_):
        b.config(bg=bg, highlightbackground=COR_BTN, pady=5)

    def ao_clicar(_):
        b.config(bg="#09090b", pady=4)

    def ao_soltar(_):
        b.config(bg=hover_bg, pady=5)

    b.bind("<Enter>", ao_entrar)
    b.bind("<Leave>", ao_sair)
    b.bind("<ButtonPress-1>", ao_clicar)
    b.bind("<ButtonRelease-1>", ao_soltar)
    b.pack(**({"side": "left", "fill": "x", "expand": True, "padx": 2} | pack))
    return b


def fileira(pai, itens, pady=(0, 4)):
    f = tk.Frame(pai, bg=COR_FUNDO)
    f.pack(fill="x", pady=pady)
    return [botao(f, t, c, fg) for t, c, fg in itens]


def rotulo(pai, texto, fg="#a1a1aa", fonte=("Segoe UI", 8, "bold"), **kw):
    kw.setdefault("font", fonte)
    return tk.Label(pai, text=texto, bg=COR_FUNDO, fg=fg, **kw)


def setl(lbl, texto, fg=None):
    if lbl.cget("text") != texto:
        lbl.config(text=texto)
    if fg and str(lbl.cget("fg")) != fg:
        lbl.config(fg=fg)


def mostrar_aviso(texto, cor=VERDE, modo=None, dur=4.0):
    st.aviso_ate = time.time() + 6
    if modo:
        st.anim_modo = modo
        st.anim_cor = cor
        st.anim_ate = time.time() + dur
    lbl_status.config(text=f'"{texto}"', fg=cor)


def alternar_visibilidade():
    st.visivel = not st.visivel
    if st.visivel:
        janela.deiconify()
        janela.attributes("-topmost", True)
        janela.attributes("-alpha", 0.95)
    else:
        janela.withdraw()


def sair_app():
    janela.destroy()
    os._exit(0)


# ---------------------------------------------------------------- conversor de arquivos (vídeo, áudio, imagem)
def converter_para_pdf(src, dst):
    suf = src.suffix.lower()
    if suf in (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff", ".tif"):
        import cv2
        img = cv2.imread(str(src))
        if img is None:
            raise RuntimeError("Não foi possível ler a imagem.")
        h, w = img.shape[:2]
        ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
        if not ok:
            raise RuntimeError("Falha ao codificar imagem para PDF.")
        jpg = buf.tobytes()
        objs = [
            b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
            b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
            f"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {w} {h}] /Resources << /XObject << /Im0 4 0 R >> >> /Contents 5 0 R >>\nendobj\n".encode(),
            f"4 0 obj\n<< /Type /XObject /Subtype /Image /Width {w} /Height {h} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length {len(jpg)} >>\nstream\n".encode() + jpg + b"\nendstream\nendobj\n",
        ]
        cont = f"q {w} 0 0 {h} 0 0 cm /Im0 Do Q".encode()
        objs.append(f"5 0 obj\n<< /Length {len(cont)} >>\nstream\n".encode() + cont + b"\nendstream\nendobj\n")
        pdf = bytearray(b"%PDF-1.4\n")
        offs = [0]
        for o in objs:
            offs.append(len(pdf))
            pdf.extend(o)
        xref_pos = len(pdf)
        pdf.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode())
        for off in offs[1:]:
            pdf.extend(f"{off:010d} 00000 n \n".encode())
        pdf.extend(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode())
        dst.write_bytes(bytes(pdf))
        return

    edge = next(
        (Path(e) for e in (
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        ) if Path(e).exists()),
        None,
    )
    if not edge:
        raise RuntimeError("Edge não encontrado para gerar PDF deste tipo de arquivo.")
    if cmd(str(edge), "--headless", "--disable-gpu", f"--print-to-pdf={dst}", src.resolve().as_uri()).returncode != 0 or not dst.exists():
        raise RuntimeError("Falha ao gerar PDF via Edge.")


def abrir_conversor():
    mostrar_aviso("Conversor pronto!", AMARELO, modo="download")
    win = abrir_unica("conv", "Conversor de Arquivos - Zucchine", "430x240")
    if not win:
        return

    arquivo_sel = [None]
    lbl_arq = rotulo(win, "Nenhum arquivo selecionado.", "#e4e4e7", ("Segoe UI", 9, "bold"), anchor="w")
    lbl_arq.pack(fill="x", padx=14, pady=(12, 6))

    f_fmt = tk.Frame(win, bg=COR_FUNDO)
    f_fmt.pack(fill="x", padx=14, pady=(0, 10))
    rotulo(f_fmt, "Converter para:", "#a1a1aa").pack(side="left", padx=(0, 8))
    var_fmt = tk.StringVar(value=FORMATOS_CONVERSAO[0])
    cb_fmt = ttk.Combobox(f_fmt, textvariable=var_fmt, values=FORMATOS_CONVERSAO, state="readonly", width=24)
    cb_fmt.pack(side="left", fill="x", expand=True)

    lbl_prog = rotulo(win, "Suporta vídeos, áudios e imagens (salva na mesma pasta).",
                      "#71717a", ("Segoe UI", 8, "italic"), wraplength=400, anchor="w")
    lbl_prog.pack(fill="x", padx=14, pady=(0, 12))

    def escolher():
        p = filedialog.askopenfilename(parent=win, title="Escolha o arquivo para converter")
        if p:
            arquivo_sel[0] = Path(p)
            lbl_arq.config(text=f"Arquivo: {arquivo_sel[0].name[:44]}")

    def converter():
        src = arquivo_sel[0]
        if not src or not src.exists():
            messagebox.showinfo("Arquivo", "Selecione um arquivo primeiro.", parent=win)
            return
        ext = var_fmt.get().split(" ")[0].lower()
        dst = src.with_name(f"{src.stem}_convertido{ext}")
        btn_conv.config(state=tk.DISABLED)
        lbl_prog.config(text=f"Convertendo para {ext}... aguarde.", fg=AMARELO)
        st.convertendo = True
        mostrar_aviso(f"Convertendo {src.name[:18]}...", AMARELO)

        def tarefa():
            try:
                if ext in (".jpg", ".png", ".webp"):
                    import cv2
                    img = cv2.imread(str(src), cv2.IMREAD_UNCHANGED)
                    if img is not None:
                        if ext == ".jpg" and img.ndim == 3 and img.shape[2] == 4:
                            img = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
                        ok = cv2.imwrite(str(dst), img)
                        if not ok:
                            raise RuntimeError("Falha ao gravar imagem.")
                    else:
                        if cmd(ffmpeg_exe(), "-y", "-i", str(src), str(dst)).returncode != 0:
                            raise RuntimeError("Falha na conversão.")
                elif ext == ".mp4":
                    c = [ffmpeg_exe(), "-y", "-i", str(src), "-c:v", "libx264", "-preset", "veryfast",
                         "-crf", "24", "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-c:a", "aac", str(dst)]
                    if cmd(*c).returncode != 0:
                        raise RuntimeError("Falha ao converter para MP4.")
                elif ext == ".mp3":
                    if cmd(ffmpeg_exe(), "-y", "-i", str(src), "-vn", "-c:a", "libmp3lame", "-b:a", "192k", str(dst)).returncode != 0:
                        raise RuntimeError("Falha ao converter para MP3.")
                elif ext == ".wav":
                    if cmd(ffmpeg_exe(), "-y", "-i", str(src), "-vn", str(dst)).returncode != 0:
                        raise RuntimeError("Falha ao converter para WAV.")
                elif ext == ".gif":
                    c = [ffmpeg_exe(), "-y", "-i", str(src), "-vf", "fps=12,scale=480:-1:flags=lanczos", str(dst)]
                    if cmd(*c).returncode != 0:
                        raise RuntimeError("Falha ao converter para GIF.")
                elif ext == ".pdf":
                    converter_para_pdf(src, dst)
                res = (True, f"Salvo: {dst.name}")
            except Exception as e:
                res = (False, f"Erro: {str(e)[:120]}")

            def fim():
                st.convertendo = False
                if win.winfo_exists():
                    btn_conv.config(state=tk.NORMAL)
                    lbl_prog.config(text=res[1], fg=VERDE if res[0] else VERMELHO)
                if res[0]:
                    mostrar_aviso("Arquivo convertido com sucesso!", VERDE, modo="limpeza")

            janela.after(0, fim)

        threading.Thread(target=tarefa, daemon=True).start()

    f_btn = tk.Frame(win, bg=COR_FUNDO)
    f_btn.pack(fill="x", padx=14, pady=(0, 12))
    botao(f_btn, "Escolher Arquivo", escolher, "#38bdf8")
    btn_conv = botao(f_btn, "Converter Agora", converter, "#ffffff", "#2563eb")


# ---------------------------------------------------------------- backup / espelhamento rápido incremental
def abrir_backup_espelho():
    mostrar_aviso("Backup / Espelho aberto!", "#38bdf8", modo="backup")
    win = abrir_unica("backup", "Backup & Espelho Rápido - Zucchine", "490x320")
    if not win:
        return

    origem = [None]
    destino = [None]

    lbl_orig = rotulo(win, "Origem  : (não selecionada)", "#e4e4e7", ("Consolas", 8), anchor="w")
    lbl_orig.pack(fill="x", padx=14, pady=(12, 4))
    lbl_dest = rotulo(win, "Destino : (não selecionado)", "#38bdf8", ("Consolas", 8), anchor="w")
    lbl_dest.pack(fill="x", padx=14, pady=(0, 8))

    var_exato = tk.BooleanVar(value=False)
    tk.Checkbutton(
        win,
        text="Espelho exato (apagar do destino o que foi excluído da origem)",
        variable=var_exato, bg=COR_FUNDO, fg="#a1a1aa", selectcolor=COR_BTN,
        activebackground=COR_FUNDO, activeforeground="#ffffff", font=("Segoe UI", 8),
    ).pack(anchor="w", padx=14, pady=(0, 8))

    txt_log = tk.Text(win, bg="#111114", fg="#f4f4f5", font=("Consolas", 8), height=7, relief="flat", bd=0, wrap="word")
    txt_log.pack(fill="both", expand=True, padx=14, pady=(0, 8))
    txt_log.insert(tk.END, "Escolha a pasta de origem e o destino (pendrive/HD) para copiar só arquivos novos ou alterados.")

    def esc_orig():
        d = filedialog.askdirectory(parent=win, title="Escolha a pasta de ORIGEM")
        if d:
            origem[0] = Path(d)
            lbl_orig.config(text=f"Origem  : {origem[0]}")

    def esc_dest():
        d = filedialog.askdirectory(parent=win, title="Escolha a pasta de DESTINO (Pendrive/HD)")
        if d:
            destino[0] = Path(d)
            lbl_dest.config(text=f"Destino : {destino[0]}")

    def iniciar():
        src_root, dst_root = origem[0], destino[0]
        if not src_root or not dst_root:
            messagebox.showinfo("Pastas", "Selecione a origem e o destino primeiro.", parent=win)
            return
        if src_root.resolve() == dst_root.resolve() or str(dst_root.resolve()).startswith(str(src_root.resolve()) + os.sep):
            messagebox.showerror("Erro", "O destino não pode ser igual nem estar dentro da origem.", parent=win)
            return

        btn_go.config(state=tk.DISABLED)
        espelho_exato = var_exato.get()
        txt_log.delete("1.0", tk.END)
        txt_log.insert(tk.END, "Comparando arquivos e copiando novidades...\n")
        mostrar_aviso("Fazendo backup incremental...", AMARELO, modo="backup", dur=6.0)

        def tarefa():
            copiados = pulados = removidos = erros = 0
            bytes_copiados = 0
            esperados = set()

            for root_dir, dirs, files in os.walk(src_root):
                dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(root_dir, d))]
                rel = Path(root_dir).relative_to(src_root)
                alvo_dir = dst_root / rel
                alvo_dir.mkdir(parents=True, exist_ok=True)

                for fname in files:
                    s_file = Path(root_dir) / fname
                    if s_file.is_symlink():
                        continue
                    d_file = alvo_dir / fname
                    esperados.add(d_file.resolve())
                    try:
                        s_st = s_file.stat()
                        precisa = True
                        if d_file.exists():
                            d_st = d_file.stat()
                            if s_st.st_size == d_st.st_size and s_st.st_mtime <= (d_st.st_mtime + 2.0):
                                precisa = False
                        if precisa:
                            shutil.copy2(s_file, d_file)
                            copiados += 1
                            bytes_copiados += s_st.st_size
                        else:
                            pulados += 1
                    except Exception:
                        erros += 1

            if espelho_exato:
                for root_dir, dirs, files in os.walk(dst_root, topdown=False):
                    for fname in files:
                        df = Path(root_dir) / fname
                        if df.resolve() not in esperados:
                            try:
                                df.unlink()
                                removidos += 1
                            except Exception:
                                erros += 1
                    for dname in dirs:
                        dd = Path(root_dir) / dname
                        try:
                            if not any(dd.iterdir()):
                                dd.rmdir()
                        except Exception:
                            pass

            mb = bytes_copiados / (1024 ** 2)
            resumo = (
                f"Backup concluído!\n"
                f"• Copiados (novos/alterados): {copiados} ({mb:.1f} MB)\n"
                f"• Pulados (já estavam iguais): {pulados}\n"
                + (f"• Removidos do destino: {removidos}\n" if espelho_exato else "")
                + (f"• Erros de leitura/cópia: {erros}" if erros else "• Zero erros.")
            )

            def fim():
                if win.winfo_exists():
                    btn_go.config(state=tk.NORMAL)
                    txt_log.delete("1.0", tk.END)
                    txt_log.insert(tk.END, resumo)
                mostrar_aviso(f"Backup OK: {copiados} copiado(s)!", VERDE, modo="backup")

            janela.after(0, fim)

        threading.Thread(target=tarefa, daemon=True).start()

    f_btn = tk.Frame(win, bg=COR_FUNDO)
    f_btn.pack(fill="x", padx=14, pady=(0, 12))
    botao(f_btn, "Origem...", esc_orig, "#e4e4e7")
    botao(f_btn, "Destino...", esc_dest, "#38bdf8")
    btn_go = botao(f_btn, "Iniciar Backup", iniciar, "#ffffff", "#0284c7")


# ---------------------------------------------------------------- limpador de metadados (fotos e vídeos)
def abrir_limpar_metadados():
    mostrar_aviso("Limpador de Metadados aberto!", AMARELO, modo="limpa_meta")
    win = abrir_unica("meta", "Limpar Metadados (EXIF / GPS) - Zucchine", "440x250")
    if not win:
        return

    arqs_sel = []
    lbl_sel = rotulo(win, "Nenhuma foto ou vídeo selecionado.", "#e4e4e7", ("Segoe UI", 9, "bold"), anchor="w")
    lbl_sel.pack(fill="x", padx=14, pady=(12, 6))

    var_sub = tk.BooleanVar(value=False)
    tk.Checkbutton(
        win, text="Substituir arquivos originais (senão salva com _sem_meta)",
        variable=var_sub, bg=COR_FUNDO, fg="#a1a1aa", selectcolor=COR_BTN,
        activebackground=COR_FUNDO, activeforeground="#ffffff", font=("Segoe UI", 8),
    ).pack(anchor="w", padx=14, pady=(0, 8))

    lbl_prog = rotulo(
        win, "Remove GPS, modelo do aparelho, data e tags de fotos (.jpg/.png/.webp) e vídeos (.mp4/.mov/.mkv).",
        "#71717a", ("Segoe UI", 8, "italic"), wraplength=410, anchor="w", justify="left",
    )
    lbl_prog.pack(fill="x", padx=14, pady=(0, 12))

    def escolher():
        files = filedialog.askopenfilenames(
            parent=win,
            title="Escolha fotos ou vídeos para remover metadados",
            filetypes=[("Imagens e Vídeos", "*.jpg *.jpeg *.png *.webp *.bmp *.mp4 *.mov *.mkv *.mp3"), ("Todos", "*.*")],
        )
        if files:
            arqs_sel[:] = [Path(f) for f in files]
            lbl_sel.config(text=f"{len(arqs_sel)} arquivo(s) selecionado(s).")

    def limpar():
        if not arqs_sel:
            messagebox.showinfo("Arquivos", "Selecione pelo menos um arquivo.", parent=win)
            return
        btn_limpar_m.config(state=tk.DISABLED)
        lbl_prog.config(text="Removendo metadados...", fg=AMARELO)
        substituir = var_sub.get()

        def tarefa():
            ok_cnt = 0
            for src in list(arqs_sel):
                try:
                    suf = src.suffix.lower()
                    dst = src.with_name(f"{src.stem}_tmp_meta{suf}") if substituir else src.with_name(f"{src.stem}_sem_meta{suf}")
                    if suf in (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff", ".tif"):
                        import cv2
                        img = cv2.imread(str(src), cv2.IMREAD_UNCHANGED)
                        if img is None:
                            continue
                        if suf in (".jpg", ".jpeg"):
                            ok = cv2.imwrite(str(dst), img, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
                        else:
                            ok = cv2.imwrite(str(dst), img)
                        if not ok:
                            continue
                    else:
                        if cmd(ffmpeg_exe(), "-y", "-i", str(src), "-map_metadata", "-1", "-c", "copy", str(dst)).returncode != 0:
                            continue
                    if substituir and dst.exists():
                        shutil.move(str(dst), str(src))
                    ok_cnt += 1
                except Exception:
                    pass

            def fim():
                if win.winfo_exists():
                    btn_limpar_m.config(state=tk.NORMAL)
                    lbl_prog.config(text=f"Concluído: {ok_cnt}/{len(arqs_sel)} arquivo(s) limpo(s)!", fg=VERDE if ok_cnt else VERMELHO)
                if ok_cnt:
                    mostrar_aviso(f"Metadados removidos de {ok_cnt} arquivo(s)!", VERDE, modo="limpa_meta")

            janela.after(0, fim)

        threading.Thread(target=tarefa, daemon=True).start()

    f_btn = tk.Frame(win, bg=COR_FUNDO)
    f_btn.pack(fill="x", padx=14, pady=(0, 12))
    botao(f_btn, "Escolher Arquivos", escolher, "#38bdf8")
    btn_limpar_m = botao(f_btn, "Limpar Metadados", limpar, COR_FUNDO, "#f59e0b")


# ---------------------------------------------------------------- teste de som (L/R) e microfone
def abrir_testes_audio():
    mostrar_aviso("Teste de Som & Microfone aberto!", VERDE, modo="cantando")
    win = abrir_unica("audio_test", "Teste de Som & Microfone - Zucchine", "420x280")
    if not win:
        return

    rotulo(win, "1. Teste de Alto-Falante / Fone (Estéreo)", "#38bdf8", ("Segoe UI", 9, "bold"), anchor="w").pack(fill="x", padx=14, pady=(12, 6))

    def tocar_canal(canal):
        def _play():
            try:
                import soundcard as sc
                sr = 48000
                t = np.linspace(0, 0.55, int(sr * 0.55), False, dtype=np.float32)
                env = np.minimum(1.0, np.minimum(t * 25.0, (0.55 - t) * 25.0))
                tom = (0.35 * np.sin(2 * np.pi * 523.25 * t) * env).astype(np.float32)
                est = np.zeros((len(tom), 2), dtype=np.float32)
                if canal in ("L", "LR"):
                    est[:, 0] = tom
                if canal in ("R", "LR"):
                    est[:, 1] = tom
                sc.default_speaker().play(est, samplerate=sr)
            except Exception:
                pass

        threading.Thread(target=_play, daemon=True).start()

    f_som = tk.Frame(win, bg=COR_FUNDO)
    f_som.pack(fill="x", padx=14, pady=(0, 12))
    botao(f_som, "Esquerdo (L)", lambda: tocar_canal("L"), "#38bdf8")
    botao(f_som, "Ambos (L + R)", lambda: tocar_canal("LR"), VERDE)
    botao(f_som, "Direito (R)", lambda: tocar_canal("R"), "#38bdf8")

    tk.Frame(win, bg=COR_BORDA, height=1).pack(fill="x", padx=14, pady=(0, 10))
    rotulo(win, "2. Teste de Microfone em Tempo Real", AMARELO, ("Segoe UI", 9, "bold"), anchor="w").pack(fill="x", padx=14, pady=(0, 4))

    mics_disp = []
    try:
        _com_init()
        import soundcard as sc
        mics_disp = sc.all_microphones()
        mic_pad = sc.default_microphone()
    except Exception:
        mic_pad = None

    nomes_mics = [m.name for m in mics_disp] if mics_disp else ["Padrão do Windows"]
    var_mic_sel = tk.StringVar(value=mic_pad.name if mic_pad and mic_pad.name in nomes_mics else nomes_mics[0])
    cb_mic = ttk.Combobox(win, textvariable=var_mic_sel, values=nomes_mics, state="readonly", font=("Segoe UI", 8))
    cb_mic.pack(fill="x", padx=14, pady=(0, 6))
    win.geometry("420x315")

    cv_vu = tk.Canvas(win, width=390, height=22, bg="#111114", highlightthickness=1, highlightbackground=COR_BORDA)
    cv_vu.pack(padx=14, pady=(0, 6))
    barra_vu = cv_vu.create_rectangle(2, 2, 2, 20, fill=VERDE, outline="")

    lbl_mic_st = rotulo(win, "Aguardando microfone...", "#a1a1aa", ("Consolas", 8), anchor="w")
    lbl_mic_st.pack(fill="x", padx=14, pady=(0, 8))

    nivel_atual = [0.0]
    gravando_3s = [False]
    erro_mic = [None]

    def _mic_escolhido():
        import soundcard as sc
        nome_s = var_mic_sel.get()
        for m in sc.all_microphones():
            if m.name == nome_s:
                return m
        return sc.default_microphone()

    def loop_mic():
        _com_init()
        while win.winfo_exists():
            alvo_nome = var_mic_sel.get()
            usar_dshow = False
            try:
                import soundcard as sc
                mic_atual = _mic_escolhido()
                if not mic_atual:
                    usar_dshow = True
                else:
                    erro_mic[0] = None
                    ctx_m, rec, sr_m = _abrir_rec_compat(mic_atual)
                    try:
                        bloco_m = max(256, sr_m // 20)
                        while win.winfo_exists() and var_mic_sel.get() == alvo_nome:
                            d = rec.record(numframes=bloco_m)
                            pico = float(np.max(np.abs(d)))
                            nivel_atual[0] = min(1.0, pico * 2.8)
                    finally:
                        try:
                            ctx_m.__exit__(None, None, None)
                        except Exception:
                            pass
            except Exception:
                usar_dshow = True

            if usar_dshow and win.winfo_exists():
                nome_ds = _escolher_mic_dshow(alvo_nome)
                if not nome_ds:
                    erro_mic[0] = "Nenhum microfone DirectShow encontrado."
                    time.sleep(0.5)
                    continue
                erro_mic[0] = None
                p_m = None
                try:
                    p_m = subprocess.Popen(
                        [ffmpeg_exe(), "-hide_banner", "-loglevel", "error",
                         "-f", "dshow", "-audio_buffer_size", "50", "-i", f"audio={nome_ds}",
                         "-ar", "48000", "-ac", "1", "-f", "s16le", "-"],
                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW,
                    )
                    while win.winfo_exists() and var_mic_sel.get() == alvo_nome:
                        raw = p_m.stdout.read(4800)
                        if not raw or len(raw) < 2:
                            break
                        raw = raw[: len(raw) - (len(raw) % 2)]
                        arr = np.frombuffer(raw, dtype=np.int16)
                        pico = float(np.max(np.abs(arr))) / 32767.0
                        nivel_atual[0] = min(1.0, pico * 2.8)
                except Exception as e2:
                    erro_mic[0] = f"{type(e2).__name__}: {str(e2)[:48]}"
                    time.sleep(0.4)
                finally:
                    if p_m is not None:
                        try:
                            p_m.terminate()
                        except Exception:
                            pass

    def atualizar_vu():
        if not win.winfo_exists():
            return
        n = nivel_atual[0]
        larg = max(2, int(n * 386))
        cor_v = VERDE if n < 0.6 else (AMARELO if n < 0.85 else VERMELHO)
        cv_vu.coords(barra_vu, 2, 2, larg, 20)
        cv_vu.itemconfig(barra_vu, fill=cor_v)
        if not gravando_3s[0]:
            if erro_mic[0]:
                lbl_mic_st.config(text=f"Erro mic: {erro_mic[0]}", fg=VERMELHO)
            else:
                pct = int(n * 100)
                lbl_mic_st.config(
                    text=f"Nível do microfone: {pct}% " + ("(Captando som!)" if pct > 3 else "(Silêncio / Fale algo)"),
                    fg=VERDE if pct > 3 else "#a1a1aa",
                )
        win.after(60, atualizar_vu)

    def gravar_e_ouvir():
        if gravando_3s[0]:
            return
        gravando_3s[0] = True
        btn_rec3.config(state=tk.DISABLED)
        lbl_mic_st.config(text="Gravando 3 segundos... fale agora!", fg=AMARELO)

        def _rec():
            _com_init()
            tmp_w = None
            try:
                try:
                    import soundcard as sc
                    mic = _mic_escolhido()
                    ctx_r, rec, sr_r = _abrir_rec_compat(mic)
                    try:
                        audio = rec.record(numframes=sr_r * 3)
                    finally:
                        try:
                            ctx_r.__exit__(None, None, None)
                        except Exception:
                            pass
                    janela.after(0, lambda: win.winfo_exists() and lbl_mic_st.config(text="Reproduzindo gravação...", fg="#38bdf8"))
                    sc.default_speaker().play(estereo(audio), samplerate=sr_r)
                except Exception:
                    nome_ds = _escolher_mic_dshow(var_mic_sel.get())
                    if not nome_ds:
                        return
                    tmp_w = Path(tempfile.mkdtemp(prefix="zucchine_mic_")) / "teste.wav"
                    cmd(ffmpeg_exe(), "-y", "-f", "dshow", "-i", f"audio={nome_ds}",
                        "-t", "3", "-ar", "48000", "-ac", "2", str(tmp_w))
                    if tmp_w.exists():
                        janela.after(0, lambda: win.winfo_exists() and lbl_mic_st.config(text="Reproduzindo gravação...", fg="#38bdf8"))
                        import winsound
                        winsound.PlaySound(str(tmp_w), winsound.SND_FILENAME)
            except Exception:
                pass
            finally:
                if tmp_w and tmp_w.parent.exists():
                    shutil.rmtree(tmp_w.parent, ignore_errors=True)
                gravando_3s[0] = False
                if win.winfo_exists():
                    janela.after(0, lambda: btn_rec3.config(state=tk.NORMAL))

        threading.Thread(target=_rec, daemon=True).start()

    btn_rec3 = botao(win, "Gravar 3s e Ouvir Retorno", gravar_e_ouvir, "#ffffff", "#2563eb", side="top", padx=14)
    btn_rec3.pack_configure(pady=(0, 12))

    threading.Thread(target=loop_mic, daemon=True).start()
    atualizar_vu()


# ---------------------------------------------------------------- raio-x do PC (GPU, HDMI, USB e Espaço em Disco)
def classificar_gpu(nome):
    n = (nome or "").lower()
    if any(k in n for k in ("nvidia", "geforce", "rtx", "gtx", "quadro", "radeon rx", "radeon pro", "arc a", "arc b")):
        return "Dedicada"
    if any(k in n for k in ("uhd", "iris", "hd graphics", "vega", "radeon(tm) graphics", "microsoft basic")):
        return "Integrada"
    return "Não identificada"


def coletar_raiox_hardware():
    ps = r"""
$gpus = @(Get-CimInstance Win32_VideoController | Select-Object Name, CurrentHorizontalResolution, CurrentVerticalResolution, CurrentRefreshRate, AdapterRAM)
$conns = @()
try {
    $conns = @(Get-CimInstance -Namespace root\wmi -ClassName WmiMonitorConnectionParams -ErrorAction SilentlyContinue | Select-Object InstanceName, VideoOutputTechnology)
} catch {}
$discos = @()
try {
    $discos = @(Get-PhysicalDisk | Select-Object FriendlyName, MediaType, HealthStatus, @{N='GB';E={[math]::Round($_.Size/1GB, 0)}})
} catch {}
$rams = @()
try {
    $rams = @(Get-CimInstance Win32_PhysicalMemory -ErrorAction SilentlyContinue | Select-Object DeviceLocator, BankLabel, Manufacturer, Capacity, Speed, ConfiguredClockSpeed)
} catch {}
$usbs = @(Get-PnpDevice -PresentOnly -ErrorAction SilentlyContinue | Where-Object { $_.InstanceId -like 'USB*' -and $_.FriendlyName -notmatch 'Root Hub|Host Controller|Generic USB Hub' } | Select-Object FriendlyName, Status)
@{ gpus = $gpus; conns = $conns; discos = $discos; rams = $rams; usbs = $usbs } | ConvertTo-Json -Depth 4
"""
    res = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                         capture_output=True, text=True, timeout=10, creationflags=NO_WINDOW)
    if res.returncode != 0 or not res.stdout.strip():
        return {}
    return json.loads(res.stdout)


def nome_saida_video(codigo):
    mapa = {
        0: "VGA", 1: "S-Video", 2: "Composite", 3: "Component",
        4: "DVI", 5: "HDMI", 6: "LVDS (Tela Interna)",
        10: "DisplayPort (Externo)", 11: "DisplayPort (Interno / eDP)",
        15: "Miracast", -2147483648: "Tela Interna",
    }
    return mapa.get(codigo, f"Saída ({codigo})")


def abrir_raiox_pc():
    mostrar_aviso("Abrindo Raio-X do PC...", "#38bdf8", modo="raiox")
    win = abrir_unica("raiox", "Raio-X do PC & Espaço em Disco - Zucchine", "650x480")
    if not win:
        return

    nb = ttk.Notebook(win)
    nb.pack(fill="both", expand=True, padx=10, pady=10)

    tab_hw = tk.Frame(nb, bg=COR_FUNDO)
    tab_esp = tk.Frame(nb, bg=COR_FUNDO)
    nb.add(tab_hw, text=" Hardware / GPU / HDMI / USB ")
    nb.add(tab_esp, text=" O que consome espaço ")

    txt_hw = tk.Text(tab_hw, bg="#111114", fg="#f4f4f5", font=("Consolas", 8), relief="flat", bd=0, wrap="word")
    txt_hw.pack(fill="both", expand=True, padx=8, pady=8)

    def carregar_hw():
        txt_hw.delete("1.0", tk.END)
        txt_hw.insert(tk.END, "Lendo GPU, saídas de vídeo (HDMI/DP), discos e dispositivos USB...")

        def tarefa():
            try:
                dados = coletar_raiox_hardware()
            except Exception:
                dados = {}

            linhas = ["=== PLACAS DE VÍDEO (GPU) ==="]
            gpus = dados.get("gpus") or []
            if isinstance(gpus, dict):
                gpus = [gpus]
            for g in gpus:
                nome = g.get("Name") or "?"
                tipo = classificar_gpu(nome)
                res_txt = ""
                if g.get("CurrentHorizontalResolution") and g.get("CurrentVerticalResolution"):
                    hz = g.get("CurrentRefreshRate") or "?"
                    res_txt = f" | {g['CurrentHorizontalResolution']}x{g['CurrentVerticalResolution']} @ {hz}Hz"
                linhas.append(f"• {nome} [{tipo}]{res_txt}")

            linhas.append("\n=== SAÍDAS DE VÍDEO / MONITORES DETECTADOS ===")
            conns = dados.get("conns") or []
            if isinstance(conns, dict):
                conns = [conns]
            if conns:
                for i, c in enumerate(conns, 1):
                    linhas.append(f"• Monitor {i}: {nome_saida_video(c.get('VideoOutputTechnology'))}")
            else:
                linhas.append("• Nenhuma saída externa reportada pelo WMI.")

            linhas.append("\n=== DISCOS E SAÚDE ===")
            for part in psutil.disk_partitions(all=False):
                if "cdrom" in part.opts.lower():
                    continue
                try:
                    u = psutil.disk_usage(part.mountpoint)
                    linhas.append(f"• {part.mountpoint}  Livre: {u.free / 1024**3:.1f} GB / {u.total / 1024**3:.1f} GB ({u.percent:.0f}% usado)")
                except Exception:
                    pass
            discos = dados.get("discos") or []
            if isinstance(discos, dict):
                discos = [discos]
            for d in discos:
                linhas.append(f"  [{d.get('MediaType','?')}] {d.get('FriendlyName','?')} ({d.get('GB','?')} GB) -> Saúde: {d.get('HealthStatus','?')}")

            linhas.append("\n=== MEMÓRIA RAM (PENTES / SLOTS) ===")
            rams = dados.get("rams") or []
            if isinstance(rams, dict):
                rams = [rams]
            rams_validos = [r for r in rams if int(r.get("Capacity") or 0) > 0]
            if rams_validos:
                for i, r in enumerate(rams_validos, 1):
                    gb = int(r["Capacity"]) / (1024 ** 3)
                    vel = r.get("ConfiguredClockSpeed") or r.get("Speed")
                    slot = r.get("DeviceLocator") or r.get("BankLabel") or f"Slot {i}"
                    fab = (r.get("Manufacturer") or "").strip()
                    vel_txt = f" @ {vel} MHz" if vel else ""
                    fab_txt = f" ({fab})" if fab else ""
                    linhas.append(f"• {slot}: {gb:.0f} GB{vel_txt}{fab_txt}")
            else:
                linhas.append("• BIOS/WMI não reportou os pentes individuais.")

            linhas.append("\n=== DISPOSITIVOS USB CONECTADOS ===")
            usbs = dados.get("usbs") or []
            if isinstance(usbs, dict):
                usbs = [usbs]
            if usbs:
                for u in usbs:
                    st_u = "OK" if u.get("Status") == "OK" else f"ERRO ({u.get('Status')})"
                    linhas.append(f"• [{st_u}] {u.get('FriendlyName','?')}")
            else:
                linhas.append("• Nenhum dispositivo USB listado.")

            saida = "\n".join(linhas)

            def preencher():
                if win.winfo_exists():
                    txt_hw.delete("1.0", tk.END)
                    txt_hw.insert(tk.END, saida)

            janela.after(0, preencher)

        threading.Thread(target=tarefa, daemon=True).start()

    botao(tab_hw, "Atualizar Hardware", carregar_hw, "#38bdf8", side="bottom", expand=False, fill="x", padx=8).pack_configure(pady=(0, 8))
    carregar_hw()

    f_top_esp = tk.Frame(tab_esp, bg=COR_FUNDO)
    f_top_esp.pack(fill="x", padx=8, pady=8)

    opcoes_raiz = [str(Path.home())] + [p.mountpoint for p in psutil.disk_partitions(all=False) if "cdrom" not in p.opts.lower()]
    var_raiz = tk.StringVar(value=opcoes_raiz[0])
    ttk.Combobox(f_top_esp, textvariable=var_raiz, values=opcoes_raiz, state="readonly", width=26).pack(side="left", padx=(0, 6))

    txt_esp = tk.Text(tab_esp, bg="#111114", fg="#f4f4f5", font=("Consolas", 8), relief="flat", bd=0, wrap="none")
    txt_esp.pack(fill="both", expand=True, padx=8, pady=(0, 8))

    def escolher_pasta_esp():
        d = filedialog.askdirectory(parent=win, title="Escolha a pasta para analisar")
        if d:
            var_raiz.set(d)

    def analisar_espaco():
        alvo = Path(var_raiz.get())
        if not alvo.exists():
            return
        btn_analisar.config(state=tk.DISABLED)
        txt_esp.delete("1.0", tk.END)
        txt_esp.insert(tk.END, f"Analisando {alvo} (pode levar alguns segundos em discos grandes)...\n")

        def tarefa():
            pastas_tam = {}
            maiores_arqs = []

            def tam_recursivo(caminho):
                total = 0
                try:
                    with os.scandir(caminho) as it:
                        for entry in it:
                            try:
                                if entry.is_symlink():
                                    continue
                                if entry.is_file(follow_symlinks=False):
                                    sz = entry.stat(follow_symlinks=False).st_size
                                    total += sz
                                    if sz >= 50 * 1024 * 1024:
                                        maiores_arqs.append((sz, entry.path))
                                elif entry.is_dir(follow_symlinks=False):
                                    total += tam_recursivo(entry.path)
                            except OSError:
                                pass
                except OSError:
                    pass
                return total

            try:
                with os.scandir(alvo) as it:
                    for entry in it:
                        try:
                            if entry.is_symlink():
                                continue
                            if entry.is_dir(follow_symlinks=False):
                                pastas_tam[entry.name] = tam_recursivo(entry.path)
                            elif entry.is_file(follow_symlinks=False):
                                sz = entry.stat(follow_symlinks=False).st_size
                                pastas_tam[f"[Arq] {entry.name}"] = sz
                                if sz >= 50 * 1024 * 1024:
                                    maiores_arqs.append((sz, entry.path))
                        except OSError:
                            pass
            except OSError:
                pass

            top_pastas = sorted(pastas_tam.items(), key=lambda x: -x[1])[:15]
            maiores_arqs.sort(key=lambda x: -x[0])
            top_arqs = maiores_arqs[:15]

            linhas = [f"=== TOP 15 MAIORES PASTAS EM: {alvo} ==="]
            for nome, sz in top_pastas:
                linhas.append(f"{sz / 1024**3:7.2f} GB  |  {nome}")
            linhas.append("\n=== TOP 15 MAIORES ARQUIVOS (> 50 MB) ===")
            if top_arqs:
                for sz, cam in top_arqs:
                    linhas.append(f"{sz / 1024**3:7.2f} GB  |  {cam}")
            else:
                linhas.append("Nenhum arquivo acima de 50 MB encontrado.")

            saida = "\n".join(linhas)

            def preencher():
                if win.winfo_exists():
                    btn_analisar.config(state=tk.NORMAL)
                    txt_esp.delete("1.0", tk.END)
                    txt_esp.insert(tk.END, saida)

            janela.after(0, preencher)

        threading.Thread(target=tarefa, daemon=True).start()

    botao(f_top_esp, "Pasta...", escolher_pasta_esp, AMARELO, side="left", expand=False, fill="none", padx=(0, 6))
    btn_analisar = botao(f_top_esp, "Analisar Espaço Agora", analisar_espaco, "#ffffff", "#0284c7", side="left", expand=True, fill="x", padx=0)


# ---------------------------------------------------------------- scanner de erros do Windows & drivers
def ler_drivers_com_problema():
    ps = (
        "Get-PnpDevice | Where-Object { $_.Status -ne 'OK' -and $_.Present -eq $true } | "
        "Select-Object Class, FriendlyName, Status, Problem | ConvertTo-Json"
    )
    res = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                         capture_output=True, text=True, timeout=6, creationflags=NO_WINDOW)
    if res.returncode != 0 or not res.stdout.strip():
        return []
    dados = json.loads(res.stdout)
    return dados if isinstance(dados, list) else [dados]


def ler_erros_windows():
    ps = (
        "Get-WinEvent -FilterHashtable @{LogName='System','Application'; Level=1,2} -MaxEvents 20 -ErrorAction SilentlyContinue | "
        "Select-Object @{N='Hora';E={$_.TimeCreated.ToString('dd/MM HH:mm')}}, LogName, ProviderName, Id, "
        "@{N='Msg';E={($_.Message -replace '\\s+', ' ').Substring(0, [Math]::Min(120, $_.Message.Length))}} | ConvertTo-Json"
    )
    res = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                         capture_output=True, text=True, timeout=8, creationflags=NO_WINDOW)
    if res.returncode != 0 or not res.stdout.strip():
        return []
    dados = json.loads(res.stdout)
    return dados if isinstance(dados, list) else [dados]


def abrir_diagnostico():
    mostrar_aviso("Escaneando drivers e eventos...", VERDE)
    win = abrir_unica("diag", "Scanner de Erros & Drivers - Zucchine", "620x450")
    if not win:
        return

    lbl_drv = rotulo(win, "Verificando drivers...", AMARELO, ("Consolas", 8), justify="left", anchor="w")
    lbl_drv.pack(fill="x", padx=14, pady=(10, 6))

    tk.Frame(win, bg=COR_BORDA, height=1).pack(fill="x", padx=14, pady=(0, 6))
    rotulo(win, "Últimos 20 Erros / Críticos do Windows (System e Application):", anchor="w").pack(fill="x", padx=14)

    txt_ev = tk.Text(win, bg="#111114", fg="#f4f4f5", font=("Consolas", 8), relief="flat", bd=0, wrap="word")
    txt_ev.pack(fill="both", expand=True, padx=14, pady=(4, 8))

    def atualizar():
        lbl_drv.config(text="Escaneando drivers e Visualizador de Eventos...", fg=AMARELO)
        txt_ev.delete("1.0", tk.END)

        def tarefa():
            try:
                drvs = ler_drivers_com_problema()
            except Exception:
                drvs = []
            try:
                evs = ler_erros_windows()
            except Exception:
                evs = []

            def preencher():
                if not win.winfo_exists():
                    return
                if not drvs:
                    lbl_drv.config(text="✓ Drivers: Nenhum dispositivo com erro detectado no momento.", fg=VERDE)
                else:
                    linhas = [f"⚠ {len(drvs)} driver(s) com problema:"]
                    for d in drvs[:5]:
                        linhas.append(f"  - [{d.get('Class','?')}] {d.get('FriendlyName','?')} ({d.get('Status','?')})")
                    lbl_drv.config(text="\n".join(linhas), fg=VERMELHO)

                txt_ev.delete("1.0", tk.END)
                if not evs:
                    txt_ev.insert(tk.END, "Nenhum erro crítico recente encontrado nos logs System/Application.")
                else:
                    for e in evs:
                        txt_ev.insert(
                            tk.END,
                            f"[{e.get('Hora','')}] ({e.get('LogName','')}) {e.get('ProviderName','')} [ID {e.get('Id','')}]\n"
                            f"  {e.get('Msg','')}\n\n"
                        )

            janela.after(0, preencher)

        threading.Thread(target=tarefa, daemon=True).start()

    def copiar():
        conteudo = f"{lbl_drv.cget('text')}\n\n{txt_ev.get('1.0', tk.END)}"
        win.clipboard_clear()
        win.clipboard_append(conteudo)
        mostrar_aviso("Relatório de erros copiado!", VERDE, modo="limpeza")

    f = tk.Frame(win, bg=COR_FUNDO)
    f.pack(fill="x", padx=14, pady=(0, 12))
    botao(f, "Reescanear Agora", atualizar, "#38bdf8")
    botao(f, "Copiar Relatório", copiar, VERDE)
    atualizar()


# ---------------------------------------------------------------- gerenciador de atalhos personalizados
def carregar_atalhos():
    try:
        dados = json.loads(ARQ_ATALHOS.read_text(encoding="utf-8"))
        if isinstance(dados, dict):
            return {str(k): str(v).lower() for k, v in dados.items() if v}
    except Exception:
        pass
    return dict(ATALHOS_PADRAO)


def salvar_atalhos(atalhos):
    try:
        ARQ_ATALHOS.write_text(json.dumps(atalhos, indent=2, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


ATALHOS = carregar_atalhos()


def mapa_acoes():
    return {
        "Esconder / Mostrar": alternar_visibilidade,
        "Clipar 2m": acionar_clipe,
        "Replay: ON/OFF": alternar_buffer,
        "Mic: ON/OFF": alternar_mic,
        "Temp": limpar_temp,
        "Flush DNS": flush_dns,
        "Clipes": abrir_pasta_clipes,
        "Baixar Link": abrir_baixar,
        "Desligar Após": abrir_desligar,
        "Rede / LAN": abrir_rede,
        "Converter": abrir_conversor,
        "Testar Portas": abrir_testar_portas,
        "Erros & Drivers": abrir_diagnostico,
        "Reset Rede": reset_rede_completo,
        "Calc / %": abrir_calculadora,
        "Games": abrir_games,
        "Raio-X PC": abrir_raiox_pc,
        "Teste Som / Mic": abrir_testes_audio,
        "Limpar Meta": abrir_limpar_metadados,
        "Backup / Espelho": abrir_backup_espelho,
    }


def registrar_atalhos():
    try:
        keyboard.unhook_all_hotkeys()
    except Exception:
        pass
    acoes = mapa_acoes()
    for nome, combo in ATALHOS.items():
        fn = acoes.get(nome)
        if fn and combo:
            try:
                keyboard.add_hotkey(combo, lambda f=fn: janela.after(0, f))
            except Exception:
                pass


def abrir_atalhos():
    win = abrir_unica("atalhos", "Atalhos dos Botões - Zucchine", "430x400")
    if not win:
        return

    rotulo(win, "Atalhos Ativos (salvos em atalhos.json)", "#ffffff", ("Segoe UI", 10, "bold"), pady=8).pack()
    lista = tk.Listbox(win, bg="#111114", fg="#f4f4f5", selectbackground="#0284c7",
                       font=("Consolas", 9), relief="flat", bd=0)
    lista.pack(fill="both", expand=True, padx=14, pady=(0, 8))

    acoes = list(mapa_acoes().keys())
    teclas_1 = ["(Nenhuma)", "ctrl", "alt", "shift"] + [f"f{i}" for i in range(1, 13)] + list("abcdefghijklmnopqrstuvwxyz0123456789")
    teclas_2 = [f"f{i}" for i in range(1, 13)] + list("abcdefghijklmnopqrstuvwxyz0123456789") + ["space", "insert", "delete", "home", "end"]

    f_cfg = tk.Frame(win, bg=COR_FUNDO)
    f_cfg.pack(fill="x", padx=14, pady=(0, 8))

    rotulo(f_cfg, "Botão:", "#a1a1aa").grid(row=0, column=0, sticky="w", pady=3)
    var_acao = tk.StringVar(value=acoes[0])
    ttk.Combobox(f_cfg, textvariable=var_acao, values=acoes, state="readonly", width=22).grid(row=0, column=1, columnspan=2, sticky="ew", padx=(6, 0), pady=3)

    rotulo(f_cfg, "Teclas (até 2):", "#a1a1aa").grid(row=1, column=0, sticky="w", pady=3)
    var_t1 = tk.StringVar(value="ctrl")
    var_t2 = tk.StringVar(value="f1")
    ttk.Combobox(f_cfg, textvariable=var_t1, values=teclas_1, state="readonly", width=11).grid(row=1, column=1, sticky="ew", padx=(6, 3), pady=3)
    ttk.Combobox(f_cfg, textvariable=var_t2, values=teclas_2, state="readonly", width=11).grid(row=1, column=2, sticky="ew", padx=(3, 0), pady=3)
    f_cfg.columnconfigure(1, weight=1)
    f_cfg.columnconfigure(2, weight=1)

    def atualizar():
        lista.delete(0, tk.END)
        for nome, combo in sorted(ATALHOS.items()):
            lista.insert(tk.END, f"{nome:<22} ->  {combo}")

    def salvar():
        acao = var_acao.get()
        t1, t2 = var_t1.get().strip().lower(), var_t2.get().strip().lower()
        combo = t2 if t1 == "(nenhuma)" or t1 == t2 else f"{t1}+{t2}"
        for k, v in list(ATALHOS.items()):
            if v == combo and k != acao:
                del ATALHOS[k]
        ATALHOS[acao] = combo
        salvar_atalhos(ATALHOS)
        registrar_atalhos()
        atualizar()
        mostrar_aviso(f"Atalho salvo: {acao} ({combo})", "#38bdf8")

    def remover():
        sel = lista.curselection()
        if not sel:
            messagebox.showinfo("Seleção", "Selecione um atalho na lista.", parent=win)
            return
        nome = lista.get(sel[0]).split("->")[0].strip()
        if nome in ATALHOS:
            del ATALHOS[nome]
            salvar_atalhos(ATALHOS)
            registrar_atalhos()
            atualizar()
            mostrar_aviso(f"Atalho removido: {nome}", AMARELO)

    f_btn = tk.Frame(win, bg=COR_FUNDO)
    f_btn.pack(fill="x", padx=14, pady=(0, 12))
    botao(f_btn, "Salvar Atalho", salvar, "#ffffff", "#0284c7")
    botao(f_btn, "Remover Selecionado", remover, VERMELHO)
    atualizar()


# ---------------------------------------------------------------- minigames (Flappy Baymax & Defesa Hacker)
_recordes = {"flappy": 0, "defesa": 0}


def abrir_games():
    win = abrir_unica("games", "Minigames - Zucchine", "300x130")
    if not win:
        return
    rotulo(win, "Escolha um Minigame", "#ffffff", ("Segoe UI", 10, "bold"), pady=10).pack()
    f = tk.Frame(win, bg=COR_FUNDO)
    f.pack(fill="x", padx=14, pady=(4, 12))
    botao(f, "Flappy Baymax", lambda: (win.destroy(), abrir_flappy()), "#ffffff", "#2563eb")
    botao(f, "Defesa Hacker", lambda: (win.destroy(), abrir_defesa_hacker()), "#ffffff", "#9333ea")


def abrir_flappy():
    mostrar_aviso("Flappy Baymax iniciado!", AZUL, modo="clipe")
    win = abrir_unica("flappy", "Flappy Baymax - Zucchine", "340x450")
    if not win:
        return

    c = tk.Canvas(win, width=340, height=420, bg="#09090b", highlightthickness=0)
    c.pack(fill="both", expand=True)

    g = {"y": 200.0, "vy": 0.0, "canos": [], "pts": 0, "vivo": True, "tick": 0}

    def reiniciar(_=None):
        if not g["vivo"]:
            g.update({"y": 200.0, "vy": 0.0, "canos": [], "pts": 0, "vivo": True, "tick": 0})

    def pular(_=None):
        if g["vivo"]:
            g["vy"] = -6.2
        else:
            reiniciar()

    win.bind("<space>", pular)
    win.bind("<Up>", pular)
    c.bind("<Button-1>", pular)

    def loop():
        if not win.winfo_exists():
            return
        c.delete("all")
        if g["vivo"]:
            g["tick"] += 1
            g["vy"] += 0.42
            g["y"] += g["vy"]

            if g["tick"] % 48 == 1:
                topo = random.randint(60, 220)
                g["canos"].append([350, topo, False])

            novos = []
            for cano in g["canos"]:
                cano[0] -= 3.2
                x, topo, passou = cano
                if 62 < x + 36 and 86 > x:
                    if g["y"] - 10 < topo or g["y"] + 10 > topo + 115:
                        g["vivo"] = False
                if not passou and x + 36 < 68:
                    cano[2] = True
                    g["pts"] += 1
                    _recordes["flappy"] = max(_recordes["flappy"], g["pts"])
                if x > -40:
                    novos.append(cano)
            g["canos"] = novos

            if g["y"] < 12 or g["y"] > 408:
                g["vivo"] = False

        for x, topo, _ in g["canos"]:
            c.create_rectangle(x, 0, x + 36, topo, fill="#16a34a", outline="#4ade80")
            c.create_rectangle(x, topo + 115, x + 36, 420, fill="#16a34a", outline="#4ade80")

        by = g["y"]
        if g["vy"] < 0 and g["vivo"]:
            c.create_polygon(64, by + 8, 74, by + 8, 69, by + 20, fill="#f97316", outline="")
        c.create_oval(58, by - 11, 84, by + 11, fill="#f4f4f5", outline="#d4d4d8")
        c.create_oval(63, by - 4, 67, by, fill="#18181b", outline="")
        c.create_oval(75, by - 4, 79, by, fill="#18181b", outline="")
        c.create_line(65, by - 2, 77, by - 2, fill="#18181b", width=2)

        c.create_text(170, 24, text=f"Pontos: {g['pts']}   |   Recorde: {_recordes['flappy']}",
                      fill="#e4e4e7", font=("Consolas", 10, "bold"))
        if not g["vivo"]:
            c.create_text(170, 195, text="GAME OVER", fill=VERMELHO, font=("Consolas", 20, "bold"))
            c.create_text(170, 225, text="Aperte Espaço ou clique para reiniciar", fill="#a1a1aa", font=("Segoe UI", 9))

        win.after(22, loop)

    loop()


def abrir_defesa_hacker():
    mostrar_aviso("Defesa Hacker iniciada!", ROXO, modo="clipe")
    win = abrir_unica("defesa", "Defesa Hacker - Zucchine", "380x450")
    if not win:
        return

    c = tk.Canvas(win, width=380, height=420, bg="#09090b", highlightthickness=0)
    c.pack(fill="both", expand=True)

    g = {"px": 190, "tiros": [], "virus": [], "pts": 0, "vidas": 3, "dir": 1, "vivo": True, "teclas": set()}

    def criar_onda():
        g["virus"] = []
        for r in range(3):
            for col in range(6):
                g["virus"].append([45 + col * 50, 50 + r * 34])

    criar_onda()

    def key_down(e):
        k = e.keysym.lower()
        g["teclas"].add(k)
        if k == "space":
            if not g["vivo"]:
                g.update({"px": 190, "tiros": [], "pts": 0, "vidas": 3, "dir": 1, "vivo": True})
                criar_onda()
            elif len(g["tiros"]) < 4:
                g["tiros"].append([g["px"], 370])

    def key_up(e):
        g["teclas"].discard(e.keysym.lower())

    win.bind("<KeyPress>", key_down)
    win.bind("<KeyRelease>", key_up)

    def loop():
        if not win.winfo_exists():
            return
        c.delete("all")
        if g["vivo"]:
            if "left" in g["teclas"] or "a" in g["teclas"]:
                g["px"] = max(22, g["px"] - 6)
            if "right" in g["teclas"] or "d" in g["teclas"]:
                g["px"] = min(358, g["px"] + 6)

            g["tiros"] = [[x, y - 9] for x, y in g["tiros"] if y > 0]

            bater_borda = False
            for v in g["virus"]:
                v[0] += 1.6 * g["dir"]
                if v[0] > 355 or v[0] < 25:
                    bater_borda = True
            if bater_borda:
                g["dir"] *= -1
                for v in g["virus"]:
                    v[1] += 16

            vivos = []
            for vx, vy in g["virus"]:
                atingido = False
                for t in list(g["tiros"]):
                    if abs(t[0] - vx) < 15 and abs(t[1] - vy) < 12:
                        g["tiros"].remove(t)
                        atingido = True
                        g["pts"] += 10
                        _recordes["defesa"] = max(_recordes["defesa"], g["pts"])
                        break
                if not atingido:
                    if vy >= 365:
                        g["vidas"] -= 1
                        if g["vidas"] <= 0:
                            g["vivo"] = False
                    else:
                        vivos.append([vx, vy])
            g["virus"] = vivos

            if not g["virus"] and g["vivo"]:
                criar_onda()

        for tx, ty in g["tiros"]:
            c.create_rectangle(tx - 2, ty - 7, tx + 2, ty + 3, fill="#22d3ee", outline="")

        for vx, vy in g["virus"]:
            c.create_rectangle(vx - 10, vy - 7, vx + 10, vy + 7, fill="#dc2626", outline="#f87171")
            c.create_rectangle(vx - 6, vy - 3, vx - 2, vy + 1, fill="#fde047", outline="")
            c.create_rectangle(vx + 2, vy - 3, vx + 6, vy + 1, fill="#fde047", outline="")

        px_b = g["px"]
        c.create_oval(px_b - 15, 378, px_b + 15, 404, fill="#f4f4f5", outline="#d4d4d8")
        c.create_oval(px_b - 8, 386, px_b - 4, 390, fill="#18181b", outline="")
        c.create_oval(px_b + 4, 386, px_b + 8, 390, fill="#18181b", outline="")
        c.create_line(px_b - 6, 388, px_b + 6, 388, fill="#18181b", width=2)

        c.create_text(190, 20, text=f"Pts: {g['pts']}  |  Vidas: {g['vidas']}  |  Rec: {_recordes['defesa']}",
                      fill="#e4e4e7", font=("Consolas", 9, "bold"))
        if not g["vivo"]:
            c.create_text(190, 195, text="SISTEMA INFECTADO", fill=VERMELHO, font=("Consolas", 18, "bold"))
            c.create_text(190, 225, text="Aperte Espaço para reiniciar (A/D ou Setas)", fill="#a1a1aa", font=("Segoe UI", 9))

        win.after(22, loop)

    loop()


# ---------------------------------------------------------------- calculadora (regra de 3 e porcentagem)
def abrir_calculadora():
    mostrar_aviso("Calculadora aberta!", "#a78bfa", modo="clipe")
    win = abrir_unica("calc", "Regra de 3 & Porcentagem - Zucchine", "410x370")
    if not win:
        return

    def num(s):
        return float(s.strip().replace(",", "."))

    rotulo(win, "Regra de 3 Simples", "#38bdf8", ("Segoe UI", 10, "bold"), anchor="w").pack(fill="x", padx=14, pady=(10, 4))
    f3 = tk.Frame(win, bg=COR_FUNDO)
    f3.pack(fill="x", padx=14)

    def mk_entry(parent, w=9):
        e = tk.Entry(parent, width=w, bg=COR_BTN, fg="#ffffff", insertbackground="#ffffff",
                     font=("Consolas", 10), justify="center", relief="flat")
        return e

    r3_a = tk.Frame(f3, bg=COR_FUNDO)
    r3_a.pack(fill="x", pady=2)
    e_a = mk_entry(r3_a)
    e_a.pack(side="left")
    rotulo(r3_a, " está para ", "#a1a1aa").pack(side="left")
    e_b = mk_entry(r3_a)
    e_b.pack(side="left")

    r3_b = tk.Frame(f3, bg=COR_FUNDO)
    r3_b.pack(fill="x", pady=4)
    e_c = mk_entry(r3_b)
    e_c.pack(side="left")
    rotulo(r3_b, " está para ", "#a1a1aa").pack(side="left")
    lbl_x = rotulo(r3_b, "X = ?", VERDE, ("Consolas", 11, "bold"))
    lbl_x.pack(side="left", padx=6)

    var_inv = tk.BooleanVar(value=False)
    tk.Checkbutton(win, text="Inversamente proporcional", variable=var_inv, bg=COR_FUNDO, fg="#a1a1aa",
                   selectcolor=COR_BTN, activebackground=COR_FUNDO, activeforeground="#ffffff",
                   font=("Segoe UI", 8)).pack(anchor="w", padx=14)

    def calc_r3():
        try:
            a, b, c = num(e_a.get()), num(e_b.get()), num(e_c.get())
            if (c == 0 and var_inv.get()) or (a == 0 and not var_inv.get()):
                raise ZeroDivisionError
            x = (a * b) / c if var_inv.get() else (b * c) / a
            lbl_x.config(text=f"X = {x:.4g}", fg=VERDE)
        except Exception:
            lbl_x.config(text="Valores inválidos", fg=VERMELHO)

    botao(win, "Calcular Regra de 3", calc_r3, "#ffffff", "#0284c7", side="top", padx=14).pack_configure(pady=(4, 10))
    tk.Frame(win, bg=COR_BORDA, height=1).pack(fill="x", padx=14, pady=(0, 8))

    rotulo(win, "Porcentagem Rápida", AMARELO, ("Segoe UI", 10, "bold"), anchor="w").pack(fill="x", padx=14, pady=(0, 4))
    fp1 = tk.Frame(win, bg=COR_FUNDO)
    fp1.pack(fill="x", padx=14, pady=2)
    e_p = mk_entry(fp1, 7)
    e_p.pack(side="left")
    rotulo(fp1, " %  de ", "#a1a1aa").pack(side="left")
    e_v = mk_entry(fp1, 10)
    e_v.pack(side="left")

    lbl_p_res = rotulo(win, "Resultado: --", "#e4e4e7", ("Consolas", 9, "bold"), justify="left", anchor="w")
    lbl_p_res.pack(fill="x", padx=14, pady=(6, 6))

    def calc_pct():
        try:
            p_val, v_val = num(e_p.get()), num(e_v.get())
            parte = (p_val / 100.0) * v_val
            mais = v_val + parte
            menos = v_val - parte
            prop = (p_val / v_val * 100.0) if v_val != 0 else 0.0
            lbl_p_res.config(
                text=(
                    f"{p_val:g}% de {v_val:g} = {parte:.4g}\n"
                    f"+{p_val:g}%: {mais:.4g}   |   -{p_val:g}%: {menos:.4g}\n"
                    f"({p_val:g} representa {prop:.2f}% de {v_val:g})"
                ),
                fg=VERDE,
            )
        except Exception:
            lbl_p_res.config(text="Digite números válidos nos dois campos.", fg=VERMELHO)

    botao(win, "Calcular Porcentagem", calc_pct, COR_FUNDO, "#f59e0b", side="top", padx=14).pack_configure(pady=(2, 12))


# ---------------------------------------------------------------- testador de portas TCP & reset de rede
def abrir_testar_portas():
    mostrar_aviso("Testador de portas pronto!", "#22d3ee")
    win = abrir_unica("portas", "Testador de Portas TCP - Zucchine", "440x360")
    if not win:
        return

    fh = tk.Frame(win, bg=COR_FUNDO)
    fh.pack(fill="x", padx=14, pady=(12, 6))
    rotulo(fh, "IP ou Domínio:", "#a1a1aa").pack(side="left", padx=(0, 8))
    ent_host = tk.Entry(fh, bg=COR_BTN, fg="#ffffff", insertbackground="#ffffff", font=("Consolas", 9), relief="flat")
    ent_host.pack(side="left", fill="x", expand=True, ipady=4)
    ent_host.insert(0, "127.0.0.1")

    fp = tk.Frame(win, bg=COR_FUNDO)
    fp.pack(fill="x", padx=14, pady=(0, 8))
    rotulo(fp, "Portas (vírgula):", "#a1a1aa").pack(side="left", padx=(0, 8))
    ent_portas = tk.Entry(fp, bg=COR_BTN, fg="#ffffff", insertbackground="#ffffff", font=("Consolas", 9), relief="flat")
    ent_portas.pack(side="left", fill="x", expand=True, ipady=4)
    ent_portas.insert(0, "21, 22, 80, 443, 445, 3389, 5432, 8080, 9100")

    lista = tk.Listbox(win, bg="#111114", fg="#f4f4f5", selectbackground="#0284c7",
                       font=("Consolas", 9), relief="flat", bd=0)
    lista.pack(fill="both", expand=True, padx=14, pady=(0, 8))

    def testar():
        host = ent_host.get().strip()
        raw_p = ent_portas.get().strip()
        if not host or not raw_p:
            messagebox.showinfo("Dados", "Informe o IP/domínio e as portas.", parent=win)
            return
        portas = []
        for item in raw_p.replace(";", ",").split(","):
            item = item.strip()
            if item.isdigit() and 1 <= int(item) <= 65535:
                portas.append(int(item))
        if not portas:
            messagebox.showerror("Portas", "Nenhuma porta válida encontrada.", parent=win)
            return

        btn_testar.config(state=tk.DISABLED)
        lista.delete(0, tk.END)
        lista.insert(tk.END, f"Testando {len(portas)} porta(s) em {host}...")

        def checar(pt):
            t0 = time.perf_counter()
            try:
                with socket.create_connection((host, pt), timeout=1.2):
                    ms = int((time.perf_counter() - t0) * 1000)
                    return (pt, True, ms)
            except OSError:
                return (pt, False, 0)

        def tarefa():
            with concurrent.futures.ThreadPoolExecutor(max_workers=16) as ex:
                res = list(ex.map(checar, portas))

            def atualizar():
                if not win.winfo_exists():
                    return
                btn_testar.config(state=tk.NORMAL)
                lista.delete(0, tk.END)
                for pt, ok, ms in res:
                    status = f"ABERTA ({ms} ms)" if ok else "FECHADA"
                    lista.insert(tk.END, f"Porta {pt:<5}  ->  {status}")
                    if ok:
                        lista.itemconfig(tk.END, fg=VERDE)
                    else:
                        lista.itemconfig(tk.END, fg="#71717a")

            janela.after(0, atualizar)

        threading.Thread(target=tarefa, daemon=True).start()

    btn_testar = botao(win, "Testar Portas Agora", testar, "#ffffff", "#0284c7", side="top", padx=14)
    btn_testar.pack_configure(pady=(0, 12))


def reset_rede_completo():
    if not messagebox.askyesno(
        "Reset de Rede",
        "Isso vai renovar o IP (release/renew), limpar DNS e limpar cache ARP.\nA conexão pode cair por alguns segundos. Continuar?",
        parent=janela,
    ):
        return
    st.giro_ate = time.time() + 3.0
    mostrar_aviso("Resetando rede (IP/DNS/ARP)...", "#22d3ee")

    def tarefa():
        cmd("ipconfig", "/release")
        cmd("ipconfig", "/renew")
        cmd("ipconfig", "/flushdns")
        cmd("arp", "-d", "*")
        janela.after(0, lambda: mostrar_aviso("Reset de rede concluído!", VERDE, modo="limpeza"))

    threading.Thread(target=tarefa, daemon=True).start()


# ---------------------------------------------------------------- visualizador de rede (IP, Gateway, DNS, LAN)
def info_rede_local():
    dados = {"adaptador": "-", "ip_local": "-", "mascara": None, "gateway": "-", "dns": "-", "ip_publico": "Buscando..."}
    try:
        ps = (
            "Get-NetIPConfiguration | Where-Object {$_.IPv4DefaultGateway -ne $null} | "
            "Select-Object -First 1 InterfaceAlias, "
            "@{N='IPv4';E={($_.IPv4Address | Select-Object -First 1).IPAddress}}, "
            "@{N='Prefix';E={($_.IPv4Address | Select-Object -First 1).PrefixLength}}, "
            "@{N='GW';E={($_.IPv4DefaultGateway | Select-Object -First 1).NextHop}}, "
            "@{N='DNS';E={($_.DNSServer | Where-Object {$_.AddressFamily -eq 2} | "
            "Select-Object -ExpandProperty ServerAddresses) -join ', '}} | ConvertTo-Json"
        )
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            capture_output=True, text=True, timeout=4, creationflags=NO_WINDOW,
        )
        if res.returncode == 0 and res.stdout.strip():
            j = json.loads(res.stdout)
            dados["adaptador"] = j.get("InterfaceAlias") or "-"
            dados["ip_local"] = j.get("IPv4") or "-"
            dados["mascara"] = j.get("Prefix")
            dados["gateway"] = j.get("GW") or "-"
            dados["dns"] = j.get("DNS") or "-"
    except Exception:
        pass

    if dados["ip_local"] == "-":
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(("8.8.8.8", 80))
                dados["ip_local"] = s.getsockname()[0]
        except Exception:
            pass
    return dados


def fabricante_mac(mac):
    m = mac.upper().replace("-", ":")
    return OUI_FABRICANTES.get(m[:8], "Desconhecido")


def escanear_lan(ip_local, prefixo=24):
    if ip_local and ip_local != "-":
        try:
            rede = ipaddress.IPv4Network(f"{ip_local}/{prefixo or 24}", strict=False)
            alvos = [str(h) for h in list(rede.hosts())[:254]]
            with concurrent.futures.ThreadPoolExecutor(max_workers=40) as ex:
                list(ex.map(lambda ip: cmd("ping", "-n", "1", "-w", "220", ip), alvos))
        except Exception:
            pass

    dispositivos = []
    try:
        res = subprocess.run(["arp", "-a"], capture_output=True, text=True, timeout=4, creationflags=NO_WINDOW)
        for linha in res.stdout.splitlines():
            m = re.search(r"(\d+\.\d+\.\d+\.\d+)\s+([0-9a-fA-F\-]{17})\s+(\S+)", linha)
            if not m:
                continue
            ip, mac, tipo = m.group(1), m.group(2).upper().replace("-", ":"), m.group(3)
            if ip.startswith(("224.", "239.", "255.")) or ip.endswith(".255") or mac == "FF:FF:FF:FF:FF:FF":
                continue
            dispositivos.append([ip, mac, fabricante_mac(mac), tipo])
    except Exception:
        pass

    def resolver_nome(item):
        try:
            nome = socket.gethostbyaddr(item[0])[0]
        except Exception:
            nome = "-"
        return (item[0], item[1], item[2], nome)

    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as ex:
        saida = list(ex.map(resolver_nome, dispositivos))
    saida.sort(key=lambda x: tuple(int(p) for p in x[0].split(".")))
    return saida


PORTAS_LAN_PADRAO = (
    20, 21, 22, 23, 25, 53, 80, 81, 110, 135, 139, 143, 443, 445, 465,
    554, 587, 631, 993, 995, 1433, 1521, 1883, 3000, 3306, 3389, 5000,
    5060, 5432, 5900, 6379, 8000, 8080, 8443, 8888, 9000, 9090, 9100, 27017,
)


def _portas_abertas_ip(ip, portas=PORTAS_LAN_PADRAO):
    abertas = []
    for p in portas:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.settimeout(0.22)
                if s.connect_ex((ip, p)) == 0:
                    abertas.append(str(p))
        except OSError:
            pass
    return abertas


def abrir_rede():
    mostrar_aviso("Investigando rede com a lupa...", "#22d3ee")
    win = abrir_unica("rede", "Visualizador de Rede & LAN - Zucchine", "740x470")
    if not win:
        return

    lbl_cfg = rotulo(win, "Carregando IP, Gateway e DNS...", "#38bdf8", ("Consolas", 9), justify="left", anchor="w")
    lbl_cfg.pack(fill="x", padx=14, pady=(10, 6))

    tk.Frame(win, bg=COR_BORDA, height=1).pack(fill="x", padx=14, pady=(0, 6))

    topo_lan = tk.Frame(win, bg=COR_FUNDO)
    topo_lan.pack(fill="x", padx=14)
    rotulo(topo_lan, "Dispositivos na LAN (IP • MAC • Fabricante • Hostname • Portas Abertas):", anchor="w").pack(side="left")
    var_portas = tk.BooleanVar(value=True)
    tk.Checkbutton(
        topo_lan, text="Checar portas abertas", variable=var_portas,
        bg=COR_FUNDO, fg="#a1a1aa", selectcolor="#18181b",
        activebackground=COR_FUNDO, activeforeground="#ffffff", font=("Segoe UI", 8),
    ).pack(side="right")

    frame_lista = tk.Frame(win, bg=COR_FUNDO)
    frame_lista.pack(fill="both", expand=True, padx=14, pady=(4, 8))
    sb_x = tk.Scrollbar(frame_lista, orient="horizontal")
    sb_x.pack(side="bottom", fill="x")
    lista = tk.Listbox(frame_lista, bg="#111114", fg="#f4f4f5", selectbackground="#0284c7",
                       font=("Consolas", 8), relief="flat", bd=0, exportselection=False, xscrollcommand=sb_x.set)
    lista.pack(fill="both", expand=True)
    sb_x.config(command=lista.xview)

    lbl_info = rotulo(win, "Pronto.", "#71717a", ("Segoe UI", 8, "italic"), anchor="w")
    lbl_info.pack(fill="x", padx=14, pady=(0, 6))

    def carregar(escanear=False):
        checar_p = var_portas.get()
        msg_st = "Escaneando sub-rede" if escanear else "Lendo tabela ARP"
        if checar_p:
            msg_st += " e testando portas abertas..."
        else:
            msg_st += "..."
        lbl_info.config(text=msg_st, fg=AMARELO)

        def tarefa():
            info = info_rede_local()
            try:
                pub = urllib.request.urlopen("https://api.ipify.org", timeout=3).read().decode("utf-8").strip()
            except Exception:
                pub = "Indisponível"
            info["ip_publico"] = pub

            devs = escanear_lan(info["ip_local"] if escanear else None, info.get("mascara")) if escanear else escanear_lan(None)
            portas_mapa = {}
            if checar_p and devs:
                with concurrent.futures.ThreadPoolExecutor(max_workers=24) as ex:
                    futs = {ex.submit(_portas_abertas_ip, d[0]): d[0] for d in devs}
                    for fut, ip_d in futs.items():
                        try:
                            portas_mapa[ip_d] = fut.result()
                        except Exception:
                            portas_mapa[ip_d] = []

            def atualizar_ui():
                if not win.winfo_exists():
                    return
                txt = (
                    f"Adaptador : {info['adaptador']}\n"
                    f"IP Local  : {info['ip_local']}   |   IP Público: {info['ip_publico']}\n"
                    f"Gateway   : {info['gateway']}\n"
                    f"DNS       : {info['dns']}"
                )
                lbl_cfg.config(text=txt)
                lista.delete(0, tk.END)
                for ip, mac, fab, host in devs:
                    base = f"{ip:<15}  {mac}  {fab:<15}  {host:<18}"
                    if checar_p:
                        ab = portas_mapa.get(ip, [])
                        p_txt = f"Portas: {', '.join(ab)}" if ab else "Portas: -"
                        lista.insert(tk.END, f"{base}  {p_txt}")
                    else:
                        lista.insert(tk.END, base)
                if not devs:
                    lista.insert(tk.END, "Nenhum dispositivo no cache ARP. Clique em 'Escanear LAN'.")
                lbl_info.config(text=f"{len(devs)} dispositivo(s) encontrado(s).", fg=VERDE)

            janela.after(0, atualizar_ui)

        threading.Thread(target=tarefa, daemon=True).start()

    def copiar():
        sel = lista.curselection()
        if sel:
            win.clipboard_clear()
            win.clipboard_append(lista.get(sel[0]))
            lbl_info.config(text="Linha copiada para a área de transferência!", fg=VERDE)

    def abrir_pasta_rede():
        sel = lista.curselection()
        if not sel:
            lbl_info.config(text="Selecione um IP da lista primeiro.", fg=AMARELO)
            return
        m = re.match(r"(\d+\.\d+\.\d+\.\d+)", lista.get(sel[0]))
        if m:
            ip_sel = m.group(1)
            try:
                subprocess.Popen(["explorer.exe", f"\\\\{ip_sel}"], creationflags=NO_WINDOW)
                lbl_info.config(text=f"Abrindo \\\\{ip_sel} no Explorador...", fg=VERDE)
            except OSError:
                lbl_info.config(text="Não foi possível abrir o compartilhamento desse IP.", fg=VERMELHO)

    def abrir_rdp_rede():
        sel = lista.curselection()
        if not sel:
            lbl_info.config(text="Selecione um IP da lista primeiro.", fg=AMARELO)
            return
        linha = lista.get(sel[0])
        m = re.match(r"(\d+\.\d+\.\d+\.\d+)", linha)
        if m:
            ip_sel = m.group(1)
            subprocess.Popen(["mstsc", f"/v:{ip_sel}"], creationflags=NO_WINDOW)
            lbl_info.config(text=f"Abrindo Área de Trabalho Remota para {ip_sel}...", fg="#a78bfa")

    def varrer_todas_portas_ip():
        sel = lista.curselection()
        if not sel:
            lbl_info.config(text="Selecione um IP da lista primeiro para varrer 1-65535.", fg=AMARELO)
            return
        idx = sel[0]
        linha = lista.get(idx)
        m = re.match(r"(\d+\.\d+\.\d+\.\d+)", linha)
        if not m:
            return
        ip_sel = m.group(1)
        lbl_info.config(text=f"Varrendo todas as 65.535 portas em {ip_sel}...", fg=AMARELO)

        def _scan_full():
            abertas = []
            lock_p = threading.Lock()
            lote = 512

            def _testar_lote(inicio, fim):
                achadas = []
                for p in range(inicio, fim):
                    if not win.winfo_exists():
                        return
                    try:
                        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                            s.settimeout(0.15)
                            if s.connect_ex((ip_sel, p)) == 0:
                                achadas.append(p)
                    except OSError:
                        pass
                if achadas:
                    with lock_p:
                        abertas.extend(achadas)

            blocos = [(i, min(i + lote, 65536)) for i in range(1, 65536, lote)]
            feitos = 0
            with concurrent.futures.ThreadPoolExecutor(max_workers=128) as ex:
                futs = [ex.submit(_testar_lote, a, b) for a, b in blocos]
                for fut in concurrent.futures.as_completed(futs):
                    feitos += 1
                    if not win.winfo_exists():
                        return
                    if feitos % 8 == 0 or feitos == len(blocos):
                        pct = int((feitos / len(blocos)) * 100)
                        janela.after(0, lambda pc=pct, ab=sorted(abertas): win.winfo_exists() and lbl_info.config(
                            text=f"Varrendo {ip_sel} ({pc}%) | Abertas: {', '.join(map(str, ab)) or 'nenhuma ainda'}",
                            fg=AMARELO,
                        ))

            ab_ord = sorted(abertas)
            p_txt = f"Portas: {', '.join(map(str, ab_ord))}" if ab_ord else "Portas: -"
            base = re.sub(r"\s+Portas:.*$", "", linha)
            nova_linha = f"{base}  {p_txt}"

            def _fim():
                if not win.winfo_exists():
                    return
                if idx < lista.size() and lista.get(idx).startswith(ip_sel):
                    lista.delete(idx)
                    lista.insert(idx, nova_linha)
                    lista.selection_set(idx)
                lbl_info.config(text=f"{ip_sel}: {len(ab_ord)} porta(s) aberta(s) de 1-65535.", fg=VERDE)

            janela.after(0, _fim)

        threading.Thread(target=_scan_full, daemon=True).start()

    f = tk.Frame(win, bg=COR_FUNDO)
    f.pack(fill="x", padx=14, pady=(0, 12))
    botao(f, "Atualizar ARP", lambda: carregar(False), "#38bdf8")
    botao(f, "Escanear LAN", lambda: carregar(True), "#ffffff", "#0284c7")
    botao(f, "Todas Portas (IP)", varrer_todas_portas_ip, "#f97316")
    botao(f, "Copiar Linha", copiar, VERDE)
    botao(f, "Abrir \\IP", abrir_pasta_rede, AMARELO)
    botao(f, "Conectar RDP", abrir_rdp_rede, "#a78bfa")
    carregar(False)


# ---------------------------------------------------------------- desligamento programado
def disparar_desligamento():
    if st.shut_feito:
        return
    st.shut_feito, st.shut_modo = True, None
    cmd("shutdown", "/s", "/t", "30")
    mostrar_aviso("Desligando PC em 30s! (Cancele se precisar)", VERMELHO, modo="sono", dur=10.0)


def cancelar_desligamento():
    st.shut_modo = st.shut_arquivo = st.shut_alvo = None
    st.rede_parada, st.viu_trafego, st.shut_feito = 0.0, False, False
    cmd("shutdown", "/a")
    mostrar_aviso("Desligamento cancelado.", VERDE, modo="limpeza")


def downloads_ativos():
    achados = []
    for pasta in (Path.home() / "Downloads", Path.home() / "OneDrive/Downloads"):
        if pasta.exists():
            for a in pasta.iterdir():
                try:
                    if a.suffix.lower() in (".crdownload", ".part", ".tmp") and a.is_file():
                        achados.append((a, a.stat().st_size / 1048576))
                except OSError:
                    pass
    return achados


def abrir_desligar():
    mostrar_aviso("Painel de desligamento aberto.", AZUL, modo="sono")
    win = abrir_unica("dl", "Downloads e Desligamento - Zucchine", "420x390")
    if not win:
        return
    lbl_net = rotulo(win, "", "#38bdf8", ("Consolas", 9, "bold"), pady=8)
    lbl_net.pack()
    rotulo(win, "Downloads em andamento (pasta Downloads):", anchor="w").pack(fill="x", padx=14)
    lista = tk.Listbox(win, bg="#111114", fg="#f4f4f5", selectbackground="#2563eb",
                       font=("Consolas", 9), relief="flat", bd=0, height=7)
    lista.pack(fill="both", expand=True, padx=14, pady=(4, 8))
    caminhos = []
    lbl_ag = rotulo(win, "Nenhum desligamento agendado.", "#71717a", ("Segoe UI", 8, "italic"))

    def texto_ag(txt=None, fg=AMARELO):
        lbl_ag.config(text=txt or "Nenhum desligamento agendado.", fg=fg if txt else "#71717a")

    def atualizar():
        if not win.winfo_exists():
            return
        lbl_net.config(text=f"Download na rede agora: {st.kbps:.0f} KB/s")
        ativos = downloads_ativos()
        anterior = lista.curselection()
        lista.delete(0, tk.END)
        caminhos.clear()
        for a, mb in ativos:
            caminhos.append(a)
            lista.insert(tk.END, f"{a.name[:34]} ({mb:.1f} MB)")
        if not ativos:
            lista.insert(tk.END, "Nenhum .crdownload/.part na pasta Downloads.")
        elif anterior and anterior[0] < len(ativos):
            lista.selection_set(anterior[0])
        win.after(3000, atualizar)

    def apos_arquivo():
        s = lista.curselection()
        if not s or not caminhos:
            messagebox.showinfo("Seleção", "Selecione um download ativo na lista.", parent=win)
            return
        st.shut_arquivo, st.shut_modo, st.shut_feito = caminhos[s[0]], "arquivo", False
        texto_ag(f"Ativo: desligar após '{st.shut_arquivo.name[:24]}'")
        mostrar_aviso(f"Desligar após {st.shut_arquivo.name[:20]}.", AZUL, modo="sono")

    def apos_rede():
        st.shut_modo, st.rede_parada, st.viu_trafego, st.shut_feito = "rede", 0.0, False, False
        texto_ag("Ativo: desligar quando rede parar (30s < 150 KB/s)")
        mostrar_aviso("Aguardando download na rede terminar.", AZUL, modo="sono")

    f = tk.Frame(win, bg=COR_FUNDO)
    f.pack(fill="x", padx=14, pady=(0, 8))
    botao(f, "Desligar após selecionado", apos_arquivo, "#ffffff", "#2563eb")
    botao(f, "Quando rede zerar (Steam/Geral)", apos_rede, "#38bdf8")

    tk.Frame(win, bg=COR_BORDA, height=1).pack(fill="x", padx=14, pady=(2, 8))
    fh = tk.Frame(win, bg=COR_FUNDO)
    fh.pack(fill="x", padx=14, pady=(0, 8))
    rotulo(fh, "Ou desligar no horário (HH:MM):").pack(side="left")
    entrada = tk.Entry(fh, width=7, bg=COR_BTN, fg="#ffffff", insertbackground="#ffffff",
                       font=("Consolas", 10, "bold"), justify="center", relief="flat")
    entrada.pack(side="left", padx=8, ipady=3)
    entrada.insert(0, (datetime.now() + timedelta(hours=1)).strftime("%H:%M"))

    def agendar():
        try:
            h = datetime.strptime(entrada.get().strip(), "%H:%M")
        except ValueError:
            messagebox.showerror("Horário inválido", "Digite no formato HH:MM (ex: 02:30).", parent=win)
            return
        alvo = datetime.now().replace(hour=h.hour, minute=h.minute, second=0, microsecond=0)
        if alvo <= datetime.now():
            alvo += timedelta(days=1)
        st.shut_alvo, st.shut_modo, st.shut_feito = alvo, "horario", False
        texto_ag(f"Ativo: desligar às {alvo:%H:%M}")
        mostrar_aviso(f"PC será desligado às {alvo:%H:%M}.", AZUL, modo="sono")

    botao(fh, "Agendar Horário", agendar, AMARELO, side="right", expand=False, fill="none", padx=0)
    lbl_ag.pack(pady=(0, 6))
    botao(win, "Cancelar Desligamento", lambda: (cancelar_desligamento(), texto_ag()),
          "#ffffff", "#dc2626", side="top", padx=14).pack_configure(pady=(0, 12))
    atualizar()


# ---------------------------------------------------------------- baixar áudio / vídeo
def abrir_baixar():
    mostrar_aviso("Downloader pronto!", AMARELO, modo="download")
    win = abrir_unica("baixar", "Baixar Áudio / Vídeo - Zucchine", "410x210")
    if not win:
        return
    rotulo(win, "Cole o link do vídeo:", "#e4e4e7", ("Segoe UI", 9, "bold"), anchor="w").pack(fill="x", padx=14, pady=(12, 4))
    url = tk.Entry(win, bg=COR_BTN, fg="#ffffff", insertbackground="#ffffff", font=("Segoe UI", 9), relief="flat")
    url.pack(fill="x", padx=14, pady=(0, 10), ipady=6)
    lbl = rotulo(win, "Pronto para baixar em Vídeos\\Zucchine_Downloads.", font=("Segoe UI", 8, "italic"), wraplength=380)
    lbl.pack(padx=14, pady=(0, 10))

    def baixar(audio):
        link = url.get().strip()
        if not link:
            messagebox.showinfo("Link vazio", "Cole um link primeiro.", parent=win)
            return
        PASTA_MIDIAS.mkdir(parents=True, exist_ok=True)
        b_audio.config(state=tk.DISABLED)
        b_video.config(state=tk.DISABLED)
        lbl.config(text="Baixando... aguarde.", fg=AMARELO)
        mostrar_aviso("Baixando mídia...", AMARELO, modo="download", dur=6.0)

        def tarefa():
            try:
                import yt_dlp
                opts = {"outtmpl": str(PASTA_MIDIAS / "%(title)s.%(ext)s"), "ffmpeg_location": ffmpeg_exe(),
                        "noplaylist": True, "quiet": True}
                if audio:
                    opts.update(format="bestaudio/best", postprocessors=[
                        {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}])
                else:
                    opts["format"] = "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b"
                with yt_dlp.YoutubeDL(opts) as ydl:
                    ydl.download([link])
                res = (True, "Download concluído!")
            except Exception as e:
                res = (False, f"Erro: {str(e)[:200]}")
            janela.after(0, fim, *res)

        def fim(ok, msg):
            if win.winfo_exists():
                b_audio.config(state=tk.NORMAL)
                b_video.config(state=tk.NORMAL)
                lbl.config(text=msg, fg=VERDE if ok else VERMELHO)
            if ok:
                mostrar_aviso("Mídia baixada com sucesso!", "#f59e0b", modo="download")

        threading.Thread(target=tarefa, daemon=True).start()

    f = tk.Frame(win, bg=COR_FUNDO)
    f.pack(fill="x", padx=14, pady=(0, 12))
    b_audio = botao(f, "Baixar Só Áudio (.mp3)", lambda: baixar(True), COR_FUNDO, "#f59e0b")
    b_video = botao(f, "Baixar Vídeo (.mp4)", lambda: baixar(False), "#ffffff", "#2563eb")
    botao(f, "Abrir Pasta", abrir_pasta_midias, expand=False, fill="none", padx=(3, 0))


def abrir_pasta_midias():
    PASTA_MIDIAS.mkdir(parents=True, exist_ok=True)
    os.startfile(PASTA_MIDIAS)


def abrir_pasta_clipes():
    PASTA_VIDEOS.mkdir(parents=True, exist_ok=True)
    os.startfile(PASTA_VIDEOS)
    mostrar_aviso("Abrindo pasta de clipes!", "#ec4899", modo="clipe")


# ---------------------------------------------------------------- manutenção segura
def _apagar_dir_scandir(caminho):
    removidos = livres = 0
    try:
        with os.scandir(caminho) as it:
            for ent in it:
                try:
                    if ent.is_dir(follow_symlinks=False):
                        r, l = _apagar_dir_scandir(ent.path)
                        removidos += r
                        livres += l
                    else:
                        tam = ent.stat(follow_symlinks=False).st_size
                        os.unlink(ent.path)
                        removidos += 1
                        livres += tam
                except OSError:
                    continue
        os.rmdir(caminho)
        removidos += 1
    except OSError:
        pass
    return removidos, livres


def tarefa_limpar_temp():
    removidos = livres = 0
    try:
        mei_atual = normalizar_caminho(getattr(sys, "_MEIPASS", ""))
        limite = time.time() - (2 * 86400)
        for pasta in (tempfile.gettempdir(), "C:/Windows/Temp"):
            try:
                with os.scandir(pasta) as it:
                    for ent in it:
                        low = ent.name.lower()
                        if low.startswith(("_mei", "zucchine_", "abobora_")):
                            continue
                        if mei_atual and normalizar_caminho(ent.path) == mei_atual:
                            continue
                        try:
                            st_ent = ent.stat(follow_symlinks=False)
                            if st_ent.st_mtime > limite:
                                continue
                            if ent.is_dir(follow_symlinks=False):
                                r, l = _apagar_dir_scandir(ent.path)
                                removidos += r
                                livres += l
                            else:
                                os.unlink(ent.path)
                                removidos += 1
                                livres += st_ent.st_size
                        except OSError:
                            continue
            except OSError:
                continue
    finally:
        janela.after(0, fim_limpeza, removidos, livres / 1048576)


def fim_limpeza(n, mb):
    btn_limpar.config(state=tk.NORMAL, text="Temp")
    mostrar_aviso(f"Limpeza feita: {n} itens ({mb:.1f} MB livres).", VERDE, modo="limpeza")


def limpar_temp():
    btn_limpar.config(state=tk.DISABLED, text="Limpando...")
    mostrar_aviso("Limpando Temp...", LARANJA, modo="limpeza")
    threading.Thread(target=tarefa_limpar_temp, daemon=True).start()


def flush_dns():
    try:
        ok = cmd("ipconfig", "/flushdns").returncode == 0
    except OSError:
        ok = False
    mostrar_aviso("Cache DNS limpo com sucesso!" if ok else "Não foi possível limpar o DNS.",
                  "#22d3ee" if ok else VERMELHO, modo="rede" if ok else None)


# ---------------------------------------------------------------- janela principal & Baymax Pixel Art
janela = tk.Tk()
janela.title("Zucchine")
janela.overrideredirect(True)
janela.attributes("-topmost", True)
janela.attributes("-alpha", 0.95)
janela.configure(bg=COR_FUNDO, highlightbackground=COR_BORDA, highlightthickness=1)
janela.protocol("WM_DELETE_WINDOW", lambda: None)
janela.bind("<Alt-F4>", lambda e: "break")
LARG, ALT_C, ALT_E = 376, 64, 440
janela.geometry(f"{LARG}x{ALT_C}+{janela.winfo_screenwidth() - LARG - 20}+20")

_arrasto = [0, 0, 0, 0]


def _iniciar_arrasto(e):
    _arrasto[0], _arrasto[1] = e.x_root, e.y_root
    _arrasto[2], _arrasto[3] = janela.winfo_x(), janela.winfo_y()


def _mover_janela(e):
    nx = _arrasto[2] + (e.x_root - _arrasto[0])
    ny = _arrasto[3] + (e.y_root - _arrasto[1])
    janela.geometry(f"+{nx}+{ny}")


janela.bind("<Button-1>", _iniciar_arrasto)
janela.bind("<B1-Motion>", _mover_janela)

barra = tk.Frame(janela, bg=COR_FUNDO)
barra.pack(fill="x", padx=10, pady=8)

cv = tk.Canvas(barra, width=58, height=48, bg=COR_FUNDO, highlightthickness=0)
cv.pack(side="left")

BAYMAX_OLHOS = [
    "....SSWWWWWWSS....",
    "...SWWWWWWWWWWS...",
    "..SWWWWWWWWWWWWS..",
    "..SWBBWWWWWWBBWS..",
    "..SWBBBBBBBBBBWS..",
    "...SWWWWWWWWWWS...",
    "....SSWWWWWWSS....",
    "..SSWWWWWWWWWWSS..",
    ".SWWWWWWWWWWWWWWS.",
    ".SWWWWGWWWWWWWWWS.",
]

CHAPEU_MAFIA = [
    ".....MMMMMMMM.....",
    "....MMMMMMMMMM....",
    "....RRRRRRRRRR....",
    "..MMMMMMMMMMMMMM..",
]

TOCA_SONO = [
    "......ZZZZZZ......",
    ".....ZZZZZZZZ.....",
    "....ZZZZZZZWWZ....",
    "...ZZZZZZZZZZ.....",
]

LUPA_GRADE = [
    ".MMMM.",
    "MLLWLM",
    "MLLLLM",
    ".MMMM.",
    "...CC.",
    "....CC",
]

_anim_tick = 0
_particulas = []


def desenhar_baymax(modo, cor_acao, piscando, tremor_x):
    cv.delete("all")
    px, ox, oy = 3, 2 + tremor_x, 4

    escala_x = 1.0
    de_costas = False
    if modo == "giro360":
        fase_g = (_anim_tick % 8) / 8.0
        import math
        coss = math.cos(fase_g * 2 * math.pi)
        escala_x = max(0.22, abs(coss))
        de_costas = coss < 0

    for idx, linha in enumerate(BAYMAX_OLHOS):
        r = idx + 4
        for col, ch in enumerate(linha):
            if ch != ".":
                if ch == "W":
                    cor = "#f4f4f5"
                elif ch == "S":
                    cor = "#d4d4d8"
                elif ch == "G":
                    cor = "#f4f4f5" if de_costas else ("#ef4444" if modo in ("alerta", "fogo_erro") else (cor_acao or "#22c55e"))
                elif ch == "B":
                    if de_costas or (piscando and idx == 3) or (modo == "sono" and idx == 3):
                        cor = "#f4f4f5"
                    elif modo in ("alerta", "fogo_erro"):
                        cor = "#ef4444"
                    else:
                        cor = "#18181b"
                else:
                    cor = "#f4f4f5"
                x1 = ox + 9 * px + (col - 9) * px * escala_x
                x2 = ox + 9 * px + (col + 1 - 9) * px * escala_x
                cv.create_rectangle(
                    x1, oy + r * px,
                    x2, oy + (r + 1) * px,
                    fill=cor, outline="",
                )

    if modo == "mafia":
        cores_ch = {"M": "#27272a", "R": "#dc2626"}
        for r, linha in enumerate(CHAPEU_MAFIA):
            for col, ch in enumerate(linha):
                if ch != ".":
                    cv.create_rectangle(
                        ox + col * px, oy + r * px,
                        ox + (col + 1) * px, oy + (r + 1) * px,
                        fill=cores_ch[ch], outline="",
                    )
        cv.create_rectangle(ox + 4 * px, oy + 6 * px, ox + 6 * px, oy + 7 * px, fill="#18181b", outline="")
        cv.create_rectangle(ox + 12 * px, oy + 6 * px, ox + 14 * px, oy + 7 * px, fill="#18181b", outline="")
        cv.create_rectangle(ox + 11 * px, oy + 9 * px, ox + 15 * px, oy + 10 * px, fill="#78350f", outline="")
        brasa = "#ef4444" if (_anim_tick % 4 < 2) else "#f97316"
        cv.create_rectangle(ox + 15 * px, oy + 9 * px, ox + 16 * px, oy + 10 * px, fill=brasa, outline="")
        if _anim_tick % 2 == 0:
            _particulas.append([ox + 15 * px + 1, oy + 9 * px, random.uniform(0.1, 0.7), -1.1, 10, "#a1a1aa"])

    elif modo == "lupa":
        desloc_x = (-1, 0, 1, 2, 1, 0)[_anim_tick % 6]
        desloc_y = (0, -1, 0, 1, 0, 0)[_anim_tick % 6]
        lx = ox + (10 + desloc_x) * px
        ly = oy + (6 + desloc_y) * px
        cores_lp = {"M": "#38bdf8", "L": "#bae6fd", "W": "#ffffff", "C": "#78350f"}
        for r, linha in enumerate(LUPA_GRADE):
            for col, ch in enumerate(linha):
                if ch != ".":
                    cv.create_rectangle(
                        lx + col * px, ly + r * px,
                        lx + (col + 1) * px, ly + (r + 1) * px,
                        fill=cores_lp[ch], outline="",
                    )
        if _anim_tick % 3 == 0:
            _particulas.append([lx + 3 * px, ly + px, random.uniform(-0.4, 0.4), -1.0, 7, "#22d3ee"])

    elif modo == "convertendo":
        olho_shift = (0, 1, 1, 0, -1, -1)[_anim_tick % 6]
        for x_lente in (ox + 3 * px, ox + 11 * px):
            cv.create_rectangle(x_lente, oy + 6 * px, x_lente + 4 * px, oy + 9 * px, outline="#38bdf8", width=2)
        cv.create_rectangle(ox + 7 * px, oy + 7 * px, ox + 11 * px, oy + 8 * px, fill="#38bdf8", outline="")
        px_p, py_p = ox + 4 * px, oy + 10 * px
        cv.create_rectangle(px_p, py_p, px_p + 10 * px, py_p + 4 * px, fill="#fef9c3", outline="#a1a1aa")
        for r_lin in range(3):
            cv.create_rectangle(px_p + 3, py_p + 3 + r_lin * 3, px_p + 10 * px - 3, py_p + 4 + r_lin * 3, fill="#71717a", outline="")
        cv.create_rectangle(ox + (5 + olho_shift) * px, oy + 7 * px, ox + (6 + olho_shift) * px, oy + 8 * px, fill="#38bdf8", outline="")
        cv.create_rectangle(ox + (13 + olho_shift) * px, oy + 7 * px, ox + (14 + olho_shift) * px, oy + 8 * px, fill="#38bdf8", outline="")

    elif modo == "porta":
        fase_p = _anim_tick % 8
        abertura = (0, 1, 2, 3, 4, 3, 2, 1)[fase_p]
        dx = ox + 13 * px
        dy = oy + 5 * px
        cv.create_rectangle(dx, dy, dx + 5 * px, dy + 9 * px, fill="#09090b", outline="#d4d4d8", width=1)
        larg_folha = max(1, (5 - abertura) * px)
        cv.create_rectangle(dx, dy, dx + larg_folha, dy + 9 * px, fill="#92400e", outline="#78350f")
        if larg_folha > 4:
            cv.create_rectangle(dx + larg_folha - 3, dy + 4 * px, dx + larg_folha - 1, dy + 5 * px, fill="#facc15", outline="")
        if abertura >= 3:
            cv.create_rectangle(dx + larg_folha, dy + 2 * px, dx + 5 * px, dy + 7 * px, fill="#22d3ee", outline="")

    elif modo == "fogo_erro":
        for col_f in range(3, 15, 2):
            alt_f = random.randint(2, 5)
            for k in range(alt_f):
                cor_f = "#facc15" if k == 0 else ("#f97316" if k < alt_f - 1 else "#ef4444")
                cv.create_rectangle(ox + col_f * px, oy + (4 - k) * px, ox + (col_f + 2) * px, oy + (5 - k) * px, fill=cor_f, outline="")
        for _ in range(3):
            _particulas.append([ox + random.randint(3, 14) * px, oy + 4 * px, random.uniform(-0.8, 0.8), random.uniform(-2.0, -0.8), 8, random.choice(["#ef4444", "#f97316", "#facc15"])])

    elif modo == "raiox":
        cv.create_rectangle(ox + 2 * px, oy + 4 * px, ox + 16 * px, oy + 14 * px, fill="#082f49", outline="#38bdf8")
        for r_c in range(5, 10):
            cv.create_rectangle(ox + 5 * px, oy + r_c * px, ox + 13 * px, oy + (r_c + 1) * px, fill="#0284c7", outline="")
        cv.create_rectangle(ox + 6 * px, oy + 7 * px, ox + 8 * px, oy + 8 * px, fill="#082f49", outline="")
        cv.create_rectangle(ox + 10 * px, oy + 7 * px, ox + 12 * px, oy + 8 * px, fill="#082f49", outline="")
        cv.create_rectangle(ox + 8 * px, oy + 10 * px, ox + 10 * px, oy + 14 * px, fill="#bae6fd", outline="")
        for r_rib in (11, 12, 13):
            cv.create_rectangle(ox + 5 * px, oy + r_rib * px, ox + 13 * px, oy + r_rib * px + 2, fill="#38bdf8", outline="")
        scan_y = oy + (4 + (_anim_tick % 10)) * px
        cv.create_rectangle(ox + 2 * px, scan_y, ox + 16 * px, scan_y + 2, fill="#e0f2fe", outline="")

    elif modo == "cantando":
        mx, my = ox + 12 * px, oy + 8 * px
        cv.create_rectangle(mx, my, mx + 2 * px, my + 2 * px, fill="#94a3b8", outline="#e2e8f0")
        cv.create_rectangle(mx + 1, my + 2 * px, mx + 2 * px - 1, my + 5 * px, fill="#27272a", outline="")
        if _anim_tick % 4 < 2:
            cv.create_rectangle(ox + 8 * px, oy + 8 * px, ox + 10 * px, oy + 9 * px, fill="#18181b", outline="")
        else:
            cv.create_rectangle(ox + 8 * px, oy + 8 * px, ox + 10 * px, oy + 10 * px, fill="#18181b", outline="")
        if _anim_tick % 3 == 0:
            _particulas.append([ox + random.randint(11, 16) * px, oy + 6 * px, random.uniform(-0.3, 0.5), -1.2, 9, random.choice(["#4ade80", "#a855f7", "#facc15"])])

    elif modo == "limpa_meta":
        chapeu_hk = [
            ".....HHHHHHHH.....",
            "....HHHHHHHHHH....",
            "....GGGGGGGGGG....",
            "..HHHHHHHHHHHHHH..",
        ]
        cores_hk = {"H": "#18181b", "G": "#22c55e"}
        for r, linha in enumerate(chapeu_hk):
            for col, ch in enumerate(linha):
                if ch != ".":
                    cv.create_rectangle(
                        ox + col * px, oy + r * px,
                        ox + (col + 1) * px, oy + (r + 1) * px,
                        fill=cores_hk[ch], outline="",
                    )
        cv.create_rectangle(ox + 4 * px, oy + 7 * px, ox + 14 * px, oy + 8 * px, fill="#4ade80", outline="")
        if _anim_tick % 2 == 0:
            _particulas.append([ox + random.randint(1, 16) * px, oy + 2, 0.0, 1.3, 9, "#4ade80"])

    elif modo == "backup":
        bx, by = ox + 12 * px, oy + 9 * px
        cv.create_rectangle(bx, by, bx + 5 * px, by + 4 * px, fill="#b45309", outline="#78350f")
        cv.create_rectangle(bx - 2, by, bx + 5 * px + 2, by + px, fill="#d97706", outline="#92400e")
        fase_t = _anim_tick % 6
        ty = by - (fase_t * 2) if fase_t < 4 else by - ((6 - fase_t) * 2)
        tx = bx + px + fase_t
        cv.create_rectangle(tx, ty - 4, tx + 4, ty, fill="#38bdf8", outline="")
        if _anim_tick % 2 == 0:
            _particulas.append([bx + 2 * px, by, random.uniform(-0.8, 0.8), random.uniform(-1.6, -0.7), 8, random.choice(["#facc15", "#38bdf8", "#f4f4f5", "#4ade80"])])

    elif modo == "giro360":
        if _anim_tick % 2 == 0:
            _particulas.append([ox + random.randint(1, 16) * px, oy + random.randint(4, 12) * px, random.uniform(-1.5, 1.5), random.uniform(-0.6, 0.6), 6, "#22d3ee"])

    elif modo == "clipe":
        cor_f = cor_acao or ROXO
        cv.create_rectangle(ox + 2 * px, oy + 6 * px, ox + 3 * px, oy + 10 * px, fill=cor_f, outline="")
        cv.create_rectangle(ox + 15 * px, oy + 6 * px, ox + 16 * px, oy + 10 * px, fill=cor_f, outline="")
        cv.create_rectangle(ox + 3 * px, oy + 3 * px, ox + 15 * px, oy + 4 * px, fill=cor_f, outline="")
        if _anim_tick % 4 < 2:
            cv.create_rectangle(ox + 15 * px, oy + 2 * px, ox + 17 * px, oy + 4 * px, fill="#ef4444", outline="")

    elif modo == "sono":
        cores_t = {"Z": "#2563eb", "W": "#f4f4f5"}
        for r, linha in enumerate(TOCA_SONO):
            for col, ch in enumerate(linha):
                if ch != ".":
                    cv.create_rectangle(
                        ox + col * px, oy + r * px,
                        ox + (col + 1) * px, oy + (r + 1) * px,
                        fill=cores_t[ch], outline="",
                    )
        if _anim_tick % 5 == 0:
            _particulas.append([ox + 13 * px, oy + 4 * px, 0.4, -1.0, 10, "#60a5fa"])

    elif modo == "download":
        if _anim_tick % 2 == 0:
            _particulas.append([ox + random.randint(2, 15) * px, oy + 2, 0.0, 1.4, 9, "#facc15"])

    elif modo in ("limpeza", "rede"):
        cor_s = "#22d3ee" if modo == "rede" else "#4ade80"
        if _anim_tick % 2 == 0:
            _particulas.append([ox + random.randint(1, 16) * px, oy + random.randint(2, 12) * px,
                                random.uniform(-0.6, 0.6), random.uniform(-0.8, 0.2), 7, cor_s])

    elif modo == "alerta":
        if _anim_tick % 2 == 0:
            _particulas.append([ox + random.randint(5, 12) * px, oy + 4 * px,
                                random.uniform(-0.4, 0.4), -1.3, 8, "#ef4444"])

    novas = []
    for p in _particulas:
        p[0] += p[2]
        p[1] += p[3]
        p[4] -= 1
        if p[4] > 0:
            tam = 3 if p[4] > 4 else 2
            cv.create_rectangle(p[0], p[1], p[0] + tam, p[1] + tam, fill=p[5], outline="")
            novas.append(p)
    _particulas[:] = novas


resumo = tk.Frame(barra, bg=COR_FUNDO)
resumo.pack(side="left", fill="both", expand=True, padx=(10, 4))
lbl_cpu = tk.Label(resumo, bg=COR_FUNDO, fg=VERDE, font=("Consolas", 9, "bold"), anchor="w")
lbl_cpu.pack(fill="x")
lbl_ram = tk.Label(resumo, bg=COR_FUNDO, fg=VERDE, font=("Consolas", 9, "bold"), anchor="w")
lbl_ram.pack(fill="x")


def alternar_tamanho():
    st.expandido = not st.expandido
    if st.expandido:
        detalhes.pack(fill="both", expand=True, padx=12, pady=(0, 8))
        btn_expandir.config(text="▲")
        janela.geometry(f"{LARG}x{ALT_E}")
        acorda_worker.set()
        desenhar()
    else:
        detalhes.pack_forget()
        btn_expandir.config(text="▼")
        janela.geometry(f"{LARG}x{ALT_C}")


btn_expandir = tk.Button(barra, text="▼", command=alternar_tamanho, bg=COR_FUNDO, fg="#a1a1aa",
                         activebackground=COR_FUNDO, activeforeground="#ffffff", bd=0,
                         font=("Segoe UI", 10, "bold"), padx=8, cursor="hand2")
btn_expandir.pack(side="right")
btn_expandir.bind("<Enter>", lambda _: btn_expandir.config(fg="#ffffff"))
btn_expandir.bind("<Leave>", lambda _: btn_expandir.config(fg="#a1a1aa"))

detalhes = tk.Frame(janela, bg=COR_FUNDO)
tk.Frame(detalhes, bg=COR_BORDA, height=1).pack(fill="x", pady=(2, 6))
_cpu = nome_cpu()
_cpu_curto = f"{_cpu[:36]}{'...' if len(_cpu) > 36 else ''}"
lbl_hw = rotulo(
    detalhes,
    f"✓ {_cpu_curto}\n✓ {psutil.virtual_memory().total / 1024 ** 3:.0f} GB RAM",
    font=("Segoe UI", 8), justify="left", anchor="w",
)
lbl_hw.pack(fill="x")


def detectar_pentes_ram():
    pentes = []
    try:
        try:
            import pythoncom
            pythoncom.CoInitialize()
        except Exception:
            pass
        import wmi
        for m in wmi.WMI().Win32_PhysicalMemory():
            cap = int(getattr(m, "Capacity", 0) or 0)
            if cap > 0:
                vel = getattr(m, "ConfiguredClockSpeed", None) or getattr(m, "Speed", None)
                pentes.append((cap, int(vel) if vel else None))
    except Exception:
        pentes = []

    if not pentes:
        try:
            ps = "Get-CimInstance Win32_PhysicalMemory | Select-Object Capacity,Speed,ConfiguredClockSpeed | ConvertTo-Json -Compress"
            res = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                                 capture_output=True, text=True, timeout=8, creationflags=NO_WINDOW)
            if res.returncode == 0 and res.stdout.strip():
                dados = json.loads(res.stdout)
                if isinstance(dados, dict):
                    dados = [dados]
                for m in dados:
                    cap = int(m.get("Capacity") or 0)
                    if cap > 0:
                        vel = m.get("ConfiguredClockSpeed") or m.get("Speed")
                        pentes.append((cap, int(vel) if vel else None))
        except Exception:
            pass

    if pentes:
        qtd = len(pentes)
        total_gb = sum(c for c, _ in pentes) / (1024 ** 3)
        vel = next((v for _, v in pentes if v), None)
        ram_txt = f"{qtd}x RAM • {total_gb:.0f} GB" + (f" • {vel} MHz" if vel else "")
        janela.after(0, lambda t=ram_txt: lbl_hw.config(text=f"✓ {_cpu_curto}\n✓ {t}"))


threading.Thread(target=detectar_pentes_ram, daemon=True).start()
tp = tk.Frame(detalhes, bg=COR_FUNDO)
tp.pack(fill="x", pady=4)
lbl_temp = tk.Label(tp, bg=COR_FUNDO, font=("Consolas", 9, "bold"), anchor="w")
lbl_temp.pack(side="left")
lbl_ping = tk.Label(tp, bg=COR_FUNDO, font=("Consolas", 9, "bold"), anchor="e")
lbl_ping.pack(side="right")
tk.Frame(detalhes, bg=COR_BORDA, height=1).pack(fill="x", pady=(2, 4))

hdr_top = tk.Frame(detalhes, bg=COR_FUNDO)
hdr_top.pack(fill="x")
rotulo(hdr_top, "ZUCCHINE • TOP RAM • F9 ESCONDER", "#71717a", anchor="w").pack(side="left")
btn_fechar = tk.Button(hdr_top, text="×", command=sair_app, bg=COR_FUNDO, fg=VERMELHO,
                       activebackground=COR_FUNDO, bd=0, font=("Segoe UI", 10, "bold"), cursor="hand2")
btn_fechar.pack(side="right")
btn_fechar.bind("<Enter>", lambda _: btn_fechar.config(fg="#ffffff"))
btn_fechar.bind("<Leave>", lambda _: btn_fechar.config(fg=VERMELHO))

lbl_apps = tk.Label(detalhes, bg=COR_FUNDO, fg="#e4e4e7", font=("Consolas", 9), justify="left", anchor="nw")
lbl_apps.pack(fill="both", expand=True, pady=(2, 4))

btn_limpar, _, _, _ = fileira(detalhes, [
    ("Temp", limpar_temp, "#e4e4e7"), ("Flush DNS", flush_dns, "#38bdf8"),
    ("Clipes", abrir_pasta_clipes, "#c084fc"), ("Baixar Link", abrir_baixar, "#f59e0b")], pady=(2, 4))
_, btn_buffer, btn_mic = fileira(detalhes, [
    ("Clipar 2m (Shift+F9)", acionar_clipe, "#a78bfa"), ("Replay: ON", alternar_buffer, "#a78bfa"),
    ("Mic: ON", alternar_mic, VERDE)])
fileira(detalhes, [
    ("Desligar Após", abrir_desligar, "#38bdf8"), ("Rede / LAN", abrir_rede, "#22d3ee"),
    ("Converter", abrir_conversor, "#f59e0b"), ("Testar Portas", abrir_testar_portas, "#38bdf8")], pady=(0, 4))
fileira(detalhes, [
    ("Erros & Drivers", abrir_diagnostico, VERDE), ("Reset Rede", reset_rede_completo, "#22d3ee"),
    ("Calc / %", abrir_calculadora, "#a78bfa"), ("Games", abrir_games, VERDE)], pady=(0, 4))

fq = tk.Frame(detalhes, bg=COR_FUNDO)
fq.pack(fill="x", pady=(0, 4))
rotulo(fq, "Qualidade Clipe:", "#71717a", ("Segoe UI", 8)).pack(side="left", padx=(2, 6))

var_qualidade = tk.StringVar(value=st.qualidade)

seletor_q = tk.Frame(
    fq, bg=COR_BTN, cursor="hand2",
    highlightthickness=1, highlightbackground=COR_BORDA,
)
seletor_q.pack(side="left", fill="x", expand=True, padx=2)

lbl_qual_val = tk.Label(
    seletor_q, textvariable=var_qualidade, bg=COR_BTN, fg="#e4e4e7",
    font=("Segoe UI", 8, "bold"), anchor="w", padx=8, pady=4, cursor="hand2",
)
lbl_qual_val.pack(side="left", fill="x", expand=True)

lbl_qual_seta = tk.Label(
    seletor_q, text="▾", bg=COR_BTN, fg="#a78bfa",
    font=("Segoe UI", 8, "bold"), padx=6, pady=4, cursor="hand2",
)
lbl_qual_seta.pack(side="right")

_menu_q = [None]


def _selecionar_qualidade(opcao):
    var_qualidade.set(opcao)
    mudar_qualidade()
    if _menu_q[0] and _menu_q[0].winfo_exists():
        _menu_q[0].destroy()
        _menu_q[0] = None


def _abrir_menu_qualidade(_=None):
    if _menu_q[0] and _menu_q[0].winfo_exists():
        _menu_q[0].destroy()
        _menu_q[0] = None
        return

    pop = tk.Toplevel(janela)
    _menu_q[0] = pop
    pop.overrideredirect(True)
    pop.attributes("-topmost", True)
    pop.attributes("-alpha", 0.95)
    pop.configure(bg=COR_FUNDO, highlightbackground="#a78bfa", highlightthickness=1)

    seletor_q.update_idletasks()
    x = seletor_q.winfo_rootx()
    y = seletor_q.winfo_rooty() + seletor_q.winfo_height() + 2
    w = max(seletor_q.winfo_width(), 140)
    pop.geometry(f"{w}x{len(QUALIDADES) * 26 + 4}+{x}+{y}")

    for idx, op in enumerate(QUALIDADES.keys()):
        ativa = (op == var_qualidade.get())
        item = tk.Label(
            pop,
            text=f"{'▸ ' if ativa else '  '}{op}",
            bg="#27272a" if ativa else "#111114",
            fg="#c4b5fd" if ativa else "#e4e4e7",
            font=("Segoe UI", 8, "bold" if ativa else "normal"),
            anchor="w",
            padx=6,
            pady=4,
            cursor="hand2",
        )
        item.pack(fill="x", padx=2, pady=(2 if idx == 0 else 0, 0))
        item.bind("<Enter>", lambda _, b=item: b.config(bg="#27272a", fg="#ffffff"))
        item.bind(
            "<Leave>",
            lambda _, b=item, op_i=op: b.config(
                bg="#27272a" if op_i == var_qualidade.get() else "#111114",
                fg="#c4b5fd" if op_i == var_qualidade.get() else "#e4e4e7",
            ),
        )
        item.bind("<Button-1>", lambda _, op_i=op: _selecionar_qualidade(op_i))

    pop.bind("<FocusOut>", lambda _: pop.winfo_exists() and pop.destroy())
    pop.focus_force()


for widget_q in (seletor_q, lbl_qual_val, lbl_qual_seta):
    widget_q.bind("<Button-1>", _abrir_menu_qualidade)
    widget_q.bind("<Enter>", lambda _: (
        seletor_q.config(bg="#27272a", highlightbackground="#a78bfa"),
        lbl_qual_val.config(bg="#27272a"),
        lbl_qual_seta.config(bg="#27272a"),
    ))
    widget_q.bind("<Leave>", lambda _: (
        seletor_q.config(bg=COR_BTN, highlightbackground=COR_BORDA),
        lbl_qual_val.config(bg=COR_BTN),
        lbl_qual_seta.config(bg=COR_BTN),
    ))

fileira(detalhes, [
    ("Atalhos", abrir_atalhos, "#38bdf8"), ("Raio-X PC", abrir_raiox_pc, "#38bdf8"),
    ("Som / Mic", abrir_testes_audio, VERDE), ("Limpar Meta", abrir_limpar_metadados, AMARELO)], pady=(0, 4))
fileira(detalhes, [
    ("Backup", abrir_backup_espelho, "#38bdf8")], pady=(0, 4))

lbl_status = tk.Label(detalhes, bg=COR_FUNDO, fg=VERDE, font=("Segoe UI", 8, "italic"), anchor="w")
lbl_status.pack(fill="x")


def animar():
    global _anim_tick
    _anim_tick += 1
    agora = time.time()
    rede_win = janelas.get("rede")
    diag_win = janelas.get("diag")
    em_mafia = agora < st.mafioso_ate
    portas_win = janelas.get("portas")
    raiox_win = janelas.get("raiox")
    audio_win = janelas.get("audio_test")
    meta_win = janelas.get("meta")
    backup_win = janelas.get("backup")
    em_lupa = bool(rede_win and rede_win.winfo_exists())
    em_porta = bool(portas_win and portas_win.winfo_exists())
    em_fogo_erro = bool(diag_win and diag_win.winfo_exists())
    em_raiox = bool(raiox_win and raiox_win.winfo_exists())
    em_cantando = bool(audio_win and audio_win.winfo_exists())
    em_meta = bool(meta_win and meta_win.winfo_exists())
    em_backup = bool(backup_win and backup_win.winfo_exists())
    em_giro = agora < st.giro_ate

    if em_giro:
        modo, cor = "giro360", "#22d3ee"
    elif st.convertendo:
        modo, cor = "convertendo", "#38bdf8"
    elif em_mafia:
        modo, cor = "mafia", VERMELHO
    elif em_fogo_erro:
        modo, cor = "fogo_erro", VERMELHO
    elif em_raiox:
        modo, cor = "raiox", "#38bdf8"
    elif em_cantando:
        modo, cor = "cantando", VERDE
    elif em_porta:
        modo, cor = "porta", "#38bdf8"
    elif em_lupa:
        modo, cor = "lupa", "#22d3ee"
    elif em_backup:
        modo, cor = "backup", "#38bdf8"
    elif em_meta:
        modo, cor = "limpa_meta", AMARELO
    elif st.salvando:
        modo, cor = "clipe", ROXO
    elif agora < st.anim_ate:
        modo, cor = st.anim_modo, st.anim_cor
    elif st.shut_modo:
        modo, cor = "sono", AZUL
    elif st.alerta:
        modo, cor = "alerta", VERMELHO
    else:
        modo, cor = "idle", None

    piscando = modo == "idle" and (_anim_tick % 28 == 0)
    tremor_x = random.choice((-1, 0, 1)) if modo == "alerta" else 0
    estado_atual = (modo, cor, piscando) if modo == "idle" else (modo, cor, _anim_tick)
    if estado_atual != getattr(animar, "_ultimo", None):
        animar._ultimo = estado_atual
        desenhar_baymax(modo, cor, piscando, tremor_x)
    janela.after(120, animar)


# ---------------------------------------------------------------- métricas
def coletar():
    agora = time.time()
    b = psutil.net_io_counters().bytes_recv
    dt = max(0.5, agora - st.t_net)
    st.kbps, st.b_net, st.t_net = max(0.0, (b - st.b_net) / 1024 / dt), b, agora

    if st.shut_modo == "arquivo" and st.shut_arquivo is not None:
        final = st.shut_arquivo
        for ext in (".crdownload", ".part", ".tmp"):
            if str(final).lower().endswith(ext):
                final = Path(str(final)[: -len(ext)])
                break
        if not st.shut_arquivo.exists() and final.exists():
            disparar_desligamento()
    elif st.shut_modo == "rede":
        if st.kbps >= 150:
            st.viu_trafego = True
            st.rede_parada = 0.0
        elif st.viu_trafego:
            st.rede_parada += dt
            if st.rede_parada >= 30:
                disparar_desligamento()
    elif st.shut_modo == "horario" and st.shut_alvo and datetime.now() >= st.shut_alvo:
        disparar_desligamento()

    ram = psutil.virtual_memory()
    st.cpu, st.ram_pct = psutil.cpu_percent(interval=None), ram.percent
    st.ram_gb = (ram.used / 1024 ** 3, ram.total / 1024 ** 3)
    st.alerta = st.cpu >= 85 or st.ram_pct >= 88


def desenhar():
    setl(lbl_cpu, f"CPU  {st.cpu:5.1f}%", cor_uso(st.cpu))
    setl(lbl_ram, f"RAM  {st.ram_pct:5.1f}% ({st.ram_gb[0]:.1f}/{st.ram_gb[1]:.0f}G)", cor_uso(st.ram_pct, 70, 88))
    if not st.expandido:
        return
    if st.temp is not None:
        setl(lbl_temp, f"TEMP {st.temp:5.1f} °C", cor_uso(st.temp, 70, 85))
    else:
        setl(lbl_temp, "TEMP Bloqueada", "#71717a")
    if st.ping is None:
        setl(lbl_ping, "PING ...", "#71717a")
    elif st.ping < 0:
        setl(lbl_ping, "PING Offline", VERMELHO)
    else:
        setl(lbl_ping, f"PING {st.ping} ms", cor_uso(st.ping, 60, 130))
    setl(lbl_apps, "\n".join(f"{n:<20} {fmt_ram(mb):>8}" for n, mb in st.top))

    if time.time() > st.aviso_ate:
        if st.shut_modo == "horario" and st.shut_alvo:
            setl(lbl_status, f'"Desligamento agendado: {st.shut_alvo:%H:%M}."', AMARELO)
        elif st.shut_modo in ("arquivo", "rede"):
            setl(lbl_status, f'"Aguardando download ({st.kbps:.0f} KB/s)."', AMARELO)
        elif st.alerta:
            setl(lbl_status, '"Baymax superaquecido: carga elevada!"', VERMELHO)
        elif st.cpu >= 60 or st.ram_pct >= 70:
            setl(lbl_status, '"Carga moderada detectada."', AMARELO)
        else:
            setl(lbl_status, '"Baymax ativo. Como posso ajudar?"', VERDE)


def manter_topo():
    if st.visivel:
        try:
            hwnd = ctypes.windll.user32.GetAncestor(janela.winfo_id(), 2) or janela.winfo_id()
            swp = ctypes.windll.user32.SetWindowPos
            swp.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                            ctypes.c_int, ctypes.c_int, ctypes.c_uint]
            swp(ctypes.c_void_p(hwnd), ctypes.c_void_p(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
        except Exception:
            pass


def ciclo():
    try:
        coletar()
        desenhar()
        manter_topo()
    finally:
        janela.after(2000, ciclo)


# ---------------------------------------------------------------- início
psutil.cpu_percent(interval=None)
for alvo in (captura_video, captura_audio_sys, captura_audio_mic, worker_lento):
    threading.Thread(target=alvo, daemon=True).start()
registrar_atalhos()

ciclo()
animar()
janela.mainloop()