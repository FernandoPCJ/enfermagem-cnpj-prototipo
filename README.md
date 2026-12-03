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
  publicado/<AAAA-MM>/            # ESTE vai para o git
    estabelecimentos_<AAAA-MM>.parquet   # sem campo pessoal
    dicionario_<AAAA-MM>.json            # estatísticas de todos os campos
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
