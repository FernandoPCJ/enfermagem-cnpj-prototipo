"""
Leitura dos agregados da TIC Saúde.

Tudo com CSV sintético em tmp_path. O que estes testes protegem, acima de
tudo: que a margem de erro nunca se separe da proporção, e que recorte de
amostra pequena não chegue à tela.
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

import tic_agregados as tic  # noqa: E402

CABECALHO = ["ano", "publico", "tabela", "titulo", "denominador", "recorte",
             "categoria", "resposta", "proporcao", "margem_erro"]


def linha(tabela="E5", recorte="TOTAL", categoria="", resposta="Sim",
          proporcao=90.0, margem=2.0, titulo="TÍTULO", publico="enfermeiros",
          ano=2024, denominador="Total de enfermeiros"):
    return [ano, publico, tabela, titulo, denominador, recorte, categoria,
            resposta, proporcao, margem]


ENFERMEIROS = [
    linha("E5", resposta="Têm computador", proporcao=98.7, margem=0.8),
    linha("E5", resposta="Não têm computador", proporcao=1.3, margem=0.8),
    linha("E5", recorte="ESFERA ADMINISTRATIVA", categoria="Público",
          resposta="Têm computador", proporcao=98.3, margem=1.0),
    linha("E5", recorte="ESFERA ADMINISTRATIVA", categoria="Privado",
          resposta="Têm computador", proporcao=99.5, margem=1.2),
    linha("E5", recorte="REGIÃO", categoria="Norte",
          resposta="Têm computador", proporcao=98.4, margem=18.0),
    linha("E9", resposta="Sempre", proporcao=91.1, margem=3.4),
    linha("E9", resposta="Não sabe", proporcao=0.5, margem=0.4),
    linha("E9", resposta="Não respondeu", proporcao="", margem=""),
    linha("F1D", resposta="Treinamento — Sim", proporcao=19.3, margem=5.8),
    linha("F1D", resposta="Treinamento — Não", proporcao=80.3, margem=5.9),
    linha("F1D", resposta="Mestrado — Sim", proporcao=0.1, margem=0.2),
    linha("F1D", resposta="Mestrado — Não", proporcao=99.9, margem=0.2),
    linha("F2A", resposta="Os sistemas estão bem adaptados — Discorda",
          proporcao=19.0, margem=5.0),
    linha("F2A", resposta="Os sistemas estão bem adaptados — Concorda",
          proporcao=56.1, margem=6.9),
    linha("F2A", resposta="Os profissionais estão treinados — Discorda",
          proporcao=19.8, margem=5.7),
]

ESTABELECIMENTOS = [
    linha("B10", resposta="Sim", proporcao=44.2, margem=10.4,
          publico="estabelecimentos", ano=2025,
          denominador="Total de estabelecimentos"),
    linha("B10", resposta="Não sabe", proporcao=22.6, margem=10.2,
          publico="estabelecimentos", ano=2025,
          denominador="Total de estabelecimentos"),
    linha("B10", recorte="ESFERA ADMINISTRATIVA", categoria="Privado",
          resposta="Sim", proporcao=40.0, margem=5.0,
          publico="estabelecimentos", ano=2025,
          denominador="Total de estabelecimentos"),
    linha("B10", recorte="ESFERA ADMINISTRATIVA", categoria="Público",
          resposta="Sim", proporcao=46.0, margem=5.0,
          publico="estabelecimentos", ano=2025,
          denominador="Total de estabelecimentos"),
    linha("D8", resposta="Custos — Sim", proporcao=44.5, margem=11.2,
          publico="estabelecimentos", ano=2025,
          denominador="Total de estabelecimentos"),
    linha("D8", resposta="Custos — Não", proporcao=41.2, margem=10.9,
          publico="estabelecimentos", ano=2025,
          denominador="Total de estabelecimentos"),
    linha("D8", resposta="Falta de pessoas — Sim", proporcao=49.1,
          margem=10.5, publico="estabelecimentos", ano=2025,
          denominador="Total de estabelecimentos"),
]


def grava(pasta: Path, publico: str, ano: int, linhas) -> Path:
    pasta.mkdir(parents=True, exist_ok=True)
    caminho = pasta / f"tic_saude_{publico}_{ano}.csv"
    with caminho.open("w", newline="", encoding="utf-8-sig") as fh:
        escritor = csv.writer(fh, delimiter=";")
        escritor.writerow(CABECALHO)
        escritor.writerows(linhas)
    return caminho


@pytest.fixture
def publicado(tmp_path) -> Path:
    pasta = tmp_path / "tic_saude"
    grava(pasta, "enfermeiros", 2024, ENFERMEIROS)
    grava(pasta, "estabelecimentos", 2025, ESTABELECIMENTOS)
    return pasta


class TestExiste:
    def test_com_as_duas_edicoes(self, publicado):
        assert tic.existe(publicado)

    def test_pasta_que_nao_existe(self, tmp_path):
        assert not tic.existe(tmp_path / "nada")

    @pytest.mark.parametrize("publico,ano", [("enfermeiros", 2024),
                                             ("estabelecimentos", 2025)])
    def test_faltando_uma_edicao(self, publicado, publico, ano):
        (publicado / f"tic_saude_{publico}_{ano}.csv").unlink()
        assert not tic.existe(publicado)


class TestLe:
    def test_arquivo_ausente_levanta(self, tmp_path):
        with pytest.raises(tic.TicIndisponivel):
            tic.le("enfermeiros", tmp_path)

    def test_coluna_faltando_levanta(self, tmp_path):
        pasta = tmp_path / "tic_saude"
        pasta.mkdir()
        caminho = pasta / "tic_saude_enfermeiros_2024.csv"
        caminho.write_text("ano;publico;tabela\n2024;enfermeiros;E5\n",
                           encoding="utf-8-sig")
        with pytest.raises(tic.EsquemaInesperado) as erro:
            tic.le("enfermeiros", pasta)
        assert "margem_erro" in str(erro.value)

    @pytest.mark.parametrize("coluna", ["cnes", "CNPJ", "nome", "municipio"])
    def test_coluna_proibida_recusa(self, tmp_path, coluna):
        pasta = tmp_path / "tic_saude"
        grava(pasta, "enfermeiros", 2024, ENFERMEIROS)
        caminho = pasta / "tic_saude_enfermeiros_2024.csv"
        texto = caminho.read_text(encoding="utf-8-sig").splitlines()
        texto[0] += f";{coluna}"
        caminho.write_text("\n".join(texto), encoding="utf-8-sig")
        with pytest.raises(tic.EsquemaInesperado):
            tic.le("enfermeiros", pasta)

    def test_esquema_inesperado_e_indisponivel(self):
        assert issubclass(tic.EsquemaInesperado, tic.TicIndisponivel)

    def test_tabela_ausente_e_indisponivel(self):
        """A aba trata todas com um aviso só."""
        assert issubclass(tic.TabelaAusente, tic.TicIndisponivel)


class TestRecortesPermitidos:
    """A regra que impede margem de 18 pontos de virar gráfico."""

    @pytest.mark.parametrize("recorte", tic.RECORTES_PERMITIDOS)
    def test_os_permitidos_passam(self, publicado, recorte):
        if recorte == tic.RECORTE_TIPO:
            pytest.skip("o CSV sintético não tem este recorte")
        assert not tic.tabela("E5", "enfermeiros", recorte,
                              publicado).empty

    @pytest.mark.parametrize("recorte", ["REGIÃO", "FAIXA ETÁRIA",
                                         "LOCALIZAÇÃO"])
    def test_os_proibidos_levantam(self, publicado, recorte):
        """O dado existe no CSV; pedi-lo é que não pode."""
        with pytest.raises(tic.TicIndisponivel) as erro:
            tic.tabela("E5", "enfermeiros", recorte, publicado)
        assert "amostra pequena" in str(erro.value)

    def test_regiao_esta_no_csv_mas_nao_sai(self, publicado):
        """Prova que o bloqueio é da consulta, não falta de dado."""
        bruto = tic.le("enfermeiros", publicado)
        assert "REGIÃO" in set(bruto["recorte"])


class TestConsultas:
    def test_tabela_por_codigo(self, publicado):
        achada = tic.tabela("E5", "enfermeiros", raiz=publicado)
        assert list(achada["resposta"]) == ["Têm computador",
                                            "Não têm computador"]

    def test_tabela_que_nao_existe(self, publicado):
        with pytest.raises(tic.TabelaAusente):
            tic.tabela("ZZ9", "enfermeiros", raiz=publicado)

    def test_valor_devolve_proporcao_e_margem(self, publicado):
        assert tic.valor("E5", "enfermeiros", "Têm computador",
                         publicado) == (98.7, 0.8)

    def test_valor_ausente_vem_como_none(self, publicado):
        """Hífen do Cetic: não resposta, não zero."""
        assert tic.valor("E9", "enfermeiros", "Não respondeu",
                         publicado) == (None, None)

    def test_valor_de_resposta_inexistente_levanta(self, publicado):
        with pytest.raises(tic.TabelaAusente):
            tic.valor("E5", "enfermeiros", "Talvez", publicado)

    def test_denominador(self, publicado):
        assert tic.denominador_de("E5", "enfermeiros",
                                  publicado) == "Total de enfermeiros"

    def test_grupo_e_resposta(self):
        assert tic.grupo_e_resposta("Treinamento — Sim") == ("Treinamento",
                                                             "Sim")

    def test_sem_grupo(self):
        assert tic.grupo_e_resposta("Sempre") == ("", "Sempre")

    def test_com_grupo_separa_as_tabelas_de_cabecalho_duplo(self, publicado):
        """Misturar dois grupos somaria coisas diferentes."""
        treino = tic.com_grupo("F1D", "enfermeiros", "Treinamento",
                               raiz=publicado)
        assert list(treino["resposta"]) == ["Sim", "Não"]
        assert list(treino["proporcao"]) == [19.3, 80.3]

    def test_com_grupo_inexistente_lista_os_que_ha(self, publicado):
        with pytest.raises(tic.TabelaAusente) as erro:
            tic.com_grupo("F1D", "enfermeiros", "Zebra", raiz=publicado)
        assert "Mestrado" in str(erro.value)

    def test_resposta_unica_pega_o_sim_de_cada_item(self, publicado):
        motivos = tic.resposta_unica("D8", "estabelecimentos", "Sim",
                                     raiz=publicado)
        assert list(motivos["resposta"]) == ["Custos", "Falta de pessoas"]

    def test_grupos_de(self, publicado):
        assert tic.grupos_de("F1D", "enfermeiros", publicado) == [
            "Treinamento", "Mestrado"]

    def test_grupo_por_trecho(self, publicado):
        assert tic.grupo_por_trecho("F2A", "enfermeiros", "bem adaptados",
                                    publicado).startswith("Os sistemas")

    def test_trecho_ambiguo_falha_alto(self, publicado):
        """Casar com dois grupos é erro, não escolha do primeiro."""
        with pytest.raises(tic.TabelaAusente) as erro:
            tic.grupo_por_trecho("F2A", "enfermeiros", "estão", publicado)
        assert "exatamente um" in str(erro.value)

    def test_trecho_que_nao_casa(self, publicado):
        with pytest.raises(tic.TabelaAusente):
            tic.grupo_por_trecho("F2A", "enfermeiros", "zebra", publicado)

    def test_por_esfera_na_ordem(self, publicado):
        dados = tic.por_esfera("B10", "estabelecimentos", "Sim", publicado)
        assert list(dados["categoria"]) == ["Público", "Privado"]
        assert list(dados["proporcao"]) == [46.0, 40.0]


class TestApresentacao:
    @pytest.mark.parametrize("resposta", ["Não sabe", "Não respondeu",
                                          "Não se aplica",
                                          "Treinamento — Não sabe"])
    def test_sem_informacao(self, resposta):
        assert tic.e_sem_informacao(resposta)

    @pytest.mark.parametrize("resposta", ["Sim", "Não", "Sempre",
                                          "Treinamento — Sim"])
    def test_resposta_de_verdade(self, resposta):
        assert not tic.e_sem_informacao(resposta)

    def test_nao_confunde_nao_com_nao_sabe(self):
        """"Não" é resposta; "Não sabe" não é."""
        assert not tic.e_sem_informacao("Não")

    def test_sem_informacao_vai_para_o_fim(self, publicado):
        ordenada = tic.ordena_respostas(
            tic.tabela("E9", "enfermeiros", raiz=publicado))
        assert list(ordenada["resposta"])[0] == "Sempre"
        assert list(ordenada["resposta"])[-2:] == ["Não sabe",
                                                   "Não respondeu"]

    @pytest.mark.parametrize("margem,esperado", [
        (10.1, True), (18.0, True), (10.0, False), (2.0, False),
        (None, False)])
    def test_imprecisa(self, margem, esperado):
        assert tic.imprecisa(margem) is esperado

    def test_o_limite_e_dez_pontos(self):
        assert tic.MARGEM_IMPRECISA == 10.0

    def test_detecta_imprecisa_na_tabela(self, publicado):
        motivos = tic.resposta_unica("D8", "estabelecimentos", "Sim",
                                     raiz=publicado)
        assert tic.tem_alguma_imprecisa(motivos)

    def test_tabela_sem_imprecisa(self, publicado):
        assert not tic.tem_alguma_imprecisa(
            tic.tabela("E5", "enfermeiros", raiz=publicado))


class TestNuncaLeTabelaTotal:
    """A regra que separa amostra de contagem."""

    def test_so_as_duas_edicoes_sao_lidas(self):
        assert set(tic.EDICOES) == {"enfermeiros", "estabelecimentos"}

    def test_o_nome_do_arquivo_nao_tem_total(self):
        for publico in tic.EDICOES:
            assert "total" not in tic.nome_do_arquivo(publico).lower()

    def test_arquivo_de_total_nao_e_lido_nem_se_existir(self, publicado):
        """Mesmo deixado na pasta, nenhuma função o alcança."""
        isca = publicado / "tic_saude_enfermeiros_2024_total.csv"
        isca.write_text("ano;publico\n2024;x\n", encoding="utf-8-sig")
        lidos = tic.le("enfermeiros", publicado)
        assert len(lidos) == len(ENFERMEIROS)


class TestNaoEscreveNoProjeto:
    def test_so_le(self, publicado, monkeypatch):
        original = Path.open

        def vigiado(self, mode="r", *a, **k):
            assert "w" not in mode and "a" not in mode, f"escreveu em {self}"
            return original(self, mode, *a, **k)

        monkeypatch.setattr(Path, "open", vigiado)
        tic.tabela("E5", "enfermeiros", raiz=publicado)
        tic.valor("E9", "enfermeiros", "Sempre", publicado)
        tic.por_esfera("B10", "estabelecimentos", "Sim", publicado)
