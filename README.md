# Protótipo — dados de enfermagem no CNPJ

Protótipo **exploratório** para mostrar ao time de design **quais dados existem**
sobre estabelecimentos de enfermagem (CNAE **8650-0/01**) na base pública de CNPJ
da Receita Federal. Não é o dashboard final e não tem relação com o repositório
de back-end.

Duas etapas:

1. `preparar_dados.py` lê os `.zip` da Receita (vários GB), filtra só o CNAE de
   enfermagem, junta Empresas / Simples / tabelas de código e grava **um parquet**;
2. `app.py` (Streamlit) lê **apenas o parquet** e mostra o que há disponível.

Nenhuma tela lista estabelecimentos individualmente nem exibe nome, CNPJ,
endereço ou contato: só números agregados. No dicionário de dados, os campos
pessoais aparecem como `(dado sensível – oculto)`.

---

## Dois conjuntos: o completo e o publicado

Este é o ponto mais importante do projeto.

| | onde fica | vai para o git? | o que tem |
| --- | --- | --- | --- |
| **completo** | `dados/processados/` | **não** | tudo, inclusive razão social, nome fantasia, CNPJ, endereço, telefones e e-mail |
| **publicado** | `publicado/<AAAA-MM>/` | **sim** | nenhum campo pessoal; `empresa_id` no lugar do CNPJ; mais o dicionário em JSON |

O `app.py` lê **somente** de `publicado/`. O parquet completo nunca sai da
máquina de quem prepara os dados — `dados/` está inteiro no `.gitignore`.

### Por que `empresa_id` em vez de hash do CNPJ

A contagem de "empresas distintas" precisa **agrupar** por empresa, não precisa
saber qual empresa é. Um `sha256` com sal fixo no código não serve para isso: o
`cnpj_basico` tem 8 dígitos, ou seja 10⁸ valores possíveis, e o sal estaria no
repositório junto com os dados — percorrer todos os candidatos e reverter o
hash inteiro leva segundos. Hash salgado só protege quando o sal fica fora do
que se publica.

Então o `cnpj_basico` é trocado por um **id sequencial denso** (1, 2, 3…). A
ordem em que os ids são distribuídos vem de um `sha256` com sal, só para
embaralhar, e o hash é descartado. O que sobra no arquivo é `1..N`: agrupa
perfeitamente e não guarda informação nenhuma sobre o CNPJ — conhecer todos os
ids não diz quais empresas estão ali, mesmo com o sal em mãos.

O id vale **dentro de uma competência**. A mesma empresa pode receber ids
diferentes em competências diferentes, porque o conjunto muda.

### O que ainda é identificável

Os campos diretos saíram, mas cada linha continua tendo município, UF, data de
início, natureza jurídica, porte e capital social. Em teoria, essa combinação
permite reencontrar um estabelecimento específico cruzando com a consulta
pública de CNPJ.

Isso não expõe nada que já não seja público — a base da Receita é aberta, e o
objetivo aqui é não **redistribuir** dado pessoal num repositório do GitHub,
que é o que a remoção resolve. Mas se em algum momento o protótipo virar algo
mais exposto, o caminho é publicar só os agregados em vez do parquet linha a
linha.

## Estrutura

```
enfermagem-cnpj-prototipo/
  dados/                          # NADA daqui vai para o git
    brutos/<AAAA-MM>/*.zip        # 27 zips baixados do site da Receita
    processados/                  # parquet completo, com dados pessoais
    geo/br_uf.geojson             # opcional: habilita o mapa por UF
  dados/cofen/                    # JSON coletados do painel do COFEN
  publicado/<AAAA-MM>/            # ESTE vai para o git
    estabelecimentos_<AAAA-MM>.parquet   # sem campo pessoal
    dicionario_<AAAA-MM>.json            # estatísticas de todos os campos
  publicado/cofen_<AAAA-MM-DD>/   # ESTE também
    profissionais_municipio.parquet
    profissionais_uf.parquet
    nacional.json
  publicado/tic_saude/            # tabelas da TIC Saúde (Cetic.br)
    tic_saude_enfermeiros_2024.csv       # 25 tabelas, formato longo
    tic_saude_enfermeiros_2024_tabelas.csv
    tic_saude_estabelecimentos_2025.csv  # 47 tabelas
    tic_saude_estabelecimentos_2025_tabelas.csv
  publicado/anvisa_nsp/           # agregados da Anvisa (NSP)
    nsp_por_uf.csv                # cadastros e estabelecimentos por UF
    nsp_por_grupo.csv             # hospital, outros serviços, gestão, outros
    nsp_por_categoria.csv         # categoria original, com o grupo ao lado
    nsp_por_tipo.csv              # TP_CLASSIFICACAO (apoio; outro recorte)
    nsp_por_municipio.csv         # só contagem, sem nome de estabelecimento
    nsp_x_cnes_vinculos.csv       # % dos vínculos do CNES, por UF e categoria
    nsp_x_cnes_resumo.txt         # leitura dos números e conciliação
  publicado/rais/<ano>/           # agregados da RAIS (13 CSV)
  publicado/sinan/                # agregados do SINAN (7 CSV)
    sinan_por_ano.csv             # enfermagem e total do agravo, por ano
    sinan_por_uf.csv              # por UF (código IBGE + sigla)
    sinan_por_sexo.csv
    sinan_por_faixa_etaria.csv
    sinan_por_raca.csv
    sinan_evolucao.csv            # desfecho; sem a violência
    sinan_completude.csv          # % sem ocupação informada, por agravo e ano
  .streamlit/config.toml          # tema claro
  docs/cnpj-metadados.pdf         # dicionário oficial da Receita
  referencia_bi/                  # jsons de consulta ao painel original (só referência)
  cnpj_layout.py                  # layout das colunas, domínios, funções puras
  cnpj_dicionario.py              # descrições em português de cada campo
  cnpj_agregados.py               # agregações do app, testáveis sem Streamlit
  preparar_dados.py               # etapa 1
  app.py                          # etapa 2 (Streamlit)
  tests/                          # pytest, com zips falsos gerados nos próprios testes
  requirements.txt                # versões fixas, para o Streamlit Cloud
  requirements-dev.txt            # o de cima + pytest e as libs de ingestão
  cnpj_publicacao.py              # gera a versão publicável
  cofen.py                        # leitura do COFEN e casamento de municípios
  cruzamento.py                   # indicadores CNPJ × COFEN
  pytest.ini
```

---

## Instalação (Windows, PowerShell)

Na raiz do projeto:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Para **rodar os testes ou regenerar os dados**, instale o de desenvolvimento
no lugar desse — ele inclui o `requirements.txt` e mais o `pytest`, o
`openpyxl` (planilhas da TIC Saúde) e os leitores de `.dbc` do DATASUS:

```powershell
pip install -r requirements-dev.txt
```

Só o `requirements.txt` vai para o Streamlit Cloud. O app lê apenas
agregados já publicados (`.csv`, `.parquet`, `.json`) e nunca abre um
`.xlsx` nem um `.dbc`, então essas bibliotecas não têm por que subir no
deploy.

Se o PowerShell bloquear a ativação:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

---

## Rodar os testes

```powershell
python -m pytest                 # suíte padrão (~25 s)
python -m pytest -m dados_reais  # só os que leem dados/ de verdade
python -m pytest -m ""           # tudo
```

