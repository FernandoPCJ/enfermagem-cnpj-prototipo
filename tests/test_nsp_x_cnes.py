"""
Cruzamento NSP x CNES (scripts/nsp_x_cnes.py).

Roda sobre parquet sintéticos. O que os testes fixam é a regra que mais
importa: o denominador é SEMPRE vínculo do CNES, e a Anvisa só marca o
estabelecimento.
"""

from __future__ import annotations

import csv
import importlib.util
import sys
from pathlib import Path

import pandas as pd
import pytest

RAIZ = Path(__file__).resolve().parents[1]
SCRIPT = RAIZ / "scripts" / "nsp_x_cnes.py"

@pytest.fixture(scope="module")
def cruzamento():
    if not SCRIPT.is_file():
        pytest.skip("scripts/nsp_x_cnes.py não está no repositório")
    if str(RAIZ) not in sys.path:
        sys.path.insert(0, str(RAIZ))
    spec = importlib.util.spec_from_file_location("nsp_x_cnes", SCRIPT)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


CBO_ENFERMEIRO = "223505"
CBO_TECNICO = "322205"
CBO_AUXILIAR = "322230"


def quadro_de(vinculos) -> pd.DataFrame:
    """DataFrame no formato do pf_enfermagem. `vinculos`: (CNES, CBO)."""
    return pd.DataFrame(
        [{"CNES": estab, "CBO": cbo, "CNS_PROF": f"{i:015d}",
          "COMPETEN": "202608"}
         for i, (estab, cbo) in enumerate(vinculos)])


def prepara_ufs(pasta: Path, competencia: str, vinculos_por_uf):
    """Cria arquivos vazios só para o `is_file()` achar, e o leitor falso.

    O conteúdo vem do dicionário, não do disco: assim o teste roda sem
    pyarrow e a lógica do cruzamento fica coberta aqui, não só na venv.
    """
    import cnes

    quadros = {}
    for uf, vinculos in vinculos_por_uf.items():
        caminho = cnes.caminho_parquet_enfermagem(uf, competencia, pasta)
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_bytes(b"")
        quadros[caminho.name] = quadro_de(vinculos)

    def ler(caminho):
        return quadros[Path(caminho).name]

    return ler


def corrido(texto) -> str:
    """O texto com os espaços normalizados, para procurar frase.

    O resumo quebra as frases em várias linhas; procurar a frase inteira no
    texto cru falha mesmo com ela no lugar.
    """
    if not isinstance(texto, str):
        texto = "\n".join(texto)
    return " ".join(texto.split())


def lista_nsp(pasta: Path, codigos) -> Path:
    caminho = pasta / "nsp_cnes.txt"
    caminho.write_text("\n".join(codigos) + "\n", encoding="utf-8")
    return caminho


def roda(cruzamento, tmp_path: Path, vinculos_por_uf, codigos_nsp,
         competencia="2026-08") -> dict:
    dados = tmp_path / "dados"
    ler = prepara_ufs(dados, competencia, vinculos_por_uf)
    arquivo = lista_nsp(tmp_path, codigos_nsp)
    com_nsp = cruzamento.le_cnes_do_nsp(arquivo)
    tabela, contexto = cruzamento.cruza(dados, competencia, com_nsp, ler=ler)
    saida = tmp_path / "out"
    cruzamento.exporta(tabela, contexto, saida)
    with (saida / cruzamento.ARQUIVO_SAIDA).open(
            encoding="utf-8-sig", newline="") as fh:
        linhas = list(csv.DictReader(fh, delimiter=";"))
    return {
        "csv": linhas,
        "resumo": (saida / cruzamento.ARQUIVO_RESUMO).read_text(
            encoding="utf-8"),
        "tabela": tabela, "contexto": contexto,
    }


