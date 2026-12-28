"""
Conversão das tabelas da TIC Saúde.

Tudo com planilha sintética em tmp_path, no mesmo layout do Cetic:
cabeçalho em duas linhas, mesclas horizontais e verticais, bloco de
recorte e células com "-". Nenhum teste lê o arquivo real nem escreve em
publicado/ ou dados/.
"""
from __future__ import annotations

import csv
import importlib.util
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
openpyxl = pytest.importorskip("openpyxl")


@pytest.fixture(scope="module")
def tic():
    caminho = RAIZ / "scripts" / "tic_saude.py"
    spec = importlib.util.spec_from_file_location("tic_saude", caminho)
    modulo = importlib.util.module_from_spec(spec)
    sys.modules["tic_saude"] = modulo
    spec.loader.exec_module(modulo)
    return modulo


def planilha(caminho: Path, abas: dict) -> Path:
    """Monta uma planilha no layout do Cetic.

    Cada aba é (titulo, denominador, grupos, respostas, linhas), onde
    `grupos` é a linha 3 (mesclada na horizontal quando cobre várias
    respostas) e `respostas` a linha 4.
    """
    livro = openpyxl.Workbook()
    livro.remove(livro.active)
    for nome, (titulo, denominador, grupos, respostas, corpo) in abas.items():
        aba = livro.create_sheet(nome)
        aba.cell(1, 1, titulo)
        aba.cell(2, 1, denominador)
        aba.cell(3, 1, "Percentual (%)")
        aba.merge_cells(start_row=3, start_column=1, end_row=4, end_column=2)

        # linha 3: grupos, mesclados sobre as suas respostas
        coluna = 3
        for rotulo, largura in grupos:
            if rotulo:
                aba.cell(3, coluna, rotulo)
                if largura > 1:
                    aba.merge_cells(start_row=3, start_column=coluna,
                                    end_row=3, end_column=coluna + largura - 1)
            coluna += largura
        # linha 4: respostas
        for i, resposta in enumerate(respostas):
            aba.cell(4, 3 + i, resposta)

        linha = 5
        for recorte, categorias in corpo:
            primeira = linha
            for categoria, valores in categorias:
                if categoria:
                    aba.cell(linha, 2, categoria)
                for i, valor in enumerate(valores):
                    aba.cell(linha, 3 + i, valor)
                linha += 1
            aba.cell(primeira, 1, recorte)
            if linha - primeira > 1:
                aba.merge_cells(start_row=primeira, start_column=1,
                                end_row=linha - 1, end_column=1)
            elif recorte == "TOTAL":
                aba.merge_cells(start_row=primeira, start_column=1,
                                end_row=primeira, end_column=2)
        aba.cell(linha, 1, "Fonte: Cetic.br. ¹Nota de rodapé de teste.")
    livro.save(caminho)
    return caminho


SEM_GRUPO = {
    "E5": ("E5 - ENFERMEIROS, POR COMPUTADOR", "Total de enfermeiros",
           [("", 1), ("", 1)], ["Têm", "Não têm"],
           [("TOTAL", [("", [98.7, 1.3])]),
            ("ESFERA ADMINISTRATIVA", [("Público", [98.3, 1.7]),
                                       ("Privado", [99.5, 0.5])]),
            ("REGIÃO", [("Norte", [98.4, "-"]),
                        ("Nordeste", ["-", "-"])])]),
}

COM_GRUPO = {
    "F1D": ("F1D - ENFERMEIROS QUE PARTICIPARAM", "Total de enfermeiros",
            [("Treinamento", 2), ("Mestrado", 2)],
            ["Sim", "Não", "Sim", "Não"],
            [("TOTAL", [("", [19.3, 80.3, 0.11, 99.9])]),
             ("ESFERA ADMINISTRATIVA", [("Público", [17.8, 81.7, "-", 100]),
                                        ("Privado", [22.5, 77.5, 0.16, 99.8])])
             ]),
}


@pytest.fixture
def proporcao(tmp_path) -> Path:
    return planilha(tmp_path / "proporcao.xlsx", {**SEM_GRUPO, **COM_GRUPO})