A suíte padrão não toca em `dados/` nem em `publicado/`: cada teste gera zips,
`.cnv` e `.dbf` falsos minúsculos em `tmp_path`, no mesmo formato dos reais.

Os testes marcados `dados_reais` abrem o TAB_CNES descompactado e os parquets
de verdade, e por isso ficam **fora da execução padrão** (`addopts` no
`pytest.ini`): são lentos e falhariam em qualquer clone novo do repositório.
Eles existem porque validar o parser à mão contra o pacote real revelou três
defeitos que as fixtures pequenas não pegaram — cabeçalho com `N` na frente,
faixa de grupo atropelando código específico e código de letra no `TPGESTAO`.
O teste automático pega o próximo. Sem o pacote baixado, eles se pulam com uma
mensagem dizendo o que rodar.

### Por que nenhum teste pode escrever em `publicado/` ou `dados/`

Isto já deu problema de verdade. Um teste passava a pasta do parquet completo
como `tmp_path` mas deixava `raiz_publicacao` no default — que é
`Path("publicado")`, **relativo ao diretório de trabalho**. Rodando o pytest na
raiz do projeto, a etapa de publicação gravou os 3 registros das fixtures em
cima de `publicado/2026-08/estabelecimentos_2026-08.parquet` (3.846.396 →
24.877 bytes), e o app passou a mostrar 1 estabelecimento ativo no Brasil.

Há vários caminhos relativos assim (`publicado`, `dados/processados`,
`dados/geo`) e eles **têm de continuar relativos**: é assim que o app acha os
dados no Streamlit Cloud. Então a proteção fica no arranjo dos testes, em
`tests/protecao.py` e na fixture autouse `arvore_do_projeto_intacta`:

1. **prevenção** — cada teste roda com o diretório de trabalho num `tmp_path`
   próprio, então um default relativo que escape cai no descartável;
2. **detecção** — um retrato (tamanho + data de modificação) é tirado antes da
   suíte e conferido depois. Se algo mudou, **o teste que mudou falha**,
   dizendo qual arquivo e de quantos para quantos bytes.

A detecção tem dois níveis, por causa do custo:

| quando | o que confere | custo |
| --- | --- | --- |
| depois de **cada teste** | `ZONA_DE_RISCO`: `publicado/`, `dados/processados`, `dados/cofen`, `dados/cnes/processados`, `dados/geo` — 9 arquivos | ~1 ms |
| no **fim da sessão** | `publicado/` e `dados/` inteiros — 1.046 arquivos | uma varredura só |

A primeira versão varria tudo depois de cada teste. Funcionou até o TAB_CNES
do CNES ser descompactado e pôr **1.009 arquivos** em `dados/`: a varredura
passou a custar ~150 ms por teste e a suíte foi de ~24 s para ~110 s, tudo em
`os.stat`. Medido: 2.463 ms por varredura completa contra 59 ms pela zona de
risco — 42× mais barato.

A troca é consciente: uma escrita fora da zona de risco é detectada no fim da
sessão em vez de ser atribuída ao teste culpado. Se isso acontecer, a mensagem
diz para acrescentar o caminho a `ZONA_DE_RISCO` e rodar de novo. **Ao
escrever função nova que grave em disco, acrescente o destino lá.**

Ao escrever teste novo, passe `tmp_path` para toda pasta de saída, sempre, mesmo
quando o parâmetro tem default. A mesma regra vale para qualquer verificação
manual com dados reais: rode de um diretório temporário, nunca da raiz do
projeto.

Se o arquivo publicado for sobrescrito, a recuperação é barata porque o parquet
completo em `dados/processados/` não é tocado:

```powershell
python preparar_dados.py --somente-publicacao --competencia 2026-08
```

---

## Etapa 1 — preparar os dados

> **Antes de qualquer script de ingestão**, instale as dependências de
> desenvolvimento — elas não estão no `requirements.txt`, que é só do
> deploy:
>
> ```powershell
> pip install -r requirements-dev.txt
> ```
>
> Sem isso, os scripts param com `ModuleNotFoundError`: `openpyxl` nas
> planilhas da TIC Saúde, `datasus-dbc` e `dbfread` nos `.dbc` do CNES e do
> SINAN.

```powershell
python preparar_dados.py --competencia 2026-08 --origem dados\brutos\2026-08
```

Gera **os dois conjuntos** — `dados\processados\estabelecimentos_enfermagem_2026-08.parquet`
(completo, local) e `publicado\2026-08\` (publicável) — e imprime um
resumo de validação.

Se o parquet completo já existir e você só quiser regerar a parte publicável
(depois de mudar a lista de campos sensíveis, por exemplo), use o caminho
rápido, que **não relê os zips**:

```powershell
python preparar_dados.py --somente-publicacao --competencia 2026-08
``` Para a competência **2026-08** o resumo mostra também a
diferença em relação aos números do painel original, número por número.

É demorado (são ~17 GB descompactados; `Estabelecimentos0` sozinho tem ~7 GB
dentro do zip). O log mostra o progresso arquivo por arquivo e o tempo total.

Opções:

| opção | padrão | para quê |
| --- | --- | --- |
| `--competencia` | obrigatório | competência `AAAA-MM`, usada no nome do parquet e na coluna `competencia` |
| `--origem` | obrigatório | pasta com os `.zip` daquela competência |
| `--saida` | `dados/processados` | onde gravar o parquet |
| `--chunksize` | `500000` | linhas por pedaço de leitura; baixe para `200000` se faltar memória |
| `--publicado` | `publicado` | onde gravar a versão de publicação |
| `--somente-publicacao` | desligado | regera só `publicado/` a partir do parquet completo já existente |

Como funciona:

- lê direto de dentro do `.zip` (`zipfile`), sem extrair nada;
- lê em pedaços de `--chunksize` linhas e descarta o que não é enfermagem antes
  de acumular, então só os ~75 mil estabelecimentos do recorte ficam em memória;
- `Empresas` e `Simples` são lidos depois, mantendo apenas os `cnpj_basico` já
  encontrados, e entram por **left join** (um estabelecimento sem linha em
  `Empresas` continua no resultado, com essas colunas nulas).

Critério do filtro: `cnae_fiscal_principal == "8650001"` **ou** `"8650001"` como
item da lista de `cnae_fiscal_secundaria`. A comparação é item a item após
`split(",")`, nunca por substring — `8650002` e `86500010` ficam de fora.
`tipo_vinculo_cnae` recebe `PRINCIPAL` ou `SECUNDARIO`.

---

## Etapa 2 — abrir o app

```powershell
streamlit run app.py
```

Abre em `http://localhost:8501`. O seletor de competência lista os parquets
existentes em `dados\processados`.

Abas:

1. **Dicionário de dados** (a mais importante) — todo campo que existe no
   conjunto preparado, com descrição em português, tipo, % preenchido, valores
   distintos e um exemplo. Campos pessoais e de contato não mostram exemplo
   real, e a coluna *No arquivo publicado* diz quais ficaram fora do parquet
   que vai para o repositório — o time de design vê que o campo **existe** na
   base da Receita mesmo sem ele ser publicado. O botão *Só os campos
   publicados* esconde os de fora.

   As estatísticas vêm do `dicionario_<AAAA-MM>.json`, calculado sobre a
   competência **inteira** no momento da preparação. Isso muda um
   comportamento antigo: elas não reagem mais aos filtros da barra lateral.
   É de propósito — um dicionário de dados descreve a base, não o recorte, e
   calcular o % preenchido dos campos sensíveis exigiria ter os campos
   sensíveis à mão, que é justamente o que não vai para o servidor.
