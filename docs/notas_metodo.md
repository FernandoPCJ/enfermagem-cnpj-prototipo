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
