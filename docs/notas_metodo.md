# Notas de método — o que foi testado e o que o dado não responde

Registro de testes feitos, resultados e limites encontrados. A regra do
projeto é que todo gráfico responde uma pergunta do Canvas de Dados; esta
nota guarda o que **não** vira gráfico, para que ninguém refaça o mesmo
teste esperando outro resultado.

---

## SCP × CNES — retirado da tela em 14/12/2026

### O que foi testado

Sociedades em Conta de Participação (natureza jurídica `2127`) com CNAE de
enfermagem (8650-0/01) **ativas na Receita Federal**, procuradas no CNES
pelo campo `CPF_CNPJ` — o CNPJ do estabelecimento de saúde.

### Resultado

**0 de 8.190.** Nenhuma SCP ativa de enfermagem aparece como estabelecimento
no CNES, em nenhuma UF.

### Por que o zero era esperado

O CNES é um **cadastro de estabelecimentos de saúde**. O arquivo de
profissionais (PF) é um anexo dele: ninguém entra no CNES por conta
própria, só porque um estabelecimento o declarou. Uma SCP de intermediação
de mão de obra não é hospital, clínica nem UBS — não teria motivo para
estar nesse cadastro.

O teste respondeu **"a SCP é um estabelecimento de saúde cadastrado?"** e
não **"a SCP emprega profissionais de enfermagem?"**. São perguntas
diferentes, e só a segunda interessa ao projeto.

Por isso o resultado não sustenta nenhuma afirmação sobre as SCP, e o bloco
saiu da tela. O código de cálculo (`cnes_agregados.ligacao_da_uf`,
`cnes.liga_com_receita`, `cnes.scp_sem_vinculo_no_cnes`) e o arquivo
`receita.parquet` continuam no projeto — só não são exibidos.

### Próximo teste possível

Ligar as SCP pelo **CNPJ da mantenedora** (`CNPJ_MAN`), que existe no PF e
nunca foi usado no cruzamento. A mantenedora é quem mantém o
estabelecimento — mais perto do empregador que o `CPF_CNPJ`, ainda que não
seja o vínculo trabalhista.

Se a mantenedora também der zero, a conclusão muda de *"as SCP não empregam
enfermagem"* para *"o CNES não registra empregador em campo nenhum"* — que é
afirmação sobre a base, não sobre as empresas, e essa é defensável.

Implementado em `cnes.por_mantenedora` e no script
`scripts/investigar_intermediacao.py`.

---

## Dois números de "cooperativa" que medem coisas diferentes

Apareciam no mesmo painel e não são comparáveis.

| Número | De onde vem | O que conta |
| ---: | --- | --- |
| **48.610** | `NAT_JUR == "2143"` no PF | vínculos em estabelecimentos cuja **natureza jurídica** é cooperativa — inclusive CLT e estatutário |
| **18.550** | `VINCULAC` classificado como cooperado | vínculos cuja **forma de inserção** da pessoa é cooperado, em qualquer estabelecimento |

Os conjuntos se cruzam, mas nenhum contém o outro: um cooperado pode atender
num hospital municipal (entra nos 18.550, não nos 48.610); um celetista pode
trabalhar numa cooperativa (entra nos 48.610, não nos 18.550).

**Decisão:** nos gráficos de forma de inserção, "cooperado" é sempre o do
`VINCULAC` (18.550). O número por natureza jurídica do estabelecimento não
vai a cartão nem a gráfico próprio, porque o rótulo sugere a segunda leitura
e entrega a primeira.

---

## A chave do cruzamento CNES → Receita

`casados` e `so_na_receita` (em `receita.parquet`) vêm de um `merge` por
CNPJ de 14 dígitos, em que o lado do CNES é o **`CPF_CNPJ` — o CNPJ do
estabelecimento de saúde**.

Vale a mesma limitação do teste de SCP: esse campo diz **onde a pessoa
atende**, não quem a emprega ou paga. Qualquer leitura desses números como
"a empresa X emprega enfermagem" está errada.

---

## A família 08 do VINCULAC não mede pejotização

A família 08 ("intermediado") mistura formas opostas:

| Código | O que é | Tem vínculo de emprego? |
| --- | --- | --- |
| `080100` | empregado público celetista | sim |
| `080200` | contratado temporário | sim |
| `080300` | cargo comissionado | sim |
| `080400` | celetista via empresa terceira | sim |
| `080501` | autônomo **pessoa jurídica** | **não** |
| `080502` | autônomo pessoa física | não |
| `080600` | cooperado | não |

Usar a família inteira como medida de pejotização dá 20,1% quando o número
real de pessoa jurídica é **1,42%** — superestima em mais de dez vezes.

**Decisão:** o recorte do painel é por **forma de inserção** (código a
código), não por família. Pessoa jurídica é `020900` + `080501`.

---

## CNES × COFEN por UF — retirado da tela em 14/12/2026

### O que mostrava

Gráfico de barras com, para cada UF, a razão entre profissionais com vínculo
no CNES e inscritos no COFEN.

### Por que saiu

**As duas pontas usam geografias diferentes.** O CNES conta a pessoa na UF
onde ela **trabalha**; o COFEN, na UF onde ela se **inscreveu**. Quem se
inscreve num estado e trabalha em outro infla um lado e esvazia o outro, e a
razão por UF não mede cobertura — mede migração somada a cobertura, sem
separar as duas.

O sintoma eram as UFs acima de 100%: o **DF chegava a 121%**, puxado pelo
Entorno de Goiás, e **RR** também passava. Mais inscritos trabalhando ali do
que inscritos de lá. Não é erro de cálculo; é a pergunta estar mal formada.

O cartão **"% dos inscritos no COFEN" (54,7%) continua**, porque no total
nacional as duas geografias se fecham: quem muda de estado continua dentro
do Brasil nos dois lados.

### Substituto planejado

**Profissionais de enfermagem por 1.000 habitantes**, usando a população
estimada do IBGE por UF e município. Isso responde a pergunta que se queria
fazer — onde há mais ou menos enfermagem disponível — sem depender da UF de
inscrição.

Fonte: estimativas populacionais do IBGE, publicadas anualmente e de acesso
livre. Ainda não baixada.

O cálculo antigo e os dados não foram apagados: `carrega_cofen_ufs` continua
no `app.py` e o `profissionais_uf.parquet` do COFEN continua publicado — o
substituto vai usar os mesmos números com outro denominador.

---

## O CNES só enxerga quem foi declarado

Todo número de forma de inserção é **piso**, não medida completa. O
profissional que atua como PJ sem um estabelecimento declará-lo não aparece.
Dos inscritos no COFEN, 54,71% têm vínculo no CNES — os outros 45% não estão
necessariamente fora do mercado.

Para fechar a conta faltaria RAIS, CAGED ou eSocial.