2. **Visão geral** — total, ativos, % de ativos, empresas distintas, matriz /
   filial, principal / secundário.
3. **Território** — ranking por UF e por região, top 20 municípios, a seção
   **Pontos de atenção** e, se existir `dados\geo\br_uf.geojson`, um mapa de
   ativos por UF. O botão **Somente ativos** vale para os três gráficos: por
   padrão eles somam todas as situações cadastrais, enquanto o painel original
   conta só os ativos — o título do gráfico sempre diz qual recorte está em uso.
4. **Perfil das empresas** — situação cadastral, porte, natureza jurídica (top
   15), Simples / MEI e faixa de capital social.
5. **Evolução** — aberturas por ano e situação cadastral por ano de abertura. O
   ano da competência é **parcial** (a competência 2026-08 cobre só até agosto),
   e aparece marcado nos dois gráficos. O ano sai da competência selecionada,
   não está fixo no código.
6. **CNPJ × COFEN** — cruzamento dos estabelecimentos com os profissionais
   inscritos, por UF e por município.
7. **Vínculos (CNES)** — formas de inserção, pejotização e jornada, do CNES.
8. **Vínculos formais (RAIS)** — contrato, jornada, remuneração, afastamento e
   rotatividade do emprego formal. Lê `publicado/rais/<ano>/`.
9. **Saúde do trabalhador (SINAN)** — o que **acontece** com quem trabalha:
   acidente com material biológico, acidente grave, LER/DORT, transtorno
   mental e violência no trabalho. Lê `publicado/sinan/`.

   A aba conta **notificações**, nunca "casos" — caso não notificado não
   aparece na base, e a mesma pessoa notificada duas vezes conta duas vezes.
   Anos de 2023 em diante saem marcados como **preliminares** (na violência,
   só 2025), com barra mais clara e legenda: base preliminar ainda está sendo
   digitada e tende a crescer.

   Nenhum número da aba é dividido por vínculo da RAIS ou profissional do
   CNES: o denominador é sempre o total do próprio agravo dentro do SINAN.
   Há teste que falha se a aba importar outra base.

   Dois pontos que a aba exibe de propósito, porque sem eles o número engana:
   a nota de que o acidente grave mudou de patamar em 2020 (prática de
   notificação, não acidente a mais), e o par de percentuais da violência —
   a enfermagem é uma coisa sobre todas as notificações e quase o dobro sobre
   as que têm ocupação informada, porque metade não tem. A aba mostra os dois
   juntos, calculados dos CSV.

10. **Segurança do paciente (Anvisa)** — quantos serviços de saúde têm
    Núcleo de Segurança do Paciente (NSP) **cadastrado** na Anvisa, e quanto
    da enfermagem trabalha neles. Lê `publicado/anvisa_nsp/`.

    A aba diz, na abertura e no rodapé, que **cadastro não é
    funcionamento**: o registro mostra que o serviço declarou ter NSP, não
    que ele opere.

    Duas contagens sempre juntas: **cadastros** (linhas do arquivo) e
    **estabelecimentos** (códigos CNES distintos) — um mesmo CNES aparece
    mais de uma vez quando o cadastro foi feito por CNPJs diferentes.

    O denominador da cobertura é sempre vínculo de enfermagem do próprio
    CNES; nada da Anvisa é somado ao numerador. Nenhum número dos cartões
    está escrito no código — há teste que falha se estiver.

11. **Tecnologia na enfermagem (TIC Saúde)** — infraestrutura de TIC,
    telessaúde, capacitação e IA, pela pesquisa do Cetic.br. Lê
    `publicado/tic_saude/`.

    É a única aba construída sobre **pesquisa por amostra**, e isso muda
    tudo: cada número é uma proporção **com margem de erro**, desenhada na
    barra, escrita no rótulo e repetida no hover. Margem acima de 10 pontos
    sai em cinza-claro, com aviso de **estimativa imprecisa**.

    **Nada desta aba se soma nem se compara** com CNES, COFEN ou RAIS, que
    contam registros — por isso ela não tem nenhum cartão de contagem. As
    tabelas de "total" do pacote do Cetic, que projetam população a partir
    da amostra, nem chegam a ser convertidas.

    Só os recortes TOTAL, esfera administrativa e tipo de estabelecimento.
    Região, faixa etária, localização e UBS existem nos CSV e ficam de
    fora: margens acima de 15 pontos.

   As abas 6 a 11 só aparecem quando os dados delas estão publicados; o resto
   do app funciona sem elas.

### Pontos de atenção (aba Território)

Tabela agregada dos 20 municípios com mais estabelecimentos, com total,
% de ativos, % de Sociedade em Conta de Participação (SCP), % de matrizes e a
natureza jurídica mais comum. Serve para achar concentração fora do padrão —
município pequeno com muitos registros, poucos ativos, muita SCP ou quase só
matrizes. Só agregados: nenhuma coluna identifica estabelecimento.

O código da SCP é **2127**, conferido contra a tabela `Naturezas` da própria
competência (não 2240, como aparece em algumas listas). O reconhecimento usa o
código e, como rede de segurança, também a descrição.

Nesta tabela o município vem como `NOME (UF)`, e o ranking de municípios
também: o mesmo nome se repete em estados diferentes, e somá-los juntaria
cidades distintas.

### Mapa de ativos por UF (opcional)

A malha está em `publicado\geo\br_uf.geojson`, versionada no repositório.
Sem o arquivo, a aba mostra um aviso e apenas os gráficos de barra.

