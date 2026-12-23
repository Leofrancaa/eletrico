"""Leitura de DWG/DXF: DXF sintético gerado pelo ezdxf (o DWG passa pelo ODA File Converter, fora dos testes)."""
import pytest

ezdxf = pytest.importorskip("ezdxf")

from analisador.dwg import extrair_dwg, localizar_oda  # noqa: E402
from analisador.extracao import detectar_fornecedor, paginas_bom  # noqa: E402
from analisador.pipeline import analisar_arquivo  # noqa: E402


@pytest.fixture
def dxf(tmp_path):
    doc = ezdxf.new("R2018", setup=True)
    msp = doc.modelspace()
    b = doc.blocks.new("HDV1")
    b.add_circle((0, 0), 5)
    for tag, y, invisivel in (("TAG1", 2, False), ("DESC1", -1, False), ("MFG", -4, True), ("CAT", -7, True)):
        a = b.add_attdef(tag, (6, y), dxfattribs={"height": 2.5})
        a.is_invisible = invisivel
    for i, (tag, desc, mfg, cat) in enumerate((("-S1", "BOTAO DE EMERGENCIA", "SCHNEIDER", "XB5AS8445"),
                                               ("-K1", "RELE DE SEGURANCA", "PILZ", "PNOZ X2.8P"))):
        msp.add_blockref("HDV1", (50 + 60 * i, 200)).add_auto_attribs(
            {"TAG1": tag, "DESC1": desc, "MFG": mfg, "CAT": cat})
    msp.add_text("Alimentação 380 V 3F+N+PE 60 Hz", height=3.5).set_placement((10, 250))
    msp.add_text("急停", height=2.5, rotation=90).set_placement((300, 150))
    msp.add_mtext("Seccionadora geral -Q0\\PCom bloqueio por cadeado", dxfattribs={"char_height": 3, "insert": (10, 180)})
    oculto = doc.layers.add("OCULTO")
    oculto.off()
    msp.add_text("TEXTO EM CAMADA DESLIGADA", height=2.5, dxfattribs={"layer": "OCULTO"}).set_placement((10, 100))
    folha = doc.layouts.new("Folha 2")
    folha.add_text("Mahe Robot Automation Co., LTD", height=3).set_placement((300, 10))
    caminho = tmp_path / "diagrama.dxf"
    doc.saveas(caminho)
    return caminho


def _texto(doc):
    return "\n".join(l.texto for p in doc.paginas for l in p.linhas)


def test_extrai_textos_atributos_e_layouts(dxf):
    doc = extrair_dwg(dxf)
    assert doc.tipo == "dxf" and doc.folhas == {1: "Model", 2: "Folha 2"}
    txt = _texto(doc)
    for esperado in ("Alimentação 380 V 3F+N+PE 60 Hz", "Seccionadora geral -Q0", "Com bloqueio por cadeado",
                     "急停", "-S1", "BOTAO DE EMERGENCIA"):
        assert esperado in txt
    assert "CAMADA DESLIGADA" not in txt
    # atributo invisível não aparece na folha, mas vai para a lista de componentes (página 0)
    pag1 = "\n".join(l.texto for l in doc.paginas[1].linhas)
    assert "SCHNEIDER" not in pag1
    comp = doc.paginas[0]
    assert comp.numero == 0 and comp.origem == "bom_dwg"
    assert "PNOZ X2.8P" in "\n".join(l.texto for l in comp.linhas)
    assert paginas_bom(doc) == [0]


def test_fornecedor_no_carimbo_do_layout(dxf):
    assert detectar_fornecedor(extrair_dwg(dxf)) == "Mahe Robot Automation Co., LTD"


def test_relatorio_a_partir_de_dxf(dxf, tmp_path, requisitos):
    r = analisar_arquivo(dxf, tmp_path / "reports", requisitos)
    assert r.html.exists() and r.xlsx.exists()
    assert r.paginas == 2 and r.fornecedor == "Mahe Robot Automation Co., LTD"


def test_dwg_sem_conversor_da_mensagem_clara(tmp_path, monkeypatch):
    monkeypatch.setattr("analisador.dwg.localizar_oda", lambda: None)
    falso = tmp_path / "x.dwg"
    falso.write_bytes(b"AC1032")
    with pytest.raises(RuntimeError, match="ODA File Converter"):
        extrair_dwg(falso)


def test_localizar_oda_pela_variavel_de_ambiente(tmp_path, monkeypatch):
    exe = tmp_path / "ODAFileConverter.exe"
    exe.write_bytes(b"")
    monkeypatch.setenv("ODA_FILE_CONVERTER", str(exe))
    assert localizar_oda() == exe


def test_projeto_com_um_dxf_por_folha(tmp_path, requisitos):
    for n, txt in ((10, "ROBOT R3 L1 L2 PE GRYL 16"), (15, "EMERGENCIA -S1 PNOZ rele de seguranca"), (2, "Alimentacao 380 V 60 Hz")):
        d = ezdxf.new()
        d.modelspace().add_text(txt, height=3).set_placement((0, 0))
        d.saveas(tmp_path / f"Drawing{n}.dxf")
    r = analisar_arquivo(sorted(tmp_path.glob("*.dxf")), tmp_path / "reports", requisitos)
    assert r.paginas == 3 and r.html.exists()
    # ordem natural: Drawing2, Drawing10, Drawing15; a emergência da folha 15 vale para o projeto todo
    assert not any(i.item["id"] == "EMG-01" and i.resultado.status == "NAO_CONFORME" for i in r.itens)
