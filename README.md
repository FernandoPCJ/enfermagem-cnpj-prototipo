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
  requirements-dev.txt            # o de cima + pytest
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

Se o PowerShell bloquear a ativação:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

---

## Rodar os testes

```powershell
python -m pytest
```

Os testes não usam os dados reais: cada um gera zips falsos minúsculos no mesmo
formato (sem cabeçalho, `;`, latin-1).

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
2. **detecção** — um retrato de `publicado/` e `dados/` (tamanho + data de
   modificação de cada arquivo) é tirado antes da suíte e conferido no fim de
   cada teste. Se algo mudou, **o teste que mudou falha**, dizendo qual arquivo
   e de quantos para quantos bytes.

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

O mapa só aparece se existir `dados\geo\br_uf.geojson`. Sem o arquivo, a aba
mostra um aviso e apenas os gráficos de barra.

O app detecta sozinho como o geojson identifica cada UF e aceita dois formatos:

| `properties` da feature | o que é | o que o app faz |
| --- | --- | --- |
| `codarea` | malha territorial do IBGE, código de 2 dígitos (`"23"` = CE) | traduz sigla → código pela tabela `UF_PARA_CODIGO_IBGE` |
| `sigla` | geojsons que já traem a sigla (`"CE"`) | usa a sigla direto |

Qualquer outro formato cai num aviso explicando o que é esperado, em vez de
desenhar um mapa vazio.

**Onde baixar a malha das UFs.** A fonte é a malha territorial do IBGE, no
portal de Downloads → Geociências → Organização do território → Malhas
territoriais, ou pela API de malhas do IBGE (`servicodados.ibge.gov.br`,
serviço `/api/v3/malhas`, pedindo as UFs em GeoJSON). Salve o arquivo como
`dados\geo\br_uf.geojson`.

Não consegui conferir essas URLs daqui (esta máquina está sem internet), então
trate o caminho exato como indicação e não como link verificado. Se o arquivo
que você baixar vier com a UF em outra propriedade, basta acrescentá-la a
`CHAVES_GEOJSON` em `cnpj_layout.py` — ou me mandar o nome dela.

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

O `pytest` fica de fora do `requirements.txt` (está no `requirements-dev.txt`):
não é preciso instalá-lo no servidor.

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