@pytest.fixture
def margem(tmp_path) -> Path:
    """Mesma forma, outros números — é como o Cetic publica."""
    abas = {}
    for nome, (t, d, g, r, corpo) in {**SEM_GRUPO, **COM_GRUPO}.items():
        novo = [(rec, [(cat, [("-" if v == "-" else 0.5) for v in vals])
                       for cat, vals in cats]) for rec, cats in corpo]
        abas[nome] = (t, d, g, r, novo)
    return planilha(tmp_path / "margem.xlsx", abas)


class TestEstrutura:
    def test_codigo_e_titulo(self, tic):
        assert tic.codigo_e_titulo("E5 - ENFERMEIROS, POR X") == (
            "E5", "ENFERMEIROS, POR X")

    def test_codigo_com_letra_no_fim(self, tic):
        assert tic.codigo_e_titulo("E14A - ALGO")[0] == "E14A"

    def test_titulo_sem_codigo_nao_inventa(self, tic):
        assert tic.codigo_e_titulo("SÓ UM TÍTULO") == ("", "SÓ UM TÍTULO")

    def test_acha_o_denominador(self, tic, proporcao):
        livro = tic.abre(proporcao)
        estrutura = tic.estrutura_da_aba(livro["E5"])
        assert estrutura["denominador"] == "Total de enfermeiros"

    def test_acha_a_linha_total_sem_supor(self, tic, proporcao):
        livro = tic.abre(proporcao)
        assert tic.estrutura_da_aba(livro["E5"])["linha_total"] == 5

    def test_layout_estranho_levanta(self, tic, tmp_path):
        livro = openpyxl.Workbook()
        livro.active.cell(1, 1, "nada a ver")
        caminho = tmp_path / "estranho.xlsx"
        livro.save(caminho)
        with pytest.raises(tic.LayoutInesperado):
            tic.estrutura_da_aba(tic.abre(caminho)["Sheet"])

    def test_pega_as_notas(self, tic, proporcao):
        livro = tic.abre(proporcao)
        assert "Nota de rodapé de teste" in tic.estrutura_da_aba(
            livro["E5"])["notas"]

    def test_a_nota_nao_vira_linha_de_dado(self, tic, proporcao):
        """A nota ocupa a coluna A, igual a um recorte mesclado."""
        livro = tic.abre(proporcao)
        estrutura = tic.estrutura_da_aba(livro["E5"])
        recortes = {r for r, _, _ in estrutura["blocos"]}
        assert not any("Fonte" in r for r in recortes)


class TestRespostas:
    def test_cabecalho_de_um_nivel(self, tic, proporcao):
        livro = tic.abre(proporcao)
        rotulos = [r for _, r in
                   tic.estrutura_da_aba(livro["E5"])["colunas"]]
        assert rotulos == ["Têm", "Não têm"]

    def test_cabecalho_de_dois_niveis_junta_grupo_e_resposta(self, tic,
                                                             proporcao):
        """Sem o grupo, "Sim" apareceria duas vezes sem dizer de quê."""
        livro = tic.abre(proporcao)
        rotulos = [r for _, r in
                   tic.estrutura_da_aba(livro["F1D"])["colunas"]]
        assert rotulos == ["Treinamento — Sim", "Treinamento — Não",
                           "Mestrado — Sim", "Mestrado — Não"]

    def test_o_recorte_mesclado_desce_pelas_linhas(self, tic, proporcao):
        livro = tic.abre(proporcao)
        estrutura = tic.estrutura_da_aba(livro["E5"])
        nomeados = tic.recortes_nomeados(estrutura["blocos"])
        assert ("REGIÃO", "Nordeste") in [(r, c) for r, c, _ in nomeados]

    def test_todas_as_categorias_do_bloco(self, tic, proporcao):
        livro = tic.abre(proporcao)
        nomeados = tic.recortes_nomeados(
            tic.estrutura_da_aba(livro["E5"])["blocos"])
        regiao = [c for r, c, _ in nomeados if r == "REGIÃO"]
        assert regiao == ["Norte", "Nordeste"]


