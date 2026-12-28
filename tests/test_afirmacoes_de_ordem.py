"""
Nenhuma nota pode afirmar ordem sobre barras que se sobrepõem.

Motivo: a nota do D8 dizia "Falta de pessoas capacitadas é o motivo mais
citado". As nove barras estão entre ~45% e ~55%, todas com margem acima de
10 pontos — os intervalos se sobrepõem e a ordem na população pode ser
outra. Afirmar ordem ali é ler ruído como achado.

Duas camadas:

  1. A regra em si (`ordem_e_indistinguivel`), com dado sintético: roda
     sempre, em qualquer máquina.
  2. A varredura da aba contra os CSV reais: roda onde a publicação
     existe, e é pulada onde não existe.
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

pd = pytest.importorskip("pandas")

import tic_agregados as tic  # noqa: E402

APP = RAIZ / "app.py"

# Caminho ABSOLUTO, de propósito. A fixture autouse do conftest faz chdir
# para um diretório temporário em todo teste, para proteger a árvore do
# projeto — então o padrão relativo do tic_agregados ("publicado/tic_saude")
# não acha nada de dentro de um teste. Com o relativo, estes testes ou eram
# pulados ou quebravam com "não encontrei", em vez de conferir a aba.
PUBLICADO = RAIZ / "publicado" / "tic_saude"


def quadro(linhas) -> pd.DataFrame:
    return pd.DataFrame(linhas, columns=["resposta", "proporcao",
                                         "margem_erro"])


class TestARegra:
    """Com dado sintético — não depende de haver publicação."""

    def test_margens_largas_tornam_a_ordem_indistinguivel(self):
        """49 ± 10 contra 47 ± 11: podem estar invertidas."""
        assert tic.ordem_e_indistinguivel(quadro([
            ("Falta de pessoas", 49.1, 10.5),
            ("Incompatibilidade", 47.1, 11.6),
        ]))

    def test_margens_estreitas_permitem_ordenar(self):
        """90 ± 1 contra 10 ± 1: a ordem é clara."""
        assert not tic.ordem_e_indistinguivel(quadro([
            ("Sim", 90.0, 1.0), ("Não", 10.0, 1.0),
        ]))

    def test_encostadas_mas_separadas(self):
        """60 ± 4 (56..64) contra 50 ± 5 (45..55): não se tocam."""
        assert not tic.ordem_e_indistinguivel(quadro([
            ("A", 60.0, 4.0), ("B", 50.0, 5.0),
        ]))

    def test_tocando_na_borda_ja_conta_como_sobreposicao(self):
        """60 ± 5 (55..65) contra 50 ± 5 (45..55): tocam em 55."""
        assert tic.ordem_e_indistinguivel(quadro([
            ("A", 60.0, 5.0), ("B", 50.0, 5.0),
        ]))

    def test_so_as_duas_maiores_importam(self):
        """Uma barra pequena e incerta lá embaixo não muda a conclusão."""
        assert not tic.ordem_e_indistinguivel(quadro([
            ("A", 90.0, 1.0), ("B", 10.0, 1.0), ("C", 5.0, 30.0),
        ]))

    def test_uma_barra_so_nao_tem_ordem(self):
        assert not tic.ordem_e_indistinguivel(quadro([("A", 90.0, 1.0)]))

    def test_sem_margem_compara_os_pontos(self):
        assert not tic.ordem_e_indistinguivel(quadro([
            ("A", 90.0, None), ("B", 10.0, None),
        ]))

    def test_ausente_nao_entra(self):
        """Hífen do Cetic não é barra."""
        assert not tic.ordem_e_indistinguivel(quadro([
            ("A", 90.0, 1.0), ("B", None, None),
        ]))

    @pytest.mark.parametrize("texto,esperado", [
        ("é o motivo mais citado", ["mais citado"]),
        ("SP lidera o ranking", ["lidera"]),
        ("fica à frente das demais", ["à frente"]),
        ("o maior deles", ["o maior"]),
        ("os motivos aparecem com peso parecido", []),
        # Casa por palavra inteira: estas duas NÃO afirmam ordem, e com
        # busca por substring eram reprovadas.
        ("quanto maior, menos o serviço existe", []),
        ("as diferenças são menores que elas", []),
        ("lideranças de enfermagem", []),
        ("as margens se sobrepõem", []),
        ("a amostra não permite ordenar os motivos", []),
        # O detector NÃO entende negação, de propósito: entender negação é
        # problema aberto e um detector que erra para o lado permissivo é
        # pior que nenhum. A nota é que não usa o vocabulário.
        ("não permite dizer qual é o mais citado", ["mais citado"]),
    ])
    def test_detecta_o_vocabulario_de_ordem(self, texto, esperado):
        assert tic.afirma_ordem(texto) == esperado


class TestAsNotasDaAba:
    """Só o texto da aba — roda em QUALQUER máquina, com ou sem CSV.

    Estes testes moravam na classe que depende dos CSV reais, e por isso
    eram pulados em ambiente sem publicação: a falha de "não permite dizer
    qual é o mais citado" só apareceu na máquina do usuário. O que não
    precisa de dado não pode ficar atrás de um skip.
    """

    NOTAS = ("_nota_das_barreiras", "_acesso_tic", "_pratica_tic",
             "_habilidades_tic", "_avaliacao_tic", "_inovacoes_tic",
             "_barreiras_tic")

    @pytest.mark.parametrize("funcao", NOTAS)
    def test_a_nota_nao_usa_vocabulario_de_ordem(self, arvore_do_app,
                                                 funcao):
        """O detector não entende negação, de propósito.

        Entender negação é problema aberto, e um detector que erra para o
        lado permissivo é pior que nenhum. A saída é a nota não usar o
        vocabulário: "não permite ordenar os motivos" em vez de "não
        permite dizer qual é o mais citado".
        """
        texto = textos_da_funcao(arvore_do_app, funcao)
        achadas = tic.afirma_ordem(texto)
        assert not achadas, f"{funcao} usa {achadas}"

    def test_o_detector_pegaria_a_nota_antiga(self):
        """Prova que a varredura não passa de largo pelo texto original."""
        antiga = ("Falta de pessoas capacitadas é o motivo mais citado; "
                  "entre os enfermeiros, só cerca de 1 em 5 fez capacitação.")
        assert tic.afirma_ordem(antiga) == ["mais citado"]

    def test_pega_a_frase_com_negacao_tambem(self):
        """A frase que falhou na máquina do usuário."""
        assert tic.afirma_ordem(
            "a amostra não permite dizer qual é o mais citado") == [
                "mais citado"]

    def test_a_redacao_atual_passa(self):
        assert tic.afirma_ordem(
            "a amostra não permite ordenar os motivos") == []


# --------------------------------------------------------- a aba real --

# Qual tabela cada bloco desenha, e como. Sem isto não há como ligar a
# nota ao gráfico de que ela fala.
GRAFICOS_DA_ABA = {
    "_acesso_tic": [("E6B", "enfermeiros", "tabela", None),
                    ("E9", "enfermeiros", "tabela", None)],
    "_pratica_tic": [("E15B", "enfermeiros", "tabela", None)],
    "_habilidades_tic": [("F1D", "enfermeiros", "com_grupo",
                          "Treinamento ou capacitação"),
                         ("F3", "enfermeiros", "tabela", None)],
    "_barreiras_tic": [("D8", "estabelecimentos", "resposta_unica", "Sim")],
    "_inovacoes_tic": [("C2", "estabelecimentos", "tabela", None)],
}


def carrega(codigo, publico, modo, argumento):
    if modo == "tabela":
        return tic.tabela(codigo, publico, raiz=PUBLICADO)
    if modo == "com_grupo":
        return tic.com_grupo(codigo, publico, argumento, raiz=PUBLICADO)
    return tic.resposta_unica(codigo, publico, argumento, raiz=PUBLICADO)


@pytest.fixture(scope="module")
def arvore_do_app() -> ast.Module:
    return ast.parse(APP.read_text(encoding="utf-8"))


def textos_da_funcao(arvore, nome: str) -> str:
    for no in ast.walk(arvore):
        if isinstance(no, ast.FunctionDef) and no.name == nome:
            return " ".join(" ".join(c.value.split())
                            for c in ast.walk(no)
                            if isinstance(c, ast.Constant)
                            and isinstance(c.value, str))
    return ""


@pytest.mark.skipif(not tic.existe(PUBLICADO),
                    reason="sem publicado/tic_saude/ nesta máquina")
class TestAAbaContraOsDadosReais:
    """Varre cada bloco: se as barras se sobrepõem, a nota não afirma ordem."""

    @pytest.mark.parametrize("bloco", sorted(GRAFICOS_DA_ABA))
    def test_o_bloco_nao_afirma_ordem_indevida(self, arvore_do_app, bloco):
        texto = textos_da_funcao(arvore_do_app, bloco)
        palavras = tic.afirma_ordem(texto)
        if not palavras:
            return
        indistinguiveis = []
        for codigo, publico, modo, argumento in GRAFICOS_DA_ABA[bloco]:
            try:
                dados = carrega(codigo, publico, modo, argumento)
            except tic.TicIndisponivel:
                continue
            if tic.ordem_e_indistinguivel(dados):
                indistinguiveis.append(codigo)
        assert not indistinguiveis, (
            f"{bloco} diz {palavras} sobre {indistinguiveis}, cujas duas "
            f"maiores barras têm intervalos que se sobrepõem")

    def test_o_d8_tem_mesmo_barras_sobrepostas(self):
        """O caso que motivou a regra: se deixar de valer, revisar a nota."""
        motivos = tic.resposta_unica("D8", "estabelecimentos", "Sim",
                                     raiz=PUBLICADO)
        assert tic.ordem_e_indistinguivel(motivos)


