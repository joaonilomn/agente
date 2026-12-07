"""Zucchine (Edição Gamer / Lite) - overlay para clipes e utilidades rápidas.

Funções: monitor básico (CPU/RAM/ping), replay de 2 min (tela + áudio do PC + mic) em Shift+F9
com seletor de qualidade, baixar áudio/vídeo por link, flush DNS, minigames, atalhos,
teste de som/mic e limpeza de metadados. F9 esconde/mostra a janela.
"""
import ctypes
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
import wave
from collections import deque
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from types import SimpleNamespace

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
PASTA_DADOS = Path(os.environ.get("APPDATA") or Path.home()) / "Zucchine"
PASTA_DADOS.mkdir(parents=True, exist_ok=True)
ARQ_ATALHOS = PASTA_DADOS / "atalhos.json"
ATALHOS_PADRAO = {"Esconder / Mostrar": "f9", "Clipar 2m": "shift+f9"}

QUALIDADES = {
    "480p (Leve)": (480, 20, 68),
    "720p (Média)": (720, 24, 75),
    "1080p (Alta)": (1080, 30, 82),
}
FPS_MAX, DURACAO, TAXA = 30, 120, 48000
PASTA_VIDEOS = Path.home() / "Videos" / "Zucchine_Clipes"
PASTA_MIDIAS = Path.home() / "Videos" / "Zucchine_Downloads"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

COR_FUNDO, COR_BORDA, COR_BTN = "#09090b", "#27272a", "#18181b"
VERDE, AMARELO, VERMELHO, ROXO, AZUL = "#4ade80", "#facc15", "#f87171", "#a855f7", "#3b82f6"

buffer_frames = deque(maxlen=FPS_MAX * DURACAO)
buffer_sys = deque(maxlen=10 * DURACAO)
buffer_mic = deque(maxlen=10 * DURACAO)
trava_buffer = threading.Lock()
janelas = {}
_ffmpeg = []

st = SimpleNamespace(
    buffer_on=True, mic=True, salvando=False, visivel=True, expandido=False,
    qualidade="720p (Média)",
    aviso_ate=0.0, anim_ate=0.0, anim_modo="idle", anim_cor=VERDE,
    cpu=0.0, ram_pct=0.0, ram_gb=(0.0, 0.0), alerta=False, ping=None, nivel_mic=0.0,
)
acorda_worker = threading.Event()


def cmd(*args, **kw):
    return subprocess.run(list(args), creationflags=NO_WINDOW, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, **kw)


def ffmpeg_exe():
    if not _ffmpeg:
        import imageio_ffmpeg
        _ffmpeg.append(imageio_ffmpeg.get_ffmpeg_exe())
    return _ffmpeg[0]


def cor_uso(v, alerta=60, critico=85):
    return VERMELHO if v >= critico else AMARELO if v >= alerta else VERDE


def worker_lento():
    while True:
        if st.expandido:
            try:
                t0 = time.perf_counter()
                with socket.create_connection(("8.8.8.8", 53), timeout=1.5):
                    pass
                st.ping = int((time.perf_counter() - t0) * 1000)
            except OSError:
                st.ping = -1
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


# ---------------------------------------------------------------- utilidades de janela e botões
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
    win = abrir_unica("audio_test", "Teste de Som & Microfone - Zucchine", "420x315")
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
        "Flush DNS": flush_dns,
        "Clipes": abrir_pasta_clipes,
        "Baixar Link": abrir_baixar,
        "Games": abrir_games,
        "Som / Mic": abrir_testes_audio,
        "Limpar Meta": abrir_limpar_metadados,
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
LARG, ALT_C, ALT_E = 376, 64, 272
janela.geometry(f"{LARG}x{ALT_C}+{janela.winfo_screenwidth() - LARG - 20}+20")

style = ttk.Style(janela)
try:
    style.theme_use("clam")
except Exception:
    pass
style.configure(
    "Zucchine.TCombobox",
    fieldbackground=COR_BTN,
    background=COR_BTN,
    foreground="#e4e4e7",
    arrowcolor="#a78bfa",
    bordercolor=COR_BORDA,
    lightcolor=COR_BTN,
    darkcolor=COR_BTN,
    selectbackground="#27272a",
    selectforeground="#ffffff",
    padding=3,
)
style.map(
    "Zucchine.TCombobox",
    fieldbackground=[("readonly", COR_BTN), ("disabled", COR_FUNDO)],
    foreground=[("readonly", "#e4e4e7")],
    selectbackground=[("readonly", COR_BTN)],
    selectforeground=[("readonly", "#ffffff")],
    bordercolor=[("focus", "#a78bfa"), ("active", "#3f3f46")],
    arrowcolor=[("active", "#ffffff")],
)
janela.option_add("*TCombobox*Listbox.background", "#111114")
janela.option_add("*TCombobox*Listbox.foreground", "#e4e4e7")
janela.option_add("*TCombobox*Listbox.selectBackground", "#27272a")
janela.option_add("*TCombobox*Listbox.selectForeground", "#a78bfa")
janela.option_add("*TCombobox*Listbox.font", ("Segoe UI", 8))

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

_anim_tick = 0
_particulas = []