class TestNormalizaCnes:
    @pytest.mark.parametrize("valor,esperado", [
        ("0439924", "0439924"), ("439924", "0439924"), (439924, "0439924"),
        ("439924.0", "0439924"), (" 439924 ", "0439924"),
        ("2077485", "2077485"),
    ])
    def test_completa_o_zero_a_esquerda(self, cruzamento, valor, esperado):
        """Aqui completar é junção, não invenção.

        Os dois lados são códigos do mesmo universo de 7 dígitos: o CNES
        grava "0439924" e a exportação da Anvisa pode ter perdido o zero.
        No anvisa_nsp.py, ao ler o arquivo bruto, completar seria inventar.
        """
        assert cruzamento.normaliza_cnes(valor) == esperado

    @pytest.mark.parametrize("valor", ["", None, "ABC", "   "])
    def test_invalido_vira_vazio(self, cruzamento, valor):
        assert cruzamento.normaliza_cnes(valor) == ""


class TestDenominador:
    """A regra central: o denominador é sempre vínculo do CNES."""

    def test_conta_vinculos_do_cnes_nao_estabelecimentos_da_anvisa(
            self, cruzamento, tmp_path):
        saidas = roda(cruzamento, tmp_path, {
            "CE": [("2077485", CBO_ENFERMEIRO), ("2077485", CBO_ENFERMEIRO),
                   ("3000001", CBO_ENFERMEIRO)],
        }, ["2077485"])
        linha = [l for l in saidas["csv"]
                 if l["uf"] == "CE" and l["categoria"] == "Enfermeiro"][0]
        # 3 vínculos no CNES, 2 deles em estabelecimento com NSP
        assert linha["vinculos_total"] == "3"
        assert linha["vinculos_em_estab_com_nsp"] == "2"
        assert linha["pct"] == "66.67"

    def test_nsp_que_o_cnes_nao_conhece_nao_entra(self, cruzamento, tmp_path):
        """Estabelecimento da Anvisa sem vínculo no CNES não muda nada."""
        saidas = roda(cruzamento, tmp_path, {
            "CE": [("2077485", CBO_ENFERMEIRO)],
        }, ["2077485", "9999999", "8888888"])
        linha = saidas["csv"][0]
        assert linha["vinculos_total"] == "1"
        assert linha["vinculos_em_estab_com_nsp"] == "1"
        assert saidas["contexto"]["nsp_total"] == 3
        assert saidas["contexto"]["nsp_no_cnes"] == 1

    def test_nenhuma_contagem_da_anvisa_sai_no_csv(self, cruzamento, tmp_path):
        saidas = roda(cruzamento, tmp_path, {
            "CE": [("2077485", CBO_ENFERMEIRO)],
        }, ["2077485", "9999999"])
        colunas = set(saidas["csv"][0])
        assert colunas == {"uf", "categoria", "vinculos_total",
                           "vinculos_em_estab_com_nsp", "pct"}
        for proibida in ("cadastros", "estabelecimentos_anvisa", "nsp_total"):
            assert proibida not in colunas

    def test_o_percentual_nunca_passa_de_100(self, cruzamento, tmp_path):
        saidas = roda(cruzamento, tmp_path, {
            "CE": [("2077485", CBO_ENFERMEIRO)],
        }, ["2077485"])
        for linha in saidas["csv"]:
            assert 0 <= float(linha["pct"]) <= 100


class TestCategorias:
    def test_separa_as_tres_categorias(self, cruzamento, tmp_path):
        saidas = roda(cruzamento, tmp_path, {
            "CE": [("2077485", CBO_ENFERMEIRO), ("2077485", CBO_TECNICO),
                   ("3000001", CBO_AUXILIAR)],
        }, ["2077485"])
        por_categoria = {l["categoria"]: l["vinculos_total"]
                         for l in saidas["csv"] if l["uf"] == "CE"}
        assert por_categoria == {"Enfermeiro": "1",
                                 "Técnico de enfermagem": "1",
                                 "Auxiliar de enfermagem": "1"}

    def test_usa_a_regra_de_cbo_do_projeto(self, cruzamento, tmp_path):
        """223570 (perfusionista) é excluído pelo cnes.py."""
        saidas = roda(cruzamento, tmp_path, {
            "CE": [("2077485", CBO_ENFERMEIRO), ("2077485", "223570")],
        }, ["2077485"])
        linha = [l for l in saidas["csv"]
                 if l["uf"] == "CE" and l["categoria"] == "Enfermeiro"][0]
        assert linha["vinculos_total"] == "1"

    def test_cbo_fora_da_enfermagem_nao_conta(self, cruzamento, tmp_path):
        saidas = roda(cruzamento, tmp_path, {
            "CE": [("2077485", CBO_ENFERMEIRO), ("2077485", "225125")],
        }, ["2077485"])
        total = sum(int(l["vinculos_total"]) for l in saidas["csv"]
                    if l["uf"] == "CE")
        assert total == 1


