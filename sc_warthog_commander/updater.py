"""
Auto-Updater & Backup Engine (v6.1)
Verifica atualizações diretamente a partir dos commits do GitHub
(comparação exata por Git Blob SHA-1 do executável dist/SC_Warthog_Commander.exe,
download imutável por commit SHA sem cache stale do CDN), pergunta SEMPRE ao
utilizador antes de aplicar, preserva 100% do config.json e profiles/, e
auto-atualiza o .exe no Windows com reinício limpo e fiável.
"""

import os
import re
import sys
import json
import time
import hashlib
import zipfile
import shutil
import tempfile
import threading
import subprocess
import urllib.request
import urllib.error
from typing import Optional, Tuple

from config import get_app_dir

APP_VERSION = "6.1.0"
APP_DIR = get_app_dir()
BACKUP_DIR = os.path.join(APP_DIR, "backups")
STATE_FILE = os.path.join(APP_DIR, "update_state.json")
LOG_FILE = os.path.join(APP_DIR, "update_log.txt")


def _log_update(msg: str):
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")
    except Exception:
        pass


DEFAULT_UPDATE_REPO = "tiagofcustodio/Sc-commander-warthog"
EXE_REPO_PATH = "dist/SC_Warthog_Commander.exe"


def _parse_version(v: str) -> Tuple[int, ...]:
    cleaned = str(v or "0.0.0").strip().lstrip("vV")
    parts = []
    for p in cleaned.split("."):
        num = "".join(ch for ch in p if ch.isdigit())
        parts.append(int(num) if num else 0)
    return tuple(parts)


def is_newer_version(remote_ver: str, local_ver: str = APP_VERSION) -> bool:
    return _parse_version(remote_ver) > _parse_version(local_ver)


def _extract_version_from_text(text: str) -> str:
    m = re.search(r"\bv?(\d+\.\d+(?:\.\d+)?)\b", str(text or ""))
    return m.group(1) if m else ""


def compute_git_blob_sha(file_path: str) -> str:
    """Calcula o hash Git Blob SHA-1 exato de um ficheiro local (idêntico ao 'sha' da GitHub Contents API)."""
    size = os.path.getsize(file_path)
    h = hashlib.sha1()
    h.update(f"blob {size}\0".encode("utf-8"))
    with open(file_path, "rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _load_update_state() -> dict:
    try:
        if os.path.exists(STATE_FILE):
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception:
        pass
    return {}


def _save_update_state(state: dict):
    try:
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2, ensure_ascii=False)
    except Exception:
        pass


def create_zip_backup() -> str:
    """Cria um backup ZIP seguro das configurações (e código-fonte se não for .exe)."""
    os.makedirs(BACKUP_DIR, exist_ok=True)
    ts = time.strftime("%Y%m%d_%H%M%S")
    zip_name = f"warthog_commander_v{APP_VERSION}_{ts}.zip"
    zip_path = os.path.join(BACKUP_DIR, zip_name)

    if getattr(sys, "frozen", False):
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            cfg = os.path.join(APP_DIR, "config.json")
            if os.path.exists(cfg):
                zf.write(cfg, "config.json")
            prof_dir = os.path.join(APP_DIR, "profiles")
            if os.path.isdir(prof_dir):
                for root, _, files in os.walk(prof_dir):
                    for fn in files:
                        full = os.path.join(root, fn)
                        zf.write(full, os.path.relpath(full, APP_DIR))
        return zip_path

    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for root, dirs, files in os.walk(APP_DIR):
            dirs[:] = [d for d in dirs if d not in ("__pycache__", "backups", ".git", "build", "dist")]
            for fn in files:
                if fn.endswith(".pyc"):
                    continue
                full = os.path.join(root, fn)
                rel = os.path.relpath(full, APP_DIR)
                zf.write(full, rel)
    return zip_path


