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

Para fechar a conta faltaria RAIS, CAGED ou eSocial. A RAIS entrou em
21/12/2026 — ver a seção abaixo. Ela cobre a outra metade do problema (o
emprego formal), não o pedaço que falta aqui: quem atua como PJ continua fora
das duas bases.

---

## RAIS 2025

Fonte: Relação Anual de Informações Sociais, Ministério do Trabalho e Emprego.
Microdados públicos, distribuídos por ano e UF
(<https://pdet.mte.gov.br/microdados-rais-e-caged>). Declaração obrigatória do
empregador, o que torna a base boa para emprego formal e cega para todo o
resto.

**Ano usado:** 2025 (a última fechada).

**Filtro por CBO.** Conferido código a código na aba "ocupação" do
`RAIS_vinculos_layout2023a2025.xlsx`, o dicionário oficial da RAIS 2023–2025,
versionado em `docs/layouts/`:

| Categoria | CBO |
|---|---|
| Enfermeiro | `223505` a `223565`, **sem o `223570`** (13 códigos: enfermeiro, auditor, de bordo, de centro cirúrgico, de terapia intensiva, do trabalho, nefrologista, neonatologista, obstétrico, psiquiátrico, puericultor e pediátrico, sanitarista, da Estratégia de Saúde da Família) |
| Técnico de enfermagem | `322205`, `322210`, `322215`, `322220`, `322245` |
| Auxiliar de enfermagem | `322230`, `322235`, `322250` |
| Fora dos gráficos | `322225` instrumentador cirúrgico, `322240` auxiliar de saúde (navegação marítima) |
| Fora do recorte | `223570` perfusionista (excluído antes de qualquer categoria) |

Os dois últimos estão na família 3222 mas não são enfermagem. Caem em "Outros
3222", que **fica fora de todos os gráficos e do total da aba** — 12.050
vínculos, citados só aqui.

**O caso do `223570` — resolvido em 21/12/2026.** O código é
**Perfusionista** (opera circulação extracorpórea; formação distinta da
enfermagem). Até essa data as duas bases discordavam: o `cnes.py` já o tinha
em `CBOS_EXCLUIDOS`, enquanto o script da RAIS, por filtrar pelo prefixo
`2235`, o contava como Enfermeiro.

Agora **os dois excluem**, com a mesma regra e a mesma justificativa: o
`scripts/rais_enfermagem.py` ganhou seu próprio `CBOS_EXCLUIDOS`, aplicado
antes de qualquer categoria — o perfusionista não entra nem em "Outros 3222".

Consequência prática: **os CSVs em `publicado/rais/2025/` são anteriores a
essa mudança** e ainda incluem perfusionistas na contagem de enfermeiro. Para
alinhar, é preciso rodar o script de novo (ver "Como refazer" abaixo). Quando
isso for feito, o número de enfermeiros cai um pouco — não é erro de cálculo,
é o recorte ficando igual ao do CNES.

**O caso do `322240` — medido e fechado em 21/12/2026.** "Auxiliar de saúde
(navegação marítima)" não está em `CBOS_EXCLUIDOS` do `cnes.py`, então lá ele
**entra** no recorte como "outra ocupação de enfermagem"; na RAIS cai em
"Outros 3222" e fica **fora** dos gráficos.

A contagem no CNES 2026-08 resolveu a questão pelo tamanho: **65 vínculos e 61
profissionais** no país inteiro.

| UF | vínculos | | UF | vínculos |
|---|---|---|---|---|
| SP | 25 | | AP | 2 |
| MG | 13 | | PR | 2 |
| AM | 10 | | MA, PE, RJ, RS, TO | 1 cada |
| PA | 4 | | | |
| RO | 4 | | | |

São 0,0036% dos 1.818.920 vínculos e 0,0042% dos 1.461.022 profissionais —
**abaixo de 0,005%, não move nenhum número publicado**. A distribuição é
coerente com a ocupação: portos e navegação (SP, AM, PA, AP).

**Decisão:** o CNES **mantém** o código no recorte por enquanto; na RAIS ele
continua em "Outros 3222", fora dos gráficos. A divergência fica registrada e
conhecida, não corrigida — uniformizar daria trabalho e mudaria a quinta casa
decimal. Se algum dia o recorte passar a ser por lista de códigos em vez de
família, é a hora de alinhar.

**Confirmação dos excluídos.** Na mesma contagem nacional, `322225`
(instrumentador cirúrgico), `322255` (técnico em ACS) e `223570`
(perfusionista) tiveram **zero vínculos** no recorte do CNES — ou seja,
`e_cbo_enfermagem` os barra antes de o parquet ser gravado, como deveria. Para
referência, no CE esses três somavam 5.026 vínculos na família 2235/3222 antes
da exclusão (5.004 do `322255`), então o filtro está de fato segurando volume,
não zero por ausência de casos.

**Como refazer os agregados.**

1. Baixar os `RAIS_VINC_PUB_*.7z` de
   `ftp://ftp.mtps.gov.br/pdet/microdados/RAIS/2025/` para uma pasta **fora do
   repositório** (por exemplo `C:\Users\<voce>\dados_obenf\05_rais\brutos`).
2. Ter o 7-Zip instalado — o script lê os `.7z` por `stdout` do `7z.exe`, sem
   descompactar no disco. O caminho padrão é
   `C:\Program Files\7-Zip\7z.exe`; outro caminho vai em `--7z`.
3. Rodar:

   ```
   python scripts/rais_enfermagem.py --brutos <pasta dos .7z> --saida <pasta de saída>
   ```

4. Copiar os 13 CSVs gerados para `publicado/rais/2025/`.

O separador do arquivo é detectado na linha de cabeçalho: os arquivos de 2025
vêm com vírgula, embora o layout do MTE documente ponto e vírgula na primeira
linha. Se um ano vier com o outro, o script acompanha sozinho.

Os microdados brutos **nunca entram no repositório**: o `.gitignore` cobre
`*.7z` e `*.COMT` como rede de segurança, mas o lugar deles é fora da pasta do
projeto. O script grava só contagens, médias e medianas — nenhuma linha
individual.

**Recortes.**

- Só vínculos **ativos em 31/12/2025**. Quem foi admitido e desligado dentro
  do ano não entra no estoque — aparece só no cálculo de rotatividade, que usa
  `vinculos_no_ano` e `desligados_no_ano`.
- Vínculos marcados como **abandonados** foram excluídos (6.928 no total,
  detalhados em `00_controle.csv`).
- Recortes com menos de 30 vínculos não foram publicados.

**Vínculo não é pessoa.** A unidade da RAIS é o contrato: quem tem dois
empregos formais aparece duas vezes. É a mesma ressalva do CNES por motivo
diferente — lá a duplicidade é de estabelecimento, aqui é de contrato. A
contagem de pessoas deduplicada continua vindo do CNES (1.461.022
profissionais). Os 1.792.732 vínculos da RAIS e os 1.818.920 do CNES são
números de coisas diferentes e **não devem ser comparados nem somados**.

**Remuneração.** Valor de dezembro de 2025, nominal: sem correção pela
inflação e sem desconto. A aba mostra mediana, não média — a distribuição é
assimétrica e a média fica acima do que a maioria recebe.

**O que a RAIS não vê.** PJ, cooperado, autônomo e informal. Toda a medida de
pejotização continua sendo a do CNES. Juntas, as duas bases ainda não fecham o
universo do COFEN.

---

## SINAN — agravos relacionados ao trabalho

Fonte: Sistema de Informação de Agravos de Notificação, Ministério da Saúde.
Arquivos `.dbc` por agravo e ano, lidos com o mesmo `cnes_dbc` do CNES
(`datasus-dbc` + `dbfread`).

**Agravos e anos.** Cinco fichas, de 2019 a 2025:

| Sigla | Agravo |
|---|---|
| `ACBI` | Acidente de trabalho com exposição a material biológico |
| `ACGR` | Acidente de trabalho grave |
| `LERD` | LER/DORT |
| `MENT` | Transtorno mental relacionado ao trabalho |
| `VIOL` | Violência interpessoal/autoprovocada |

**Final × preliminar.** Base **final** até 2022; de **2023 em diante é
preliminar**. O `VIOL` fecha um ano depois: final até 2024. A coluna
`situacao` marca isso em `sinan_por_ano.csv`, linha a linha — misturar as
duas numa série temporal faz os anos recentes parecerem menores do que são,
porque ainda estão sendo digitados.

**Filtro de enfermagem.** Pelo campo `ID_OCUPA_N` (CBO de 6 dígitos), com a
mesma regra da RAIS — o script **importa** as listas de
`scripts/rais_enfermagem.py` em vez de copiá-las, para as duas bases não
divergirem de novo (ver o caso do `223570` acima). Enfermeiro `223505`–`223565`,
técnico e auxiliar pelas listas, demais `3222` em "Outros 3222" (fora dos
gráficos), `223570` perfusionista excluído.

**`REL_TRAB` no VIOL.** A ficha de violência cobre qualquer violência, não só
a do trabalho, então ali só entram as notificações com `REL_TRAB = 1` (sim).
O código vem do dicionário do SINAN NET: 1-Sim, 2-Não, 9-Ignorado. **O
denominador também é filtrado**: o total do agravo no ano conta só violência
relacionada ao trabalho, senão a participação da enfermagem sairia diluída
por um fator enorme. Sem a coluna `REL_TRAB` no arquivo, nada é contado — não
dá para adivinhar o que é do trabalho.

**Ocupação.** `ID_OCUPA_N` tem seis dígitos, confirmado na inspeção.

**Idade.** `NU_IDADE_N` vem codificado: o primeiro dígito é a unidade
(4 = ano), os três seguintes a quantidade — `4035` são 35 anos. Unidades
abaixo de ano (hora, dia, mês) viram 0. Valor fora de 4 dígitos ou com
unidade desconhecida vira "Ignorada", sem completar com zero à esquerda, o
que inventaria uma unidade inexistente. Faixas: até 24, 25–34, 35–44, 45–54,
55+.

**Rótulos.** Conferidos no dicionário de dados do SINAN NET (Notificação
Individual, revisão de novembro/2018, `portalsinan.saude.gov.br`) em
22/12/2026:

- `CS_SEXO`: M masculino, F feminino, I ignorado.
- `CS_RACA`: 1 branca, 2 preta, 3 amarela, 4 parda, 5 indígena, 9 ignorado.
- `EVOLUCAO` **muda de agravo para agravo** — é o campo mais fácil de errar.
  No `ACBI` são altas com/sem conversão sorológica, paciente fonte negativo,
  abandono e dois tipos de óbito; no `ACGR`, cura, três graus de incapacidade,
  óbito pelo acidente e por outras causas; `LERD` e `MENT` compartilham uma
  terceira escala (cura, cura não confirmada, três incapacidades, dois
  óbitos, outro).
As escalas acima foram **confirmadas contra os 35 arquivos reais** na
inspeção de 22/12/2026: ACBI usa 1–6 e 9, ACGR 1–7 e 9, LERD e MENT 1–9.
Nenhum código fora da tabela.

- **O `VIOL` não gera tabela de evolução.** Na inspeção, `EVOLUCAO` estava
  vazio em **99,9%** das notificações — 616.466 vazios em 616.548 no ano de
  2024. Não é código a conferir: é campo que a base não preenche. Uma
  distribuição tirada de 0,1% das linhas pareceria dado e não seria. O
  `sinan_resumo.txt` registra isso como "campo não preenchido na base".

Qualquer código fora das tabelas acima sai como `código <n>` e aparece na
seção "A conferir" do resumo.

**UF.** `SG_UF_NOT` traz o **código IBGE de dois dígitos**, apesar do nome
(35 = SP, 31 = MG, 23 = CE). A saída leva as duas colunas, `uf_codigo` e
`uf`: a sigla é o que se lê, o código é o que está no arquivo, e quem for
conferir precisa dos dois. O mapa é o que o projeto já tinha
(`cnes_agregados.CODIGO_IBGE_PARA_UF`, invertido de
`cnpj_layout.UF_PARA_CODIGO_IBGE`) — nenhuma tabela nova. Código fora da
tabela do IBGE é contado e listado no resumo.

**Completude da ocupação — a ressalva mais importante desta base.**

O recorte de enfermagem depende de `ID_OCUPA_N` estar preenchido, e muitas
vezes não está. Contam como ocupação não informada: o campo vazio, as
sentinelas de seis dígitos que a base usa (`999991`, `999992`, `999993`,
`999994`, `998999`), lixo como `XXX` e `9999.9`, e **qualquer valor que não
sejam seis dígitos numéricos**. O script não completa com zero à esquerda:
`23505` não vira `023505`, porque isso inventaria um código que a base não
trouxe.

O `sinan_completude.csv` traz, por agravo e ano, o total de notificações, o
quanto está sem ocupação e o percentual. Medido na rodada de 22/12/2026 sobre
os 35 arquivos:

| Agravo | sem ocupação (2019–2025) | por ano |
|---|---|---|
| `VIOL` | **49,9%** | de 62,4% (2021) a 44,1% (2025) |
| `ACBI` | 9,4% | 7,7% a 12,1% |
| `ACGR` | 3,8% | 3,5% a 5,2% |
| `LERD` | 3,2% | 2,2% a 4,5% |
| `MENT` | 2,9% | 1,9% a 4,0% |

No VIOL, **metade das notificações relacionadas ao trabalho não diz qual era
a ocupação da pessoa**. O percentual é calculado sobre o mesmo denominador do
resto do VIOL (só `REL_TRAB = 1`), para ser comparável.

Consequência prática: **onde a completude é baixa, o número de enfermagem é
piso, não total.** Não dá para dizer quantos casos de enfermagem houve, só
quantos foram notificados *com a ocupação registrada*. No VIOL a diferença
entre as duas leituras é grande: a enfermagem é **12,4%** de toda violência
relacionada ao trabalho, mas **24,7%** das notificações em que a ocupação foi
registrada. O número verdadeiro está entre os dois, e onde exatamente depende
de a ausência de ocupação ser ou não aleatória — o que não dá para saber
daqui. Apresente os dois, nunca só um.

A comparação **entre agravos** fica distorcida pelo mesmo motivo: o `VIOL`
tem 50% sem ocupação e o `MENT` tem 3%. Nenhuma série do SINAN deve ser
comparada entre agravos sem olhar essa tabela antes.

**A completude do VIOL está melhorando, e isso contamina a série temporal.**
Caiu de 54,8% (2019) para 44,1% (2025) sem ocupação. Então o crescimento das
notificações de enfermagem no VIOL — de 418 em 2019 para 1.793 em 2025 — é em
parte mais notificação e em parte **melhor registro da ocupação**. A série do
VIOL não é comparável nem consigo mesma ao longo do tempo sem essa ressalva.
Nos outros quatro agravos a completude é estável, então ali a série se
compara consigo mesma.

**No app.** Os agregados ficam em `publicado/sinan/` (os sete CSV, sem dado
pessoal) e alimentam a aba **"Saúde do trabalhador (SINAN)"**, carregados por
`sinan_agregados.py`. A aba conta notificações, marca os anos preliminares,
deixa "Outros 3222" fora de todo gráfico e **não divide por nenhuma outra
base** — o denominador é sempre o total do próprio agravo no SINAN. Se a pasta
sumir ou um CSV vier com esquema diferente, a aba mostra um aviso e o resto do
app continua funcionando.

A aba exibe duas ressalvas de propósito, porque sem elas o número engana: a
mudança de patamar do acidente grave em 2020 (prática de notificação, não
acidente a mais) e o par de percentuais da violência, com os dois
denominadores lado a lado.

**Como rodar.**

1. Baixar os `.dbc` do SINAN para uma pasta **fora do repositório**.
2. `python scripts/sinan_enfermagem.py --inspecionar <pasta>` descreve os
   arquivos (linhas, colunas, categorias mais frequentes) sem gravar nada.
3. `python scripts/sinan_enfermagem.py --entrada <pasta> --saida <pasta>`
   grava as seis tabelas agregadas.

Saída: `sinan_por_ano.csv` (com o total do agravo no ano ao lado, para mostrar
a participação da enfermagem **dentro do próprio SINAN**), `sinan_por_uf.csv`,
`sinan_por_sexo.csv`, `sinan_por_faixa_etaria.csv`, `sinan_por_raca.csv`,
`sinan_completude.csv`, `sinan_evolucao.csv` (sem o VIOL) e
`sinan_resumo.txt`. Só contagens; nenhuma linha individual, em nenhum modo —
nem no `--inspecionar`.

**Aviso de leitura, o mais importante desta seção.** **Aumento de notificações
não significa necessariamente aumento de casos.** O SINAN mede notificação, e
notificação depende de quantos serviços notificam, de treinamento, de
campanha e de fiscalização. Uma série que sobe pode ser mais vigilância sobre
o mesmo número de acidentes — e uma que cai pode ser subnotificação, não
melhora. Some a isso o fato de 2023 em diante ser preliminar: os anos
recentes tendem a aparecer menores. Nenhum número desta base deve ser
apresentado como "aumento de acidentes" sem essa ressalva junto.

---

## Anvisa — Núcleos de Segurança do Paciente

Fonte: portal de dados abertos da Anvisa,
<https://dados.anvisa.gov.br/dados/TA_NUCLEO_SEGURANCA.csv>. Baixado em
**23/12/2026** (11.417 linhas). O arquivo fica **fora do repositório**, em
`dados_obenf/16_anvisa_nsp/brutos/`.

**O que é cada linha.** Um **estabelecimento** com Núcleo de Segurança do
Paciente cadastrado na Anvisa — não uma pessoa, não um núcleo avaliado.

**Formato.** CSV com `;`, encoding `cp1252`. Três armadilhas, todas tratadas
no `scripts/anvisa_nsp.py` e cobertas por teste:

| Armadilha | O que acontece sem tratar |
|---|---|
| A 1ª coluna vem como `#UF` | A coluna some: o nome lido é `#UF`, e toda UF sai vazia |
| `UF = 99` é não informado | Vira uma UF inexistente no mapa e entra como se fosse estado |
| `DT_CADASTRO_PJ` em **MM/DD/YYYY** | Lida como DD/MM, 12/25 vira mês 25 |

Como só o ano é usado, a troca mês/dia não muda o resultado hoje — mas fica
registrada aqui e em teste, porque quem precisar de mês ou dia vai tropeçar.

**UF.** O campo pode vir como sigla ou como código do IBGE; o script aceita os
dois, usando o mapa que o projeto já tem (`cnpj_layout.UF_PARA_CODIGO_IBGE`,
invertido). O `99` não está nesse mapa, então cai em "Não informada" por
construção.

**CNES.** Só é aceito com **sete dígitos**. O script não completa com zero à
esquerda: um código mais curto não é CNES, e completar inventaria um
estabelecimento que o arquivo não trouxe — mesmo erro que o `zfill` causava na
idade do SINAN e no CBO da RAIS.

**Dado pessoal.** O arquivo traz `NOME_FANTASIA`, `NOME_RAZAO_SOCIAL`,
`NU_CNPJ` e `NU_CNPJ_MANTENEDORA`. **Nenhum sai nas tabelas**, em nenhum modo
— nem no `--inspecionar`. Município aparece só agregado, com contagem, junto
da UF para desambiguar homônimos. Há teste que preenche os campos sensíveis de
propósito e verifica que nada deles aparece na saída.

**Cadastros × estabelecimentos.** 1.046 códigos de CNES aparecem em mais de
uma linha, então o arquivo tem duas contagens diferentes e as duas saem lado
a lado:

- **cadastros** — linhas do arquivo;
- **estabelecimentos** — CNES distintos, com cada linha sem CNES contando
  como um estabelecimento próprio (sem código não dá para saber se é
  repetida).

Somar cadastros como se fossem estabelecimentos superestima; descartar as
linhas sem CNES subestima. O `--inspecionar` mostra por que o código se
repete, só em contagens: quantos têm CNPJ diferente, quantos mantêm a mesma
categoria e quantos são linha idêntica.

**Grupos de categoria.** `CATEGORIA` tem 26 valores e mistura serviço de saúde
com órgão de gestão — somar tudo junto daria "estabelecimentos com NSP"
contando secretaria e prefeitura. O script acrescenta a coluna `grupo`,
**mantendo a categoria original ao lado**:

| Grupo | Categorias |
|---|---|
| Serviço de saúde – hospital | Hospital, Hospital Sentinela, Hospital Colaborador |
| Serviço de saúde – outros | Estabelecimento de Assistência a Saúde, Ambulatório, Serviço de Hemoterapia, Hemocentro, Laboratório de Análises Clínicas, Laboratório de saúde pública, Farmácia Pública, Banco de Células e Tecidos Germinativos |
| Gestão e vigilância | Secretaria Municipal de Saúde, Secretaria Estadual de Saúde, Prefeitura Municipal, Fundo Municipal, Visa Municipal, Visa Estadual, Visa Regional Estadual, Ministério, Vigilância epidemiológica, CIAT |
| Outros | Empresa, Associação, Universidades/centros de pesquisa, Centro de Orientação de Viajantes, Centro de Equivalência Farmacêutica e/ou Bioeq |

A comparação é feita sem acento e sem caixa, porque o arquivo mistura grafias.
Categoria nova cai em "Outros" e aparece no resumo como aviso. Há teste que
percorre as 26 categorias reais e exige que nenhuma caia em "Outros" por
descuido.

**Duas classificações da Anvisa, não uma.** `CATEGORIA` e `TP_CLASSIFICACAO`
são campos distintos do próprio arquivo da Anvisa, com recortes diferentes, e
**não batem**:

| campo | "hospital" |
|---|---|
| `TP_CLASSIFICACAO` = "Hospital" | 7.766 |
| `CATEGORIA` agrupada em "Serviço de saúde – hospital" | 5.655 |

A diferença de ~2.100 não é erro de contagem: são critérios diferentes da
Anvisa para a mesma palavra. O painel usa a **`CATEGORIA` agrupada como
classificação principal**, porque é a que distingue serviço de saúde de órgão
de gestão — que é a pergunta do projeto. O `TP_CLASSIFICACAO` fica como
**tabela de apoio** (`nsp_por_tipo.csv`), para conferência. Os dois números
nunca devem ser apresentados como se medissem a mesma coisa.

Distribuição do `TP_CLASSIFICACAO` em 23/12/2026 (11.417 linhas): Hospital
7.766, Instituição 2.856, Empresa privada 544, em branco 219, Orgão 32 —
ou seja, ~98% preenchido.

> **Histórico.** Esta tabela chegou a ser removida por engano: o
> `--inspecionar` imprimia "(8 valores distintos)" e isso foi lido como "8
> linhas preenchidas". O título do bloco agora mostra os dois números
> (distintos **e** total de cadastros), e os blocos saem da mesma passada que
> gera as tabelas — antes havia uma segunda leitura do arquivo só para
> `TP_CLASSIFICACAO` e `SUB_CATEGORIA`, e dois caminhos de contagem para o
> mesmo número divergem sem ninguém ver. Há teste que compara cada bloco
> impresso com um `value_counts` direto do mesmo CSV, para todas as colunas
> exibidas.

**Um campo que não virou tabela.**

- `DT_CADASTRO_PJ`: **sem tabela por ano**. As datas vão de **2001 a 2026**, e
  o NSP só passou a ser obrigatório com a **RDC 36/2013** — ou seja, há
  cadastro doze anos antes de o núcleo existir como exigência. Isso confirma
  que a data é a do cadastro da empresa na Anvisa, não a da criação do
  núcleo. Uma série por ano seria lida como criação de núcleos.

**Saída.** Em `publicado/anvisa_nsp/`: `nsp_por_uf.csv`, `nsp_por_grupo.csv`
(as duas com `cadastros` e `estabelecimentos`), `nsp_por_categoria.csv`,
`nsp_por_tipo.csv` (apoio, também com as duas contagens),
`nsp_por_municipio.csv` e `nsp_resumo.txt`. Mais o `nsp_cnes.txt` — a lista de
códigos CNES distintos e válidos, para o cruzamento. **O `nsp_cnes.txt` está
no `.gitignore`** e não é versionado, mesmo gravado nessa pasta.

---

### Cruzamento NSP × vínculos do CNES

`scripts/nsp_x_cnes.py` responde uma pergunta só: que fatia dos vínculos de
enfermagem do CNES está em estabelecimento com NSP cadastrado.

```
python scripts/nsp_x_cnes.py --nsp-cnes <nsp_cnes.txt> --competencia 2026-08
```

Lê os `pf_enfermagem_<UF>_<AAMM>.parquet` de `dados/cnes/processados/` (fora
do git) e grava `publicado/anvisa_nsp/nsp_x_cnes_vinculos.csv` com `uf`,
`categoria`, `vinculos_total`, `vinculos_em_estab_com_nsp` e `pct`, mais uma
linha `BR` por categoria. Categorias pela mesma regra de CBO do projeto,
importada do `cnes.py`.

**O denominador é SEMPRE vínculo do próprio CNES.** A Anvisa entra só como
marca no estabelecimento — nada dela é somado ao numerador, e nenhuma
contagem da Anvisa aparece nessa tabela. Misturar os dois universos daria um
percentual sem significado. Há teste que falha se alguma coluna da Anvisa
aparecer na saída.

**Zero à esquerda.** Aqui o código É completado para sete dígitos nos dois
lados: o CNES grava `0439924` e a exportação da Anvisa pode ter perdido o
zero. É normalização de junção entre códigos do mesmo universo — diferente de
completar na leitura do arquivo bruto, que inventaria um código que o arquivo
não trouxe. O resumo do `anvisa_nsp.py` avisa quantos valores têm menos de
sete dígitos, para dar para medir o tamanho do problema antes do cruzamento.

**O que o cruzamento não diz:** se o núcleo funciona, que o profissional
participa dele, ou qualquer coisa sobre estabelecimento que o CNES não
conhece — esse último fica fora do numerador por construção, porque não há
vínculo para contar nele. O resumo informa quantos dos estabelecimentos com
NSP o CNES conhece.

**Quem tem NSP e o CNES não conhece.** O resumo abre esse grupo por grupo da
Anvisa, só em contagens. A maioria em "gestão e vigilância" é o esperado:
secretaria municipal e prefeitura não são estabelecimento de atendimento e
não têm registro no CNES. Hospital é outra história — se a fatia de
hospitais entre os não encontrados passar de 20%, o resumo avisa, porque aí
o provável é problema de código (zero à esquerda perdido, CNES desativado,
competência diferente) e não ausência real de registro.

#### Regra única de CBO (23/12/2026)

A classificação de CBO do recorte de enfermagem mora em **um arquivo só**,
`cbo_enfermagem.py` na raiz, importado pelo `cnes.py`, pelo
`scripts/rais_enfermagem.py` e, por tabela, pelo `scripts/sinan_enfermagem.py`.
Nenhum dos três redefine código de CBO. Há teste (`tests/test_regra_unica_cbo.py`)
que varre as faixas **223500–223599 e 322200–322299** inteiras e falha se os
três discordarem em qualquer código — inclusive em código que ainda não existe.

A regra:

| categoria | CBOs |
|---|---|
| Enfermeiro | toda a família 2235, menos os excluídos |
| Técnico de enfermagem | 322205, 322210, 322215, 322220, 322245 |
| Auxiliar de enfermagem | 322230, 322235, 322250 |
| Outros 3222 | o resto da família 3222 (322240 etc.) — fora dos gráficos |
| Excluídos | 223570 perfusionista, 322225 instrumentador cirúrgico, 322255 técnico em ACS |

**O que mudou no CNES.** Até 23/12 o `classifica_cbo` reconhecia, na família
3222, apenas `322205` como técnico e `322230` como auxiliar; os outros seis
caíam em "outra ocupação de enfermagem" — **123.750 vínculos em 2026-08**,
quase todos técnico e auxiliar de especialidade. A repartição nacional, medida
dos parquets locais da competência 2026-08:

| categoria | antes | depois | diferença |
|---|---:|---:|---:|
| Enfermeiro | 561.390 | 561.390 | 0 |
| Técnico | 993.919 | 1.102.558 | **+108.639** |
| Auxiliar | 139.861 | 154.907 | **+15.046** |
| Outros 3222 | 123.750 | 65 | −123.685 |
| **Total do recorte** | **1.818.920** | **1.818.920** | **0** |

Os seis códigos que mudaram: 322210 (5.064), 322215 (1.955), 322220 (890),
322245 (100.730) → Técnico; 322235 (298), 322250 (14.748) → Auxiliar.

**O total do recorte não muda** — só a repartição dentro dele. Há teste que
falha se mudar.

**Por que os excluídos continuam três.** A regra combinada falava só do
`223570`, mas mover `322225` e `322255` para "Outros 3222" os colocaria
*dentro* do recorte do CNES: medido no arquivo bruto, só em CE+PE+RN o
`322255` tem **11.367 vínculos** (CE 5.004, PE 5.372, RN 991). Isso
aumentaria o total, contra o requisito de total inalterado. Então os três
seguem fora, agora nos três módulos. Para a RAIS e o SINAN isso não muda
número publicado: lá esses dois códigos estavam em "Outros 3222", que já
ficava fora dos gráficos e do total.

**Como regenerar os agregados** (a partir dos parquets locais, sem rebaixar
nada da internet):

```
python scripts/validar_cnes_nacional.py --competencia 2026-08
python scripts/publicar_cnes.py --competencia 2026-08
```

A validação não escreve nada; a publicação é a única parte do pipeline do
CNES que escreve em `publicado/`. **A RAIS não precisa ser regenerada** por
causa desta mudança: a regra dela já era esta. Só o `publicado/rais/2025/`
segue anterior à exclusão do `223570` — pendência antiga, de outra ordem.

### TIC Saúde (Cetic.br)

Pesquisa **amostral** sobre uso de TIC nos estabelecimentos de saúde e pelos
profissionais. Entrou em 28/12/2026 como `scripts/tic_saude.py`. São
**tabelas prontas, não microdados**: cada célula já é uma proporção
estimada, com margem de erro.

**Esta base não se soma nem se compara com as outras.** CNES, COFEN e RAIS
contam registros; a TIC Saúde estima proporções a partir de uma amostra. Um
número daqui ao lado de um número do CNES é comparação entre coisas
diferentes, por mais que as unidades pareçam as mesmas.

Daí a regra mais importante do conversor: as tabelas **`tabela_total` e
`margem_de_erro_total`** do mesmo pacote **nunca são lidas**. São
estimativas de população projetadas da amostra — e, postas ao lado do
"1.818.920 vínculos" do CNES, seriam lidas como contagem concorrente. O
script recusa esses arquivos **pelo nome, antes de abrir**, e há teste para
cada variante do nome.

**Só enfermeiros.** A edição 2024 pesquisou profissionais (médicos e
enfermeiros); o recorte do projeto usa os enfermeiros. **Não há técnico nem
auxiliar de enfermagem na TIC Saúde** — então esta base não responde nada
sobre as duas categorias que são a maioria da força de trabalho em todas as
outras bases do painel.

**2024 é a última edição com profissionais.** A de 2025 (12ª) pesquisou
**apenas estabelecimentos**. As duas não formam série de uma mesma coisa.

**O hífen é NÃO RESPOSTA AO ITEM.** Está no relatório metodológico do
Cetic, repetido em todas as pesquisas da casa. Não é "não se aplica" nem
"sem casos na amostra" — e isso importa porque **"Não se aplica" existe como
opção de resposta própria**, com coluna própria, em E6B e F2A. No CSV o
hífen vira célula vazia, e o significado fica registrado no script e na
saída do `--inspecionar`.

**Toda proporção tem margem de erro.** As duas planilhas têm a mesma forma,
célula a célula; o conversor junta pela posição e recusa a margem se as abas
não baterem. Nenhuma proporção deve ser citada sem a margem: com amostra
deste tamanho, diferenças de poucos pontos entre recortes podem não existir.

**Saída.** `tic_saude_<publico>_<ano>.csv` em formato longo (`ano`,
`publico`, `tabela`, `titulo`, `denominador`, `recorte`, `categoria`,
`resposta`, `proporcao`, `margem_erro`) e
`tic_saude_<publico>_<ano>_tabelas.csv` (`tabela`, `titulo`, `denominador`,
`notas`). Quando o cabeçalho tem dois níveis, o grupo entra na `resposta`
("Treinamento — Sim"): sem ele, "Sim" apareceria seis vezes por aba sem
dizer de quê.

**Leitura das planilhas.** O layout não é suposto: o script acha a linha
`TOTAL` para saber onde começa o corpo, e deriva dela as linhas de
cabeçalho. As pastas do Cetic declaram um desenho que não está dentro do
zip, e o openpyxl quebra ao procurá-lo; o script desliga a leitura de
imagem. O modo `read_only`, que também contorna, perde as mesclas — e sem
mesclas não há como saber a que recorte pertence cada linha.

Rodada de 28/12/2026 sobre a edição 2024 de enfermeiros: 25 tabelas, 10.165
linhas, 2.101 sem proporção (não resposta).

**Fonte.** Cetic.br, TIC Saúde 2024, tabelas em
`tic_saude_2024_enfermeiros_tabela_xlsx_v1.0.zip`, licença CC BY 4.0,
baixado em 28/12/2026.

#### A aba "Tecnologia na enfermagem (TIC Saúde)"

O `tic_agregados.py` lê `publicado/tic_saude/` no padrão do
`anvisa_agregados.py`: exceções próprias (`TicIndisponivel`,
`EsquemaInesperado` e `TabelaAusente`, as duas últimas subclasses da
primeira para a aba tratar tudo com um aviso só), colunas validadas na
leitura e `existe()` checando as duas edições.

**O que esta aba faz de diferente das outras.** É a única sobre pesquisa
amostral, então a margem de erro é parte do número, não nota de rodapé:

- toda figura recebe `error_x`/`error_y` — a margem aparece **desenhada**;
- o rótulo do eixo traz `(± n)` e o hover repete;
- margem acima de **10 pontos** pinta a barra de cinza-claro, com aviso de
  estimativa imprecisa. Em D8 isso vale para 7 das 9 barras, e em C2 para
  3 das 6 — sem a marcação, o gráfico seria lido como ranking;
- não há nenhum cartão de contagem, e o rodapé diz explicitamente que nada
  daqui se soma nem se compara com CNES, COFEN ou RAIS.

**Recortes bloqueados na origem.** `tabela()` só aceita TOTAL, esfera
administrativa e tipo de estabelecimento; pedir "REGIÃO" **levanta exceção**
em vez de devolver dado. O dado existe no CSV — há teste provando isso. O
bloqueio é da consulta, porque o jeito de uma margem de 18 pontos virar
gráfico é alguém conseguir pedi-la sem perceber.

**Afirmações casadas por trecho.** As frases do F2A têm 90 caracteres e
mudam de redação entre edições. `grupo_por_trecho()` casa por fragmento e
exige **exatamente um** resultado: ambíguo falha alto, em vez de escolher o
primeiro. Escrevi a frase inteira na primeira tentativa, errei a redação e
o bloco sumiu calado — foi o que motivou a função.

**Denominadores diferentes na mesma tela.** O cartão "com computador" fala
de todos os enfermeiros; o "usam sempre" só de quem tem computador. A aba
diz isso embaixo dos dois, porque multiplicá-los daria um número sem
sentido.

**Tabelas deixadas de fora:** F1G e F4, com margens de 15 a 22 pontos.

#### A aba "Segurança do paciente (Anvisa)"

O `anvisa_agregados.py` lê `publicado/anvisa_nsp/` no mesmo padrão do
`sinan_agregados.py`: exceções próprias (`AnvisaIndisponivel` e
`EsquemaInesperado`, a segunda subclasse da primeira para a aba tratar as
duas com um aviso só), colunas validadas na leitura, e a aba só entra na
lista quando `existe()` acha os três arquivos necessários
(`nsp_por_uf`, `nsp_por_grupo`, `nsp_x_cnes_vinculos`). O
`nsp_por_tipo` e o `nsp_por_municipio` são de apoio: a aba funciona sem
eles.

**Uma guarda a mais que as outras abas não têm.** O `le()` recusa qualquer
CSV que traga coluna de `cnes`, `cnpj`, nome ou razão social. O arquivo
bruto da Anvisa tem todas elas; se alguma vazar para `publicado/`, a aba
falha em vez de desenhar. Há teste para cada uma.

**Nenhum número da aba está no código.** Os 10.144 estabelecimentos, os
11.417 cadastros e os 55,4% de cobertura saem dos CSV a cada carga. Há teste
que varre os literais dos cartões e falha se algum desses números aparecer
escrito, e outro que proíbe conta dentro do cartão — a conta é do módulo de
agregados.

**Todo bloco responde a mesma pergunta do Canvas**: Eixo 3 · P 4.2, quais
ferramentas de monitoramento, vigilância e controle da qualidade do cuidado
existem. Teste garante que nenhum bloco fique sem a linha.

#### Diagnóstico dos NSP fora do recorte (`--diagnostico`)

```
python scripts/nsp_x_cnes.py --diagnostico --competencia 2026-08 \
    --nsp-cnes <nsp_cnes.txt> --nsp-entrada <TA_NUCLEO_SEGURANCA.csv> \
    --st dados/cnes/brutos
```

Não grava nada, não baixa nada. Saída só em contagens: motivo × grupo da
Anvisa, nenhum código, nome ou município.

**As quatro hipóteses, e o que cada uma é de fato.** A investigação partiu
de quatro causas paralelas; medir mostrou que duas não são causas:

| hipótese | o que é |
|---|---|
| (a) código com menos de 7 dígitos | **não está entre os não encontrados**: o `anvisa_nsp.py` descarta esses códigos antes de gravar o `nsp_cnes.txt`. É perda separada, medida no CSV bruto — **10 códigos em 11.417 linhas**, 1 recuperável |
| (b) existe no CNES, sem vínculo de enfermagem | causa real |
| (c) não existe no CNES da competência | causa real |
| (d) UF divergente | **não causa não-encontrado**: o cruzamento junta por código no país inteiro. Conferência de qualidade entre os encontrados: **21 de 6.870 (0,3%)** |

Entre os não encontrados só existem (b) e (c).

**Resultado parcial (CE, PE e RN, únicos com PF completo no disco).** Dos
127 não encontrados dessas três UFs:

| motivo | hospital | outros serviços | total |
|---|---:|---:|---:|
| existe no CNES, sem vínculo de enfermagem | 22 | 78 | 100 |
| não existe no CNES desta competência | 16 | 11 | 27 |

Os hospitais do grupo (b) **têm equipe declarada** — mediana de 3
profissionais no CE, 25 em PE, 24 em RN — e nenhum deles é de enfermagem.

**Conclusão: o numerador não tem vínculo escondido.** Hospital que existe no
CNES e não declarou nenhum enfermeiro, técnico ou auxiliar não tem vínculo
para somar; hospital que não existe na competência, idem. O único numerador
recuperável é o dos códigos curtos: 1 de 10, valendo **0 vínculos**. Os 530
hospitais não encontrados são falha de preenchimento do CNES do lado deles,
não falha do cruzamento.

**Por que o recorte publicado não serve aqui.** Os
`pf_enfermagem_*.parquet` já vêm filtrados por enfermagem: contra eles,
todo estabelecimento sem enfermeiro parece inexistente, e (b) viraria (c)
calado. O diagnóstico exige arquivo de **todas as ocupações** — ST
(estabelecimentos, um registro por estabelecimento) ou PF completo. Sem o
arquivo de uma UF, o código dela sai como "sem arquivo para decidir", nunca
como "não existe".

**O que falta para fechar.** 24 UFs sem ST nem PF completo no disco, o que
deixa 2.128 dos 2.255 sem diagnóstico (492 hospitais). O ST fica no FTP do
DATASUS em `/dissemin/publicos/CNES/200508_/Dados/ST/`, como
`ST<UF>2608.dbc`. O `baixar_cnes_pf.py` aceita `--tipo ST` e várias UFs de
uma vez; o próprio `--diagnostico` imprime o comando com a lista exata.

#### Conciliação com a aba "Vínculos (CNES)" do app

Os dois números medem coisas diferentes e **não devem ser comparados nem
apresentados lado a lado sem esta nota**:

| número | o que conta |
| --- | --- |
| aba "Vínculos (CNES)" | todo o recorte de enfermagem |
| cruzamento NSP × CNES | só Enfermeiro + Técnico + Auxiliar |

A diferença é a classe `OUTRA OCUPAÇÃO DE ENFERMAGEM`: código da família
3222 sem categoria definida, como o `322240`. Depois da regra única são
**65 vínculos em 2026-08, 0,004% do recorte** — mas o resumo continua
imprimindo a conciliação, porque "quase zero" não é zero, e porque quem viu
o número antigo precisa saber o que aconteceu.

**Histórico.** Até 23/12/2026 esta diferença valia **123.750 vínculos**, e o
cruzamento subcontava técnico e auxiliar: o `classifica_cbo` reconhecia só
`322205` e `322230` na família 3222. Ver "Regra única de CBO" acima. O resumo
do `nsp_x_cnes.py` imprime os dois totais e a diferença calculados do dado a
cada rodada, nunca fixos no código.

**Como rodar.**

```
python scripts/anvisa_nsp.py --inspecionar <arquivo>
python scripts/anvisa_nsp.py --entrada <arquivo> --saida <pasta>
```

**Os dois avisos de leitura.**

1. **Conta estabelecimentos com NSP cadastrado na Anvisa; não mede se o núcleo
   funciona.** Cadastro é ato administrativo: diz que a empresa se registrou,
   não que há núcleo atuante, com equipe ou com plano de segurança do
   paciente.
2. **`DT_CADASTRO_PJ` é a data do cadastro da empresa na Anvisa, não
   necessariamente da criação do núcleo.** A série por ano mostra adesão ao
   cadastro, não criação de núcleos — e um estabelecimento antigo pode
   aparecer com data recente só por ter recadastrado.