Ela mora em `publicado\` e não em `dados\` de propósito: `dados/` está no
`.gitignore`, e o mapa precisa ir junto para o Streamlit Cloud — foi por isso
que o mapa não desenhava lá. A malha é geometria pública, sem nenhum dado
pessoal, então versioná-la não tem o problema que as outras bases têm.

O app detecta sozinho como o geojson identifica cada UF e aceita dois formatos:

| `properties` da feature | o que é | o que o app faz |
| --- | --- | --- |
| `codarea` | malha territorial do IBGE, código de 2 dígitos (`"23"` = CE) | traduz sigla → código pela tabela `UF_PARA_CODIGO_IBGE` |
| `sigla` | geojsons que já traem a sigla (`"CE"`) | usa a sigla direto |

Qualquer outro formato cai num aviso explicando o que é esperado, em vez de
desenhar um mapa vazio.

**De onde veio a malha.** API de malhas do IBGE (v3), baixada em
**21/12/2026**:

```
https://servicodados.ibge.gov.br/api/v3/malhas/paises/BR?intrarregiao=UF&qualidade=minima&formato=application/vnd.geo+json
```

O arquivo veio como `FeatureCollection` com 27 features e `properties.codarea`
de 2 dígitos — exatamente o primeiro formato da tabela acima, sem precisar de
ajuste na leitura. `tests/test_geojson.py` confere isso e que cada código casa
com `UF_PARA_CODIGO_IBGE`.

`qualidade=minima` dá o contorno simplificado: 96 KB em vez de alguns MB. Para
um coroplético por UF é suficiente, e mantém o repositório leve.

**Depois de baixar, rode o preparador:**

```
python scripts/preparar_geojson.py
```

Sem esse passo o mapa sai **do avesso**: um retângulo inteiro pintado de uma
cor só, com apenas o contorno de um estado visível. O motivo é a orientação
dos anéis. O Plotly desenha com o d3, que espera o anel externo de cada
polígono no sentido **horário**; a malha do IBGE vem na convenção do RFC 7946,
com o externo **anti-horário**. Para o d3, um anel invertido descreve o
complemento do polígono — ou seja, "todo o resto do mundo".

O script calcula a área com sinal (fórmula do shoelace) de cada anel e
reordena os pontos: externo horário, buracos anti-horário. Grava por cima do
mesmo arquivo, mudando só a ordem dos pontos — `properties.codarea` e o resto
ficam iguais. Rodar duas vezes não faz nada na segunda; `--conferir` só
informa, sem gravar. `tests/test_geojson.py` verifica a orientação do arquivo
publicado e a idempotência do script.

Se um dia você trocar por outra malha e ela vier com a UF em outra
propriedade, basta acrescentá-la a `CHAVES_GEOJSON` em `cnpj_layout.py`.

Estabelecimentos no exterior (UF `EX` / `FR`) não têm código do IBGE e ficam
fora do mapa; o app avisa quando isso acontece.

---

## Deploy no Streamlit Cloud

O repositório já sai pronto: `publicado/` é versionado, `dados/` não.

**1. Confira que nada pessoal entrou no commit.** Antes do primeiro push:

```powershell
python -m pytest tests\test_publicacao.py
git status --short
git check-ignore -v dados\processados\estabelecimentos_enfermagem_2026-08.parquet
```

O `check-ignore` tem de responder apontando a regra `dados/` do `.gitignore`.
Se ele não responder nada, **pare**: o parquet completo não está sendo
ignorado.

**2. Suba o repositório** com `publicado/`, os `.py`, `requirements.txt`,
`.streamlit/config.toml` e o `README.md`.

**3. No Streamlit Community Cloud**, crie o app apontando para o repositório, o
branch e `app.py` como arquivo principal. Ele instala o `requirements.txt`
sozinho — as versões estão fixas de propósito, para o que roda lá ser o mesmo
que roda aqui:

```
streamlit==1.67.0
pandas==3.1.2
pyarrow==26.0.1
plotly==7.2.0
```

O `pytest` fica de fora do `requirements.txt` (está no
`requirements-dev.txt`), junto com o `openpyxl` e os leitores de `.dbc`: são
dependências dos scripts de ingestão, e o app não abre `.xlsx` nem `.dbc` —
lê só os agregados publicados. Não é preciso instalá-las no servidor.

**4. O app não precisa de nenhum segredo nem variável de ambiente.** Se um dia
precisar, use o painel de Secrets do Streamlit Cloud — `.streamlit/secrets.toml`
está no `.gitignore` e nunca deve ser commitado.

Tamanho: o parquet publicado é bem menor que o completo (saem as colunas de
texto longo, que são as maiores), e o GitHub avisa acima de 50 MB por arquivo.
Se um dia passar disso, o caminho é publicar agregados em vez de linha a linha.

### Atualizando a competência

```powershell
python preparar_dados.py --competencia 2026-09 --origem dados\brutos\2026-09
git add publicado\2026-09
git commit
git push
```

O seletor de competência do app passa a listar a nova automaticamente. O
dicionário de dados é lido do JSON daquela competência, então ele acompanha.

## Dados do COFEN

A segunda base são os **profissionais** de enfermagem inscritos nos Conselhos
Regionais, coletados do painel público do COFEN. São contagens por município,
por UF e do país — **não há pessoa física em nenhum arquivo**, então eles vão
para `publicado/` sem precisar de versão limpa.

### Ressalva sobre a fonte

Os arquivos vêm de uma **coleta automatizada experimental do painel público do
COFEN em Power BI**, como o próprio campo `fonte` dos JSON declara. Não é uma
API oficial nem um dado homologado: a extração depende das medidas e dos
filtros do painel, que podem mudar sem aviso.

Isso serve para protótipo e para orientar a conversa com o time de design.
**Não serve como fonte para produção nem para número publicado em artigo** —
para isso o caminho é pedir os dados ao COFEN ou citar as publicações oficiais
dele. O campo `profissionais_por_10_mil` traz na própria observação que a
definição exata da medida precisa ser validada com o COFEN.

### Como atualizar

1. Gere os dois JSON novos e ponha em `dados\cofen\`:
   `coren_brasil_<AAAA-MM-DD>.json` (por UF, chave `estados`) e
   `coren_brasil_nacional_<AAAA-MM-DD>.json` (país, chave `brasil`).
2. Rode:

```powershell
python preparar_dados.py ^
  --cofen dados\cofen\coren_brasil_2026-12-08.json ^
  --cofen-nacional dados\cofen\coren_brasil_nacional_2026-12-08.json ^
  --data-cofen 2026-12-08
```

Isso grava `publicado\cofen_2026-12-08\` e imprime o **relatório de
casamento** de municípios contra a competência de CNPJ mais recente que
estiver preparada (ou use `--competencia` para escolher outra).

3. Confira o relatório (abaixo) e faça o commit de `publicado\cofen_<data>\`.

O app passa a oferecer a nova data no seletor da aba **CNPJ × COFEN**.

### Três coisas que os arquivos revelam

**O total nacional não é a soma das UFs.** Em 2026-12-08 as 27 UFs somam
2.597.952 e o nacional é 2.670.650. A diferença, 72.698, é exatamente o
`nao_localizados` nacional — profissionais sem UF identificada, que não
aparecem em nenhum estado. Todo número nacional sai do arquivo nacional.

**No arquivo nacional o município vem sem UF.** Cada entrada traz `uf: "BR"`,
e a lista tem 5.297 nomes contra 5.570 somando as UFs: nomes iguais em estados
diferentes foram fundidos ("SÃO DOMINGOS" existe em 5 UFs). Por isso o nível
de município sai sempre do arquivo por UF.

**A soma das categorias é maior que o total.** Nacionalmente
713.913 + 1.750.165 + 471.131 = 2.935.209 contra 2.670.650 de total. Um
profissional pode ter mais de uma inscrição — quem era técnico e se formou
enfermeiro, por exemplo. Categorias não se somam nem são partes de um todo.

O município traz só `total_profissionais`, `enfermeiros`, `tecnicos` e
`outros`. `auxiliares` existe apenas no nível de UF e do país.

### Casamento de municípios

O COFEN identifica município por **nome + UF**; a Receita tem código próprio
(que **não** é o do IBGE) e o nome em `municipio_descricao`. O casamento é por
`(UF, nome normalizado)`:

- maiúsculas, sem acento, espaços colapsados;
- **hífen vira espaço** (`BIRITIBA-MIRIM` → `BIRITIBA MIRIM`);
- **apóstrofo é removido**, não vira espaço — a Receita escreve
  `SANT'ANA DO LIVRAMENTO` como `SANTANA DO LIVRAMENTO`, e virar espaço daria
  `SANT ANA`, que não casaria.