class TestNacional:
    def test_o_br_soma_as_ufs(self, cruzamento, tmp_path):
        saidas = roda(cruzamento, tmp_path, {
            "CE": [("2077485", CBO_ENFERMEIRO)],
            "PE": [("3000001", CBO_ENFERMEIRO), ("4000002", CBO_ENFERMEIRO)],
        }, ["2077485", "3000001"])
        br = [l for l in saidas["csv"]
              if l["uf"] == "BR" and l["categoria"] == "Enfermeiro"][0]
        assert br["vinculos_total"] == "3"
        assert br["vinculos_em_estab_com_nsp"] == "2"

    def test_o_resumo_tem_a_frase_pedida(self, cruzamento, tmp_path):
        saidas = roda(cruzamento, tmp_path, {
            "CE": [("2077485", CBO_ENFERMEIRO), ("3000001", CBO_ENFERMEIRO)],
        }, ["2077485"])
        assert ("dos vínculos de enfermagem do CNES estão em"
                in corrido(saidas["resumo"]))
        assert "50,0%" in saidas["resumo"]

    def test_o_resumo_traz_o_aviso(self, cruzamento, tmp_path):
        saidas = roda(cruzamento, tmp_path, {
            "CE": [("2077485", CBO_ENFERMEIRO)],
        }, ["2077485"])
        texto = corrido(saidas["resumo"])
        assert "denominador é o total de vínculos do próprio CNES" in texto
        assert "não mede se o núcleo funciona" in texto

    def test_uf_sem_parquet_e_relatada(self, cruzamento, tmp_path):
        saidas = roda(cruzamento, tmp_path, {
            "CE": [("2077485", CBO_ENFERMEIRO)],
        }, ["2077485"])
        assert saidas["contexto"]["ufs_lidas"] == ["CE"]
        assert len(saidas["contexto"]["ufs_faltando"]) == 26
        assert "UFs sem parquet" in saidas["resumo"]


class TestSaidaSemDadoPessoal:
    def test_o_cns_nao_sai(self, cruzamento, tmp_path):
        saidas = roda(cruzamento, tmp_path, {
            "CE": [("2077485", CBO_ENFERMEIRO)] * 3,
        }, ["2077485"])
        texto = saidas["resumo"] + " ".join(
            str(v) for l in saidas["csv"] for v in l.values())
        assert "000000000000000" not in texto
        assert "CNS" not in texto.upper().replace("CNES", "")

    def test_nenhum_valor_parece_identificador(self, cruzamento, tmp_path):
        import re

        saidas = roda(cruzamento, tmp_path, {
            "CE": [("2077485", CBO_ENFERMEIRO)],
        }, ["2077485"])
        padrao = re.compile(r"\b\d{11}\b|\b\d{14}\b|\b\d{15}\b")
        texto = " ".join(str(v) for l in saidas["csv"] for v in l.values())
        assert not padrao.search(texto)


class TestEntradaAusente:
    def test_sem_nsp_cnes_para_com_mensagem_util(self, cruzamento, tmp_path):
        with pytest.raises(SystemExit) as erro:
            cruzamento.le_cnes_do_nsp(tmp_path / "nao_existe.txt")
        assert "anvisa_nsp" in str(erro.value)

    def test_nsp_cnes_vazio_para(self, cruzamento, tmp_path):
        caminho = tmp_path / "nsp_cnes.txt"
        caminho.write_text("\n\n", encoding="utf-8")
        with pytest.raises(SystemExit):
            cruzamento.le_cnes_do_nsp(caminho)

    def test_sem_parquet_nenhum_para(self, cruzamento, tmp_path):
        arquivo = lista_nsp(tmp_path, ["2077485"])
        com_nsp = cruzamento.le_cnes_do_nsp(arquivo)
        with pytest.raises(SystemExit) as erro:
            cruzamento.cruza(tmp_path / "vazio", "2026-08", com_nsp)
        assert "processar_cnes" in str(erro.value)


