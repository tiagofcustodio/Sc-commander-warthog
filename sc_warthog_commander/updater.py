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

APP_VERSION = "6.4.0"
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
    # Se a versão remota for mais antiga do que a versão local já compilada, nunca pede downgrade!
    is_remote_older = bool(parsed_remote_ver and _parse_version(parsed_remote_ver) < _parse_version(APP_VERSION))
    update_available = bool(
        remote_blob_sha
        and local_blob_sha
        and (remote_blob_sha != local_blob_sha)
        and (not is_remote_older)
    )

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


def _build_clean_subprocess_env() -> dict:
    """
    Constrói um ambiente 100% limpo para o script de atualização e para o novo .exe.
    CRÍTICO em PyInstaller --onefile: o processo filho herda _PYI_ARCHIVE_FILE,
    _PYI_APPLICATION_HOME_DIR, _PYI_PARENT_PROCESS_LEVEL e _MEIPASS do processo antigo;
    se não forem removidas, o novo .exe tenta ler a pasta temporária _MEI apagada do antigo
    e fecha silenciosamente sem arrancar!
    """
    clean = {}
    meipass = str(getattr(sys, "_MEIPASS", "") or "").lower().rstrip("\\/")
    drop_exact = {"TCL_LIBRARY", "TK_LIBRARY", "PYTHONHOME", "PYTHONPATH"}

    for k, v in os.environ.items():
        ku = k.upper()
        if ku.startswith("_PYI_") or ku.startswith("_MEIPASS") or ku in drop_exact:
            continue
        if ku == "PATH" and meipass:
            parts = [p for p in v.split(os.pathsep) if p.strip().lower().rstrip("\\/") != meipass]
            clean[k] = os.pathsep.join(parts)
        else:
            clean[k] = v
    return clean


def _ps_single_quote(val: str) -> str:
    """Escapa uma string para literal PowerShell com plicas simples ('...')."""
    return "'" + str(val or "").replace("'", "''") + "'"


