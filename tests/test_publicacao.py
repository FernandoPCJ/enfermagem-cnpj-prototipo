"""
Testes da versão publicável. O objetivo é um só: nada de dado pessoal pode
chegar ao repositório.

Os testes de vazamento são deliberadamente paranoicos — varrem valor por
valor procurando o que PARECE CNPJ, CEP, e-mail ou telefone, em vez de
confiar na lista de colunas. Uma coluna nova que ninguém classificou tem de
fazer a suíte falhar.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd
import pytest

import cnpj_publicacao as pub
import preparar_dados as pd_mod
from cnpj_layout import CAMPOS_SENSIVEIS, TEXTO_OCULTO

# --------------------------------------------------------------------------
# Padrões de dado pessoal
# --------------------------------------------------------------------------

CNPJ_14 = re.compile(r"\d{14}")
CEP_8 = re.compile(r"^\s*\d{8}\s*$")
EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[A-Za-z]{2,}")
TELEFONE = re.compile(r"^\s*\d{8,9}\s*$")


def valores_de_texto(df: pd.DataFrame):
    """Gera (coluna, valor) de toda célula de texto do DataFrame."""
    for coluna in df.columns:
        serie = df[coluna]
        if pd.api.types.is_numeric_dtype(serie) or \
                pd.api.types.is_datetime64_any_dtype(serie) or \
                pd.api.types.is_bool_dtype(serie):
            continue
        for valor in serie.dropna().astype(str).unique():
            yield coluna, valor


# --------------------------------------------------------------------------
# Fixtures
# --------------------------------------------------------------------------


@pytest.fixture
def completo(origem: Path) -> pd.DataFrame:
    """O DataFrame completo, como sai do pipeline (com dados pessoais)."""
    estabelecimentos = pd_mod.carrega_estabelecimentos(origem, chunksize=2)
    cnpjs = set(estabelecimentos["cnpj_basico"])
    empresas = pd_mod.carrega_por_cnpj_basico(
        origem, "Empresas", pd_mod.COLUNAS_EMPRESAS, cnpjs, chunksize=2)
    simples = pd_mod.carrega_por_cnpj_basico(
        origem, "Simples", pd_mod.COLUNAS_SIMPLES, cnpjs, chunksize=2)
    df = estabelecimentos.merge(empresas, on="cnpj_basico", how="left")
    df = df.merge(simples, on="cnpj_basico", how="left")
    df = pd_mod.aplica_descricoes(df, origem)
    df = pd_mod.adiciona_derivadas(df, "2026-08")
    # valores que os testes de vazamento têm de procurar
    df.loc[0, "correio_eletronico"] = "contato@clinica.com.br"
    df.loc[0, "cep"] = "60000000"
    df.loc[0, "telefone_1"] = "988776655"
    return df


@pytest.fixture
def publicavel(completo: pd.DataFrame) -> pd.DataFrame:
    return pub.dataframe_publicavel(completo)


# --------------------------------------------------------------------------
# Colunas
# --------------------------------------------------------------------------


class TestColunas:
    def test_nenhuma_coluna_sensivel_sobrevive(self, publicavel):
        assert not set(publicavel.columns) & CAMPOS_SENSIVEIS

    @pytest.mark.parametrize("campo", sorted(CAMPOS_SENSIVEIS))
    def test_cada_campo_sensivel_foi_removido(self, publicavel, campo):
        assert campo not in publicavel.columns

    def test_a_lista_cobre_o_que_o_pedido_nomeia(self):
        pedidos = {
            "cnpj_completo", "cnpj_ordem", "cnpj_dv", "razao_social",
            "nome_fantasia", "tipo_logradouro", "logradouro", "numero",
            "complemento", "bairro", "cep", "ddd_1", "telefone_1", "ddd_2",
            "telefone_2", "ddd_fax", "fax", "correio_eletronico",
            "nome_cidade_exterior",
        }
        assert pedidos <= CAMPOS_SENSIVEIS

    def test_as_colunas_uteis_continuam(self, publicavel):
        for campo in ("uf", "regiao", "municipio_descricao", "tipo_vinculo_cnae",
                      "situacao_cadastral_descricao", "porte_empresa_descricao",
                      "natureza_juridica_descricao", "capital_social",
                      "ano_inicio_atividade", "competencia",
                      "opcao_simples_descricao", "opcao_mei_descricao"):
            assert campo in publicavel.columns, campo

    def test_ordem_das_colunas_preservada(self, completo, publicavel):
        esperada = [pub.COLUNA_EMPRESA_ID] + [
            c for c in completo.columns if c not in CAMPOS_SENSIVEIS]
        assert list(publicavel.columns) == esperada

    def test_mesmo_numero_de_linhas(self, completo, publicavel):
        assert len(publicavel) == len(completo)


# --------------------------------------------------------------------------
# Vazamento por valor
# --------------------------------------------------------------------------


class TestVazamentoDeValores:
    def test_nenhum_valor_parece_cnpj(self, publicavel):
        achados = [(c, v) for c, v in valores_de_texto(publicavel)
                   if CNPJ_14.search(v)]
        assert not achados, f"valores com 14 dígitos seguidos: {achados[:5]}"

    def test_nenhum_valor_parece_cep(self, publicavel):
        achados = [(c, v) for c, v in valores_de_texto(publicavel)
                   if CEP_8.match(v)]
        assert not achados, f"valores com cara de CEP: {achados[:5]}"

    def test_nenhum_valor_parece_email(self, publicavel):
        achados = [(c, v) for c, v in valores_de_texto(publicavel)
                   if EMAIL.search(v)]
        assert not achados, f"valores com cara de e-mail: {achados[:5]}"

    def test_nenhum_valor_parece_telefone(self, publicavel):
        achados = [(c, v) for c, v in valores_de_texto(publicavel)
                   if TELEFONE.match(v)]
        assert not achados, f"valores com cara de telefone: {achados[:5]}"

    def test_a_razao_social_nao_aparece_em_lugar_nenhum(self, completo, publicavel):
        razoes = {str(v).strip().lower()
                  for v in completo["razao_social"].dropna() if str(v).strip()}
        assert razoes, "a fixture precisa ter razão social para o teste valer"
        presentes = {v.strip().lower() for _c, v in valores_de_texto(publicavel)}
        assert not razoes & presentes

    def test_o_cnpj_basico_nao_aparece_em_lugar_nenhum(self, completo, publicavel):
        basicos = {str(v).strip() for v in completo["cnpj_basico"].dropna()}
        assert basicos
        presentes = {v.strip() for _c, v in valores_de_texto(publicavel)}
        assert not basicos & presentes

    def test_os_padroes_realmente_pegam_o_conjunto_completo(self, completo):
        """Sanidade do detector: no parquet COMPLETO ele acha de tudo."""
        valores = list(valores_de_texto(completo))
        assert any(CNPJ_14.search(v) for _c, v in valores)
        assert any(EMAIL.search(v) for _c, v in valores)
        assert any(CEP_8.match(v) for _c, v in valores)

    def test_cnae_secundaria_nao_e_falso_positivo(self, publicavel):
        """A lista de CNAEs tem muitos dígitos, mas separados por vírgula."""
        if "cnae_fiscal_secundaria" not in publicavel.columns:
            pytest.skip("coluna ausente nesta fixture")
        for valor in publicavel["cnae_fiscal_secundaria"].dropna().astype(str):
            assert not CNPJ_14.search(valor), valor


# --------------------------------------------------------------------------
# empresa_id
# --------------------------------------------------------------------------


class TestEmpresaId:
    def test_existe_e_e_inteiro(self, publicavel):
        assert pub.COLUNA_EMPRESA_ID in publicavel.columns
        assert str(publicavel[pub.COLUNA_EMPRESA_ID].dtype) == "Int64"

    def test_conta_as_mesmas_empresas_distintas(self, completo, publicavel):
        """O que o app precisa: o número de empresas distintas tem de fechar."""
        assert publicavel[pub.COLUNA_EMPRESA_ID].nunique() == \
            completo["cnpj_basico"].nunique()

    def test_agrupa_igual_ao_cnpj_basico(self, completo, publicavel):
        """Linhas da mesma empresa recebem o mesmo id, e só elas."""
        por_cnpj = completo.groupby("cnpj_basico").size().sort_values().tolist()
        por_id = publicavel.groupby(pub.COLUNA_EMPRESA_ID).size().sort_values().tolist()
        assert por_cnpj == por_id

    def test_ids_sao_densos_de_1_a_n(self, publicavel):
        ids = sorted(publicavel[pub.COLUNA_EMPRESA_ID].dropna().unique())
        assert ids == list(range(1, len(ids) + 1))

    def test_nao_guarda_nada_do_cnpj(self, completo, publicavel):
        """Nem o id nem sua representação em texto contêm o cnpj_basico."""
        ids = {str(v) for v in publicavel[pub.COLUNA_EMPRESA_ID].dropna()}
        basicos = {str(v) for v in completo["cnpj_basico"].dropna()}
        assert not ids & basicos
        for identificador in ids:
            assert len(identificador) <= 8  # é um contador, não um CNPJ

    def test_ordem_nao_segue_a_ordem_do_cnpj(self):
        """Se os ids seguissem a ordem do CNPJ, a ordenação vazaria."""
        cnpjs = pd.Series([f"{n:08d}" for n in range(1, 201)])
        ids = pub.monta_empresa_id(cnpjs)
        crescente = list(ids) == sorted(ids)
        assert not crescente

    def test_deterministico(self):
        cnpjs = pd.Series(["00000001", "00000002", "00000003"])
        assert list(pub.monta_empresa_id(cnpjs)) == list(pub.monta_empresa_id(cnpjs))

    def test_sal_diferente_muda_a_atribuicao(self):
        cnpjs = pd.Series([f"{n:08d}" for n in range(1, 51)])
        a = list(pub.monta_empresa_id(cnpjs, sal="um"))
        b = list(pub.monta_empresa_id(cnpjs, sal="outro"))
        assert a != b

    def test_vazio_fica_nulo(self):
        ids = pub.monta_empresa_id(pd.Series(["00000001", "", None]))
        assert ids.iloc[0] == 1
        assert pd.isna(ids.iloc[1]) and pd.isna(ids.iloc[2])


# --------------------------------------------------------------------------
# Barreira de segurança
# --------------------------------------------------------------------------


class TestBarreira:
    def test_recusa_gravar_com_coluna_sensivel(self):
        with pytest.raises(ValueError, match="campo sensível"):
            pub.confere_parquet_publicavel(pd.DataFrame({"uf": ["CE"], "cep": ["60000000"]}))

    def test_aceita_dataframe_limpo(self):
        pub.confere_parquet_publicavel(pd.DataFrame({"uf": ["CE"]}))

    def test_recusa_dicionario_com_exemplo_nao_mascarado(self):
        with pytest.raises(ValueError, match="não mascarado"):
            pub.confere_dicionario({"campos": [
                {"campo": "razao_social", "sensivel": True, "exemplo": "CLÍNICA X"}]})


# --------------------------------------------------------------------------
# Dicionário em JSON
# --------------------------------------------------------------------------


class TestDicionarioJson:
    @pytest.fixture
    def dicionario(self, completo) -> dict:
        return pub.monta_dicionario(completo, "2026-08")

    def test_traz_todos_os_campos_inclusive_os_sensiveis(self, completo, dicionario):
        campos = {c["campo"] for c in dicionario["campos"]}
        assert set(completo.columns) <= campos
        assert CAMPOS_SENSIVEIS <= campos
        assert pub.COLUNA_EMPRESA_ID in campos

    def test_estatisticas_de_campo_sensivel_existem(self, dicionario):
        razao = next(c for c in dicionario["campos"] if c["campo"] == "razao_social")
        assert razao["sensivel"] is True
        assert razao["no_parquet_publicado"] is False
        assert razao["tipo"] == "texto"
        assert razao["distintos"] >= 1
        assert razao["preenchido_pct"] > 0

    def test_exemplo_de_campo_sensivel_vem_mascarado(self, dicionario):
        for campo in dicionario["campos"]:
            if campo["sensivel"]:
                assert campo["exemplo"] == TEXTO_OCULTO, campo["campo"]

    def test_nenhum_exemplo_contem_dado_pessoal(self, dicionario):
        for campo in dicionario["campos"]:
            exemplo = str(campo["exemplo"])
            assert not CNPJ_14.search(exemplo), campo["campo"]
            assert not EMAIL.search(exemplo), campo["campo"]

    def test_marca_quem_vai_para_o_parquet(self, dicionario):
        por_campo = {c["campo"]: c for c in dicionario["campos"]}
        assert por_campo["uf"]["no_parquet_publicado"] is True
        assert por_campo["cnpj_basico"]["no_parquet_publicado"] is False
        assert por_campo[pub.COLUNA_EMPRESA_ID]["no_parquet_publicado"] is True

    def test_cabecalho(self, completo, dicionario):
        assert dicionario["competencia"] == "2026-08"
        assert dicionario["total_linhas"] == len(completo)
        assert dicionario["empresas_distintas"] == completo["cnpj_basico"].nunique()
        assert dicionario["gerado_em"].endswith("Z")

    def test_serializa_em_json_utf8(self, dicionario):
        texto = json.dumps(dicionario, ensure_ascii=False)
        assert "sensível" in texto or "sensivel" in texto
        assert json.loads(texto)["competencia"] == "2026-08"


# --------------------------------------------------------------------------
# Escrita em disco e o modo --somente-publicacao
# --------------------------------------------------------------------------


class TestEscrita:
    def test_grava_os_dois_arquivos(self, completo, tmp_path):
        pytest.importorskip("pyarrow", reason="o parquet exige pyarrow")
        caminhos = pub.escreve_publicacao(completo, "2026-08", tmp_path)
        assert caminhos["parquet"].exists() and caminhos["dicionario"].exists()
        assert caminhos["parquet"].parent.name == "2026-08"
        assert caminhos["parquet"].name == "estabelecimentos_2026-08.parquet"
        assert caminhos["dicionario"].name == "dicionario_2026-08.json"

    def test_parquet_gravado_nao_tem_coluna_sensivel(self, completo, tmp_path):
        pytest.importorskip("pyarrow", reason="o parquet exige pyarrow")
        caminhos = pub.escreve_publicacao(completo, "2026-08", tmp_path)
        relido = pd.read_parquet(caminhos["parquet"])
        assert not set(relido.columns) & CAMPOS_SENSIVEIS
        achados = [(c, v) for c, v in valores_de_texto(relido)
                   if CNPJ_14.search(v) or EMAIL.search(v) or CEP_8.match(v)]
        assert not achados, achados[:5]

    def test_le_dicionario_de_volta(self, completo, tmp_path):
        pytest.importorskip("pyarrow", reason="o parquet exige pyarrow")
        pub.escreve_publicacao(completo, "2026-08", tmp_path)
        lido = pub.le_dicionario("2026-08", tmp_path)
        assert lido["competencia"] == "2026-08"
        assert len(lido["campos"]) > 50

    def test_somente_publicacao_nao_rele_os_zips(self, completo, tmp_path, monkeypatch):
        pytest.importorskip("pyarrow", reason="o parquet exige pyarrow")
        processados = tmp_path / "processados"
        processados.mkdir()
        completo.to_parquet(
            pd_mod.caminho_parquet_completo("2026-08", processados), index=False)

        def nao_deve_ser_chamado(*_a, **_k):
            raise AssertionError("--somente-publicacao não pode ler os zips")

        monkeypatch.setattr(pd_mod, "carrega_estabelecimentos", nao_deve_ser_chamado)
        caminhos = pd_mod.publica_do_parquet("2026-08", processados, tmp_path / "publicado")
        assert caminhos["parquet"].exists() and caminhos["dicionario"].exists()

    def test_somente_publicacao_sem_parquet_completo(self, tmp_path):
        with pytest.raises(FileNotFoundError, match="parquet completo"):
            pd_mod.publica_do_parquet("2026-08", tmp_path / "vazio", tmp_path / "pub")

    def test_main_aceita_somente_publicacao_sem_origem(self, completo, tmp_path, monkeypatch):
        pytest.importorskip("pyarrow", reason="o parquet exige pyarrow")
        processados = tmp_path / "processados"
        processados.mkdir()
        completo.to_parquet(
            pd_mod.caminho_parquet_completo("2026-08", processados), index=False)
        assert pd_mod.main([
            "--somente-publicacao", "--competencia", "2026-08",
            "--saida", str(processados), "--publicado", str(tmp_path / "pub"),
        ]) == 0

    def test_main_ainda_exige_origem_no_modo_completo(self, tmp_path):
        with pytest.raises(SystemExit):
            pd_mod.main(["--competencia", "2026-08"])


# --------------------------------------------------------------------------
# Arquivos de deploy
# --------------------------------------------------------------------------


RAIZ = Path(__file__).resolve().parents[1]


class TestArquivosDeDeploy:
    def test_gitignore_ignora_dados_e_nao_publicado(self):
        linhas = [l.strip() for l in (RAIZ / ".gitignore").read_text(
            encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")]
        assert "dados/" in linhas
        assert not any(l.rstrip("/") == "publicado" for l in linhas)

    def test_gitignore_cobre_venv_e_caches(self):
        linhas = [l.strip() for l in (RAIZ / ".gitignore").read_text(
            encoding="utf-8").splitlines()]
        for alvo in (".venv/", "__pycache__/", ".pytest_cache/"):
            assert alvo in linhas, alvo

    def test_requirements_com_versoes_fixas(self):
        linhas = [l.strip() for l in (RAIZ / "requirements.txt").read_text(
            encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")]
        assert linhas, "requirements.txt vazio"
        for linha in linhas:
            assert "==" in linha, f"versão não fixada: {linha}"
        texto = "\n".join(linhas)
        for pacote in ("streamlit==1.67.0", "pandas==3.1.2",
                       "pyarrow==26.0.1", "plotly==7.2.0"):
            assert pacote in texto, pacote

    def test_requirements_de_deploy_sem_pytest(self):
        """O Streamlit Cloud instala requirements.txt; pytest não faz parte."""
        texto = (RAIZ / "requirements.txt").read_text(encoding="utf-8")
        assert "pytest" not in texto

    def test_config_toml_com_tema_claro(self):
        texto = (RAIZ / ".streamlit" / "config.toml").read_text(encoding="utf-8")
        assert "[theme]" in texto
        assert 'base = "light"' in texto

    def test_readme_tem_secao_de_deploy(self):
        texto = (RAIZ / "README.md").read_text(encoding="utf-8")
        assert "Deploy no Streamlit Cloud" in texto