class TestContaQuadro:
    """A lógica do cruzamento, sem arquivo nenhum."""

    def test_marca_o_estabelecimento_com_nsp(self, cruzamento):
        tabela, estabelecimentos, _ = cruzamento.conta_quadro(
            quadro_de([("2077485", CBO_ENFERMEIRO),
                       ("3000001", CBO_ENFERMEIRO)]),
            {"2077485"})
        linha = tabela[tabela["classe"] == "ENFERMEIRO"].iloc[0]
        assert linha["vinculos_total"] == 2
        assert linha["vinculos_em_estab_com_nsp"] == 1
        assert estabelecimentos == {"2077485", "3000001"}

    def test_o_zero_a_esquerda_casa_dos_dois_lados(self, cruzamento):
        """O CNES grava "0439924"; a Anvisa pode ter perdido o zero."""
        tabela, _, _ = cruzamento.conta_quadro(
            quadro_de([("0439924", CBO_ENFERMEIRO)]), {"0439924"})
        assert tabela.iloc[0]["vinculos_em_estab_com_nsp"] == 1

        # e o inverso: NSP sem o zero, CNES com
        tabela, _, _ = cruzamento.conta_quadro(
            quadro_de([("0439924", CBO_ENFERMEIRO)]),
            {cruzamento.normaliza_cnes("439924")})
        assert tabela.iloc[0]["vinculos_em_estab_com_nsp"] == 1

    def test_classe_sem_vinculo_nao_vira_linha(self, cruzamento):
        tabela, _, _ = cruzamento.conta_quadro(
            quadro_de([("2077485", CBO_ENFERMEIRO)]), {"2077485"})
        assert set(tabela["classe"]) == {"ENFERMEIRO"}

    def test_quadro_sem_coluna_de_estabelecimento_para(self, cruzamento):
        quadro = pd.DataFrame([{"CBO": CBO_ENFERMEIRO, "X": 1}])
        with pytest.raises(SystemExit) as erro:
            cruzamento.conta_quadro(quadro, set(), "teste.parquet")
        assert "estabelecimento" in str(erro.value)

    def test_quadro_vazio_nao_quebra(self, cruzamento):
        quadro = pd.DataFrame(columns=["CNES", "CBO"])
        tabela, estabelecimentos, _ = cruzamento.conta_quadro(quadro, set())
        assert tabela.empty
        assert estabelecimentos == set()

    def test_nenhum_nsp_da_zero_por_cento(self, cruzamento):
        tabela, _, _ = cruzamento.conta_quadro(
            quadro_de([("2077485", CBO_ENFERMEIRO)] * 5), set())
        assert tabela.iloc[0]["vinculos_total"] == 5
        assert tabela.iloc[0]["vinculos_em_estab_com_nsp"] == 0

    def test_cada_arquivo_e_lido_uma_vez(self, cruzamento, tmp_path):
        """Antes lia duas: uma para contar, outra para os estabelecimentos."""
        dados = tmp_path / "dados"
        ler = prepara_ufs(dados, "2026-08",
                          {"CE": [("2077485", CBO_ENFERMEIRO)]})
        leituras = []

        def conta_leitura(caminho):
            leituras.append(caminho)
            return ler(caminho)

        arquivo = lista_nsp(tmp_path, ["2077485"])
        cruzamento.cruza(dados, "2026-08",
                         cruzamento.le_cnes_do_nsp(arquivo),
                         ler=conta_leitura)
        assert len(leituras) == 1, leituras


