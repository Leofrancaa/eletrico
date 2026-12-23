"""Interface do Analisador (entrada do executável).

Janela nativa com interface HTML (pywebview + WebView2 do Windows). Não sobe servidor:
o HTML é carregado direto e chama o Python pela ponte js_api.

Rodar sem compilar:  python app_gui.py
Gerar o .exe:        build_exe.bat
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
import traceback
import webbrowser
from pathlib import Path

import webview

from analisador import DESENVOLVIDO_POR, IDEALIZADO_POR, __version__
from analisador import i18n
from analisador.i18n import campo, t
from analisador.avaliacao import carregar_requisitos, info_checklist
from analisador.pipeline import analisar_pdf
from analisador.dwg import nome_projeto
from analisador.regras import CONFORME, EVIDENCIA_INSUFICIENTE, NAO_CONFORME
from analisador import parametros
from analisador.avaliacao import acoes_ta
from analisador.relatorio import parametros_pendentes, texto_ta, titulo


def _recurso(rel: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / rel


def _dialogo(nome: str):
    """Compatível com pywebview 4.x (OPEN_DIALOG) e 5.x+ (FileDialog.OPEN)."""
    fd = getattr(webview, "FileDialog", None)
    if fd is not None:
        return getattr(fd, nome)
    return getattr(webview, f"{nome}_DIALOG")


def _arquivo_config() -> Path:
    """Preferências do usuário (idioma). Fica no perfil do Windows: a pasta do .exe pode ser somente leitura."""
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or str(Path.home())
    return Path(base) / "ElectricalDiagramAnalyzer" / "config.json"


def _ler_config() -> dict:
    try:
        return json.loads(_arquivo_config().read_text(encoding="utf-8"))
    except Exception:
        return {}


def _salvar_config(**valores) -> None:
    try:
        cfg = _ler_config()
        cfg.update(valores)
        destino = _arquivo_config()
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass  # sem permissão de escrita: só não lembra o idioma na próxima vez


class Api:
    def __init__(self):
        self._janela = None  # atributos com "_" não são expostos ao JavaScript
        self._relatorios: set[str] = set()  # HTMLs gerados nesta sessão (os únicos que ler_relatorio entrega)

    # ------------------------------------------------------------ idioma
    def idioma(self):
        return i18n.atual()

    def definir_idioma(self, idioma: str):
        _salvar_config(idioma=i18n.definir(idioma))
        return i18n.atual()

    # ------------------------------------------------------------ diálogos
    def escolher_pdfs(self):
        r = self._janela.create_file_dialog(_dialogo("OPEN"), allow_multiple=True,
                                            file_types=(t("Diagrams (*.pdf;*.dwg;*.dxf)"), t("PDF diagrams (*.pdf)"),
                                                        t("AutoCAD drawings (*.dwg;*.dxf)"), t("All files (*.*)")))
        return list(r) if r else []

    def escolher_saida(self):
        r = self._janela.create_file_dialog(_dialogo("FOLDER"))
        return r[0] if r else None

    def info(self):
        """Dados do rodapé e estado da IA local (chamado pela interface ao abrir)."""
        try:
            chk = info_checklist()
        except Exception as e:
            chk = {"fonte": "requisitos.json", "itens": 0, "data": "", "erro": str(e)}
        try:
            from analisador.ia import AvaliadorIA
            ia = AvaliadorIA()
            est = {"ok": ia.disponivel, "modelo": ia.modelo, "motivo": getattr(ia, "motivo", "")}
        except Exception as e:
            est = {"ok": False, "modelo": "", "motivo": f"{type(e).__name__}: {e}"}
        try:
            carregar_requisitos()  # carrega os parâmetros do cliente (padrão + salvos pelo usuário)
            pend = len(parametros.pendentes())
        except Exception:
            pend = None
        return {"versao": __version__, "idealizado": IDEALIZADO_POR, "desenvolvido": DESENVOLVIDO_POR,
                "checklist": chk, "ia": est, "idioma": i18n.atual(), "parametros_pendentes": pend}

    # ------------------------------------------------------------ parâmetros do cliente
    def parametros(self):
        try:
            carregar_requisitos()
            return {"itens": parametros.listar(i18n.atual()), "arquivo": str(parametros.arquivo_local())}
        except Exception as e:
            return {"erro": f"{type(e).__name__}: {e}", "itens": []}

    def salvar_parametros(self, valores: dict):
        try:
            return {"ok": True, "pendentes": parametros.salvar(valores or {})}
        except Exception as e:
            return {"ok": False, "erro": f"{type(e).__name__}: {e}"}

    def abrir(self, caminho: str):
        """Abre relatório/Excel/pasta no programa padrão do Windows.

        Roda em outra thread e retorna na hora: o os.startfile só volta depois que o outro programa
        abre e rouba o foco, e devolver a resposta à janela nesse momento derrubava o WebView2
        (System.NullReferenceException)."""
        threading.Thread(target=_abrir_externo, args=(caminho,), daemon=True).start()
        return True

    def ler_relatorio(self, caminho: str):
        """HTML do relatório completo, mostrado dentro da janela (iframe srcdoc)."""
        if caminho not in self._relatorios:
            return {"erro": t("report not found: {c}", c=caminho)}
        try:
            return {"html": Path(caminho).read_text(encoding="utf-8")}
        except OSError as e:
            return {"erro": f"{type(e).__name__}: {e}"}

    # ------------------------------------------------------------ análise
    def analisar(self, opcoes: dict):
        threading.Thread(target=self._executar, args=(opcoes,), daemon=True).start()

    def _evento(self, **dados):
        self._janela.evaluate_js(f"window.evento({json.dumps(dados, ensure_ascii=False)})")

    def _executar(self, o: dict):
        # cada trabalho = 1 arquivo, ou vários DWG/DXF da mesma pasta analisados como um projeto só
        trabalhos = o.get("trabalhos") or [[p] for p in o.get("pdfs", [])]
        pdfs = [[Path(p) for p in tr] if len(tr) > 1 else Path(tr[0]) for tr in trabalhos]
        if o.get("idioma"):
            i18n.definir(o["idioma"])  # relatório e mensagens no idioma escolhido na interface
        try:
            reqs = carregar_requisitos()
            ia = None
            if o.get("ia"):
                from analisador.ia import AvaliadorIA
                ia = AvaliadorIA()
                if not ia.disponivel:
                    self._evento(tipo="aviso", msg=t("Analysis done without the local AI. {r}", r=ia.motivo))
            for i, pdf in enumerate(pdfs, 1):
                base = nome_projeto(pdf) if isinstance(pdf, list) else pdf
                saida = Path(o["saida"]) if o.get("saida") else base.parent / "reports"
                self._evento(tipo="inicio", i=i, total=len(pdfs), nome=base.name)
                try:
                    r = analisar_pdf(pdf, saida, reqs, ia=ia, progresso=self._progresso(i))
                except Exception as e:
                    saida.mkdir(parents=True, exist_ok=True)
                    (saida / "error.log").write_text(traceback.format_exc(), encoding="utf-8")
                    self._evento(tipo="erro", i=i, nome=base.name,
                                 msg=t("{erro}. Details in {caminho}", erro=f"{type(e).__name__}: {e}", caminho=saida / "error.log"))
                    continue
                self._relatorios.add(str(r.html))
                self._evento(tipo="ok", i=i, **self._payload(r))
        except Exception as e:
            self._evento(tipo="erro", i=0, nome=t("Could not start the analysis"), msg=f"{type(e).__name__}: {e}")
        finally:
            self._evento(tipo="fim")

    def _progresso(self, i: int):
        """Callback do pipeline -> evento 'progresso' (no máx. ~8 por segundo)."""
        ultimo = {"t": 0.0, "msg": ""}

        def cb(frac: float, msg: str):
            agora = time.monotonic()
            if frac < 1 and agora - ultimo["t"] < 0.12 and msg.split(" ")[0] == ultimo["msg"].split(" ")[0]:
                return
            ultimo.update(t=agora, msg=msg)
            self._evento(tipo="progresso", i=i, frac=round(frac, 3), msg=msg)
        return cb

    @staticmethod
    def _payload(r) -> dict:
        itens = sorted(r.itens, key=lambda x: x.item["linha_excel"])
        ncs = [x for x in itens if x.resultado.status == NAO_CONFORME]
        ncs.sort(key=lambda x: not x.item.get("critico"))
        eis = [x for x in itens if x.resultado.status == EVIDENCIA_INSUFICIENTE]
        eis.sort(key=lambda x: not x.resultado.indicios)  # com indício da IA local primeiro

        def indicios(x):
            return [{"p": ev.pagina, "t": ev.trecho} for ev in x.resultado.indicios]

        def pags(x):
            return ", ".join(sorted({str(e.pagina) for e in x.resultado.evidencias if e.pagina}, key=int))
        acoes = acoes_ta(r.itens)
        return {
            "nome": r.pdf.name, "pct": r.ind["percentual"], "avaliados": r.ind["avaliados"], "verificaveis": r.ind["verificaveis"], "total": r.ind["total"],
            "pct10": r.ind["percentual_nr10"], "pct12": r.ind["percentual_nr12"], "acoes_ta": len(acoes),
            "ta": texto_ta(r.pdf.name, acoes),
            "par_pend": [i18n.nome_parametro(c) for c in parametros_pendentes(acoes)],
            "cont": r.ind["contagem"], "criticos": r.ind["nc_criticos"], "avisos": r.avisos,
            "fornecedor": r.fornecedor, "idioma": i18n.atual(), "paginas": r.paginas, "quando": time.strftime("%Y-%m-%d %H:%M"),
            "html": str(r.html), "xlsx": str(r.xlsx), "pasta": str(r.html.parent),
            "ncs": [{"id": x.item["id"], "ref": campo(x.item, "referencia"), "obs": x.resultado.observacao,
                     "achado": x.resultado.encontrado, "exigido": x.resultado.exigido,
                     "critico": bool(x.item.get("critico")), "pags": pags(x), "ind": indicios(x)} for x in ncs],
            "eis": [{"id": x.item["id"], "ref": campo(x.item, "referencia"), "tit": titulo(x.item),
                     "obs": x.resultado.observacao, "ind": indicios(x)} for x in eis],
        }


def _log_erro(texto: str) -> Path:
    """Registra erros da interface em %LOCALAPPDATA%/ElectricalDiagramAnalyzer/gui_error.log."""
    destino = _arquivo_config().parent / "gui_error.log"
    try:
        destino.parent.mkdir(parents=True, exist_ok=True)
        with destino.open("a", encoding="utf-8") as f:
            f.write(f"\n[{time.strftime('%Y-%m-%d %H:%M:%S')}] v{__version__}\n{texto}\n")
    except Exception:
        pass
    print(texto, file=sys.stderr)
    return destino


def _abrir_externo(caminho: str):
    try:
        if sys.platform == "win32":
            os.startfile(caminho)
        else:
            webbrowser.open(Path(caminho).resolve().as_uri())
    except Exception:
        try:
            webbrowser.open(Path(caminho).resolve().as_uri())
        except Exception:
            _log_erro(f"abrir({caminho!r})\n{traceback.format_exc()}")


def _capturar_erros_dotnet():
    """Erros .NET da janela (WinForms/WebView2) vão para o log em vez de fechar o programa."""
    if sys.platform != "win32":
        return
    try:
        import clr  # pythonnet, já usado pelo pywebview
        clr.AddReference("System.Windows.Forms")
        from System import AppDomain, UnhandledExceptionEventHandler
        from System.Threading import ThreadExceptionEventHandler
        from System.Windows.Forms import Application, UnhandledExceptionMode
        Application.SetUnhandledExceptionMode(UnhandledExceptionMode.CatchException)
        Application.ThreadException += ThreadExceptionEventHandler(lambda _s, e: _log_erro(str(e.Exception)))
        AppDomain.CurrentDomain.UnhandledException += UnhandledExceptionEventHandler(
            lambda _s, e: _log_erro(str(e.ExceptionObject)))
    except Exception:
        _log_erro(f"_capturar_erros_dotnet\n{traceback.format_exc()}")


WEBVIEW2_ID = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"


def _pasta_app() -> Path:
    return Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent


def _webview2_disponivel() -> bool:
    """WebView2 portátil ao lado do .exe (pasta webview2) ou instalado no Windows."""
    portatil = _pasta_app() / "webview2"
    if (portatil / "msedgewebview2.exe").exists():
        os.environ["WEBVIEW2_BROWSER_EXECUTABLE_FOLDER"] = str(portatil)
        try:
            webview.settings["WEBVIEW2_RUNTIME_PATH"] = str(portatil)  # pywebview >= 6
        except (AttributeError, KeyError):
            pass
        return True
    if sys.platform != "win32":
        return True
    import winreg
    chaves = [(winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{WEBVIEW2_ID}"),
              (winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\Microsoft\EdgeUpdate\Clients\{WEBVIEW2_ID}"),
              (winreg.HKEY_CURRENT_USER, rf"Software\Microsoft\EdgeUpdate\Clients\{WEBVIEW2_ID}")]
    for raiz, chave in chaves:
        try:
            with winreg.OpenKey(raiz, chave) as k:
                versao, _ = winreg.QueryValueEx(k, "pv")
                if versao and versao != "0.0.0.0":
                    return True
        except OSError:
            continue
    return False


def _mensagem(texto: str):
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, texto, "Electrical Diagram Analyzer", 0x10)
    else:
        print(texto)


def _ligar_arrastar(janela):
    """Arrastar e soltar diagramas (PDF/DWG/DXF) na janela. O WebView2 só entrega o caminho completo do arquivo
    pela ponte do pywebview (pywebviewFullPath), por isso o 'drop' é tratado no Python."""
    try:
        from webview.dom import DOMEventHandler
    except Exception:
        return

    def nada(_e):
        pass

    def soltar(e):
        try:
            arquivos = (e.get("dataTransfer") or {}).get("files") or []
            caminhos = [f.get("pywebviewFullPath") for f in arquivos]
            pdfs = [c for c in caminhos if c and c.lower().endswith((".pdf", ".dwg", ".dxf"))]
            sem_caminho = sum(1 for c in caminhos if not c)  # pywebview antigo não informa o caminho
            outros = len(arquivos) - len(pdfs) - sem_caminho
            janela.evaluate_js(f"window.soltouArquivos({json.dumps(pdfs, ensure_ascii=False)}, {outros}, {sem_caminho})")
        except Exception:
            (_pasta_app() / "dragdrop_error.log").write_text(traceback.format_exc(), encoding="utf-8")

    try:
        doc = janela.dom.document
        doc.events.dragenter += DOMEventHandler(nada, True, False)
        doc.events.dragover += DOMEventHandler(nada, True, False, debounce=500)
        doc.events.drop += DOMEventHandler(soltar, True, False)
    except Exception:
        (_pasta_app() / "dragdrop_error.log").write_text(traceback.format_exc(), encoding="utf-8")


def main():
    i18n.definir(_ler_config().get("idioma", "en"))
    if not _webview2_disponivel():
        _mensagem(t("This computer does not have Microsoft Edge WebView2, which is required to open the interface.\n\n"
                    "Offline fix: copy the 'webview2' folder from the distribution package next to "
                    "ElectricalDiagramAnalyzer.exe, or ask IT to install the 'WebView2 Runtime' (offline installer)."))
        return
    _capturar_erros_dotnet()
    api = Api()
    html = _recurso("ui/index.html").read_text(encoding="utf-8")
    janela = webview.create_window("Electrical Diagram Analyzer", html=html, js_api=api,
                                   width=1220, height=800, min_size=(960, 640), background_color="#EDF1F6")
    api._janela = janela
    # força o motor Edge: sem ele o pywebview cairia no Internet Explorer e a interface quebraria
    webview.start(_ligar_arrastar, janela, gui="edgechromium" if sys.platform == "win32" else None)


if __name__ == "__main__":
    try:
        main()
    except Exception:  # sem console no .exe: registra o erro ao lado do executável
        destino = _pasta_app() / "startup_error.log"
        destino.write_text(traceback.format_exc(), encoding="utf-8")
        _mensagem(t("The analyzer could not be opened.\nDetails in: {caminho}", caminho=destino))