class TestCelulaAusente:
    @pytest.mark.parametrize("valor", ["-", "–", "—", "", "   ", None])
    def test_reconhece_a_ausencia(self, tic, valor):
        assert tic.e_ausente(valor)

    @pytest.mark.parametrize("valor", [0, 0.0, "0", 98.7])
    def test_zero_nao_e_ausencia(self, tic, valor):
        """Zero é resposta: virar vazio apagaria um dado."""
        assert not tic.e_ausente(valor)
        assert tic.numero(valor) is not None

    def test_o_significado_esta_registrado(self, tic):
        """Não resposta — do relatório metodológico, não de palpite."""
        assert "não resposta" in tic.SIGNIFICADO_DO_HIFEN

    def test_nao_chama_de_nao_se_aplica(self, tic):
        """"Não se aplica" é opção de resposta, com coluna própria."""
        assert "não se aplica" not in tic.SIGNIFICADO_DO_HIFEN.lower()

    def test_hifen_vira_vazio_no_csv(self, tic, proporcao, margem):
        longo, _ = tic.converte(proporcao, margem, "enfermeiros", 2024)
        nordeste = [x for x in longo
                    if x["tabela"] == "E5" and x["categoria"] == "Nordeste"]
        assert all(x["proporcao"] == "" for x in nordeste)
        assert all(x["margem_erro"] == "" for x in nordeste)

    def test_proporcao_sai_como_numero(self, tic, proporcao, margem):
        """99, não "99%"."""
        longo, _ = tic.converte(proporcao, margem, "enfermeiros", 2024)
        valores = [x["proporcao"] for x in longo if x["proporcao"] != ""]
        assert all(isinstance(v, float) for v in valores)


class TestJuncaoComAMargem:
    def test_junta_pela_mesma_celula(self, tic, proporcao, margem):
        longo, _ = tic.converte(proporcao, margem, "enfermeiros", 2024)
        publico = [x for x in longo if x["tabela"] == "E5"
                   and x["categoria"] == "Público"]
        assert [x["proporcao"] for x in publico] == [98.3, 1.7]
        assert [x["margem_erro"] for x in publico] == [0.5, 0.5]

    def test_junta_certo_com_cabecalho_de_dois_niveis(self, tic, proporcao,
                                                      margem):
        """A coluna 5 da proporção tem que casar com a 5 da margem."""
        longo, _ = tic.converte(proporcao, margem, "enfermeiros", 2024)
        mestrado = [x for x in longo if x["resposta"] == "Mestrado — Sim"
                    and x["categoria"] == "Privado"]
        assert mestrado[0]["proporcao"] == 0.16
        assert mestrado[0]["margem_erro"] == 0.5

    def test_sem_margem_as_linhas_saem_mesmo_assim(self, tic, proporcao):
        longo, _ = tic.converte(proporcao, None, "enfermeiros", 2024)
        assert longo and all(x["margem_erro"] == "" for x in longo)

    def test_margem_de_outra_edicao_e_recusada(self, tic, proporcao,
                                               tmp_path):
        outra = planilha(tmp_path / "outra.xlsx", SEM_GRUPO)
        with pytest.raises(tic.LayoutInesperado) as erro:
            tic.converte(proporcao, outra, "enfermeiros", 2024)
        assert "F1D" in str(erro.value)