class TestNaoEncontrados:
    """Quem tem NSP e o CNES não conhece, por grupo da Anvisa."""

    def _contexto(self, nao_encontrados, grupos):
        return {"nao_encontrados": set(nao_encontrados),
                "grupos_do_nsp": grupos}

    def test_agrupa_por_grupo_da_anvisa(self, cruzamento):
        linhas = cruzamento.diagnostico_dos_nao_encontrados(self._contexto(
            ["1000001", "1000002", "1000003"],
            {"1000001": "Gestão e vigilância",
             "1000002": "Gestão e vigilância",
             "1000003": "Outros"}))
        texto = corrido(linhas)
        assert "Gestão e vigilância" in texto
        assert "3 estabelecimento(s)" in texto

    def test_so_contagens_nenhum_codigo(self, cruzamento):
        """Nenhum código de estabelecimento aparece no texto."""
        linhas = cruzamento.diagnostico_dos_nao_encontrados(self._contexto(
            ["1000001", "1000002"], {"1000001": "Outros"}))
        texto = corrido(linhas)
        assert "1000001" not in texto
        assert "1000002" not in texto

    def test_avisa_quando_ha_muitos_hospitais(self, cruzamento):
        """Hospital que o CNES não conhece é sinal de problema no código."""
        linhas = cruzamento.diagnostico_dos_nao_encontrados(self._contexto(
            [f"100000{i}" for i in range(4)],
            {f"100000{i}": "Serviço de saúde – hospital" for i in range(3)}))
        texto = corrido(linhas)
        assert "ATENÇÃO" in texto
        assert "zero à esquerda perdido" in texto

    def test_nao_avisa_quando_e_gestao(self, cruzamento):
        """O esperado: órgão de gestão não é estabelecimento de atendimento."""
        linhas = cruzamento.diagnostico_dos_nao_encontrados(self._contexto(
            [f"100000{i}" for i in range(5)],
            {f"100000{i}": "Gestão e vigilância" for i in range(5)}))
        texto = corrido(linhas)
        assert "ATENÇÃO" not in texto
        assert "é o esperado" in texto

    def test_sem_mapa_de_grupo_nao_quebra(self, cruzamento):
        linhas = cruzamento.diagnostico_dos_nao_encontrados(self._contexto(
            ["1000001"], {}))
        assert "(grupo desconhecido)" in corrido(linhas)

    def test_sem_nao_encontrados_nao_imprime_nada(self, cruzamento):
        assert cruzamento.diagnostico_dos_nao_encontrados(
            self._contexto([], {})) == []

    def test_o_cruzamento_devolve_os_nao_encontrados(self, cruzamento,
                                                     tmp_path):
        saidas = roda(cruzamento, tmp_path, {
            "CE": [("2077485", CBO_ENFERMEIRO)],
        }, ["2077485", "9999999"])
        assert saidas["contexto"]["nao_encontrados"] == {"9999999"}

    def test_le_o_mapa_de_grupo(self, cruzamento, tmp_path):
        caminho = tmp_path / "nsp_cnes_grupo.csv"
        caminho.write_text("cnes;grupo\n2077485;Serviço de saúde – hospital\n",
                           encoding="utf-8-sig")
        assert cruzamento.le_grupos_do_nsp(caminho) == {
            "2077485": "Serviço de saúde – hospital"}

    def test_sem_o_arquivo_de_grupo_devolve_vazio(self, cruzamento, tmp_path):
        assert cruzamento.le_grupos_do_nsp(tmp_path / "nao_existe.csv") == {}