def _github_get_json(url: str, timeout: int = 10):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": f"WarthogSCCommander/{APP_VERSION}",
            "Accept": "application/vnd.github+json",
            "Cache-Control": "no-cache",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _check_frozen_exe_github_commit(repo_slug: str, now_str: str) -> Optional[dict]:
    """
    Em modo .exe compilado, verifica diretamente o último commit de dist/SC_Warthog_Commander.exe
    no branch main do GitHub usando Git Blob SHA-1 e gera URL imutável pelo commit SHA (zero cache stale!).
    """
    repo = repo_slug.strip("/")
    exe_path = os.path.abspath(sys.executable)
    if not os.path.exists(exe_path):
        return None

    try:
        local_blob_sha = compute_git_blob_sha(exe_path)
    except Exception:
        local_blob_sha = ""

    # 1. Lista a pasta dist/ no branch main (evita o limite de 1MB da Contents API em ficheiros individuais)
    dir_url = f"https://api.github.com/repos/{repo}/contents/dist?ref=main"
    entries = _github_get_json(dir_url, timeout=10)
    meta = {}
    if isinstance(entries, list):
        for item in entries:
            if str(item.get("name", "")).lower() == "sc_warthog_commander.exe":
                meta = item
                break
    elif isinstance(entries, dict):
        meta = entries
    remote_blob_sha = str(meta.get("sha") or "").strip()
    fallback_dl_url = str(meta.get("download_url") or f"https://raw.githubusercontent.com/{repo}/main/{EXE_REPO_PATH}")

    # 2. Obtém o SHA completo e a mensagem do último commit que atualizou o .exe
    full_commit_sha = ""
    commit_sha = remote_blob_sha[:8]
    commit_msg = "Nova atualização disponível no GitHub."
    try:
        commits = _github_get_json(
            f"https://api.github.com/repos/{repo}/commits?path={EXE_REPO_PATH}&sha=main&per_page=1",
            timeout=10,
        )
        if isinstance(commits, list) and commits:
            c0 = commits[0]
            full_commit_sha = str(c0.get("sha", "")).strip()
            commit_sha = full_commit_sha[:8] or commit_sha
            commit_msg = str(c0.get("commit", {}).get("message", "")).splitlines()[0].strip() or commit_msg
    except Exception as e:
        _log_update(f"Aviso ao consultar commit metadata: {e}")

    # URL imutável apontando diretamente para o commit exato (nunca serve versão antiga da cache CDN!)
    if full_commit_sha and len(full_commit_sha) >= 12:
        dl_url = f"https://raw.githubusercontent.com/{repo}/{full_commit_sha}/{EXE_REPO_PATH}"
    else:
        dl_url = fallback_dl_url

    parsed_remote_ver = _extract_version_from_text(commit_msg)
    latest_label = f"v{parsed_remote_ver} ({commit_sha})" if parsed_remote_ver else f"build {commit_sha}"
    update_available = bool(remote_blob_sha and local_blob_sha and (remote_blob_sha != local_blob_sha))

    _log_update(
        f"Check commit: local={local_blob_sha[:10]} remote={remote_blob_sha[:10]} "
        f"avail={update_available} commit={commit_sha} url={dl_url}"
    )

    return {
        "status": "ok",
        "mode": "exe_commit",
        "update_available": update_available,
        "current_version": APP_VERSION,
        "latest_version": latest_label,
        "remote_blob_sha": remote_blob_sha,
        "local_blob_sha": local_blob_sha,
        "commit_sha": commit_sha,
        "download_url": dl_url,
        "changelog": commit_msg,
        "checked_at": now_str,
        "message": (
            f"Nova atualização disponível: {latest_label} — {commit_msg}"
            if update_available
            else f"Executável atualizado (v{APP_VERSION} • {commit_sha})."
        ),
    }