O que a normalização não resolve está em `APELIDOS_MUNICIPIO`, em `cofen.py`,
com dez entradas levantadas do relatório sobre os dados reais — grafia (`AÇU` /
`ASSU`, `PARATY` / `PARATI`, `BRAZÓPOLIS` / `BRASÓPOLIS`), preposição
(`ELDORADO DO CARAJÁS` / `ELDORADO DOS CARAJAS`) e nome oficial trocado em um
dos cadastros (`JANUÁRIO CICCO` / `BOA SAÚDE`).

#### Como ler o relatório

Ele separa duas coisas que não devem ser somadas:

| bloco | o que mede | o que esperar |
| --- | --- | --- |
| **qualidade do casamento** | municípios da Receita que acharam par; divergências de grafia pendentes | tem de fechar: 99,98% e **zero** divergências |
| **cobertura dos profissionais** | % dos profissionais do COFEN em município que tem estabelecimento | ~96%, e **não dá para subir** |

A cobertura não chega a 99% porque **1.523 municípios têm profissional
inscrito e nenhum CNPJ com CNAE 8650-0/01** — 106.308 profissionais. Não há o
que casar ali: é um achado sobre o país, não um defeito do cruzamento. A meta
de 99% faz sentido para a primeira linha, não para a segunda.

### A aba CNPJ × COFEN

Mostra os dois lados juntos, sempre como **razão** (`por 1.000 profissionais`),
nunca como soma ou diferença: o COFEN conta profissionais, o CNPJ conta
estabelecimentos, e as datas são diferentes.

Os filtros da barra lateral (situação, porte, matriz/filial) valem **só para o
lado CNPJ** — o lado COFEN é o total publicado da coleta, que não tem esses
atributos. A aba diz isso na tela.

A seção final liga o cruzamento ao **Objetivo 3** da pesquisa (tipos de
vínculo, contratação via pessoa jurídica). A concentração de Sociedades em
Conta de Participação em alguns municípios **pode** indicar essas formas de
contratação, mas é **hipótese a investigar, não conclusão**: confirmar exigiria
dado de vínculo (RAIS, CAGED, eSocial) ou trabalho de campo, que não está em
nenhuma das duas bases.

## Investigação: CNES/DATASUS (profissionais)

Terceira base, ainda **só investigação**: nada publicado em `publicado/`,
nenhuma aba no app. A pergunta é se o CNES responde o que a base de CNPJ não
responde — **vínculo**, **jornada** e **local de trabalho** — começando por uma
UF só, o Ceará.

A diferença de natureza importa: os arquivos de Profissionais (PF) do CNES são
por **vínculo**. Uma linha é um profissional num estabelecimento com um CBO e
uma carga horária, e o mesmo profissional aparece em várias linhas se tiver
vários vínculos. Isso é exatamente o que interessa ao Objetivo 3, e é o que nem
o CNPJ nem o COFEN têm.

### Dado pessoal

O PF traz **nome** e, dependendo da competência, **CPF e CNS** de pessoas
reais. Por isso tudo mora em `dados/cnes/`, que o `.gitignore` cobre inteiro e
a proteção dos testes vigia. O script de exploração nunca imprime valor de
campo que identifique pessoa — só % preenchido e número de distintos.

### Instalação (uma vez)

Já vêm no `requirements-dev.txt`; se preferir instalar só estes:

```powershell
pip install datasus-dbc dbfread
```

O `.dbc` do DATASUS é um DBF comprimido com PKWare DCL implode: nenhuma
biblioteca comum de DBF abre direto. Escolhi `datasus-dbc` porque distribui
wheel pronta (núcleo em Rust) e não exige compilador nem Visual C++ Build
Tools no Windows — `pyreaddbc`, a alternativa mais citada, depende de extensão
em C e costuma falhar na instalação. Se a wheel não existir para a sua versão
de Python, o `converter_cnes_dbc.py` também aceita `pyreaddbc`:

```powershell
pip install pyreaddbc
```

O script tenta os backends em ordem e diz qual usou. Em 28/12/2026 o
`datasus-dbc` 0.1.3 com `dbfread` 2.0.7 leu os `.dbc` de CE, PE e RN sem
precisar de compilador; são essas as versões fixadas no
`requirements-dev.txt`.

### Processamento em lote (várias UFs)

```powershell
python scripts\processar_cnes.py --competencia 2026-08 --ufs CE PE RN
python scripts\processar_cnes.py --competencia 2026-08                  # as 27
```

Por UF: baixa o `.dbc`, converte, aplica o recorte de enfermagem e grava
`dados\cnes\processados\pf_enfermagem_<UF>_<AAMM>.parquet`. Esse é o parquet
intermediário — pequeno, porque o recorte é ~30% das linhas do PF.

| opção | efeito |
| --- | --- |
| `--ufs CE PE RN` | só essas; sem a opção, as 27 |
| `--refazer` | reprocessa UF cujo parquet de enfermagem já existe |
| `--guardar-completo` | grava também o parquet com todas as ocupações |
| `--apagar-brutos` | apaga o `.dbc` depois de converter com sucesso |

Três coisas pensadas para rodar as 27 sem dor de cabeça:

- **retomada**: UF cujo parquet já existe é pulada, então uma queda do FTP no
  meio não obriga a recomeçar;
- **reaproveitamento**: se o parquet **completo** daquela UF já existe (de uma
  conversão anterior), ele é lido em vez de reconverter o `.dbc`, o que
  economiza minutos por UF;
- **isolamento**: erro numa UF não derruba as outras 26; o resumo final lista
  quais falharam e o código de saída é diferente de zero.

O parquet completo **não** é guardado por padrão: somando as 27 UFs ele passa
de muitos GB sem servir para esta investigação.

### Agregados nacionais (validação antes de publicar)

```powershell
python scripts\validar_cnes_nacional.py --competencia 2026-08
```

Lê os parquets intermediários de todas as UFs presentes e **imprime** os
agregados: Brasil (com profissionais deduplicados pelo CNS), por UF, recortes
nacionais, família de vínculo por UF, ligação com a Receita e o casamento de
municípios. Não grava nada — nem em `publicado/`, nem em `dados/`.

**Supressão de células pequenas.** No nível de município, contagens de 1 a 4
viram `<5`. Duas coisas vão além da regra simples, porque sem elas a regra não
protege nada:

- *supressão complementar*: quando sobra uma única célula suprimida num
  recorte, a menor das publicadas é suprimida também. Sem isso, num recorte de
  duas categorias (intermediado × resto) a célula volta por subtração contra o
  total: 100 − 97 = 3;
- *supressão do total do município*: totais de 1 a 4 também viram `<5`. Um
  município com 3 vínculos, todos da mesma família, teria o recorte `<5` e o
  total `3` publicado ao lado.

UF e Brasil saem sem supressão. `--sem-supressao-complementar` mostra só a
regra primária, para comparação.

**Profissionais por município somam mais que o total da UF**, porque quem tem
vínculo em dois municípios conta nos dois. É um fato do mundo, não um defeito:
os números de UF e do Brasil são os que fecham.