class TestConciliacao:
    """Por que 1.695.170 e não 1.818.920."""

    def test_a_diferenca_e_so_o_residuo(self, cruzamento, tmp_path):
        """322240 não tem categoria; 322235 virou auxiliar e entra nas três."""
        saidas = roda(cruzamento, tmp_path, {
            "CE": [("2077485", CBO_ENFERMEIRO), ("2077485", CBO_TECNICO),
                   ("2077485", CBO_AUXILIAR), ("2077485", "322235"),
                   ("2077485", "322240")],
        }, ["2077485"])
        conciliacao = saidas["contexto"]["conciliacao"]

        assert conciliacao["OUTRA OCUPAÇÃO DE ENFERMAGEM"] == 1
        assert sum(conciliacao[c] for c in cruzamento.CLASSES) == 4

    def test_o_resumo_mostra_os_dois_totais(self, cruzamento, tmp_path):
        saidas = roda(cruzamento, tmp_path, {
            "CE": [("2077485", CBO_ENFERMEIRO), ("2077485", "322240")],
        }, ["2077485"])
        resumo = saidas["resumo"]
        assert "Conciliação com a aba CNES do app" in resumo
        assert "recorte de enfermagem (aba CNES):  2" in resumo
        assert "três categorias (este cruzamento): 1" in resumo
        assert "diferença:                         1" in resumo
        assert "322240" in corrido(resumo)

    def test_o_resumo_explica_a_causa(self, cruzamento, tmp_path):
        """Inclusive o histórico: quem viu 123.750 antes precisa entender."""
        saidas = roda(cruzamento, tmp_path, {
            "CE": [("2077485", CBO_ENFERMEIRO), ("2077485", "322240")],
        }, ["2077485"])
        texto = corrido(saidas["resumo"])

        assert "322240" in texto
        assert "123.750" in texto
        assert "322205" in texto and "322230" in texto
        assert "cbo_enfermagem.py" in texto
        assert "não devem ser apresentados" in texto.replace("NÃO", "não")

    @pytest.mark.parametrize("cbo", ["322210", "322215", "322220", "322245",
                                     "322235", "322250"])
    def test_os_seis_codigos_pararam_de_divergir(self, cruzamento, cbo):
        """Eram a divergência de 123.750 vínculos; agora os três concordam.

        O cnes.py reconhecia só 322205 e 322230 na família 3222. Desde
        23/12 a regra vem do cbo_enfermagem.py, e técnico e auxiliar de
        especialidade contam como tal nos três módulos.
        """
        import importlib.util

        import cnes

        caminho = RAIZ / "cbo_enfermagem.py"
        spec = importlib.util.spec_from_file_location("cbo_enfermagem",
                                                     caminho)
        comum = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(comum)

        assert cnes.classifica_cbo(cbo) != cnes.CLASSE_OUTRA_ENFERMAGEM
        assert comum.categoria(cbo) in (comum.TECNICO, comum.AUXILIAR)

    @pytest.mark.parametrize("cbo", ["322205", "322230"])
    def test_os_dois_que_o_cnes_ja_reconhecia(self, cruzamento, cbo):
        import cnes

        assert cnes.classifica_cbo(cbo) in (cnes.CLASSE_TECNICO,
                                           cnes.CLASSE_AUXILIAR)

    def test_sem_conciliacao_nao_imprime(self, cruzamento):
        from collections import Counter

        assert cruzamento.texto_da_conciliacao({"conciliacao": Counter()}) == []


class TestDiagnostico:
    """Por que um NSP não aparece no recorte. Só contagens."""

    def quadro(self, cruzamento, **kw):
        base = dict(nao_encontrados={"1000001", "1000002", "1000003"},
                    no_cnes={"1000001"},
                    grupos={"1000001": "Serviço de saúde – hospital",
                            "1000002": "Serviço de saúde – hospital",
                            "1000003": "Gestão e vigilância"})
        base.update(kw)
        return cruzamento.classifica_nao_encontrados(**base)

    def test_separa_existe_de_nao_existe(self, cruzamento):
        quadro = self.quadro(cruzamento)
        assert quadro[cruzamento.MOTIVO_SEM_ENFERMAGEM] == {
            "Serviço de saúde – hospital": 1}
        assert quadro[cruzamento.MOTIVO_AUSENTE] == {
            "Serviço de saúde – hospital": 1, "Gestão e vigilância": 1}

    def test_uf_nao_lida_nao_vira_nao_existe(self, cruzamento):
        """Chutar ausência de arquivo não lido inventaria diagnóstico."""
        quadro = self.quadro(cruzamento, ufs_cobertas={"CE"},
                             uf_do_nsp={"1000001": "CE", "1000002": "SP",
                                        "1000003": "SP"})
        assert quadro[cruzamento.MOTIVO_SEM_ENFERMAGEM] == {
            "Serviço de saúde – hospital": 1}
        assert sum(quadro[cruzamento.MOTIVO_INDETERMINADO].values()) == 2
        assert cruzamento.MOTIVO_AUSENTE not in quadro

    def test_sem_cobertura_declarada_julga_tudo(self, cruzamento):
        quadro = self.quadro(cruzamento, ufs_cobertas=None)
        assert cruzamento.MOTIVO_INDETERMINADO not in quadro

    def test_a_tabela_nao_mostra_codigo(self, cruzamento):
        texto = corrido(cruzamento.tabela_do_diagnostico(
            self.quadro(cruzamento)))
        for codigo in ("1000001", "1000002", "1000003"):
            assert codigo not in texto

    def test_a_tabela_tem_motivo_e_grupo(self, cruzamento):
        texto = corrido(cruzamento.tabela_do_diagnostico(
            self.quadro(cruzamento)))
        assert cruzamento.MOTIVO_SEM_ENFERMAGEM in texto
        assert "Serviço de saúde – hospital" in texto

    def test_zero_a_esquerda_recuperavel(self, cruzamento):
        resultado = cruzamento.recuperaveis_por_zero_a_esquerda(
            ["439924", "12345"], {"0439924"})
        assert resultado == {"curtos": 2, "recuperados": 1}

    def test_a_conclusao_diz_que_nao_ha_numerador_escondido(self, cruzamento):
        texto = corrido(cruzamento.conclusao_do_diagnostico(
            self.quadro(cruzamento), {"curtos": 2, "recuperados": 0}, 0))
        assert "não há vínculo para somar ao numerador" in texto
        assert "falha de preenchimento do CNES" in texto

    def test_a_conclusao_conta_os_vinculos_recuperaveis(self, cruzamento):
        texto = corrido(cruzamento.conclusao_do_diagnostico(
            self.quadro(cruzamento), {"curtos": 3, "recuperados": 2}, 47))
        assert "2 de 3 códigos curtos" in texto
        assert "47 vínculo(s)" in texto

    def test_a_conclusao_avisa_do_indeterminado(self, cruzamento):
        quadro = self.quadro(cruzamento, ufs_cobertas={"CE"},
                             uf_do_nsp={"1000001": "CE", "1000002": "SP",
                                        "1000003": "SP"})
        texto = corrido(cruzamento.conclusao_do_diagnostico(
            quadro, {"curtos": 0, "recuperados": 0}, 0))
        assert "2 ficaram sem diagnóstico" in texto