def _build_update_ps1_content(
    app_dir: str,
    current_exe: str,
    staged_exe: str,
    old_exe: str,
    log_file: str,
    download_url: str = "",
    expected_sha: str = "",
) -> str:
    """
    Gera um script PowerShell (.ps1) isolado e 100% independente de PID/PC/WMI que:
      1. Limpa variáveis internas do PyInstaller (_PYI_*, _MEIPASS*).
      2. Aguarda/encerra TODAS as instâncias do programa antigo pelo NOME (Get-Process -Name / Stop-Process)
         ANTES de iniciar qualquer download ou substituição!
      3. SÓ DEPOIS de o programa antigo estar 100% fechado: descarrega o novo .exe (se download_url
         fornecido), valida o cabeçalho PE ('MZ'), tamanho (>5MB) e substitui atomicamente.
      4. Relança o novo .exe via Start-Process (com fallback cmd start e explorer.exe)
         e VERIFICA pelo nome do programa se o novo processo arrancou com sucesso.
    """
    exe_basename = os.path.basename(current_exe)
    proc_name = os.path.splitext(exe_basename)[0]

    return f"""$ErrorActionPreference = 'SilentlyContinue'
try {{
    $Host.UI.RawUI.WindowTitle = 'SC HOTAS Commander - Atualizador'
}} catch {{}}

$AppDir      = {_ps_single_quote(app_dir)}
$Target      = {_ps_single_quote(current_exe)}
$Staged      = {_ps_single_quote(staged_exe)}
$OldExe      = {_ps_single_quote(old_exe)}
$ExeName     = {_ps_single_quote(exe_basename)}
$ProcName    = {_ps_single_quote(proc_name)}
$LogFile     = {_ps_single_quote(log_file)}
$DownloadUrl = {_ps_single_quote(download_url)}
$ExpectedSha = {_ps_single_quote(expected_sha)}

function Write-UpdLog([string]$msg) {{
    try {{
        Write-Host $msg
        $ts = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
        Add-Content -LiteralPath $LogFile -Value "[$ts] [UPDATER] $msg" -Encoding UTF8
    }} catch {{}}
}}

Write-Host '============================================================'
Write-Host '   SC HOTAS COMMANDER - ATUALIZACAO AUTOMATICA'
Write-Host '============================================================'
Write-UpdLog "[1/4] A aguardar encerramento do programa antigo '$ProcName' ($ExeName)..."

# 1. Limpa variaveis PyInstaller herdadas do processo antigo (evita crash silencioso no relancamento --onefile!)
Get-ChildItem Env: | Where-Object {{
    $_.Name -match '^(_PYI_|_MEIPASS)' -or $_.Name -in @('TCL_LIBRARY','TK_LIBRARY','PYTHONHOME','PYTHONPATH')
}} | ForEach-Object {{
    Remove-Item -Path ("Env:" + $_.Name) -ErrorAction SilentlyContinue
}}

# Aguarda 1.5s para o programa antigo concluir o fecho limpo apos o clique em Atualizar
Start-Sleep -Milliseconds 1500

# 2. GATE OBRIGATORIO: O update SO PODE INICIAR depois de ZERO instancias do programa antigo estarem abertas!
for ($attempt = 1; $attempt -le 25; $attempt++) {{
    $procs = @(Get-Process -Name $ProcName -ErrorAction SilentlyContinue)
    if ($procs.Count -eq 0) {{
        break
    }}
    if ($attempt -ge 2) {{
        Write-UpdLog "A encerrar $($procs.Count) instancia(s) antiga(s) por nome '$ProcName' (tentativa $attempt)..."
        foreach ($p in $procs) {{
            try {{ Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue }} catch {{}}
        }}
        try {{
            $tk = Start-Process -FilePath 'taskkill.exe' -ArgumentList @('/F','/T','/IM',$ExeName) -WindowStyle Hidden -PassThru -ErrorAction SilentlyContinue
            if ($tk) {{ $null = $tk.WaitForExit(3000) }}
        }} catch {{}}
    }}
    Start-Sleep -Milliseconds 700
}}

$remaining = @(Get-Process -Name $ProcName -ErrorAction SilentlyContinue)
if ($remaining.Count -gt 0) {{
    Write-UpdLog "[UPDATE ERROR] O programa antigo '$ProcName' ainda esta em execucao. Fecha-o manualmente e tenta novamente."
    Start-Sleep -Seconds 5
    exit 1
}}

Write-UpdLog "[2/4] Programa antigo 100% fechado! A iniciar atualizacao..."
Start-Sleep -Milliseconds 400

# 3. Se o download foi adiado para depois do fecho do programa antigo, descarrega e valida AGORA
if ($DownloadUrl -and (-not (Test-Path -LiteralPath $Staged))) {{
    try {{
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 -bor [Net.SecurityProtocolType]::Tls13
    }} catch {{
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    }}

    $dlOk = $false
    for ($d = 1; $d -le 2; $d++) {{
        try {{
            $urlTry = $DownloadUrl
            if ($d -gt 1) {{
                $sep = if ($urlTry.Contains('?')) {{ '&' }} else {{ '?' }}
                $urlTry = "$urlTry$($sep)_nocache=$([int][double]::Parse((Get-Date -UFormat %s)))"
            }}
            Write-UpdLog "A descarregar nova versao do GitHub (tentativa $d)..."
            $wc = New-Object System.Net.WebClient
            $wc.Headers.Add('User-Agent', 'WarthogSCCommander-Updater/6.2')
            $wc.Headers.Add('Cache-Control', 'no-cache')
            $wc.DownloadFile($urlTry, $Staged)
            $wc.Dispose()

            if (Test-Path -LiteralPath $Staged) {{
                $fi = Get-Item -LiteralPath $Staged
                $fs = [System.IO.File]::OpenRead($Staged)
                $hdr = New-Object byte[] 2
                $null = $fs.Read($hdr, 0, 2)
                $fs.Close()
                if ($fi.Length -ge 5242880 -and $hdr[0] -eq 77 -and $hdr[1] -eq 90) {{
                    Write-UpdLog "Download validado OK ($([math]::Round($fi.Length / 1MB, 1)) MB, PE/MZ valido)."
                    $dlOk = $true
                    break
                }} else {{
                    Write-UpdLog "Download invalido ou incompleto ($($fi.Length) bytes). A remover ficheiro temporario..."
                    Remove-Item -LiteralPath $Staged -Force -ErrorAction SilentlyContinue
                }}
            }}
        }} catch {{
            Write-UpdLog "Erro no download (tentativa $d): $($_.Exception.Message)"
            Remove-Item -LiteralPath $Staged -Force -ErrorAction SilentlyContinue
            Start-Sleep -Seconds 2
        }}
    }}

    if (-not $dlOk) {{
        Write-UpdLog "[UPDATE ERROR] Falha ao descarregar nova versao. A reabrir a versao atual..."
        Start-Process -FilePath $Target -WorkingDirectory $AppDir -ErrorAction SilentlyContinue
        Start-Sleep -Seconds 4
        Remove-Item -LiteralPath $MyInvocation.MyCommand.Path -Force -ErrorAction SilentlyContinue
        exit 1
    }}
}}

Write-UpdLog "[3/4] A substituir executavel '$ExeName'..."

# 4. Substitui o executavel de forma atomica com retentativas (contorna lock temporario do Defender)
if (Test-Path -LiteralPath $OldExe) {{
    Remove-Item -LiteralPath $OldExe -Force -ErrorAction SilentlyContinue
}}

$replaced = $false
for ($r = 1; $r -le 30; $r++) {{
    try {{
        if (Test-Path -LiteralPath $Target) {{
            Move-Item -LiteralPath $Target -Destination $OldExe -Force -ErrorAction Stop
        }}
        Move-Item -LiteralPath $Staged -Destination $Target -Force -ErrorAction Stop
        $replaced = $true
        break
    }} catch {{
        try {{
            Copy-Item -LiteralPath $Staged -Destination $Target -Force -ErrorAction Stop
            Remove-Item -LiteralPath $Staged -Force -ErrorAction SilentlyContinue
            $replaced = $true
            break
        }} catch {{}}
        Get-Process -Name $ProcName -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
        Start-Sleep -Milliseconds 1000
    }}
}}

if (-not $replaced) {{
    if ((-not (Test-Path -LiteralPath $Target)) -and (Test-Path -LiteralPath $OldExe)) {{
        Move-Item -LiteralPath $OldExe -Destination $Target -Force -ErrorAction SilentlyContinue
    }}
    Write-UpdLog "[UPDATE ERROR] Nao foi possivel substituir '$Target' apos 30 tentativas."
    Start-Sleep -Seconds 5
    exit 1
}}

Write-UpdLog "[4/4] Executavel atualizado! A iniciar a nova versao '$ExeName'..."

# 5. Relanca o novo executavel e confirma pelo NOME do programa se esta realmente em execucao
$launched = $false
try {{
    Start-Process -FilePath $Target -WorkingDirectory $AppDir -ErrorAction Stop
}} catch {{
    Write-UpdLog "Aviso Start-Process: $($_.Exception.Message)"
}}

Start-Sleep -Milliseconds 2500
if (@(Get-Process -Name $ProcName -ErrorAction SilentlyContinue).Count -gt 0) {{
    $launched = $true
}}

if (-not $launched) {{
    Write-UpdLog "'$ProcName' nao detetado apos Start-Process; a tentar fallback cmd start..."
    try {{
        Start-Process -FilePath 'cmd.exe' -ArgumentList @('/c','start','""','/D',$AppDir,$Target) -WindowStyle Hidden -ErrorAction SilentlyContinue
    }} catch {{}}
    Start-Sleep -Milliseconds 2500
    if (@(Get-Process -Name $ProcName -ErrorAction SilentlyContinue).Count -gt 0) {{
        $launched = $true
    }}
}}

if (-not $launched) {{
    Write-UpdLog "'$ProcName' nao detetado apos cmd start; a tentar fallback explorer.exe..."
    try {{
        Start-Process -FilePath 'explorer.exe' -ArgumentList @($Target) -ErrorAction SilentlyContinue
    }} catch {{}}
    Start-Sleep -Milliseconds 2500
    if (@(Get-Process -Name $ProcName -ErrorAction SilentlyContinue).Count -gt 0) {{
        $launched = $true
    }}
}}

if ($launched) {{
    Write-UpdLog "[UPDATE OK] Novo '$ProcName' confirmado em execucao!"
}} else {{
    Write-UpdLog "[UPDATE WARN] Relancamento disparado, mas processo '$ProcName' nao foi detetado em 7.5s."
}}

Start-Sleep -Milliseconds 1500
if (Test-Path -LiteralPath $OldExe) {{
    Remove-Item -LiteralPath $OldExe -Force -ErrorAction SilentlyContinue
}}
Remove-Item -LiteralPath $MyInvocation.MyCommand.Path -Force -ErrorAction SilentlyContinue
"""