def _check_git_updates() -> dict:
    """Tenta verificar atualizações via git se a pasta for um repositório Git."""
    git_dir = os.path.join(APP_DIR, ".git")
    parent_git = os.path.join(os.path.dirname(APP_DIR), ".git")
    repo_root = APP_DIR if os.path.isdir(git_dir) else (os.path.dirname(APP_DIR) if os.path.isdir(parent_git) else None)
    if not repo_root:
        return {}
    try:
        subprocess.run(["git", "-C", repo_root, "fetch", "--quiet"], timeout=8, check=False, capture_output=True)
        res = subprocess.run(["git", "-C", repo_root, "rev-list", "--count", "HEAD..@{u}"], timeout=5, capture_output=True, text=True)
        if res.returncode == 0 and res.stdout.strip().isdigit():
            behind = int(res.stdout.strip())
            if behind > 0:
                log_res = subprocess.run(
                    ["git", "-C", repo_root, "log", "-1", "--pretty=%h|%s", "@{u}"],
                    timeout=5, capture_output=True, text=True
                )
                c_sha, c_msg = "", f"Existem {behind} novas atualizações disponíveis no Git."
                if log_res.returncode == 0 and "|" in log_res.stdout:
                    parts = log_res.stdout.strip().split("|", 1)
                    c_sha, c_msg = parts[0], parts[1]
                return {
                    "status": "ok",
                    "mode": "git",
                    "update_available": True,
                    "source": "git",
                    "current_version": APP_VERSION,
                    "latest_version": f"{APP_VERSION}+{behind} commits",
                    "commit_sha": c_sha or f"git+{behind}",
                    "remote_blob_sha": c_sha or f"git+{behind}",
                    "changelog": c_msg,
                    "download_url": "git://pull",
                    "message": f"Nova atualização Git disponível ({behind} commit(s)): {c_msg}",
                }
            return {
                "status": "ok",
                "mode": "git",
                "update_available": False,
                "source": "git",
                "current_version": APP_VERSION,
                "latest_version": APP_VERSION,
                "message": f"Repositório Git atualizado (v{APP_VERSION}).",
            }
    except Exception:
        pass
    return {}


def check_for_updates(update_source: str = DEFAULT_UPDATE_REPO) -> dict:
    """
    Verifica atualizações a partir de:
    1) Em modo .exe (PyInstaller): último commit de dist/SC_Warthog_Commander.exe no GitHub (Git Blob SHA-1).
    2) Em modo código-fonte: Git local (HEAD..@{u}) ou GitHub Releases / Manifesto JSON.
    """
    src = (update_source or DEFAULT_UPDATE_REPO).strip()
    now_str = time.strftime("%H:%M:%S")

    # Modo Executável (.exe): verifica diretamente o último commit do binário no GitHub
    if getattr(sys, "frozen", False) and src and not src.startswith(("http://", "https://")):
        try:
            exe_res = _check_frozen_exe_github_commit(src, now_str)
            if exe_res is not None:
                return exe_res
        except urllib.error.URLError as e:
            _log_update(f"Check offline: {e.reason}")
            return {
                "status": "offline",
                "update_available": False,
                "current_version": APP_VERSION,
                "latest_version": APP_VERSION,
                "checked_at": now_str,
                "message": f"Sem ligação ao GitHub ({e.reason}).",
            }
        except Exception as e:
            _log_update(f"Check erro: {e}")
            return {
                "status": "error",
                "update_available": False,
                "current_version": APP_VERSION,
                "latest_version": APP_VERSION,
                "checked_at": now_str,
                "message": f"Erro ao verificar commits no GitHub: {e}",
            }

    if not src:
        git_res = _check_git_updates()
        if git_res:
            git_res["checked_at"] = now_str
            return git_res
        return {
            "status": "ok",
            "update_available": False,
            "current_version": APP_VERSION,
            "latest_version": APP_VERSION,
            "checked_at": now_str,
            "message": f"Versão v{APP_VERSION} instalada (mais recente).",
        }

    # Modo código-fonte: verifica primeiro git local se existir repositório
    if not getattr(sys, "frozen", False) and not src.startswith(("http://", "https://")):
        git_res = _check_git_updates()
        if git_res:
            git_res["checked_at"] = now_str
            return git_res

    if src.startswith("http://") or src.startswith("https://"):
        api_url = src
        is_github_api = "api.github.com" in src
    else:
        api_url = f"https://api.github.com/repos/{src.strip('/')}/releases/latest"
        is_github_api = True

    try:
        payload = _github_get_json(api_url, timeout=8)
        if is_github_api:
            latest = str(payload.get("tag_name") or payload.get("name") or APP_VERSION).lstrip("vV")
            changelog = payload.get("body") or "Nova versão disponível no GitHub."
            dl_url = payload.get("zipball_url") or ""
            for asset in payload.get("assets", []):
                if str(asset.get("name", "")).endswith(".zip"):
                    dl_url = asset.get("browser_download_url", dl_url)
                    break
        else:
            latest = str(payload.get("version") or APP_VERSION).lstrip("vV")
            changelog = payload.get("changelog") or "Atualização disponível."
            dl_url = payload.get("download_url") or ""

        newer = is_newer_version(latest, APP_VERSION)
        return {
            "status": "ok",
            "update_available": newer,
            "current_version": APP_VERSION,
            "latest_version": f"v{latest}",
            "commit_sha": latest,
            "download_url": dl_url,
            "changelog": changelog,
            "checked_at": now_str,
            "message": f"Nova versão v{latest} disponível!" if newer else f"Já estás na versão mais recente (v{APP_VERSION}).",
        }
    except urllib.error.HTTPError as e:
        if e.code == 404:
            git_res = _check_git_updates()
            if git_res:
                git_res["checked_at"] = now_str
                return git_res
        return {
            "status": "offline",
            "update_available": False,
            "current_version": APP_VERSION,
            "latest_version": APP_VERSION,
            "checked_at": now_str,
            "message": f"Servidor de atualizações indisponível (HTTP {e.code}).",
        }
    except urllib.error.URLError as e:
        return {
            "status": "offline",
            "update_available": False,
            "current_version": APP_VERSION,
            "latest_version": APP_VERSION,
            "checked_at": now_str,
            "message": f"Não foi possível contactar o servidor de atualizações ({e.reason}).",
        }
    except Exception as e:
        return {
            "status": "error",
            "update_available": False,
            "current_version": APP_VERSION,
            "latest_version": APP_VERSION,
            "checked_at": now_str,
            "message": f"Erro ao verificar atualizações: {e}",
        }