**Recortes no município são grossos.** Com famílias, códigos e 4 faixas de
jornada, 40,9% das células municipais caíam na supressão. No município vão
vínculo em 3 grupos (direto = famílias 01/10, intermediado = 08, outros =
02/05/06/07/09), jornada em 2 faixas (até 60h / acima de 60h), classe e nº de
vínculos por profissional. Famílias, códigos, 4 faixas de jornada e natureza
jurídica ficam em UF e Brasil, onde não há supressão.

Cada recorte conta uma coisa só, e a tabela diz qual na coluna `unidade`:
vínculos (linhas do PF) ou profissionais (pessoas).

**Municípios.** A tabela do TAB_CNES traz só o nome, sem UF: a UF vem dos dois
primeiros dígitos do código IBGE. A tabela tem 5.705 códigos, dos quais 57 são
sintéticos (`MUNICIPIO IGNORADO`, `IGNORADO OU EXTERIOR`) e saem do casamento.
Dos 5.648 restantes, 78 são códigos de municípios extintos que o CNES mantém —
não casam com a Receita e aparecem na lista de "sem par".

Dois ajustes que o pacote real exigiu:

- Fernando de Noronha tem código de Território Federal (`200010`, prefixo 20),
  que não é de UF nenhuma. Mapeado explicitamente para PE.
- **17 municípios têm mais de um código** no TAB_CNES — Manaus é `130260` e
  `132603`, João Pessoa é `250750` e `257507`, Noronha é `200010` e `260545`.
  Sem fundir, Manaus sairia partida em duas linhas e o ranking subestimaria
  justamente as capitais. O canônico é o menor código que não seja de prefixo
  histórico, o que acerta o código atual do IBGE nos casos conferíveis
  (Manaus 1302603 → `130260`, Goiânia 5208707 → `520870`).

**Casamento nos dois sentidos**, porque medem coisas diferentes: o COFEN tem
os 5.570 municípios do país, então o CNES deve casar quase 100%; a Receita só
tem município onde existe estabelecimento com CNAE de enfermagem (~4.048), e
aí o que interessa é quantos deles o CNES encontra. Os não casados saem
ordenados por nº de profissionais — o que importa não é quantos municípios
ficaram de fora, é quanta gente.

### Publicação dos agregados

```powershell
python scripts\publicar_cnes.py --competencia 2026-08
```

Grava `publicado/cnes_2026-08/` com oito arquivos: `ufs.parquet`,
`ufs_recortes.parquet` (inclui a linha `BR`), `municipios.parquet`,
`municipios_recortes.parquet`, `natureza_familia.parquet`,
`receita.parquet`, `nacional.json` e `dicionario.json`.

É a **única** parte do pipeline do CNES que escreve em `publicado/`. Rode a
validação antes, que não escreve nada.

`cnes_publicacao.confere_publicavel` recusa a gravação inteira se encontrar
coluna de nome suspeito ou valor com 11, 14 ou 15 dígitos seguidos (CPF, CNPJ,
CNS). Código IBGE e código de vínculo têm 6 dígitos, então não dão falso
positivo. Se a conferência falhar, **nada** é gravado.

O CNS é usado em memória para deduplicar o total nacional de profissionais —
uma enfermeira com vínculo em duas UFs é uma pessoa, não duas — e descartado
antes da escrita. Os testes em `tests/test_cnes_publicacao.py` varrem os
arquivos gravados procurando CNS, nome, CPF e CNPJ.

### Aba "Vínculos (CNES)"

Aparece no app quando existe `publicado/cnes_<AAAA-MM>/`. Lê só de
`publicado/`, como as outras abas, e os filtros da barra lateral **não** a
afetam: eles valem para o lado do CNPJ.

Traz cinco cartões (profissionais com vínculo, % dos inscritos no COFEN, %
intermediado, % com 2+ vínculos, % com jornada somada acima de 60h), o bloco
"SCP × CNES", família de vínculo por UF em barras empilhadas, natureza
jurídica × família em heatmap com filtro de UF, jornada somada por faixa,
ranking de municípios por % intermediado com slider de mínimo de
profissionais, e a cobertura por UF contra os inscritos no COFEN.

As ressalvas ficam abertas por padrão, logo abaixo dos cartões: VINCULAC é
declaração do estabelecimento, jornada acima de 80h pode ser erro de cadastro,
o CNES só tem quem está vinculado a estabelecimento de saúde, e a competência
é única (sem série temporal).

### Comparação entre UFs

```powershell
python scripts\comparar_cnes_ufs.py --competencia 2026-08 --ufs CE PE RN
```

Lê os parquets intermediários e imprime quatro blocos: intermediação (família
08, com 080400 celetista e 080600 cooperado separados), natureza jurídica ×
família de vínculo, ligação CNES → Receita com foco em SCP (natureza 2127), e
os municípios passados em `--municipios` (padrão: Caruaru, Limoeiro, Tibau).

Só imprime — não grava nada e não publica nada. Nenhum CPF, CNS, nome ou CNPJ
individual aparece: só contagens.

### Os três passos (uma UF por vez)

```powershell
python scripts\baixar_cnes_pf.py --uf CE --competencia 2026-08
python scripts\converter_cnes_dbc.py --arquivo dados\cnes\brutos\PFCE2608.dbc
python scripts\explorar_cnes_pf.py --arquivo dados\cnes\processados\pf_CE_2608.parquet
```

O download usa só `ftplib` da biblioteca padrão, login anônimo e modo passivo,
em `ftp.datasus.gov.br/dissemin/publicos/CNES/200508_/Dados/PF/`. Se a
competência não existir, ele lista as 5 mais recentes da UF e sai sem baixar.

### Filtro de enfermagem: família mais lista de exclusão

Duas etapas, nesta ordem:

1. **inclusão por família** — prefixo `2235` (enfermeiros) ou `3222` (técnicos
   e auxiliares), os dois confirmados no `CBO_FAM2.dbf`. Um CBO novo da família
   entra **automaticamente**, sem ninguém mexer no código;
2. **exclusão explícita** — `cnes.CBOS_EXCLUIDOS`, código por código, com o
   motivo escrito.

A ordem é o ponto. Com lista fechada de inclusão, um CBO novo de enfermagem
ficaria de fora em silêncio. Com exclusão, ele entra e só sai se alguém olhar
o rótulo oficial e decidir.

Os três excluídos hoje, todos com rótulo oficial que não menciona enfermagem:

| código | rótulo oficial | vínculos no CE | motivo |
| --- | --- | --- | --- |
| `322255` | Tecnico em agente comunitario de saude | 5.004 | ocupação de ACS |
| `223570` | Perfusionista | 17 | circulação extracorpórea, formação distinta |
| `322225` | Instrumentador cirúrgico | 5 | instrumentação |

São 5.026 vínculos, **6,6%** do que a família pegaria. O recorte do CE passa de
76.227 para **71.201 vínculos** em 21 CBOs. A seção 2 do relatório mostra o
bloco "Excluídos do recorte" com código, rótulo, motivo e contagem, e avisa em
destaque que as seções seguintes já estão sem eles. Para trazer um de volta,
tire o código de `CBOS_EXCLUIDOS` e rode de novo.

A conferência contra a tabela oficial continua ativa para o que **ainda não**
foi decidido: um código novo da família cujo rótulo não mencione enfermagem
aparece como `REVISAR`, com a contagem, para você decidir se entra na lista.