def desenhar_baymax(modo, cor_acao, piscando, tremor_x):
    cv.delete("all")
    px, ox, oy = 3, 2 + tremor_x, 4

    for idx, linha in enumerate(BAYMAX_OLHOS):
        r = idx + 4
        for col, ch in enumerate(linha):
            if ch != ".":
                if ch == "W":
                    cor = "#f4f4f5"
                elif ch == "S":
                    cor = "#d4d4d8"
                elif ch == "G":
                    cor = "#ef4444" if modo == "alerta" else (cor_acao or "#22c55e")
                elif ch == "B":
                    if piscando and idx == 3:
                        cor = "#f4f4f5"
                    elif modo == "alerta":
                        cor = "#ef4444"
                    else:
                        cor = "#18181b"
                else:
                    cor = "#f4f4f5"
                cv.create_rectangle(
                    ox + col * px, oy + r * px,
                    ox + (col + 1) * px, oy + (r + 1) * px,
                    fill=cor, outline="",
                )

    if modo == "cantando":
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

    elif modo == "clipe":
        cor_f = cor_acao or ROXO
        cv.create_rectangle(ox + 2 * px, oy + 6 * px, ox + 3 * px, oy + 10 * px, fill=cor_f, outline="")
        cv.create_rectangle(ox + 15 * px, oy + 6 * px, ox + 16 * px, oy + 10 * px, fill=cor_f, outline="")
        cv.create_rectangle(ox + 3 * px, oy + 3 * px, ox + 15 * px, oy + 4 * px, fill=cor_f, outline="")
        if _anim_tick % 4 < 2:
            cv.create_rectangle(ox + 15 * px, oy + 2 * px, ox + 17 * px, oy + 4 * px, fill="#ef4444", outline="")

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

hdr_top = tk.Frame(detalhes, bg=COR_FUNDO)
hdr_top.pack(fill="x", pady=(0, 4))
rotulo(hdr_top, "F9 ESCONDER", "#71717a", anchor="w").pack(side="left")

box_ping = tk.Frame(hdr_top, bg=COR_FUNDO)
box_ping.pack(side="left", expand=True)
tk.Label(box_ping, text="PING ", bg=COR_FUNDO, fg="#71717a", font=("Consolas", 9, "bold")).pack(side="left")
lbl_ping = tk.Label(box_ping, text="...", bg=COR_FUNDO, fg="#71717a", font=("Consolas", 9, "bold"))
lbl_ping.pack(side="left")

btn_fechar = tk.Button(hdr_top, text="×", command=sair_app, bg=COR_FUNDO, fg=VERMELHO,
                       activebackground=COR_FUNDO, bd=0, font=("Segoe UI", 10, "bold"), cursor="hand2")
btn_fechar.pack(side="right")
btn_fechar.bind("<Enter>", lambda _: btn_fechar.config(fg="#ffffff"))
btn_fechar.bind("<Leave>", lambda _: btn_fechar.config(fg=VERMELHO))

_, btn_buffer, btn_mic = fileira(detalhes, [
    ("Clipar 2m (Shift+F9)", acionar_clipe, "#a78bfa"),
    ("Replay: ON", alternar_buffer, "#a78bfa"),
    ("Mic: ON", alternar_mic, VERDE),
])
fileira(detalhes, [
    ("Clipes", abrir_pasta_clipes, "#c084fc"),
    ("Baixar Link", abrir_baixar, "#f59e0b"),
    ("Flush DNS", flush_dns, "#38bdf8"),
    ("Games", abrir_games, VERDE),
])

fq = tk.Frame(detalhes, bg=COR_FUNDO)
fq.pack(fill="x", pady=(0, 4))
rotulo(fq, "Qualidade Clipe:", "#a1a1aa", ("Segoe UI", 8, "bold")).pack(side="left", padx=(2, 6))
var_qualidade = tk.StringVar(value=st.qualidade)
opt_qualidade = ttk.Combobox(fq, textvariable=var_qualidade, values=list(QUALIDADES.keys()),
                             style="Zucchine.TCombobox", state="readonly", width=15, font=("Segoe UI", 8, "bold"))
opt_qualidade.pack(side="left", fill="x", expand=True, padx=2)
opt_qualidade.bind("<<ComboboxSelected>>", mudar_qualidade)

fileira(detalhes, [
    ("Atalhos", abrir_atalhos, "#38bdf8"),
    ("Som / Mic", abrir_testes_audio, VERDE),
    ("Limpar Meta", abrir_limpar_metadados, AMARELO),
])

lbl_status = tk.Label(detalhes, bg=COR_FUNDO, fg=VERDE, font=("Segoe UI", 8, "italic"), anchor="w")
lbl_status.pack(fill="x", pady=(2, 0))


def animar():
    global _anim_tick
    _anim_tick += 1
    agora = time.time()
    audio_win = janelas.get("audio_test")
    meta_win = janelas.get("meta")
    em_cantando = bool(audio_win and audio_win.winfo_exists())
    em_meta = bool(meta_win and meta_win.winfo_exists())

    if em_cantando:
        modo, cor = "cantando", VERDE
    elif em_meta:
        modo, cor = "limpa_meta", AMARELO
    elif st.salvando:
        modo, cor = "clipe", ROXO
    elif agora < st.anim_ate:
        modo, cor = st.anim_modo, st.anim_cor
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
    ram = psutil.virtual_memory()
    st.cpu, st.ram_pct = psutil.cpu_percent(interval=None), ram.percent
    st.ram_gb = (ram.used / 1024 ** 3, ram.total / 1024 ** 3)
    st.alerta = st.cpu >= 85 or st.ram_pct >= 88


def desenhar():
    setl(lbl_cpu, f"CPU  {st.cpu:5.1f}%", cor_uso(st.cpu))
    setl(lbl_ram, f"RAM  {st.ram_pct:5.1f}% ({st.ram_gb[0]:.1f}/{st.ram_gb[1]:.0f}G)", cor_uso(st.ram_pct, 70, 88))
    if not st.expandido:
        return
    if st.ping is None:
        setl(lbl_ping, "...", "#71717a")
    elif st.ping < 0:
        setl(lbl_ping, "Offline", VERMELHO)
    else:
        setl(lbl_ping, f"{st.ping} ms", cor_uso(st.ping, 60, 130))
    if time.time() > st.aviso_ate:
        if st.alerta:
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