class TestTabelaTotalNuncaELida:
    """A regra que protege o painel de misturar amostra com contagem."""

    @pytest.mark.parametrize("nome", [
        "tic_saude_2024_enfermeiros_tabela_total_v1.0.xlsx",
        "tic_saude_2024_enfermeiros_tabela_margem_de_erro_total_v1.0.xlsx",
        "TIC_SAUDE_2025_ESTABELECIMENTOS_TABELA_TOTAL_v1.0.XLSX",
    ])
    def test_recusa_pelo_nome(self, tic, tmp_path, nome):
        caminho = planilha(tmp_path / "base.xlsx", SEM_GRUPO)
        alvo = caminho.with_name(nome)
        caminho.rename(alvo)
        with pytest.raises(tic.TicSaudeIndisponivel) as erro:
            tic.abre(alvo)
        assert "TOTAL" in str(erro.value)

    def test_recusa_antes_de_abrir(self, tic, tmp_path):
        """Nem precisa existir: o nome já basta."""
        with pytest.raises(tic.TicSaudeIndisponivel):
            tic.confere_arquivo(tmp_path / "x_tabela_total_v1.0.xlsx")

    def test_o_nome_normal_passa(self, tic, proporcao):
        assert tic.confere_arquivo(proporcao) == proporcao

    def test_converte_recusa_o_total(self, tic, tmp_path):
        caminho = planilha(tmp_path / "tabela_total.xlsx", SEM_GRUPO)
        with pytest.raises(tic.TicSaudeIndisponivel):
            tic.converte(caminho, None, "enfermeiros", 2024)


class TestExporta:
    def test_os_dois_csv(self, tic, proporcao, margem, tmp_path):
        longo, tabelas = tic.converte(proporcao, margem, "enfermeiros", 2024)
        escritos = tic.exporta(tmp_path / "saida", "enfermeiros", 2024,
                               longo, tabelas)
        assert [c.name for c in escritos] == [
            "tic_saude_enfermeiros_2024.csv",
            "tic_saude_enfermeiros_2024_tabelas.csv"]

    def test_as_colunas_do_longo(self, tic, proporcao, margem, tmp_path):
        longo, tabelas = tic.converte(proporcao, margem, "enfermeiros", 2024)
        tic.exporta(tmp_path, "enfermeiros", 2024, longo, tabelas)
        caminho = tmp_path / "tic_saude_enfermeiros_2024.csv"
        with caminho.open(encoding="utf-8-sig") as fh:
            lido = csv.DictReader(fh, delimiter=";")
            assert lido.fieldnames == list(tic.CABECALHO_LONGO)

    def test_as_colunas_das_tabelas(self, tic, proporcao, margem, tmp_path):
        longo, tabelas = tic.converte(proporcao, margem, "enfermeiros", 2024)
        tic.exporta(tmp_path, "enfermeiros", 2024, longo, tabelas)
        caminho = tmp_path / "tic_saude_enfermeiros_2024_tabelas.csv"
        with caminho.open(encoding="utf-8-sig") as fh:
            lido = list(csv.DictReader(fh, delimiter=";"))
        assert list(lido[0]) == list(tic.CABECALHO_TABELAS)
        assert {x["tabela"] for x in lido} == {"E5", "F1D"}

    def test_toda_tabela_tem_as_suas_notas(self, tic, proporcao, margem):
        _, tabelas = tic.converte(proporcao, margem, "enfermeiros", 2024)
        assert all("Cetic.br" in t["notas"] for t in tabelas)

    def test_o_ano_e_o_publico_vao_em_toda_linha(self, tic, proporcao,
                                                 margem):
        longo, _ = tic.converte(proporcao, margem, "enfermeiros", 2024)
        assert {x["ano"] for x in longo} == {2024}
        assert {x["publico"] for x in longo} == {"enfermeiros"}


class TestInspecionar:
    def test_mostra_codigo_titulo_e_denominador(self, tic, proporcao):
        texto = tic.texto_da_inspecao(proporcao)
        assert "[E5]" in texto
        assert "ENFERMEIROS, POR COMPUTADOR" in texto
        assert "Total de enfermeiros" in texto

    def test_mostra_os_blocos_de_recorte(self, tic, proporcao):
        texto = tic.texto_da_inspecao(proporcao)
        assert "ESFERA ADMINISTRATIVA: Público, Privado" in texto
        assert "REGIÃO: Norte, Nordeste" in texto

    def test_mostra_as_notas(self, tic, proporcao):
        assert "Nota de rodapé de teste" in tic.texto_da_inspecao(proporcao)

    def test_explica_o_hifen(self, tic, proporcao):
        texto = tic.texto_da_inspecao(proporcao)
        assert "não resposta" in texto
        assert "opção de resposta" in texto