def _get_powershell_exe() -> str:
    sys_root = os.environ.get("SystemRoot") or r"C:\Windows"
    ps_path = os.path.join(sys_root, "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    return ps_path if os.path.exists(ps_path) else "powershell.exe"


def apply_exe_self_update(
    download_url: str,
    expected_blob_sha: str = "",
    auto_exit_delay: float = 0.7,
    on_before_exit=None,
) -> dict:
    """
    Fluxo seguro em 2 fases exigido pelo utilizador:
      1. Só corre quando o utilizador clica explicitamente em 'Atualizar Agora'.
      2. Cria backup ZIP de segurança, lança o atualizador externo PowerShell (janela de progresso)
         e FECHA IMEDIATAMENTE o programa antigo!
      3. O atualizador externo AGUARDA que ZERO instâncias do programa antigo estejam em execução
         (pelo nome do programa) e SÓ DEPOIS descarrega, substitui e inicia a nova versão!
    """
    if not getattr(sys, "frozen", False):
        return {"ok": False, "message": "Auto-atualização de .exe só está ativa no executável compilado."}

    if not download_url or not download_url.startswith(("http://", "https://")):
        return {"ok": False, "message": "URL de atualização inválido."}

    current_exe = os.path.abspath(sys.executable)
    app_dir = os.path.dirname(current_exe)
    staged_exe = current_exe + ".new"
    old_exe = current_exe + ".old"

    _log_update(f"USER CONFIRMED self-update: url={download_url} expected_sha={expected_blob_sha[:10]}")

    try:
        backup_path = create_zip_backup()
    except Exception as e:
        _log_update(f"Aviso backup ZIP falhou: {e}")
        backup_path = ""

    try:
        # Remove qualquer .new antigo órfão para garantir download limpo APÓS fechar o programa antigo
        if os.path.exists(staged_exe):
            try:
                os.remove(staged_exe)
            except OSError:
                pass

        _save_update_state({
            "last_update_ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "blob_sha": expected_blob_sha,
            "source_url": download_url,
        })

        ps1_path = os.path.join(tempfile.gettempdir(), f"sc_warthog_update_{int(time.time())}.ps1")
        ps1_content = _build_update_ps1_content(
            app_dir=app_dir,
            current_exe=current_exe,
            staged_exe=staged_exe,
            old_exe=old_exe,
            log_file=LOG_FILE,
            download_url=download_url,
            expected_sha=expected_blob_sha,
        )
        with open(ps1_path, "w", encoding="utf-8-sig", newline="\r\n") as pf:
            pf.write(ps1_content)

        _log_update(f"Launching external PowerShell updater (waits for '{os.path.basename(current_exe)}' to close first): {ps1_path}")

        clean_env = _build_clean_subprocess_env()
        CREATE_NEW_CONSOLE = 0x00000010
        CREATE_NEW_PROCESS_GROUP = 0x00000200
        CREATE_BREAKAWAY_FROM_JOB = 0x01000000
        ps_exe = _get_powershell_exe()
        ps_cmd = [
            ps_exe,
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy", "Bypass",
            "-File", ps1_path,
        ]
        try:
            subprocess.Popen(
                ps_cmd,
                cwd=tempfile.gettempdir(),
                env=clean_env,
                creationflags=CREATE_NEW_CONSOLE | CREATE_NEW_PROCESS_GROUP | CREATE_BREAKAWAY_FROM_JOB,
                close_fds=True,
            )
        except OSError:
            subprocess.Popen(
                ps_cmd,
                cwd=tempfile.gettempdir(),
                env=clean_env,
                creationflags=CREATE_NEW_CONSOLE | CREATE_NEW_PROCESS_GROUP,
                close_fds=True,
            )

        # Fecha o programa antigo imediatamente após breve pausa para a UI receber a resposta
        def _delayed_exit():
            time.sleep(max(0.4, auto_exit_delay))
            if callable(on_before_exit):
                try:
                    on_before_exit()
                except Exception:
                    pass
            os._exit(0)

        threading.Thread(target=_delayed_exit, daemon=True).start()

        return {
            "ok": True,
            "restarting": True,
            "closing_for_update": True,
            "backup": backup_path,
            "message": "A fechar o programa antigo... A atualização vai iniciar assim que encerrar!",
        }
    except Exception as e:
        _log_update(f"ERROR self-update exception: {e}")
        return {"ok": False, "backup": backup_path, "message": f"Erro ao iniciar atualizador: {e}"}


def apply_update(download_url: str, expected_blob_sha: str = "", on_before_exit=None) -> dict:
    """Aplica atualização (self-update do .exe em modo compilado, ou Git/ZIP em código-fonte)."""
    clean_url_path = (download_url or "").lower().split("?", 1)[0]
    if getattr(sys, "frozen", False) and download_url and (clean_url_path.endswith(".exe") or download_url != "git://pull"):
        if not clean_url_path.endswith(".zip"):
            return apply_exe_self_update(
                download_url,
                expected_blob_sha=expected_blob_sha,
                on_before_exit=on_before_exit,
            )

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