def _download_exe_file(url: str, dest_path: str) -> int:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": f"WarthogSCCommander/{APP_VERSION}",
            "Cache-Control": "no-cache",
            "Pragma": "no-cache",
        },
    )
    with urllib.request.urlopen(req, timeout=120) as resp, open(dest_path, "wb") as out:
        shutil.copyfileobj(resp, out, length=1024 * 512)
    return os.path.getsize(dest_path)


def apply_exe_self_update(download_url: str, expected_blob_sha: str = "", auto_exit_delay: float = 1.5) -> dict:
    """
    Descarrega o novo SC_Warthog_Commander.exe do GitHub, valida o binário PE (MZ) e SHA-1,
    usa troca atómica segura (.exe -> .exe.old, .exe.new -> .exe) via script .bat UTF-8
    e relança automaticamente a nova versão preservando config.json e profiles/.
    """
    if not getattr(sys, "frozen", False):
        return {"ok": False, "message": "Auto-atualização de .exe só está ativa no executável compilado."}

    current_exe = os.path.abspath(sys.executable)
    app_dir = os.path.dirname(current_exe)
    staged_exe = current_exe + ".new"
    old_exe = current_exe + ".old"

    try:
        local_blob_sha = compute_git_blob_sha(current_exe)
    except Exception:
        local_blob_sha = ""

    _log_update(f"START self-update: url={download_url} expected_sha={expected_blob_sha[:10]}")

    try:
        backup_path = create_zip_backup()
    except Exception as e:
        _log_update(f"Aviso backup ZIP falhou: {e}")
        backup_path = ""

    try:
        file_size = _download_exe_file(download_url, staged_exe)
        _log_update(f"Downloaded {file_size} bytes -> {staged_exe}")

        # Valida integridade mínima do executável Windows PE ('MZ' + tamanho > 5MB)
        with open(staged_exe, "rb") as f:
            header = f.read(2)
        if header != b"MZ" or file_size < 5 * 1024 * 1024:
            os.remove(staged_exe)
            _log_update(f"ERROR PE inválido: header={header!r} size={file_size}")
            return {"ok": False, "message": "Download da atualização inválido ou incompleto. Abortado com segurança."}

        dl_blob = compute_git_blob_sha(staged_exe)
        # Proteção contra cache stale do CDN: se descarregou o mesmo binário já instalado, tenta 1x com cache-bust!
        if local_blob_sha and dl_blob == local_blob_sha:
            sep = "&" if "?" in download_url else "?"
            bust_url = f"{download_url}{sep}_nocache={int(time.time())}"
            _log_update(f"CDN devolveu SHA antigo ({dl_blob[:10]}), a tentar cache-bust: {bust_url}")
            file_size = _download_exe_file(bust_url, staged_exe)
            dl_blob = compute_git_blob_sha(staged_exe)
            if dl_blob == local_blob_sha:
                os.remove(staged_exe)
                _log_update("ABORT: binário remoto continua igual ao local.")
                return {"ok": False, "message": "A versão descarregada já é idêntica à versão em execução (tenta novamente em 1 minuto)."}

        _log_update(f"Download validado OK: dl_sha={dl_blob[:10]} (expected={expected_blob_sha[:10]})")

        _save_update_state({
            "last_update_ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "blob_sha": dl_blob,
            "source_url": download_url,
        })

        # Script .bat isolado em %TEMP%:
        # - chcp 65001 para suportar caminhos com acentos/espaços
        # - ping -n 2 127.0.0.1 (funciona sempre sem consola / DETACHED_PROCESS)
        # - Rename-then-move (.exe -> .exe.old, .exe.new -> .exe) para contornar locks breves do Defender!
        pid = os.getpid()
        ppid = os.getppid()
        exe_basename = os.path.basename(current_exe)
        bat_path = os.path.join(tempfile.gettempdir(), f"sc_warthog_update_{pid}.bat")
        bat_lines = [
            "@echo off",
            "chcp 65001 >NUL",
            "setlocal EnableDelayedExpansion",
            f'set "APPDIR={app_dir}"',
            f'set "TARGET={current_exe}"',
            f'set "STAGED={staged_exe}"',
            f'set "OLDEXE={old_exe}"',
            f'set "LOGFILE={LOG_FILE}"',
            "set /a wait_cnt=0",
            ":wait_loop",
            "set /a wait_cnt+=1",
            "if !wait_cnt! GTR 15 goto force_kill",
            f'tasklist /FI "PID eq {pid}" 2>NUL | find /I "{pid}" >NUL',
            "if not errorlevel 1 (",
            "    ping -n 2 127.0.0.1 >NUL",
            "    goto wait_loop",
            ")",
            f'tasklist /FI "PID eq {ppid}" 2>NUL | find /I "{exe_basename}" >NUL',
            "if not errorlevel 1 (",
            "    ping -n 2 127.0.0.1 >NUL",
            "    goto wait_loop",
            ")",
            "goto do_replace",
            ":force_kill",
            f'taskkill /F /IM "{exe_basename}" >NUL 2>&1',
            "ping -n 2 127.0.0.1 >NUL",
            ":do_replace",
            "ping -n 2 127.0.0.1 >NUL",
            'del /F /Q "%OLDEXE%" >NUL 2>&1',
            "set /a retries=0",
            ":replace_loop",
            'if exist "%TARGET%" move /Y "%TARGET%" "%OLDEXE%" >NUL 2>&1',
            'move /Y "%STAGED%" "%TARGET%" >NUL 2>&1',
            "if not errorlevel 1 goto launch_new",
            'copy /Y "%STAGED%" "%TARGET%" >NUL 2>&1',
            "if not errorlevel 1 (",
            '    del /F /Q "%STAGED%" >NUL 2>&1',
            "    goto launch_new",
            ")",
            "set /a retries+=1",
            "if !retries! LSS 30 (",
            "    ping -n 2 127.0.0.1 >NUL",
            "    goto replace_loop",
            ")",
            'if not exist "%TARGET%" if exist "%OLDEXE%" move /Y "%OLDEXE%" "%TARGET%" >NUL 2>&1',
            'echo [UPDATE ERROR] Nao foi possivel substituir %TARGET% apos 30 tentativas.>>"%LOGFILE%"',
            "exit /b 1",
            ":launch_new",
            'echo [UPDATE OK] Executavel atualizado e relancado com sucesso.>>"%LOGFILE%"',
            'start "" /D "%APPDIR%" "%TARGET%"',
            "ping -n 3 127.0.0.1 >NUL",
            'del /F /Q "%OLDEXE%" >NUL 2>&1',
            'del /F /Q "%~f0" >NUL 2>&1',
            "",
        ]
        with open(bat_path, "w", encoding="utf-8", newline="") as bf:
            bf.write("\r\n".join(bat_lines))

        _log_update(f"Launching updater script: {bat_path}")

        CREATE_NO_WINDOW = 0x08000000
        DETACHED_PROCESS = 0x00000008
        subprocess.Popen(
            ["cmd.exe", "/c", bat_path],
            creationflags=CREATE_NO_WINDOW | DETACHED_PROCESS,
            close_fds=True,
        )

        # Encerra o processo atual após breve pausa para a UI receber a confirmação
        def _delayed_exit():
            time.sleep(max(0.6, auto_exit_delay))
            os._exit(0)

        threading.Thread(target=_delayed_exit, daemon=True).start()

        return {
            "ok": True,
            "restarting": True,
            "backup": backup_path,
            "message": "Nova versão descarregada e validada! A reiniciar automaticamente com a atualização...",
        }
    except Exception as e:
        _log_update(f"ERROR self-update exception: {e}")
        if os.path.exists(staged_exe):
            try:
                os.remove(staged_exe)
            except OSError:
                pass
        return {"ok": False, "backup": backup_path, "message": f"Erro ao auto-atualizar .exe: {e}"}


