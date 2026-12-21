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