Os rótulos em `ROTULOS_CBO` são conveniência de leitura e **precisam de
conferência na tabela CBO oficial**; o que não reconheço sai marcado como
`(rótulo não confirmado)`. O código cru e a contagem são impressos sempre, e
o script lista **todos** os CBOs de enfermagem que existirem no arquivo.

O mesmo vale para os códigos de vínculo: a tabela de domínio não vem no PF, e
os rótulos em `ROTULOS_VINCULO` são palpite marcado como tal.

### Nomes de coluna: descoberta, não suposição

O layout do PF variou ao longo dos anos e eu não pude abrir um arquivo real.
Em vez de fixar nomes, cada papel (CBO, identificador, vínculo, carga horária,
município…) tem uma lista de candidatos em `CANDIDATOS_DE_COLUNA`, e a
exploração imprime uma tabela dizendo qual coluna achou para cada papel e o
que testou. O que não existir aparece como `— AUSENTE —`, e a seção
correspondente diz que não é calculável em vez de inventar número.

Se algum papel importante sair como ausente, me mande a lista de colunas que o
script imprime na seção 1 e eu acerto os candidatos.

### Tabelas de domínio oficiais (TAB_CNES)

Os códigos do PF não vêm decodificados no arquivo. As tabelas estão num pacote
do TabWin no mesmo FTP, em `/dissemin/publicos/CNES/200508_/Auxiliar/`:

```powershell
python scripts\baixar_tabelas_cnes.py --listar
python scripts\baixar_tabelas_cnes.py
```

O primeiro comando só lista a pasta e diz qual pacote o script escolheria —
útil porque eu não pude ver essa pasta e o nome pode não ser o que espero.
O segundo baixa, descompacta em `dados\cnes\tabelas\` e mostra quais `.cnv`
achou para cada papel.

#### `ESFERA_A`: o pacote não tem a tabela certa

A coluna `ESFERA_A` do PF vem com **letras** (`M`, `E`, `D`), e o
`EsferAdm.CNV` do pacote usa números (`01` FEDERAL, `02` ESTADUAL,
`03` MUNICIPAL, `04` PRIVADA). Não é o mesmo domínio.

Varri as 1.009 tabelas do TAB_CNES: a **única** cujo domínio cobre `M`/`E`/`D`
é o `TPGESTAO.CNV` (`D` DUPLA, `E` ESTADUAL, `M` MUNICIPAL, `Z`/`S` SEM
GESTÃO). Os outros candidatos — `ESFERAJUR.CNV` e `ESFERAJURC.CNV` — mapeiam
**códigos de natureza jurídica** para grupos de esfera, não letras.

O script usa os rótulos do `TPGESTAO.CNV` para essa coluna, mas **avisa na
tela** que coincidir o domínio não prova que significa a mesma coisa:

```
Esfera administrativa (ESFERA_A)
  A tabela do papel 'esfera' decodifica só 0% dos valores desta coluna.
  Valores que ela não cobre: D, E, M
  A única tabela do pacote que cobre é a do papel 'gestao' (100%).
  ATENÇÃO: coincidir o domínio não prova que significa a
  mesma coisa. Use como pista, não como decodificação
  confirmada — confira na documentação do CNES.
```

`E` = estadual e `M` = municipal são plausíveis nas duas leituras, mas `D` =
"dupla" é conceito de **gestão**, não de esfera. Antes de usar essa coluna em
texto, confirme com a documentação do CNES ou trate `ESFERA_A` e `TPGESTAO`
como a mesma informação repetida.

Esse diagnóstico é genérico: para qualquer coluna, o script mede quanto a
tabela apontada cobre e, abaixo de 50%, procura entre todas as tabelas
carregadas qual cobre melhor. Assim uma tabela apontada para a coluna errada
aparece como aviso, e não como uma lista de `(sem rótulo na tabela)`.

#### Nomes reais no pacote

O `TAB_CNES.zip` traz 1.009 arquivos com caixa bem misturada. Os que importam:

| papel | arquivo | observação |
| --- | --- | --- |
| vínculo | `VINCULO.dbf` | 58 códigos hierárquicos de 6 dígitos; `Vinculo.cnv` tem só 3 de 1 dígito e **não serve** |
| CBO 2002 | `CBO_02.dbf` + `CBO.dbf` | lidos nessa ordem: o 1º tem acento, o 2º tem 108 códigos a mais |
| famílias de CBO | `CBO_FAM2.dbf` | confirma `2235` = Enfermeiros, `3222` = Técnicos e auxiliares |
| tipo de unidade | `TP_ESTAB.CNV` | |
| natureza jurídica | `NATJUR.CNV` | |
| município | `br_municip_completo.cnv` | 5.657 entradas contra 5.598 do `BR_municip.cnv` |
| esfera | `EsferAdm.CNV` | |
| gestão | `TPGESTAO.CNV` | código de **letra** (`D`, `E`, `M`) |

`CBO_94.cnv`, `TECNICOS.cnv` e `MEDICOS.cnv` são da **CBO 1994**, com código de
5 dígitos. Não servem para o PF e estão numa lista de bloqueio explícita
(`CNV_DE_CBO_ANTIGA`) para ninguém apontar o papel `cbo` para eles por engano.

#### O formato, e três armadilhas dele

`.cnv` é texto do TabWin: cabeçalho com a contagem e a largura do código
(`5598 6`, `5 2 L`, `N 103 4` — o `N` opcional na frente), depois `ordem`,
`descrição` e `lista de códigos`.

1. **O corte é por dois ou mais espaços**, não pelo último espaço: descrição
   que termina em número (`ATENDE SUS 1`) quebraria a segunda forma.
2. **Faixa nunca é expandida para dentro do dicionário.** O `NATJUR.CNV` real
   traz a linha de GRUPO (`1. Administracao Publica   1000-1999`) **antes** da
   específica (`124-4 Municipio   1244`). Expandindo a faixa, o grupo tomava o
   lugar e `NAT_JUR 1244` era decodificado como "Administracao Publica". Agora
   o código exato sempre ganha, e a faixa só atende quem não tem linha própria.
3. **A descrição pode repetir o código.** `br_municip` traz
   `110001 ALTA FLORESTA D'OESTE`, e `NATJUR` tem colunas de hierarquia
   (`01  24  124-4 Municipio`). O parser descarta a ordem e até duas colunas
   numéricas depois dela.

As tabelas em `.dbf` são lidas por um leitor próprio, de biblioteca padrão
(`le_dbf_dominio`): são de duas colunas e não valem uma dependência a mais.

**Rótulo e origem andam juntos.** Toda decodificação sai marcada como
`oficial (TAB_CNES)` ou `palpite — confira`. Um palpite meu não pode chegar a
um texto de pesquisa parecendo dado oficial.

### Correção: o CNES tem natureza jurídica e CNPJ

A primeira rodada afirmou que o CNES não tinha nenhum dos dois. **Estava
errado.** O PF do CE 2026-08 traz `NAT_JUR` 100% preenchido (29 valores),
`CPF_CNPJ` com `PF_PJ` indicando pessoa física ou jurídica, e `CNPJ_MAN` da
mantenedora. Isso muda a conclusão: dá para ligar CNES e Receita **direto**,
pelos 14 dígitos, sem tabela intermediária.