class TestOQueFalta:
    """O script diz o que falta e o comando; não baixa nada."""

    def test_lista_as_ufs_e_o_comando(self, cruzamento):
        texto = corrido(cruzamento.texto_do_que_falta(["SP", "RJ"], "2026-08"))
        assert "2 UF(s)" in texto
        assert "SP RJ" in texto
        assert "--tipo ST" in texto
        assert "ST<UF>2608.dbc" in texto

    def test_avisa_que_o_recorte_publicado_nao_serve(self, cruzamento):
        """Foi a armadilha da primeira medição."""
        texto = corrido(cruzamento.texto_do_que_falta(["SP"], "2026-08"))
        assert "pf_enfermagem_*.parquet) NÃO serve" in texto

    def test_sem_falta_nao_imprime(self, cruzamento):
        assert cruzamento.texto_do_que_falta([], "2026-08") == []

    def test_nao_toca_na_rede(self, cruzamento, monkeypatch):
        """Nenhuma conexão: o usuário baixa."""
        import ftplib

        def proibido(*a, **k):
            raise AssertionError("o diagnóstico não pode abrir conexão")

        monkeypatch.setattr(ftplib, "FTP", proibido)
        cruzamento.texto_do_que_falta(["SP"], "2026-08")


class TestVinculosDosCodigos:
    def test_conta_so_os_codigos_pedidos(self, cruzamento, tmp_path):
        quadros = {"CE": quadro_de([("2077485", CBO_ENFERMEIRO),
                                    ("2077485", CBO_TECNICO),
                                    ("3000001", CBO_ENFERMEIRO)])}
        lidos = []

        def ler(caminho):
            lidos.append(caminho)
            return quadros[caminho.stem.split("_")[-2]]

        pasta = tmp_path / "cnes"
        pasta.mkdir()
        for uf in quadros:
            cnes_caminho = cruzamento.cnes.caminho_parquet_enfermagem(
                uf, "2026-08", pasta)
            cnes_caminho.parent.mkdir(parents=True, exist_ok=True)
            cnes_caminho.touch()

        assert cruzamento.vinculos_dos_codigos(
            pasta, "2026-08", {"2077485"}, ler=ler) == 2
        assert len(lidos) == 1, "um arquivo, uma leitura"

    def test_sem_codigo_nao_le_nada(self, cruzamento, tmp_path):
        def proibido(caminho):
            raise AssertionError("não devia ler arquivo nenhum")

        assert cruzamento.vinculos_dos_codigos(
            tmp_path, "2026-08", set(), ler=proibido) == 0