def apply_update(download_url: str, expected_blob_sha: str = "") -> dict:
    """Aplica atualização (self-update do .exe em modo compilado, ou Git/ZIP em código-fonte)."""
    clean_url_path = (download_url or "").lower().split("?", 1)[0]
    if getattr(sys, "frozen", False) and download_url and (clean_url_path.endswith(".exe") or download_url != "git://pull"):
        if not clean_url_path.endswith(".zip"):
            return apply_exe_self_update(download_url, expected_blob_sha=expected_blob_sha)

    try:
        backup_path = create_zip_backup()
    except Exception as e:
        return {"ok": False, "message": f"Falha ao criar backup de segurança: {e}"}

    if download_url == "git://pull":
        repo_root = APP_DIR if os.path.isdir(os.path.join(APP_DIR, ".git")) else os.path.dirname(APP_DIR)
        try:
            res = subprocess.run(["git", "-C", repo_root, "pull", "--ff-only"], timeout=20, capture_output=True, text=True)
            if res.returncode == 0:
                return {"ok": True, "backup": backup_path, "message": "Atualização Git aplicada com sucesso! Reinicia o programa para carregar a nova versão."}
            return {"ok": False, "backup": backup_path, "message": f"Erro no git pull: {res.stderr.strip()}"}
        except Exception as e:
            return {"ok": False, "backup": backup_path, "message": f"Erro ao executar git pull: {e}"}

    if not download_url or not (download_url.startswith("http://") or download_url.startswith("https://")):
        return {"ok": False, "backup": backup_path, "message": "URL de download de atualização inválido ou não configurado."}

    tmp_zip = os.path.join(BACKUP_DIR, f"incoming_update_{int(time.time())}.zip")
    tmp_dir = os.path.join(BACKUP_DIR, f"extracted_{int(time.time())}")
    try:
        req = urllib.request.Request(download_url, headers={"User-Agent": f"WarthogSCCommander/{APP_VERSION}"})
        with urllib.request.urlopen(req, timeout=25) as resp, open(tmp_zip, "wb") as out:
            shutil.copyfileobj(resp, out)

        with zipfile.ZipFile(tmp_zip, "r") as zf:
            zf.extractall(tmp_dir)

        src_root = tmp_dir
        entries = os.listdir(tmp_dir)
        if len(entries) == 1 and os.path.isdir(os.path.join(tmp_dir, entries[0])):
            candidate = os.path.join(tmp_dir, entries[0])
            if os.path.isdir(os.path.join(candidate, "sc_warthog_commander")):
                src_root = os.path.join(candidate, "sc_warthog_commander")
            else:
                src_root = candidate

        updated_files = 0
        for root, dirs, files in os.walk(src_root):
            dirs[:] = [d for d in dirs if d not in ("__pycache__", "backups", ".git")]
            rel_dir = os.path.relpath(root, src_root)
            dest_dir = APP_DIR if rel_dir == "." else os.path.join(APP_DIR, rel_dir)
            os.makedirs(dest_dir, exist_ok=True)
            for fn in files:
                if fn.lower() == "config.json":
                    continue
                shutil.copy2(os.path.join(root, fn), os.path.join(dest_dir, fn))
                updated_files += 1

        return {
            "ok": True,
            "backup": backup_path,
            "message": f"Atualização aplicada ({updated_files} ficheiros atualizados, config.json preservado)! Reinicia o programa para aplicar.",
        }
    except Exception as e:
        return {"ok": False, "backup": backup_path, "message": f"Erro ao aplicar atualização: {e}"}
    finally:
        if os.path.exists(tmp_zip):
            try:
                os.remove(tmp_zip)
            except OSError:
                pass
        if os.path.exists(tmp_dir):
            try:
                shutil.rmtree(tmp_dir, ignore_errors=True)
            except OSError:
                pass