A seção 8 da exploração faz essa ligação contra o parquet completo de CNPJ e
conta os dois lados — quantos estabelecimentos do CNES têm CNAE de enfermagem
na Receita, quantos CNPJs ativos de enfermagem **não** aparecem no CNES, e a
natureza jurídica dos que casaram, com a SCP (2127) destacada.

Nenhum CNPJ, CPF ou nome individual é impresso: `CPF_CNPJ` e `CNPJ_MAN` entram
na lista de campos mascarados justamente porque são usados no cruzamento.

### VINCULAC: seis dígitos, hierárquico

O código de vínculo não tem um dígito, tem **seis**, e os dois primeiros são a
família. Sobre os 76.227 vínculos de enfermagem do CE em 2026-08:

| família | vínculos | % | rótulo oficial (`VINCULO.dbf`) | flags |
| --- | --- | --- | --- | --- |
| `01` | 50.590 | 66,4% | VINCULO EMPREGATICIO | **exatamente** `VINCUL_C = 1` |
| `08` | 24.392 | 32,0% | **INTERMEDIADO** | **nenhuma** |
| `02` | 782 | 1,0% | AUTONOMO | **exatamente** `VINCUL_A = 1` |
| `05` | 344 | 0,5% | RESIDENCIA | nenhuma |
| `07`/`09`/`10`/`06` | 119 | 0,2% | BOLSA / INFORMAL / SERVIDOR CEDIDO P/ INIC. PRIVADA / ESTAGIO | nenhuma |

Dentro da família 08, os maiores são `08/04 CELETISTA` (11.584) e
`08/06 COOPERADO` (11.205), e existe um `08/05/01 AUTONOMO / PESSOA JURIDICA`
explícito (112), mais `02/09 AUTONOMO / PESSOA JURIDICA` (63).

O rótulo da **família** mostra só o primeiro nível (`08 INTERMEDIADO`). Antes
ele herdava o rótulo inteiro de um código irmão qualquer, e a família 08
aparecia como `08 INTERMEDIADO / 06 COOPERADO` — o subtipo de um dos sete.

#### Códigos que o TAB_CNES não documenta

Dos 31 códigos de VINCULAC que aparecem no PF do CE, **um** não está em
nenhuma das duas fontes: `080701`, com 22 vínculos. Conferido arquivo por
arquivo — não está no `VINCULO.dbf` (58 códigos) nem no `Vinculo.cnv` (3). A
família 08 documenta os subtipos 01 a 06; o 07, não.

Nesse caso o rótulo é montado pela **hierarquia do próprio código**, usando só
as partes que a tabela documenta em códigos irmãos:

```
080701 -> 08 INTERMEDIADO / 07 (subtipo não documentado)
          (código não documentado no TAB_CNES)
```

Nenhum nome é inventado para o subtipo, e a coluna `origem` da tabela de
vínculos diz de onde cada rótulo saiu: `VINCULO.dbf`, `Vinculo.cnv` ou
`hierarquia do código`.

Os códigos nessa situação ficam em `cnes.VINCULOS_SEM_ROTULO_OFICIAL`, com o
motivo escrito, e o relatório tem o bloco "Códigos sem rótulo oficial" com a
contagem. Um código novo sem rótulo que **não** esteja nessa lista aparece
como `NÃO ESPERADO` no relatório e faz o teste de dados reais falhar — foi
assim que o `080701` apareceu.

O encaixe é exato nos três casos, e virou verificação automática na seção 3: se
deixar de fechar numa competência nova, há algo a entender antes de interpretar
qualquer número. O ponto que interessa ao Objetivo 3 é a família `08`: um terço
dos vínculos de enfermagem **não é contratado nem autônomo** na contabilidade
do próprio CNES.

### Jornada: por vínculo e por profissional são perguntas diferentes

A seção 4 conta **vínculos**; a 5b soma as horas do mesmo `CNS_PROF` e conta
**profissionais**. Um técnico com três vínculos de 40h aparece três vezes em
"40 a 44h" na seção 4 e uma vez em "acima de 80h" na 5b.

A rodada anterior misturou dois cortes sem avisar: a faixa "60h ou mais" é
`>= 60` (1.377 vínculos) e a linha "acima de 60h" é `> 60` (45). Agora as duas
aparecem com o operador escrito, mais a contagem de quem tem exatamente 60h.

## Convenção de `key` no app

O mesmo gráfico aparece em mais de uma aba (a situação cadastral está na visão
geral e no perfil das empresas). Sem uma `key` explícita, o Streamlit deriva o
id do elemento dos parâmetros e dois gráficos iguais colidem com
`StreamlitDuplicateElementId`.

Por isso:

- `mostra_grafico(fig, key=...)` é o **único** ponto do app que chama
  `st.plotly_chart`, e `key` é obrigatória;
- `grafico_barras(...)` recebe `key` como argumento **keyword-only** sem valor
  padrão, então não dá para esquecer;
- toda `key` usa o prefixo da aba: `visao_`, `territorio_`, `perfil_`,
  `evolucao_`, `dicionario_`, `sidebar_`, `filtro_`;
- `tests/test_app_keys.py` lê o `app.py` com `ast` e falha se alguma `key`
  faltar, repetir ou perder o prefixo — inclusive nas chamadas aos helpers de
  gráfico, que é por onde passa quase tudo.

Esse teste roda sem Streamlit instalado. No mesmo arquivo há um segundo nível
que sobe o app de verdade com `streamlit.testing.v1.AppTest` sobre um parquet
pequeno; ele é pulado se faltar `streamlit` ou `pyarrow`.

## Observações sobre os dados

- Os CSVs **não têm cabeçalho**: a ordem das colunas em `cnpj_layout.py` é o que
  dá nome a cada campo. Conferida contra `docs/cnpj-metadados.pdf`.
- Encoding **latin-1**, separador `;`, campos entre aspas, tudo lido como texto.
- Datas vêm como `AAAAMMDD`; `"0"`, `"00000000"` e vazio são nulos.
- `capital_social` usa vírgula decimal (`"1000,00"`).
- `municipio` é o **código da Receita**, não o do IBGE. Para cruzar com malhas
  do IBGE é preciso uma tabela de correspondência, que não existe nos arquivos.
- `cnae_fiscal_secundaria` é uma lista separada por vírgula.
- A situação cadastral aparece no PDF oficial com grafia inconsistente
  (`01 – NULA`, mas `2 – ATIVA`); os arquivos usam dois dígitos. O código
  normaliza os zeros à esquerda antes de traduzir, então as duas grafias
  funcionam.
- Opção pelo Simples e pelo MEI têm três valores: `SIM`, `NÃO` e
  **`SEM REGISTRO NO SIMPLES`** — este último é quem não aparece no arquivo
  `Simples` da competência, ou aparece com a opção em branco. Versões antigas
  do pipeline gravavam `OUTROS` nesse caso; o app entende os dois, então um
  parquet antigo continua abrindo sem reprocessar.
- Praticamente nenhum estabelecimento é MEI hoje: os registros de MEI são em
  sua maioria históricos (têm `data_exclusao_mei`). A barra do `SIM` fica
  invisível no gráfico, por isso o app mostra o número absoluto ao lado.
- `referencia_bi/` guarda respostas do painel original e serve só para conferir
  números à mão; nada ali é lido pelo código.
