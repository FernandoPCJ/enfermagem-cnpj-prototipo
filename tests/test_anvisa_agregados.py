"""
Leitura dos agregados da Anvisa.

Tudo com CSV sintético em tmp_path: nenhum teste lê ou escreve em
publicado/ nem em dados/ do projeto.
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

pd = pytest.importorskip("pandas")

import anvisa_agregados as anvisa  # noqa: E402

POR_UF = [("CE", 100, 90), ("SP", 300, 250), ("MG", 200, 180)]
POR_GRUPO = [
    (anvisa.GRUPO_GESTAO, 50, 45),
    (anvisa.GRUPO_OUTROS, 10, 9),
    (anvisa.GRUPO_SERVICO, 240, 225),
    (anvisa.GRUPO_HOSPITAL, 300, 241),
]
VINCULOS = [
    ("BR", "Enfermeiro", 1000, 400, 40.0),
    ("BR", "Técnico de enfermagem", 2000, 1200, 60.0),
    ("BR", "Auxiliar de enfermagem", 500, 250, 50.0),
    ("CE", "Enfermeiro", 400, 100, 25.0),
    ("CE", "Técnico de enfermagem", 600, 300, 50.0),
    ("SP", "Enfermeiro", 600, 300, 50.0),
]


def grava(pasta: Path, nome: str, cabecalho, linhas) -> Path:
    pasta.mkdir(parents=True, exist_ok=True)
    caminho = pasta / f"{nome}.csv"
    with caminho.open("w", newline="", encoding="utf-8-sig") as fh:
        escritor = csv.writer(fh, delimiter=";")
        escritor.writerow(cabecalho)
        escritor.writerows(linhas)
    return caminho


@pytest.fixture
def publicado(tmp_path) -> Path:
    pasta = tmp_path / "anvisa_nsp"
    grava(pasta, "nsp_por_uf", ["uf", "cadastros", "estabelecimentos"],
          POR_UF)
    grava(pasta, "nsp_por_grupo", ["grupo", "cadastros", "estabelecimentos"],
          POR_GRUPO)
    grava(pasta, "nsp_x_cnes_vinculos",
          ["uf", "categoria", "vinculos_total",
           "vinculos_em_estab_com_nsp", "pct"], VINCULOS)
    grava(pasta, "nsp_por_tipo",
          ["tp_classificacao", "cadastros", "estabelecimentos"],
          [("Hospital", 400, 350), ("Instituição", 200, 175)])
    return pasta


class TestExiste:
    def test_com_os_arquivos_necessarios(self, publicado):
        assert anvisa.existe(publicado)

    def test_pasta_que_nao_existe(self, tmp_path):
        assert not anvisa.existe(tmp_path / "nao_existe")

    @pytest.mark.parametrize("nome", anvisa.ARQUIVOS_NECESSARIOS)
    def test_faltando_um_necessario(self, publicado, nome):
        (publicado / f"{nome}.csv").unlink()
        assert not anvisa.existe(publicado)

    def test_arquivo_de_apoio_nao_e_necessario(self, publicado):
        """A aba funciona sem o nsp_por_tipo e sem o nsp_por_municipio."""
        (publicado / "nsp_por_tipo.csv").unlink()
        assert anvisa.existe(publicado)


class TestLe:
    def test_arquivo_ausente_levanta(self, tmp_path):
        with pytest.raises(anvisa.AnvisaIndisponivel):
            anvisa.le("nsp_por_uf", tmp_path)

    def test_coluna_faltando_levanta(self, tmp_path):
        pasta = tmp_path / "anvisa_nsp"
        grava(pasta, "nsp_por_uf", ["uf", "cadastros"], [("CE", 1)])
        with pytest.raises(anvisa.EsquemaInesperado) as erro:
            anvisa.le("nsp_por_uf", pasta)
        assert "estabelecimentos" in str(erro.value)

    def test_esquema_inesperado_e_indisponivel(self):
        """A aba trata as duas com um aviso só."""
        assert issubclass(anvisa.EsquemaInesperado, anvisa.AnvisaIndisponivel)

    @pytest.mark.parametrize("coluna", ["cnes", "CNES", "nu_cnpj",
                                        "nome_fantasia", "razao_social"])
    def test_coluna_proibida_recusa_a_leitura(self, tmp_path, coluna):
        """Agregado não leva código nem nome: se vazar, a aba não lê."""
        pasta = tmp_path / "anvisa_nsp"
        grava(pasta, "nsp_por_uf",
              ["uf", "cadastros", "estabelecimentos", coluna],
              [("CE", 1, 1, "x")])
        with pytest.raises(anvisa.EsquemaInesperado) as erro:
            anvisa.le("nsp_por_uf", pasta)
        assert "não pode ser publicada" in str(erro.value)

    def test_uf_e_lida_como_texto(self, tmp_path):
        """Código de UF não pode virar número: "05" não é 5.

        Testa o comportamento, não o nome do dtype — o pandas mudou de
        object para StringDtype e o teste quebraria sem nada ter piorado.
        """
        pasta = tmp_path / "anvisa_nsp"
        grava(pasta, "nsp_por_uf", ["uf", "cadastros", "estabelecimentos"],
              [("05", 1, 1), ("35", 2, 2)])
        assert list(anvisa.le("nsp_por_uf", pasta)["uf"]) == ["05", "35"]


class TestTotais:
    def test_soma_do_csv(self, publicado):
        assert anvisa.totais(publicado) == {"cadastros": 600,
                                            "estabelecimentos": 520}

    def test_nenhum_numero_fixo_no_modulo(self):
        """Os totais reais não podem estar escritos no código."""
        fonte = (RAIZ / "anvisa_agregados.py").read_text(encoding="utf-8")
        for numero in ("10144", "11417", "10.144", "11.417", "55,4"):
            assert numero not in fonte


class TestPorGrupo:
    def test_ordem_de_exibicao(self, publicado):
        """Serviço de saúde primeiro, gestão e vigilância por último."""
        assert list(anvisa.por_grupo(publicado)["grupo"]) == [
            anvisa.GRUPO_HOSPITAL, anvisa.GRUPO_SERVICO,
            anvisa.GRUPO_GESTAO, anvisa.GRUPO_OUTROS]

    def test_grupo_desconhecido_vai_para_o_fim(self, tmp_path):
        pasta = tmp_path / "anvisa_nsp"
        grava(pasta, "nsp_por_grupo",
              ["grupo", "cadastros", "estabelecimentos"],
              [("Zebra", 1, 1), (anvisa.GRUPO_HOSPITAL, 2, 2)])
        assert list(anvisa.por_grupo(pasta)["grupo"])[-1] == "Zebra"

    def test_traz_as_duas_contagens(self, publicado):
        tabela = anvisa.por_grupo(publicado)
        assert {"cadastros", "estabelecimentos"} <= set(tabela.columns)


class TestPorUf:
    def test_do_maior_para_o_menor(self, publicado):
        assert list(anvisa.por_uf(publicado)["uf"]) == ["SP", "MG", "CE"]


class TestCobertura:
    def test_brasil_so_a_linha_do_pais(self, publicado):
        assert set(anvisa.cobertura_do_brasil(publicado)["uf"]) == {"BR"}

    def test_brasil_na_ordem_das_categorias(self, publicado):
        assert list(anvisa.cobertura_do_brasil(publicado)["categoria"]) == [
            "Enfermeiro", "Técnico de enfermagem", "Auxiliar de enfermagem"]

    def test_geral_e_calculado_do_csv(self, publicado):
        """(400 + 1200 + 250) / (1000 + 2000 + 500)."""
        assert anvisa.cobertura_geral(publicado) == pytest.approx(
            1850 / 3500 * 100)

    def test_geral_nao_e_media_das_categorias(self, publicado):
        """Média simples daria 50%; o certo é ponderar pelos vínculos."""
        assert anvisa.cobertura_geral(publicado) != pytest.approx(50.0)

    def test_sem_vinculo_nao_divide_por_zero(self, tmp_path):
        pasta = tmp_path / "anvisa_nsp"
        grava(pasta, "nsp_x_cnes_vinculos",
              ["uf", "categoria", "vinculos_total",
               "vinculos_em_estab_com_nsp", "pct"],
              [("BR", "Enfermeiro", 0, 0, 0.0)])
        assert anvisa.cobertura_geral(pasta) == 0.0

    def test_por_uf_tira_a_linha_do_pais(self, publicado):
        assert "BR" not in set(anvisa.cobertura_por_uf(publicado)["uf"])

    def test_tem_uf(self, publicado):
        assert anvisa.tem_uf(publicado)

    def test_sem_uf_quando_so_ha_brasil(self, tmp_path):
        pasta = tmp_path / "anvisa_nsp"
        grava(pasta, "nsp_x_cnes_vinculos",
              ["uf", "categoria", "vinculos_total",
               "vinculos_em_estab_com_nsp", "pct"],
              [("BR", "Enfermeiro", 10, 5, 50.0)])
        assert not anvisa.tem_uf(pasta)

    def test_sem_arquivo_nao_quebra(self, tmp_path):
        assert not anvisa.tem_uf(tmp_path)

    def test_total_por_uf_soma_as_categorias(self, publicado):
        tabela = anvisa.cobertura_total_por_uf(publicado)
        do_ce = tabela[tabela["uf"] == "CE"].iloc[0]
        assert do_ce["vinculos_total"] == 1000
        assert do_ce["pct"] == pytest.approx(400 / 1000 * 100)

    def test_total_por_uf_do_maior_para_o_menor(self, publicado):
        assert list(anvisa.cobertura_total_por_uf(publicado)["uf"]) == [
            "SP", "CE"]


class TestNaoEscreveNoProjeto:
    def test_so_le(self, publicado, monkeypatch):
        """Nenhuma função do módulo abre arquivo para escrita."""
        original = Path.open

        def vigiado(self, mode="r", *a, **k):
            assert "w" not in mode and "a" not in mode, f"escreveu em {self}"
            return original(self, mode, *a, **k)

        monkeypatch.setattr(Path, "open", vigiado)
        anvisa.totais(publicado)
        anvisa.por_grupo(publicado)
        anvisa.por_uf(publicado)
        anvisa.cobertura_geral(publicado)
        anvisa.cobertura_total_por_uf(publicado)


class TestUfSemInformacao:
    """"Não informada" não é UF: vai para o fim do gráfico, em cinza."""

    @pytest.mark.parametrize("valor", ["Não informada", "não informada",
                                       "Não informada "])
    def test_reconhece(self, valor):
        assert anvisa.e_uf_sem_informacao(valor)

    @pytest.mark.parametrize("valor", ["CE", "SP", "RN", "BR"])
    def test_uf_de_verdade(self, valor):
        assert not anvisa.e_uf_sem_informacao(valor)

    def test_continua_na_tabela(self, tmp_path):
        """Some do ranking, não do dado: a contagem segue certa."""
        pasta = tmp_path / "anvisa_nsp"
        grava(pasta, "nsp_por_uf", ["uf", "cadastros", "estabelecimentos"],
              POR_UF + [("Não informada", 37, 37)])
        tabela = anvisa.por_uf(pasta)
        assert "Não informada" in set(tabela["uf"])
        assert int(tabela["estabelecimentos"].sum()) == 520 + 37
