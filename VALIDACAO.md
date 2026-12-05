# Ledger de validação

Registro público das correções, hipóteses, evidências, testes, limitações e critérios de aprovação do Fiscaliza SP. Cada entrada aponta para algo que pode ser conferido: um commit, uma execução do GitHub Actions, um arquivo ou um teste.

**Princípios permanentes:**

1. **Implementado não é validado.** Uma regra só é usada para publicar uma conclusão depois de passar pelos critérios de aprovação descritos aqui.
2. **Classificar não é publicar.** A capacidade de um algoritmo classificar algo não autoriza a publicação do resultado; publicar exige uma aprovação registrada. Vale para os pagamentos do SOF e, no futuro, para indicadores territoriais, alertas investigativos e sistemas de inteligência artificial.
3. **Enquanto houver item crítico aberto** (seção 1), o projeto não avança para indicadores investigativos (etapa 3) nem para inteligência artificial (etapa 4), e não faz divulgação ampla.

Situações possíveis de um item: `aberto` → `implementado` (código no repositório, testes automáticos passando) → `validado` (critério de aprovação cumprido, com evidência registrada) → `fechado`.

**Identificadores de commits antigos.** Este ledger não cita identificadores de commits anteriores à limpeza do histórico, porque eles dariam acesso direto a versões que continham dados pessoais. Commits são citados pelo título. A correspondência entre identificadores antigos e novos é mantida em registro privado do responsável.

---

## 1. Itens críticos

| ID | Item | Situação | Evidência | Critério de fechamento |
| --- | --- | --- | --- | --- |
| P1 | Dados pessoais nos arquivos publicados atualmente | implementado | Barreira independente (`coletor/privacy_gate.py`) ampliada em 2026-12-02 (seção 3.2): 0 achados bloqueantes na base atual, nos diagnósticos, no resumo da validação e na documentação. Roda nos testes, antes do commit da coleta, antes da publicação do site e nos sorteios de validação | P2 e P3 fechados; barreira ativa em todos os workflows que gravam no repositório |
| P2 | Dados pessoais no histórico do Git | implementado | Histórico reescrito em 2026-12-02 com `--force-with-lease`. Nova clonagem do GitHub: 0 achados nos 22 commits alcançáveis, conteúdo atual idêntico, testes passando (seção 6). Commits antigos ainda respondem por identificador direto | Pedido ao Suporte do GitHub aberto e atendido |
| P3 | Cópias fora do Git | parcialmente fechado | 9 artefatos `github-pages` com dados pessoais excluídos em 2026-12-02 (seção 4.3). Restam referências residuais fora do controle do projeto | Suporte do GitHub acionado; registro do incidente completo (seção 4.6) |
| P4 | Coletas rodando com código anterior às correções | fechado | Agendamento pausado em "Pause collection, cancel old-code run, add independent privacy release gate". A [execução da etapa 3](https://github.com/Fernandosr85/fiscaliza-sp/actions/runs/46895180176), construída com código anterior às correções, foi cancelada em 2026-12-02 antes de gravar | — |
| P5 | Nome de pessoa física em texto livre (objeto, termos) | aberto | O campo `fornecedor` omite pessoas físicas desde a primeira coleta. A barreira não detecta nomes | Medir na revisão das amostras (coluna `observacao`); decidir uma regra e registrá-la aqui |
| P6 | Outros dados pessoais em texto livre | implementado | Barreira e scrubber cobrem, desde 2026-12-02: RG e outros documentos, e-mail de provedor pessoal, celular, dados bancários e PIX, endereço introduzido por "residente e domiciliado". Telefone fixo gera alerta, não bloqueio (seção 3.2). 0 achados na base atual | Medição nas amostras confirma que não há exposição não detectada |
| L1 | Registro do incidente e orientação jurídica | aberto | Registro técnico na seção 4.6 | Orientação jurídica obtida e decisão sobre comunicação registrada |
| I1 | Identidade contratual PNCP × SOF (regra) | implementado | Cruzamento v4 (seção 3.1), que corrige um defeito de leitura de números da v3 encontrado na triagem das amostras; testes em `coletor/test_pagamentos.py`, incluindo o contraexemplo da auditoria e o caso real que a v3 errou | Critérios A1, A2 e A3 (seção 5.6) cumpridos para cada classe exibida |
| I2 | Exibição de valores do SOF | implementado | `coletor/politica_sof.json` vazio; valores de classes não aprovadas também ficam fora dos dados abertos | Só muda por commit que cite a entrada de aprovação na seção 6 |
| I3 | Validação por amostragem | aberto | R (300) e D (100) sorteadas e reavaliadas com a v4; F da v3 descartada; nova F (320) sorteada com a v4; revisão pendente | Amostras revisadas e métricas registradas na seção 6 |
| I5 | Compatibilidade de órgão entre subprefeituras no cruzamento PNCP × SOF | aberto | Achado de 2026-12-04 (seção 6): a palavra "subprefeitura" basta para dar "órgão compatível" entre subprefeituras diferentes. O cruzamento congelado (v4) não foi alterado | Depois de A2 e A3 com a v4: (1) listar os cruzamentos cuja compatibilidade dependeu só de "subprefeitura"; (2) criar nova versão com correspondência institucional explícita; (3) comparar as duas versões; (4) validar à mão os cruzamentos afetados; (5) só então reavaliar a publicação dos pagamentos, mesmo que A2 e A3 tenham sido aprovados |
| I6 | Identidade de publicação no PNCP | implementado | Atribuição pela unidade compradora (`coletor/unidades.json`) e publicações repetidas da mesma obrigação (`coletor/publicacoes_repetidas.json`), ambas sem apagar registros nem alterar os campos originais (seção 6) | Grupos inconclusivos resolvidos com prova documental, ou mantidos somados e registrados como inconclusivos |
| I4 | Material restrito da validação | implementado | Planilhas, respostas do algoritmo e vereditos fora do repositório público; compromissos SHA-256 publicados; rodadas novas gravam só o pacote cifrado (seção 5.4) | — |

Itens que bloqueiam as etapas 3 e 4 e a divulgação ampla: P1, P2, P3, P5, L1, I1, I2, I3. A publicação de pagamentos depende também de I5.

---

## 2. Registro de correções

| Data | Commit (título) | Correção | Motivo |
| --- | --- | --- | --- |
| 2026-12-01 | "Collector: split failing windows, retry pending ones, backfill empty orgs" | Janelas que falham são divididas e repetidas; órgãos vazios são recarregados | Um erro HTTP 500 numa janela descartava o CNPJ inteiro do Município |
| 2026-12-01 | "Collector: time budget, circuit breaker and cheaper retries" | Orçamento de tempo, disjuntor e novas tentativas mais baratas | Uma execução bateu o limite de 5 h e perdeu tudo |
| 2026-12-02 | "Handle PNCP outages gracefully, run twice a day, fix emergency vocabulary" | Saída controlada quando o PNCP cai, com aviso no site; vocabulário de emergência separado de dispensa/inexigibilidade | Falha agendada durante indisponibilidade do PNCP; a busca misturava conceitos |
| 2026-12-02 | "Payments: match PNCP contracts to SOF and show paid amounts" | Primeiro cruzamento com o SOF (v1) | **Defeito encontrado na auditoria:** somava registros e aceitava correspondência única por valor. Nunca publicou valores (seção 4.4) |
| 2026-12-02 | "P0 fixes from external review: CPF removal, strict SOF matching, no 25% framing" | Remoção de CPF (nomes de MEI e descrições); cruzamento v2; aumento de valor calculado só por termos aditivos, sem enquadramento no limite de 25% | Primeira auditoria externa |
| 2026-12-02 | "Pause collection, cancel old-code run, add independent privacy release gate" | Coleta pausada; barreira de privacidade independente; CPFs sem rótulo, parcialmente mascarados e com rótulo "C.P.F."; dados regenerados | Segunda auditoria externa |
| 2026-12-02 | "SOF identity matcher v3, display policy gated on validation, sampling tools" | Cruzamento v3 (o número do contrato decide; o valor nunca supera número contraditório); política de exibição vazia até a validação; ferramentas de amostragem e métricas | Segunda auditoria externa |
| 2026-12-02 | "Ledger: fill in commit id" (mensagem incompleta) | IDs de recursos do GitHub isentos só no contexto da própria URL; `README.md` e `VALIDACAO.md` varridos; hashes do código nas amostras | Falso positivo: o ID de uma execução do Actions citada neste ledger passa no dígito verificador de CPF |
| 2026-12-02 | "SOF matcher v4: full contract-number comparison and commitment-note class" | Número do contrato comparado por inteiro (sequencial e ano, em qualquer ordem); notas de empenho viram a classe `empenho`, sem valores atribuídos e sem consulta; métricas reavaliam R e D com a versão vigente; F da v3 descartada | A v3 lia só o primeiro grupo de dígitos: "2024/6903 - IG" e "2024/6715 - IG" viravam o mesmo número (um caso `forte` falso em F) e "2024NE085952" virava "contrato 2024" |
| 2026-12-02 | "Privacy gate: personal data beyond CPFs; restricted validation material; 99% criterion" | Barreira e scrubber ampliados (seção 3.2); isenção de IDs do GitHub restrita à URL e ao texto do link para a mesma URL; relatórios mostram só o formato do achado; material restrito fora do repositório e lacrado; critério de 99%; amostra F | Terceira auditoria externa |

---

## 3. Regras vigentes

### 3.1 Cruzamento PNCP × SOF (versão 4)

**Chave de busca:** ano do contrato + número do processo, só com dígitos + CNPJ. Ela devolve **candidatos**.

**Número do contrato:** lido por inteiro, como sequencial e ano, em qualquer ordem ("015/2026", "02419-2025-PE", "2024/6903 - IG"). Dois números são iguais quando os sequenciais coincidem e os anos, se houver nos dois, também. Um número de nota de empenho ("2024NE085952") não é comparável a um número de contrato.

**Classificação:** registros com empenho totalmente anulado são descartados antes da comparação, e valores de registros diferentes nunca são somados.

| Classe | Regra | Registro escolhido |
| --- | --- | --- |
| `forte` | Um único candidato com o mesmo número de contrato (número e, quando houver, ano), órgão compatível ou não informado e o mesmo valor principal (tolerância de 0,5% ou R$ 1) | sim |
| `forte_ressalva` | Como `forte`, mas com valor principal diferente | sim |
| `provavel` | O SOF não traz número; um único candidato com mesmo valor e órgão compatível | sim |
| `ambiguo` | Mais de um candidato atende à regra | não |
| `conflito` | O número no SOF contradiz o do PNCP (um valor coincidente não muda isso) | não |
| `inconclusivo` | Sem número nem valor que confirmem | não |
| `nao_encontrado` | Nenhum candidato | não |
| `empenho` | O registro do PNCP é uma nota de empenho, não um contrato. O SOF responde por contrato, então nenhum valor é atribuído e não há consulta (hipótese H9) | não |

**Exibição:** apenas as classes listadas em `coletor/politica_sof.json`. Hoje a lista está vazia.

### 3.2 Privacidade

- **Fornecedor pessoa física:** nome e CPF omitidos no coletor e no navegador.
- **Texto livre** (objeto, informação complementar, termos, títulos de documentos), limpo no coletor e de novo ao gravar:
  - CPF em qualquer formato, inclusive inválido, incompleto ou parcialmente mascarado;
  - RG, PIS/PASEP/NIS/NIT, CNH, título de eleitor e passaporte;
  - e-mail de provedor pessoal e celular;
  - dados bancários e chave PIX;
  - endereço introduzido por "residente e domiciliado" ou "residente na rua".

  O navegador repete a limpeza de CPF.
- **Barreira independente** (`coletor/privacy_gate.py`): não importa o coletor e varre dados, diagnósticos, resumo da validação, documentação e o site montado.
  - **Bloqueia** (código de saída 1) as mesmas categorias. Telefone fixo é só **alerta**, porque repartições públicas publicam os seus.
  - **Isenções** são por contexto, nunca por valor: um ID de 11 dígitos do GitHub Actions só é ignorado dentro da própria URL ou como texto de um link para essa mesma URL.
  - **Relatórios** mostram arquivo, registro, campo, tipo e o formato do achado (dígitos como `#`, letras como `x`), porque os logs do CI são públicos.

---

## 4. Hipóteses e evidências

### 4.1 Hipóteses a testar na validação

| ID | Hipótese | Como testar |
| --- | --- | --- |
| H1 | A chave processo + CNPJ + ano encontra o registro correto entre os candidatos | Amostra R: taxa de `perdeu` (seção 5.5) |
| H2 | O `numOriginalContrato` do SOF corresponde ao número do contrato no PNCP | Amostras R e F, classe `forte`; amostra D, `conflito` |
| H3 | Diferenças de valor principal se explicam por reajuste, aditamento ou registro desatualizado | Amostra D, estrato `divergencia_valor` |
| H4 | Registros com empenho totalmente anulado são sobras de recadastramento | Amostra D, estrato `multiplos_registros` |
| H5 | A comparação de órgão por palavras não gera incompatibilidades falsas | Casos `conflito`/`inconclusivo` cujo verdadeiro registro tenha sido rejeitado só pelo órgão |
| H6 | A limpeza de dados pessoais não apaga CNPJ, número de processo SEI, valores, datas nem telefones e e-mails institucionais | `coletor/test_privacy_gate.py` (implementado e passando) |
| H8 | **Consórcios.** Quando o contrato é assinado por um consórcio, o CNPJ informado no PNCP pode ser o de uma consorciada, e a chave de busca não encontra o registro do SOF | Achado em 2 casos da triagem de R (Subprefeitura Casa Verde). Medir na revisão: casos `nao_encontrado` cujo documento indique consórcio |
| H9 | **Notas de empenho publicadas como contratos.** 52,9% dos contratos elegíveis (10.375, quase todos do Fundo Municipal de Saúde) têm número de nota de empenho; um contrato do SOF pode corresponder a várias delas | Classe `empenho` sem atribuição (v4). Para atribuir pagamentos, seria preciso consultar empenhos no SOF, não contratos. **Ainda não iniciada** |
| H7 | **Expansão de cobertura por evidência documental complementar.** Documentos independentes (Diário Oficial, SEI, Portal da Transparência) permitem confirmar parte das correspondências `provavel`, pelo número do contrato e pelo vínculo com o processo, sem reduzir a precisão exigida | População: contratos `provavel`. Métrica: aumento da cobertura de correspondências verificadas. Controle: comparação com a regra atual. Restrição: não promover `provavel` a `forte` sem evidência nova. **Ainda não iniciada** |

### 4.2 Evidência anterior à amostragem

- Diagnóstico SOF ([execução do diagnóstico](https://github.com/Fernandosr85/fiscaliza-sp/actions/runs/46883420276), `diagnostico/sof.json`): 6 contratos de 6 órgãos, todos localizados, com valor principal igual ao do PNCP.
- **Isso não estima a taxa de erro.** Com 0 erros em 6 casos, o limite superior de 95% da taxa de erro é 1 − 0,05^(1/6) ≈ 39,3%.

### 4.3 Levantamento para a limpeza do histórico (2026-12-02)

| Item | Resultado |
| --- | --- |
| Branches | só `main` |
| Tags e releases | nenhuma |
| Pull requests (`refs/pull/*`) | nenhum |
| Forks | 0 |
| Commits | 22 antes da limpeza; 10 continham dados pessoais em `data/` |
| Arquivos com achados | `data/contratos.json`, `data/contratos.csv`, `data/novos.xml`, `data/rss/46392114000125.xml` (Secretaria de Educação) |
| Material restrito da validação | Planilhas com valores do SOF e respostas do algoritmo, públicos no repositório de 2026-12-02 15h23 UTC até a limpeza; removidos de todo o histórico |
| Diagnósticos e amostra inicial | 0 achados em todas as versões |
| Nomes de pessoas físicas no campo fornecedor | omitidos desde a primeira coleta |
| Logs do Actions | o coletor imprime só identificadores, CNPJ de órgãos e mensagens de erro |
| Artefatos `github-pages` | **9** com dados pessoais, todos excluídos em 2026-12-02 por volta de 16h UTC. O levantamento inicial apontava 8; o 9º foi achado conferindo, no log de cada publicação, o commit realmente publicado (a publicação usa o estado da branch naquele momento, que pode ser posterior ao commit que disparou a execução). Os 6 artefatos restantes foram conferidos da mesma forma e não contêm dados pessoais |
| Site no ar | limpo desde 2026-12-02 14h18 UTC (seção 4.6) |
| Telegram | nenhuma mensagem enviada |

### 4.4 Valores do SOF já publicados

- **No site e nos dados abertos:** nenhum. Todas as versões de `data/contratos.json` têm 0 registros com campo `sof`.
- **No repositório:** as planilhas de validação, com candidatos do SOF e seus valores, ficaram públicas no repositório (não no site) de 15h23 UTC até a limpeza do histórico, em 2026-12-02. Elas listam candidatos, não atribuições.

### 4.5 Reescrita do histórico

- **Aprovação:** dada pelo responsável em 2026-12-02, encaminhando a terceira auditoria, com estas condições:
  - `--force-with-lease` com o identificador remoto conferido;
  - nova verificação de workflows, branches e tags;
  - conteúdo preservado e testes executados;
  - correspondência entre commits antigos e novos mantida em registro privado;
  - nova clonagem do GitHub e nova auditoria depois do push;
  - dados preparados para o Suporte do GitHub.
- **Removido de todos os commits:**
  - todas as versões antigas de `data/`; a base atual, já limpa, volta num commit final;
  - as planilhas de revisão e as respostas do algoritmo;
  - identificadores de commits antigos citados no conteúdo dos arquivos. Nas mensagens de commit, o git-filter-repo os traduz para os novos.
- **Teste prévio** numa cópia local, sem push: conteúdo final idêntico ao atual, 0 achados em todo o histórico, testes passando.
- **Resultado da execução:** seção 6.

### 4.6 Registro do incidente de dados pessoais

Registro técnico, mantido também em cumprimento ao dever de registro de incidentes. Orientação jurídica pendente (item L1). A Resolução CD/ANPD nº 15/2024 regula a comunicação de incidentes que possam acarretar risco ou dano relevante aos titulares e exige que todo incidente, comunicado ou não, fique registrado por pelo menos cinco anos. A avaliação de risco e a decisão sobre comunicação cabem ao responsável, com orientação jurídica.

| Item | Registro |
| --- | --- |
| Natureza | CPFs de pessoas físicas (em geral, microempreendedores individuais cujo nome empresarial inclui nome e CPF) publicados junto com o nome em textos de contratos do PNCP republicados pelo projeto |
| Origem | Texto publicado pelos órgãos no PNCP e republicado sem limpeza suficiente |
| Ocorrências | 3.309 em 10 versões de 4 arquivos. A contagem repete o mesmo dado em JSON, CSV, RSS e entre versões |
| Identificadores distintos | 396 CPFs válidos distintos, em 756 contratos. Há ainda 6 números com rótulo de CPF inválidos ou incompletos, que podem ser titulares adicionais ou erros de digitação dos mesmos, e 1 CPF parcialmente mascarado |
| Titulares afetados (estimativa) | entre 396 e cerca de 403 |
| Exposição no site | de 2026-12-02 01h43 UTC (01/12 22h43 em Brasília) a 2026-12-02 14h18 UTC (11h18 em Brasília). Nos últimos 15 minutos, restavam 56 CPFs |
| Exposição nos feeds RSS | mesmo período; de 1 a 4 ocorrências por versão |
| Exposição no repositório | de 2026-12-02 por volta de 01h43 UTC até a reescrita do histórico (seção 6) |
| Exposição em artefatos | até a exclusão, em 2026-12-02 por volta de 16h UTC |
| Medidas | coleta pausada; limpeza em três camadas; barreira independente; dados regenerados; artefatos excluídos; histórico reescrito; pedido de remoção de referências residuais ao Suporte do GitHub |
| Riscos residuais | clones e downloads de terceiros, leitores de RSS, caches externos e commits antigos acessíveis por identificador até a ação do Suporte do GitHub |

---

## 5. Protocolo de validação do cruzamento PNCP × SOF

### 5.1 Congelamento

A revisão vale para a versão 4 do cruzamento, identificada nos resumos públicos pelo SHA-256 dos arquivos que decidem a classificação: `pagamentos.py` e `politica_sof.json`.

- **Por que o hash e não o commit:** o hash continua verificável depois de uma reescrita do histórico, que muda os identificadores dos commits.
- **R e D:** foram sorteadas com a v3. A amostra não depende da classificação em R e só parcialmente em D, e o revisor aponta o registro verdadeiro entre os candidatos. Por isso os vereditos valem para qualquer versão: as métricas recalculam a resposta da versão vigente a partir dos candidatos guardados (`coletor/validacao_metricas.py`, função `reclassify`), que estão cobertos pelo compromisso SHA-256.
- **Mudanças nas regras:** qualquer mudança nas regras de classificação invalida a aprovação das classes afetadas, e as amostras definidas pela classe (F) precisam de novo sorteio, com nova semente. Foi o que aconteceu na passagem da v3 para a v4.

### 5.2 Amostra representativa (R)

- **População:** contratos elegíveis, isto é, com CNPJ do fornecedor e número de processo com pelo menos 10 dígitos. Em 2026-12-02 eram 19.629, de 20.330 contratos, em 11 órgãos.
- **Tamanho:** 300.
- **Estratificação por órgão:** alocação proporcional, com no mínimo 10 por órgão. O peso de cada contrato é N_h / n_h.
- **Sorteio determinístico:** ordenação por SHA-256 de `semente|id`. A semente é pública e registrada antes da execução.
- **Uso:** estimativas da população (precisão, cobertura e taxas). Como as probabilidades de seleção são desiguais, as estimativas usam os pesos, e R não é usada sozinha no critério A1.

### 5.3 Amostra de casos difíceis (D)

100 contratos fora de R:

| Estrato | Cota | Definição |
| --- | --- | --- |
| `multiplos_registros` | 30 | Mais de um registro no SOF para a chave |
| `antigo` | 20 | Assinado antes de 2024. A base não tem contratos anteriores a 2023 |
| `aditamento` | 20 | Termo aditivo no PNCP, ou aditamento ou reajuste registrado no SOF |
| `divergencia_valor` | 20 | Mesmo número com valor diferente, ou candidato único com valor diferente |
| `outras_ambiguidades` | 10 | Classes `ambiguo`, `conflito`, `inconclusivo` ou `provavel` |

Uso: só análise de erros. Nunca entra nas estimativas de R.

### 5.3.1 Amostra de extensão da classe `forte` (F)

- **Tamanho fixado antes de qualquer veredito:** 320 contratos classificados como `forte`. São 300, conforme a proposta da terceira auditoria, mais 20 de reserva para casos que os documentos não permitam decidir.
- **Sem extensão adaptativa:** o tamanho não muda depois de ver resultados.
- **Sorteio:** contratos elegíveis fora de R e D são examinados numa ordem aleatória definida pela semente (SHA-256 de `semente|F|id`); os primeiros 320 classificados como `forte` formam a amostra. Isso equivale a uma amostra aleatória simples da classe, tal como classificada na data da consulta, o que mantém o modelo binomial do critério A1.
- **Uso:** critério A1 da classe `forte`. Métricas relatadas separadamente de R e D.
- **Semente:** registrada na seção 6 antes da execução.
- **Notas de empenho** são puladas sem consulta, porque nunca podem ser `forte`; isso não altera a distribuição da amostra.
- **Primeira F (v3)** descartada antes de qualquer veredito, por causa do defeito da v3; resumo e pacote cifrado guardados em `validacao/descartadas/`.

### 5.4 Material restrito e revisão cega

| Material | Acesso |
| --- | --- |
| Protocolo, sementes, desenho, identificadores dos contratos sorteados, hashes de compromisso | público (`validacao/*.json`, este ledger) |
| Planilhas de revisão (candidatos do SOF com valores, sem indicar a escolha do algoritmo) | revisores |
| Respostas do algoritmo | lacradas até o encerramento |
| Vereditos humanos | restritos durante a revisão |
| Métricas consolidadas | públicas após o encerramento |

- **R e D:** sorteadas antes desta regra, com o material retirado do repositório e de todo o histórico. Os hashes SHA-256 em `validacao/amostras.json` (`compromissos_sha256`) permitem verificar, no encerramento, que nada foi alterado depois dos vereditos.
- **Rodadas novas:** o workflow grava no repositório só o resumo público e um pacote cifrado em `validacao/lacrado/`. O pacote usa AES-256 com chave aleatória, e essa chave é cifrada com RSA-OAEP por `validacao/chave_publica.pem`. A chave privada fica fora do repositório, com o responsável.

Para abrir um pacote:

```bash
openssl pkeyutl -decrypt -inkey CHAVE_PRIVADA.pem -pkeyopt rsa_padding_mode:oaep -pkeyopt rsa_oaep_md:sha256 \
  -in validacao/lacrado/NOME.key.enc -out k.txt
openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -in validacao/lacrado/NOME.tgz.enc -pass file:k.txt | tar -xz
```

**Preenchimento.** Para cada contrato, conferir o PNCP (termo de contrato, publicações e, se necessário, o processo SEI) e preencher:

| Coluna | Como preencher |
| --- | --- |
| `codigo_sof_correto` | O `cod` do candidato que de fato é este contrato; `nenhum` se nenhum candidato é; ou `indeterminado` |
| `evidencia_url`, `evidencia_descricao` | Documento usado e o que ele mostra |
| `revisor`, `data_revisao` | Quem revisou e quando |
| `observacao` | Dados pessoais em texto livre (P5), divergências e explicações |

**IA na revisão.** Anotações feitas por IA não contam como veredito. Uma triagem por IA só vale com confirmação humana linha a linha no documento citado, com o campo `revisor` indicando isso. O script de métricas trata como pendente qualquer linha com `revisor` vazio ou contendo "pendente".

**Cegueira.** O arquivo de respostas do algoritmo deve ficar com alguém que não revisa (por exemplo, o auditor) até o fim da revisão. Na amostra F o revisor sabe que todos os casos são `forte`, mas não sabe qual candidato foi escolhido.

### 5.5 Métricas (`coletor/validacao_metricas.py`, executado sobre a pasta restrita)

Calculadas separadamente para R, D e F, sempre com a resposta da versão vigente do cruzamento (recalculada a partir dos candidatos guardados):

- **Precisão por classe** e **atribuição errada**, com limite superior unilateral de 95% (Clopper-Pearson exato). Também o mesmo limite contando os indeterminados como erros (análise de sensibilidade).
- **Cobertura:** proporção com registro escolhido; em R, também ponderada.
- **Taxas** de `ambiguo`, `nao_encontrado`, `conflito` e `inconclusivo`.
- **Divergência financeira** entre as atribuições corretas.
- **Correspondências perdidas.**
- **Contagem por estrato** (em D).

### 5.6 Critérios de aprovação (versão 2, registrada em 2026-12-02 antes de qualquer veredito)

Uma classe só entra em `politica_sof.json` se cumprir todos:

- **A1 (amostra de tamanho fixo da classe; F para `forte`):**
  - limite superior unilateral de 95% da atribuição errada de no máximo **1%** (precisão mínima de 99%). Com 0 erros, isso exige pelo menos 299 casos decididos; com 1 erro, 473. Com F fixada em 320, a classe só é aprovada sem nenhum erro e com no máximo 21 indeterminados;
  - no máximo 10% de indeterminados;
  - nenhum caso pendente.
- **A2 (D):** nenhuma atribuição errada da classe.
- **A3 (R):** nenhuma atribuição errada da classe.
- **Pré-condição:** os itens de privacidade P1 a P3 e L1 fechados antes de qualquer valor ir ao ar.

**Mudança em relação à versão 1:** o teto era de 2% de erro (98% de precisão) e A1 era avaliado em R. A terceira auditoria lembrou que a primeira havia proposto precisão acima de 99% e que estender a amostra depois de ver os resultados compromete a cobertura do intervalo. A mudança foi registrada antes de qualquer veredito.

Classes sem amostra de tamanho fixo (`forte_ressalva`, `provavel`) não podem ser aprovadas. Para `provavel`, o caminho é a hipótese H7, não um algoritmo mais permissivo.

O script informa os critérios, mas **não altera a política**. A aprovação é um commit humano que cita a entrada da seção 6.

### 5.7 Como rodar

1. Registrar a semente na seção 6.
2. No GitHub, abra **Actions → Montar amostras de validação (PNCP × SOF) → Run workflow**, escolha o tipo e informe a semente.
3. Abrir o pacote lacrado (5.4) e entregar as planilhas ao revisor; o arquivo de respostas fica com quem não revisa.
4. Depois da revisão: `python coletor/validacao_metricas.py --pasta PASTA_RESTRITA`, conferir os hashes e registrar o resultado na seção 6.

---

## 6. Execuções e decisões

| Data | Evento | Evidência |
| --- | --- | --- |
| 2026-12-02 | Primeira auditoria externa recebida | seção 2 |
| 2026-12-02 | Segunda auditoria externa: preparação da limpeza do histórico (force push condicionado à aprovação do escopo); pausa das coletas; barreira independente; revisão do cruzamento; amostras de 300 + 100; este ledger; bloqueio das etapas 3 e 4 | — |
| 2026-12-02 | Execução da etapa 3 com código antigo cancelada antes de gravar | [execução cancelada](https://github.com/Fernandosr85/fiscaliza-sp/actions/runs/46895180176) |
| 2026-12-02 | Semente das amostras R e D registrada antes do sorteio: `fiscaliza-sp-validacao-v3-1` | — |
| 2026-12-02 | Amostras R e D sorteadas: R com 300/300; D com 100/100, todas as cotas preenchidas após examinar 1.586 contratos; 1.886 consultas ao SOF, 0 erros. Situações em R: `forte` 121, `provavel` 96, `inconclusivo` 35, `nao_encontrado` 32, `conflito` 13, `forte_ressalva` 3, `ambiguo` 0. Proporção ponderada de `forte`: 39,5% | [execução do sorteio](https://github.com/Fernandosr85/fiscaliza-sp/actions/runs/46905677095), `validacao/amostras.json` |
| 2026-12-02 | Observação: 32% de R ficou em `provavel`. O SOF muitas vezes não traz o número do contrato, o que indica uma limitação da fonte, mais do que do algoritmo (hipótese H7) | — |
| 2026-12-02 | Terceira auditoria externa. O responsável aprovou: reescrita do histórico com condições; exclusão imediata dos artefatos; revisão cega com material restrito; critério de 99%; amostra F de tamanho fixo; H7; registro do incidente. Mantidos: agendamentos suspensos, pagamentos não publicados, sem divulgação ampla | — |
| 2026-12-02 | 9 artefatos com dados pessoais excluídos | seção 4.3 |
| 2026-12-02 | Barreira e scrubber ampliados; material restrito retirado do repositório; tamanho de F fixado em 320; critérios versão 2 | commit "Privacy gate: personal data beyond CPFs; restricted validation material; 99% criterion" |
| 2026-12-02 16h10 UTC | **Histórico reescrito.** Push com `--force-with-lease` contra o identificador remoto conferido imediatamente antes, sem workflows ativos, só `refs/heads/main` no remoto e sem tags, PRs ou forks. Removidos de todos os commits: versões antigas de `data/`, planilhas e respostas da validação, identificadores de commits antigos no conteúdo dos arquivos e um ID de execução citado em prosa numa versão antiga deste ledger (falso positivo). Conteúdo atual idêntico (mesma árvore). 22 commits | commit "Restore sanitized data snapshot after history cleanup" |
| 2026-12-02 | **Verificação pós-push em clone novo do GitHub:** 0 achados da barreira ampliada em todo o histórico alcançável; nenhum identificador antigo no conteúdo nem nas mensagens; nenhum material restrito em nenhum commit; testes passando; JSON, CSV e RSS atuais limpos; resumo público da validação sem valores do SOF; agendamento suspenso. CI da publicação: barreira sobre o site montado com 0 achados | — |
| 2026-12-02 | **Resíduos:** commits antigos ainda respondem por identificador direto na API do GitHub, como a documentação prevê. Pedido de remoção ao Suporte do GitHub preparado, a cargo do responsável. 7 artefatos `github-pages` de commits antigos sem dados pessoais (só citam o identificador antigo nos metadados) expiram em até 1 dia. A correspondência entre identificadores antigos e novos está em registro privado | — |
| 2026-12-02 | Semente da amostra F registrada antes do sorteio: `fiscaliza-sp-validacao-v3-forte-1` (tamanho fixado: 320) | — |
| 2026-12-02 | **Amostra F sorteada:** 320/320 contratos `forte`, depois de examinar 794 contratos elegíveis fora de R e D; 0 erros de consulta. Situação dos examinados: `forte` 320 (40,3%), `provavel` 224 (28,2%), `nao_encontrado` 123, `inconclusivo` 106, `conflito` 19, `forte_ressalva` 2. Hashes do código congelado iguais aos de R e D. Material restrito publicado só cifrado; aberto fora do repositório, com os compromissos SHA-256 conferidos | [execução do sorteio F](https://github.com/Fernandosr85/fiscaliza-sp/actions/runs/46923366261), `validacao/amostra_forte.json`, `validacao/lacrado/` |
| 2026-12-02 | Planilhas de R, D e F entregues ao responsável fora do repositório; respostas do algoritmo entregues como arquivos lacrados, a serem guardados por quem não revisa | — |
| 2026-12-02 | **Triagem por IA (ChatGPT) das 720 linhas, feita pelo responsável:** 715 linhas marcadas `indeterminado` só a partir da própria planilha, sem documento; 11 com documento oficial. Não usada como veredito. Achados úteis: consórcios (H8) e códigos do SOF repetidos entre linhas. Destes, 11 são reaproveitamento do código em anos diferentes, e 2 são um contrato do SOF ligado a várias notas de empenho (H9) | planilhas guardadas fora do repositório |
| 2026-12-02 | **Defeito da v3 encontrado ao investigar a triagem:** o número do contrato era lido só pelo primeiro grupo de dígitos. Na amostra F, 1 caso `forte` falso (Cultura, nº 2024/6903 no PNCP contra 2024/6715 no SOF, mesmo processo, empresa e valor). Corrigido na v4 | commit "SOF matcher v4: full contract-number comparison and commitment-note class" |
| 2026-12-02 | **Reavaliação com a v4 das 720 linhas sorteadas:** 516 sem mudança; 200 passam a `empenho` (R 142, D 58); em R, 3 conflitos falsos da v3 viram `forte`; em F, o caso acima vira `conflito`. Todas as mudanças se explicam pelos dois formatos de número. Em R, 82 dos 96 casos `provavel` eram notas de empenho | — |
| 2026-12-02 | Primeira amostra F descartada antes de qualquer veredito; semente da nova F registrada antes do sorteio: `fiscaliza-sp-validacao-v4-forte-1` (tamanho fixado: 320) | `validacao/descartadas/` |
| 2026-12-02 | **Nova amostra F (v4) sorteada:** 320/320 contratos `forte`, examinando 772 contratos elegíveis fora de R e D. 409 eram notas de empenho, puladas sem consulta; 363 foram consultados, com 0 erros. Situação dos consultados: `forte` 320 (88%), `provavel` 15, `conflito` 11, `nao_encontrado` 9, `forte_ressalva` 7, `inconclusivo` 1. Hash do código igual ao da v4 publicada. Compromissos SHA-256 conferidos fora do repositório. 10 contratos coincidem com a F descartada, por acaso | [execução do sorteio F v4](https://github.com/Fernandosr85/fiscaliza-sp/actions/runs/46934570362), `validacao/amostra_forte.json`, `validacao/lacrado/` |
| 2026-12-02 | Planilha da nova F entregue ao responsável fora do repositório; a planilha da F descartada não deve ser revisada | — |
| 2026-12-02 | Triagem por IA (ChatGPT) da nova F: 29 códigos sugeridos com documento oficial (28 da Cultura, pela relação oficial de contratos da Secretaria; 1 do Município), 291 linhas sem pesquisa. Não contam como veredito. Um caso com valor diferente no documento (R$ 6.500) e no PNCP e no SOF (R$ 4.000) fica para conferência humana | planilha guardada fora do repositório |
| 2026-12-02 | **Auditoria da triagem documental v3 feita pelo responsável** (agente externo): os indícios só registram a presença de números (processo, CNPJ, nº do contrato); não verificam ano, valor, objeto, fornecedor, espécie do documento nem assinatura. Na amostra F o número do candidato é, por construção, o do PNCP, então achá-lo no documento não é prova independente. 35 das 226 linhas com indício têm fatores de risco (PNCP sem ano, sequencial curto, ano em três dígitos, candidato sem número na mesma linha). Das 94 sem indício, 73 têm documento ilegível ao v3 (61 PDFs do próprio contrato sem texto). Nenhum indício é tratado como veredito | relatório privado de exceções |
| 2026-12-02 | Leitura documental da amostra F por workflow próprio (`coletor/documentos_extrair.py`, testado com PDF com texto, PDF escaneado com OCR, DOCX e ZIP): documentos do contrato, dos termos aditivos e da compra de origem, texto página a página, OCR em português nas páginas sem texto. Material com dados pessoais publicado só cifrado; resumo público só com contagens | workflow "Ler documentos da amostra (revisão documental)" |
| 2026-12-03 | Primeira leitura (pacote `documentos-F-v4`): 716 documentos listados, 634 lidos, 0 contratos sem documento. 82 documentos (72 contratos, sobretudo da Educação) perdidos porque uma página de OCR esgotava o tempo e a exceção descartava o arquivo inteiro. **Correção:** Tesseract com uma thread por processo, página em tamanho limitado, nova tentativa menor e página não lida registrada sem perder o resto do documento; teste de regressão | commit "OCR: single-threaded Tesseract…" |
| 2026-12-03 | Releitura dos 72 contratos (pacote `documentos-F-v4-ocr`): 214/214 documentos lidos, 1.079 páginas por OCR, nenhum tempo esgotado. Com a fusão, os 716 documentos da F têm texto | [execução da releitura](https://github.com/Fernandosr85/fiscaliza-sp/actions/runs/47020419269), `validacao/reprocessar_F_v4_ocr.json` |
| 2026-12-03 | **Propostas da revisão documental** (`coletor/revisao_documental.py`) entregues ao responsável fora do repositório, com `revisor` e `data_revisao` em branco. Regra: termo, extrato, aditivo ou apostila do próprio contrato com o número do candidato (sequencial e ano) em contexto de instrumento, mais processo ou CNPJ e valor conferidos; nunca `nenhum` por ausência de prova. Nenhuma proposta conflita com decisão anterior; nenhum código proposto tem valor do SOF diferente do PNCP. Limitação registrada: no F o número do candidato é o do PNCP por construção, então o documento confirma o lado PNCP e a identidade com o SOF se apoia em mesmo órgão, mesmo número e mesmo valor. Código SOF repetido entre exercícios passa a ser sinalizado. Propostas não são vereditos | relatório privado de exceções |
| 2026-12-03 | **Assinatura da amostra F:** o responsável declarou ter conferido todas as propostas pelo trecho do documento (com abertura do documento quando necessário) e pediu o registro; as assinaturas foram lançadas por Claude a pedido dele, e a observação de cada linha registra isso. 291 linhas assinadas (códigos e indeterminados); 29 `pendente_sem_documento` sem assinatura. A1 ainda não atendido: há pendentes e as linhas decididas não chegam a 299 | planilha guardada fora do repositório |
| 2026-12-03 | **Busca de documento para as 29 pendentes da F.** O Diário Oficial e o e-publi recusam acesso a partir dos servidores usados (HTTP 403 e falha de conexão), e a consulta de processos exige CAPTCHA, que não é contornado. Fontes usadas: as relações oficiais de contratos publicadas pela Cultura (2024 a 2026), pela Educação (2024 a 2026) e pela Subprefeitura Capela do Socorro, lidas por workflow e guardadas só cifradas. Novo `coletor/revisao_relacoes.py` (com testes): propõe código só quando a mesma linha da relação traz o número do candidato (sequencial, ano e mesma série), o processo do PNCP e o valor; linha de aditamento que cita o contrato pelo número e pelo processo é aceita e sinalizada. Correção em `number_hits`: siglas compostas do próprio número ('SMC-G') passam a ser aceitas, o que revelou o termo no PNCP para 4 pendentes e uma nova prova para uma linha já assinada como indeterminada (só relatada). Resultado, entregue fora do repositório com `revisor` em branco: 24 propostas de código (4 pelo termo no PNCP, 18 pela linha da relação, 2 por linha de aditamento), 1 indeterminado com prova e 4 ainda sem documento | relatório privado; [execução](https://github.com/Fernandosr85/fiscaliza-sp/actions/runs/47104884084), `validacao/relacoes_oficiais_F_v4.json` |
| 2026-12-03 | **Auditoria da leitura, a pedido do responsável** (hipótese dele: arquivos ZIP ou modalidade diferente). Os 25 ZIP da F foram abertos. Dois defeitos reais: (1) um termo escaneado por celular (10 páginas) saiu com texto vazio porque o limiar automático do Tesseract falhou na foto; corrigido com nova leitura em cópias preto e branco (`ocr_binarizado`) e teste; 14 contratos com página de OCR vazia foram relidos; (2) um arquivo do PNCP mostra os bytes de outro PDF impressos como texto (defeito na origem), agora registrado como `pdf_bruto_como_texto`. Modalidade: contratos registrados pelo Contratos.gov.br (pregão e alguns diretos) têm no PNCP só o edital ou o termo de referência; o termo está no Contratos.gov.br ou no SEI indicado por ele. Lidos por workflow: os termos de 046/SMC-G/2024, 60/SME/2025 e 089/SMC-G/2025-A. Nos dois primeiros, o termo traz o valor do SOF e o PNCP registra o valor com diferença de centavos. Resultado: as 29 pendentes ficam com 28 propostas de código e 1 indeterminado; nenhuma pendente. **Correção posterior (conferência do responsável):** o indeterminado da Capela do Socorro (45/SUBCS/24) foi leitura errada da página: cada registro começa pelo número e traz contratada e valor depois; a empresa antes do número pertence ao registro anterior. O registro traz número, processo, concorrência 007/SUB-CS/2024, objeto, contratada e valor iguais aos do PNCP e do SOF: passa a proposta de código. Total: 29 propostas, nenhuma pendente | relatório privado; `validacao/diagnostico_F_v4.json`, `validacao/cgov_F_v4*.json`, `validacao/reprocessar_F_v4_ocr2.json` |
| 2026-12-03 | Duas propostas apoiadas só em linha de aditamento foram reforçadas: o termo 008/SMC-G/2025 (SEI indicado no Contratos.gov.br) traz número, processo, CNPJ e valor; para 291/SME/2024 o Contratos.gov.br tem o registro de celebração com número, processo e valor do SOF, sem arquivo do termo. A planilha de 2026 da Cultura enviada pelo responsável é idêntica (mesmo SHA-256) à lida pelo workflow. Regra das relações ajustada para anos com dois dígitos e siglas unidas ('45/SUBCS/24'), com teste: chega ao mesmo registro da Capela do Socorro e não muda nenhuma outra proposta | relatório privado; `validacao/cgov_F_v4_b.json`, `validacao/cgov_F_v4_c.json` |
| 2026-12-03 | **Amostra F encerrada.** O responsável conferiu as 29 propostas contra os documentos indicados e confirmou todas; as assinaturas foram lançadas por Claude a pedido dele, com registro na observação de cada linha. A linha já assinada como indeterminada para a qual surgiu prova nova foi mantida como estava. Resultado da F (classe `forte`, matcher v4): 320 de 320 linhas revisadas, 308 atribuições confirmadas, 0 atribuições erradas, 12 indeterminadas (3,8%), nenhuma pendente; limite superior unilateral de 95% da atribuição errada = 0,97%. **Critério A1 atendido para `forte`.** Observação do responsável: os dados do PNCP conferem; o que varia é onde estão os documentos (PNCP, Contratos.gov.br, SEI, relações das Secretarias e páginas das Subprefeituras) | `coletor/validacao_metricas.py` sobre a pasta restrita |
| 2026-12-03 | **Guarda de publicação** (pedido do responsável: o que acontece no site quando algo muda depois da aprovação). (1) Falha fechada: `exibir` só vale com bloco `aprovacao` que nomeie a versão do cruzamento em uso, o SHA-256 de `coletor/pagamentos.py` como aprovado e a entrada do ledger; sem isso, ou se o arquivo mudar depois, nada é exibido e o motivo sai em `pagamentos_suspensos` e no `meta.json`. Resultados de versões antigas nunca são exibidos. (2) Quarentena: uma atribuição já exibida que mude (código, número, ano ou principal) ou desapareça fica com os valores ocultos e o site mostra "Em reconferência", até uma liberação humana com documento em `coletor/sof_liberacoes.json`. Mudança em `pagamentos.py` só acrescenta `guard_change` e a chamada em `run`; `classify` e as regras de número, órgão e valor não mudaram. Testes cobrem os casos. `exibir` continua vazio | commit "Publication guard…" |
| 2026-12-03 | **Arquivo de provas da amostra F.** `coletor/arquivo_provas.py` (com testes) e o workflow "Arquivo de provas da validação". Os 304 documentos usados como prova nas 320 linhas assinadas foram baixados e guardados como estavam hoje (323 MB), só cifrados, como anexo da release `provas-F-v4` (fora do histórico do git); conferido depois da abertura: 304 arquivos, nenhum hash divergente. Publicados: a lista de endereços (`validacao/provas-F-v4_urls.json`), a lista endereço → SHA-256 (`validacao/provas-F-v4_hashes.json`) e resumos só com contagens. O mapa linha → código → arquivo → página (contém vereditos) ficou cifrado em `validacao/lacrado/provas-F-v4-vinculos.*`; compromisso SHA-256 do mapa: `b2e1d879dab2071030ed812c1f5a88e1c058dfef9ecf5c1628952c6ed9cf35fa`; do manifesto: `81ded83fdfca264fad5b3ff22ba6441a4fc85845b1ec9b32d402d65b11ba2686`. As 320 linhas têm arquivo. Comparado com a leitura de ontem, só a página da Capela do Socorro mudou (página dinâmica; o registro 45/SUBCS/24 continua nela). Primeira conferência dos links, uma hora depois: 293 iguais e 11 recusados com HTTP 403, todos do portal da Prefeitura (prefeitura.sp.gov.br), que passou a recusar o endereço do servidor de nuvem depois de muitas descargas; recusa não é remoção, e a conferência agora separa `removido` (404/410), `bloqueado` (401/403/429) e `indisponivel`. É exatamente o caso que o arquivo cobre: as cópias desses 11 documentos estão guardadas. A conferência mensal automática fica desligada até decisão do responsável | release `provas-F-v4` |
| 2026-12-03 | **Leitura documental das amostras D e R** (pedido do responsável), pelas mesmas regras da F e sem abrir as respostas do algoritmo. Escopo: os 200 contratos que não são notas de empenho (D 42, R 158; lista em `validacao/leitura_RD_v4.json`); as 200 notas de empenho (D 58, R 142) ficam em branco, com observação, para etapa própria. Fontes: documentos do PNCP; para contratos registrados pelo Contratos.gov.br, os arquivos indicados lá (SP Regula 005/2025, SVMA 007 e 010/2024, anexo do empenho da Capela do Socorro 90077/2025); termos e relações oficiais das Secretarias de Governo (56/2024 e 06/2025) e da Saúde (099/2025). O portal da Prefeitura recusou o servidor de nuvem (HTTP 403) por alguns minutos; as relações da Secretaria de Governo (2024) e da Saúde (2025) foram abertas num navegador para localizar os termos, e os termos foram depois lidos pelo workflow. **Ajustes nas regras, com testes:** (1) caracteres invisíveis de largura zero dentro do número ('N​º 098/S​MSUB/2026', comum em exportações do SEI) são removidos antes da busca; (2) a descrição da prova diz onde o documento foi publicado (PNCP, Contratos.gov.br, SEI ou site da Prefeitura) em vez de sempre "PNCP"; (3) relações da Secretaria de Governo entram na regra das relações. Reexecutada sobre a F assinada, nenhuma proposta muda. **Resultado, entregue fora do repositório com `revisor` e `data_revisao` em branco:** D: 33 propostas de código (32 pelo documento do contrato, 1 pela relação oficial), 4 indeterminados, 5 sem documento; R: 122 propostas de código (112 pelo documento, 9 pela relação, 1 por análise manual do anexo do empenho que cita o contrato pelo número, com processo e valor iguais, sinalizada), 28 indeterminados, 8 sem documento. Das 13 sem documento, 12 não têm candidato no SOF (nada a propor; a resposta fica com o revisor) e 1 tem candidato sem documento que mostre o número (Cultura 05980-2025-PE: no PNCP só o despacho autorizatório, com processo e valor, e o número não está na relação de 2025 da Secretaria). Nenhum código proposto para duas linhas. Varredura de dados pessoais nas planilhas e no relatório: 0 achados. Propostas não são vereditos | relatório privado; `validacao/cgov_RD_v4*.json`, `validacao/rd_unidades_v4.json` |
| 2026-12-03 | **Assinatura parcial das amostras D e R:** o responsável declarou ter conferido todas as propostas pelo trecho do documento ou pela linha da relação oficial e pediu o registro; as assinaturas foram lançadas por Claude a pedido dele, com registro na observação de cada linha. Antes de assinar, conferido: as planilhas de partida são idênticas às dos compromissos SHA-256 de `validacao/amostras.json`; nenhuma coluna de origem, ID, ordem ou candidato mudou; todo código proposto está entre os candidatos da linha e tem documento e descrição; nenhuma nota de empenho tem proposta; 0 achados de dados pessoais. Assinadas: D 37 (33 códigos, 4 indeterminados) e R 150 (122 códigos, 28 indeterminados). Sem assinatura: 13 linhas sem documento (12 sem nenhum candidato do SOF, para as quais as únicas respostas possíveis pelo protocolo são `nenhum` ou `indeterminado`, e 1 da Cultura com candidato sem prova) e as 200 notas de empenho (D 58, R 142). As respostas do algoritmo continuam lacradas: o protocolo só as abre no fim da revisão | planilhas guardadas fora do repositório |
| 2026-12-04 | **Atribuição pela unidade compradora** (achado na conferência da carga dos 61 órgãos; correção aprovada pelo responsável). Nenhum dos 477 registros publicados com o CNPJ da Subprefeitura Butantã era da Butantã: a unidade compradora informada no próprio PNCP era outra subprefeitura (M'Boi Mirim 103, Guaianases 54, Sapopemba 52, Capela do Socorro 37, Jabaquara 32 etc.) ou a Secretaria das Subprefeituras (64, R$ 1,28 bi). O painel atribuía cerca de R$ 1,36 bi à Butantã. Em 49 desses registros o objeto cita a região da unidade; em nenhum cita o Butantã. Novo `coletor/atribuicao.py` (com testes) e tabela `coletor/unidades.json`, revisada à mão (77 unidades, correspondência exata do nome normalizado; Diretorias Regionais de Educação ficam com a SME e Coordenadorias de Saúde com o Fundo Municipal de Saúde). Campos novos `orgao_atribuido` e `atribuicao`; `orgao_cnpj`, identificadores, valores e o registro do SOF não mudam. Conferido na base reconstruída sem nova coleta: 24.701 registros, mesma ordem, 0 registros com outro campo alterado, mesma soma de valor global, barreira de privacidade sem achados, pagamentos exibidos 0. 483 registros passam a outro órgão (477 da Butantã, 6 da Secretaria das Subprefeituras); a Butantã fica sem nenhum registro próprio no PNCP. **Efeito na validação:** o cruzamento v4 lê `orgao` e `unidade` da publicação e não usa a atribuição, então nada muda nas amostras. A conferência mostrou, porém, um limite da H5: a palavra "subprefeitura" não está entre as ignoradas, então qualquer subprefeitura do SOF é "compatível" com qualquer registro de subprefeitura. Quem decide continua sendo a chave (processo + CNPJ da empresa) e o número do contrato; corrigir a compatibilidade exige nova versão do cruzamento e fica para depois de A2 e A3 | `data/meta.json` (`contratos_por_orgao_atribuido`, `atribuicao`, `unidades_sem_regra`) |
| 2026-12-04 | **Validação dos 7 pares de possível publicação repetida** (mesmo órgão, número, fornecedor, valor e data de assinatura; pedido do responsável: 100% dos pares, nada sai da soma sem confirmação). Conferidos no PNCP o registro de cada contrato e a lista de arquivos (API pública, lida pelo navegador em nuvem). **(1) SME `621/SME/2026`** (`46392114000125-2-000587/2024` e `-001006/2026`, R$ 1.658.243,60): as duas publicações vêm do Compras.gov.br com a mesma ata e a mesma compra, e cada uma traz um arquivo de contrato com o mesmo nome (`TC6212026PLURAL.pdf`): mesma obrigação, com documento nos dois; conteúdo dos arquivos não comparado byte a byte. **(2) Cultura `01645-2026-PE`** (`49269244000163-2-000131/2026` e `-000191/2026`, R$ 5.500): compras diferentes (141 e 223/2026), mas o documento anexado às duas é o mesmo documento SEI (nº 155317870): mesma obrigação, confirmada pelo documento. **(3) Saúde `00038`** (`13864377000130-2-000281/2026` e `-000285/2026`, R$ 77.768,76), **(4) Iprem `00020`** (`47109087000101-2-000002/2021` e `-000011/2023`, R$ 16.500), **(5) SMIT `00018`** (`46392163000168-2-000009/2025` e `-000010/2025`, R$ 1.085) e **(7) Iprem `00023`** (`47109087000101-2-000001/2021` e `-000004/2023`, R$ 1.845.000): publicações do Contratos.gov.br com a mesma compra, o mesmo número de contrato do mesmo órgão no mesmo ano, mesmo fornecedor, valor e datas; o contrato está anexado a no máximo uma das duas (em 3 e 5, só na publicação do tipo "Outros"; em 4 e 7, em nenhuma). Mesma obrigação pelo número e pela compra, sem documento nos dois lados. No par 7 as publicações divergem na vigência (fim em 25/10/2024 ou em 26/10/2026; 36 parcelas de R$ 51.250) e no processo digitado. **(6) Cultura `107526460`** (`49269244000163-2-000911/2024` e `-000913/2024`, R$ 6.000 cada): **não é repetição** — são duas pessoas físicas diferentes, editais diferentes (fomento à dança e ao teatro) e compras diferentes; o mesmo número foi digitado nas duas. O par só apareceu porque o fornecedor pessoa física não é publicado na base, então a chave de detecção não deve ser usada para pessoas físicas. **Resultado:** 6 pares com a mesma obrigação publicada duas vezes (R$ 3.604.097,36 contados em dobro hoje), 1 par de instrumentos distintos. Nenhum valor foi tirado da soma; a regra de contar uma vez aguarda decisão do responsável | — |
| 2026-12-04 | **Decisão do responsável sobre os 7 pares e implementação.** Pares 1 (SME) e 2 (Cultura): duplicidade confirmada, valor contado uma vez. Pares 3, 4, 5 e 7: evidência forte mas inconclusiva (coincidência de número, compra, fornecedor e valor não basta sem referência documental inequívoca), ambos continuam somados; o par 7 tem divergência de vigência. Par 6: descartado. Implementação: tabela revisada `coletor/publicacoes_repetidas.json` (grupos PR-0001 a PR-0007, com situação, registro de referência e motivo) e `coletor/repeticoes.py` (com testes); cada membro recebe o campo `repeticao` (grupo, situação, referência, validação) e o CSV ganha três colunas; nenhum registro é apagado. Registro de referência escolhido pela consistência: PR-0001 fica com `46392114000125-2-001006/2026` (ano do contrato; a outra publicação traz 2024 para um contrato de 2026); PR-0002 fica com `49269244000163-2-000131/2026` (primeira publicação; as duas compras, 141 e 223/2026, são do mesmo processo SEI). No site, só as cópias de grupos confirmados ficam fora das somas, contadas como registros; a página do contrato mostra "Publicações vinculadas" só nesses casos. Regra nova: a detecção de candidatos nunca usa pessoa física, cujo fornecedor não é publicado (teste de regressão com o par 6). Conferido numa cópia reconstruída sem nova coleta: 24.701 registros, mesma ordem, nenhum outro campo alterado, 14 registros marcados, 2 fora da soma, redução de exatamente R$ 1.663.743,60 (pares 1 e 2), 0 candidatos sem revisão; `coletor/pagamentos.py` com o mesmo SHA-256 (`7f961c36…`). Os R$ 1,94 mi dos pares 3, 4, 5 e 7 seguem como valor potencialmente duplicado | `data/meta.json` (`publicacoes_repetidas`) |
| 2026-12-04 | **Publicações repetidas em recortes e guarda contra mudanças na fonte** (pedido do responsável). (1) A cópia de um grupo confirmado nunca é somada, nem quando aparece sozinha num filtro; o site avisa que o valor está contado na publicação de referência, com o link, e o painel diz quantas cópias têm a referência fora do recorte. Conferido no navegador numa cópia reconstruída: os dois registros juntos somam R$ 1,66 mi uma vez; só a cópia soma R$ 0,00 com o aviso e o link. (2) Cada grupo guarda os campos de decisão de seus registros como estavam na conferência; se o PNCP mudar algum, o grupo vira `em_revisao`, sai do efeito financeiro e é listado em `meta.json`. Arquivos e termos novos não reabrem o grupo (testes em `coletor/test_repeticoes.py`). (3) CSV com `repeticao_soma`. (4) Coleta: nova medida `concluidos_por_minuto` | — |
| 2026-12-05 | **Coleta piloto de detalhes** ([execução 47458185356](https://github.com/Fernandosr85/fiscaliza-sp/actions/runs/47458185356), manual e única, autorizada pelo responsável; agendamento desligado). Etapa do PNCP 200 min (atualização dos últimos 45 dias ≈ 38 min, detalhes 162 min); cruzamento com o SOF 25,5 min; barreira de privacidade 34 s na coleta e 20 s na publicação. Detalhes: 1.440 registros, todos concluídos (0 falhas finais), 8,9 por minuto com 4 linhas de execução; 5.771 requisições, com 11 tentativas repetidas (9 de rede, 1 erro 429, 1 erro 502) e nenhum 504; 1.097 registros com arquivos (1.292 arquivos) e 274 com termos (743 termos); 0 registros com número, valor, vigência, fornecedor ou objeto alterados. Ordem: os 14 registros dos 7 pares e depois 1.426 contratos vigentes. Retomada: a fila caiu de 23.618 para 22.178 (exatamente os 1.440 concluídos); a próxima execução começa pelos 604 vigentes restantes. Base: 24.702 registros (1 novo), 0 janelas pendentes, todos atribuídos pela tabela de unidades, 0 unidades sem regra, pagamentos exibidos 0 | `data/meta.json` (`detalhes_execucao`) |
| 2026-12-05 | **Base reconstruída com as publicações vinculadas** (sem nova coleta, a partir da base gravada pela execução piloto). Conferido: 24.702 registros na mesma ordem, cabeçalho igual, nenhum campo alterado além de `repeticao`, 14 registros marcados, 2 fora da soma, redução de exatamente R$ 1.663.743,60, nenhum grupo em revisão (os campos de decisão dos 14 registros não mudaram depois dos detalhes), 0 candidatos sem revisão, `detalhes_execucao` mantido; barreira de privacidade sem achados; `coletor/pagamentos.py` com o mesmo SHA-256 (`7f961c36…`). Filtros isolados conferidos no navegador: as duas publicações juntas somam R$ 1,66 mi uma vez; só a cópia soma R$ 0,00 com o aviso e o link da referência | `data/meta.json` (`publicacoes_repetidas`) |
| 2026-12-05 | **Segundo piloto de detalhes: só detalhes, 8 linhas de execução** ([execução 47509934031](https://github.com/Fernandosr85/fiscaliza-sp/actions/runs/47509934031), manual, autorizada pelo responsável). Resultado negativo: o PNCP respondeu 429 (muitas requisições) a 23.475 tentativas; em 240 min, só 6 registros foram detalhados e 7.823 falharam depois das três tentativas (46.990 requisições, 3,3 por segundo, contra 0,6 no primeiro piloto, que teve um único 429 com 4 linhas). Nada se perdeu: os registros que falharam continuam na fila (22.178 → 22.172), período, janelas pendentes e data da base ficaram iguais, nenhum campo principal mudou, nenhum grupo de publicações repetidas foi reaberto, barreira de privacidade sem achados, pagamentos exibidos 0, `coletor/pagamentos.py` com o mesmo SHA-256. Defeito revelado: o disjuntor de cada cliente (4 falhas seguidas) nunca disparou, porque algumas chamadas ainda passavam, e as repetições a cada 3 e 6 s mantiveram a pressão por 4 horas. Correção: pausa comum a todas as linhas a cada 429 (30 s, dobrando até 5 min, ou o tempo pedido pelo PNCP) e parada da etapa quando 40 dos últimos 50 registros falham, com testes. Recomendação: no máximo 4 linhas | `data/meta.json` (`detalhes_execucao`) |
| — | Revisão das 13 linhas sem documento e das 200 notas de empenho de D e R; depois, abertura das respostas e cálculo dos critérios A2 (D) e A3 (R): *pendente* | — |

---

## 7. Limitações conhecidas

- **Revisor único.** Sem segundo revisor, não há medida de concordância. Recomendado: revisão dupla de 30 contratos de R, com kappa de Cohen.
- **Cegueira depende de disciplina.** Se a mesma pessoa for revisora e guardiã do arquivo de respostas, a cegueira depende de ela não abri-lo. Quando o cruzamento rodar na base completa, o status (sem valores) também aparecerá em `data/contratos.json`.
- **Verdade de referência imperfeita.** Contratos sem documento podem ficar `indeterminado`; são contados à parte, limitados por A1 e incluídos na análise de sensibilidade.
- **Critério deliberadamente conservador.** Exigir zero erro em R e D pode reprovar uma classe cuja taxa real de erro esteja abaixo de 1%; o projeto aceita esse custo para evitar atribuições públicas erradas.
- **Falsos "não encontrado".** Não são medidos com precisão: o revisor vê apenas os candidatos devolvidos pela chave.
- **Momento da consulta.** O SOF muda com o tempo; as datas ficam nos resumos públicos.
- **Alcance das estimativas.** Valem para contratos elegíveis dos 11 órgãos monitorados.
- **Órgão por palavras.** A compatibilidade de órgão é heurística (hipótese H5) e não separa uma subprefeitura de outra, porque a palavra "subprefeitura" conta como coincidência (registrado em 2026-12-04).
- **Guarda de publicação.** A quarentena só compara atribuições que estavam exibidas; enquanto a exibição estiver suspensa, a próxima aprovação parte de resultados novos. O monitoramento por amostragem contínua e o alarme de fontes ainda não existem; o arquivo de provas existe para a amostra F.
- **Termos fora do PNCP.** Contratos registrados pelo Contratos.gov.br podem ter no PNCP só documentos da compra; a leitura do termo depende do Contratos.gov.br ou do SEI.
- **Pouco material para aditamentos.** Só 25 contratos elegíveis tinham termos coletados.
- **Notas de empenho sem pagamentos.** Mais da metade da base (sobretudo a Saúde) não terá valores do SOF até que a hipótese H9 seja resolvida.
- **Alcance da barreira.** Ela não detecta nomes de pessoas (P5) nem endereços sem as expressões introdutórias; telefone fixo é só alerta.
- **Cópias de terceiros.** Clones, downloads, feeds e caches externos não são apagados pela reescrita do histórico.
