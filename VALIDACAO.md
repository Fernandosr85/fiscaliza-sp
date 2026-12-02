# Ledger de validação

Registro público das correções, hipóteses, evidências, testes, limitações e critérios de aprovação do Fiscaliza SP. Cada entrada aponta para algo que pode ser conferido: um commit, uma execução do GitHub Actions, um arquivo ou um teste.

**Regra geral: implementado não é validado.** Uma regra só é usada para publicar uma conclusão depois de passar pelos critérios de aprovação descritos aqui. Enquanto houver item crítico aberto (seção 1), o projeto **não avança** para indicadores investigativos (etapa 3) nem para inteligência artificial (etapa 4).

Situações possíveis de um item: `aberto` → `implementado` (código no repositório, testes automáticos passando) → `validado` (critério de aprovação cumprido, com evidência registrada) → `fechado`.

---

## 1. Itens críticos

| ID | Item | Situação | Evidência | Critério de fechamento |
| --- | --- | --- | --- | --- |
| P1 | CPF nos dados publicados atualmente | implementado | Barreira independente (`coletor/privacy_gate.py`) com resultado de 0 achados na base atual; ela roda nos testes, antes do commit da coleta e antes da publicação do site | P2 e P3 fechados; barreira ativa em todos os workflows que gravam no repositório |
| P2 | CPF no histórico do Git | aberto | Varredura de todos os objetos do histórico, em 2026-12-02 (seção 4.3): 3.309 achados em 10 versões de 4 arquivos, presentes em 10 dos 15 commits. A reescrita de teste, numa cópia local sem push, deixou 0 achados (seção 4.5) | Histórico reescrito, nova varredura com 0 achados, pedido de limpeza de cache aberto no Suporte do GitHub. **Force push só depois da aprovação do escopo pelo responsável.** |
| P3 | Cópias fora do Git: artefatos do Pages, feeds RSS em leitores, caches | aberto | Até 8 artefatos `github-pages` com dados anteriores à correção; expiram até 2026-12-03 (seção 4.3) | Artefatos expirados ou apagados; execuções que apontam para commits antigos tratadas (seção 4.3) |
| P4 | Coletas rodando com código anterior às correções | fechado | Agendamento pausado no commit `[commit anterior à limpeza]`. A execução [46895180176](https://github.com/Fernandosr85/fiscaliza-sp/actions/runs/46895180176) (etapa 3, construída sobre `[commit anterior à limpeza]`) foi cancelada em 2026-12-02 durante a consulta, e o passo de gravação foi pulado. Depois disso, `origin/main` não recebeu nenhum commit dessa execução | — |
| P5 | Nome de pessoa física fornecedora no texto livre (objeto, termos) | aberto | O campo `fornecedor` omite pessoas físicas desde a primeira coleta (650 registros com o marcador). A barreira só detecta CPF, não nomes | Medir na revisão das amostras (coluna `observacao`); decidir uma regra e registrá-la aqui |
| P6 | Outros dados pessoais em texto livre (e-mail, telefone, endereço residencial) | aberto | Não coberto pela barreira | Medir na revisão das amostras; ampliar a barreira, se necessário |
| I1 | Identidade contratual PNCP × SOF (regra) | implementado | Cruzamento v3 (seção 3.1); testes em `coletor/test_pagamentos.py`, incluindo o contraexemplo da auditoria | Critérios A1 e A2 (seção 5) cumpridos para cada classe exibida |
| I2 | Exibição de valores do SOF | implementado | `coletor/politica_sof.json` começa vazio; valores de classes não aprovadas são retirados também dos dados abertos (testes `test_unapproved_status_is_classified_but_amounts_are_withheld` e `test_repository_policy_starts_empty_until_validation`) | Só muda por commit que cite a entrada de aprovação na seção 6 |
| I3 | Validação por amostragem | aberto | Amostras R (300) e D (100) sorteadas em 2026-12-02 (seção 6); revisão manual pendente | Amostras sorteadas, revisadas e com métricas registradas na seção 6 |

Itens críticos que bloqueiam as etapas 3 e 4: P1, P2, P3, I1, I2, I3. Os itens P5 e P6 precisam ser medidos antes de qualquer divulgação ampla.

---

## 2. Registro de correções

| Data | Commit | Correção | Motivo |
| --- | --- | --- | --- |
| 2026-12-01 | `[commit anterior à limpeza]` | Janelas que falham são divididas e repetidas; órgãos vazios são recarregados | Um erro HTTP 500 numa janela descartava o CNPJ inteiro do Município |
| 2026-12-01 | `[commit anterior à limpeza]` | Orçamento de tempo, disjuntor e novas tentativas mais baratas | Uma execução bateu o limite de 5 h e perdeu tudo |
| 2026-12-02 | `[commit anterior à limpeza]` | Saída controlada quando o PNCP cai, aviso no site; vocabulário de emergência separado de dispensa/inexigibilidade | Falha agendada durante indisponibilidade do PNCP; busca misturava conceitos |
| 2026-12-02 | `[commit anterior à limpeza]` | Primeiro cruzamento com o SOF (v1) | **Defeito encontrado na auditoria:** somava registros e aceitava correspondência única por valor. Nunca publicou valores (seção 4.4) |
| 2026-12-02 | `[commit anterior à limpeza]` | Remoção de CPF (nomes de MEI e descrições), cruzamento v2, aumento de valor calculado só por termos aditivos, sem enquadramento no limite de 25% | Primeira auditoria externa |
| 2026-12-02 | `[commit anterior à limpeza]` | Coleta pausada; barreira de privacidade independente; varredura de CPFs sem rótulo, parcialmente mascarados e com rótulo "C.P.F."; dados regenerados | Segunda auditoria externa |
| 2026-12-02 | `[commit anterior à limpeza]` (mensagem de commit incompleta: "Ledger: fill in commit id") | Barreira: IDs de recursos do GitHub (execuções, jobs, artefatos) ficam isentos só quando o mesmo número aparece na URL correspondente; `README.md` e `VALIDACAO.md` passam a ser varridos; amostras registram o SHA-256 do código do cruzamento | Falso positivo: o ID de uma execução do Actions citada neste ledger (seção 1, item P4) passa no dígito verificador de CPF |
| 2026-12-02 | `[commit anterior à limpeza]` | Cruzamento v3 (o número do contrato decide; o valor nunca supera número contraditório); política de exibição vazia até a validação; ferramentas de amostragem e métricas | Segunda auditoria externa |

---

## 3. Regras vigentes

### 3.1 Cruzamento PNCP × SOF (versão 3)

**Chave de busca:** ano do contrato + número do processo, só com dígitos + CNPJ. Ela devolve **candidatos**.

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

**Exibição:** apenas as classes listadas em `coletor/politica_sof.json`. Hoje a lista está vazia.

### 3.2 Privacidade

- Fornecedor pessoa física: nome e CPF omitidos no coletor e no navegador.
- CPF em texto livre: removido no coletor (`scrub_cpf`, `scrub_name`), no gravador (`write_outputs` sanitiza todos os registros) e no navegador.
- Barreira independente: ela não importa o coletor e varre dados, diagnósticos, validação e o site montado. Detecta:
  - CPF com dígito verificador válido, em qualquer formatação, inclusive com dígitos Unicode e espaços especiais;
  - rótulos "CPF" seguidos de número.

  Bloqueia (código de saída 1) e mascara os dígitos no relatório.

---

## 4. Hipóteses e evidências

### 4.1 Hipóteses a testar na validação

| ID | Hipótese | Como testar |
| --- | --- | --- |
| H1 | A chave processo + CNPJ + ano encontra o registro correto entre os candidatos | Amostra R: taxa de `perdeu` (seção 5.4) |
| H2 | O `numOriginalContrato` do SOF corresponde ao número do contrato no PNCP | Amostra R, classes `forte` e `forte_ressalva`; amostra D, `conflito` |
| H3 | Diferenças de valor principal se explicam por reajuste, aditamento ou registro desatualizado | Amostra D, estrato `divergencia_valor` |
| H4 | Registros com empenho totalmente anulado são sobras de recadastramento | Amostra D, estrato `multiplos_registros` |
| H5 | A comparação de órgão por palavras não gera incompatibilidades falsas | Casos `conflito`/`inconclusivo` cujo verdadeiro registro tenha sido rejeitado só pelo órgão |
| H6 | A remoção de CPF não apaga CNPJ, número de processo SEI, valores nem datas | `coletor/test_privacy_gate.py` (implementado e passando) |

### 4.2 Evidência anterior à amostragem

- Diagnóstico SOF ([execução 46883420276](https://github.com/Fernandosr85/fiscaliza-sp/actions/runs/46883420276), `diagnostico/sof.json`): 6 contratos de 6 órgãos, todos localizados, com valor principal igual ao do PNCP.
- **Isso não estima a taxa de erro.** Com 0 erros em 6 casos, o limite superior de 95% da taxa de erro é 1 − 0,05^(1/6) ≈ 39,3%. Para que esse limite fique abaixo de 2% sem nenhum erro, são precisos ao menos 149 casos.

### 4.3 Levantamento para a limpeza do histórico (2026-12-02, antes da reescrita)

| Item | Resultado |
| --- | --- |
| Branches | só `main` |
| Tags e releases | nenhuma |
| Pull requests (`refs/pull/*`) | nenhum |
| Forks | 0 |
| Commits | 15. Com achados: `[commit anterior à limpeza]`, `[commit anterior à limpeza]`, `[commit anterior à limpeza]`, `[commit anterior à limpeza]`, `[commit anterior à limpeza]`, `[commit anterior à limpeza]`, `[commit anterior à limpeza]`, `[commit anterior à limpeza]`, `[commit anterior à limpeza]`, `[commit anterior à limpeza]`. Limpos: `[commit anterior à limpeza]`, `[commit anterior à limpeza]`, `[commit anterior à limpeza]`, `[commit anterior à limpeza]`, `[commit anterior à limpeza]` |
| Arquivos com achados | `data/contratos.json`, `data/contratos.csv`, `data/novos.xml`, `data/rss/46392114000125.xml` (Secretaria de Educação) |
| Achados | 3.309 em 10 versões de arquivo: 2.857 CPFs válidos e 452 rótulos "CPF" seguidos de número. A contagem repete o mesmo dado em arquivos (JSON, CSV, RSS) e versões diferentes; na última versão afetada (`[commit anterior à limpeza]`) eram 125 ocorrências |
| Diagnósticos e amostra inicial | `diagnostico/*` e `coletor/amostra_pncp.json`: 0 achados em todas as versões |
| Nomes de pessoas físicas no campo fornecedor | omitidos desde a primeira coleta |
| Logs do Actions | o coletor imprime só identificadores, CNPJ de órgãos e mensagens de erro |
| Artefatos `github-pages` | até 8 com dados anteriores à correção (execuções de `[commit anterior à limpeza]` a `[commit anterior à limpeza]`); expiram até 2026-12-03 |
| Site no ar | deploy de `[commit anterior à limpeza]`, verificado pela barreira no passo de publicação |
| Telegram | nenhuma mensagem enviada (nenhuma coleta rodou depois que o envio foi adicionado) |

### 4.5 Reescrita de teste (2026-12-02, cópia local, push desativado)

- **Comando:** `git filter-repo --sensitive-data-removal --invert-paths --path data/` (git-filter-repo 2.47.0), seguido de um commit que devolve `data/` exatamente como publicado em `[commit anterior à limpeza]`.
- **Árvore final idêntica à atual** (`67e8855…`): o conteúdo do repositório não muda, só o histórico.
- **Histórico reescrito:**
  - 17 commits; o commit só de dados `[commit anterior à limpeza]` ficou vazio e foi removido;
  - primeiro commit alterado: `[commit anterior à limpeza]`;
  - todos os identificadores de commit mudam;
  - `[commit anterior à limpeza]`, `[commit anterior à limpeza]` e `[commit anterior à limpeza]` ficam ausentes.
- **Verificação:** varredura de todos os objetos com 0 CPFs, depois da correção do falso positivo acima; testes passando.

### 4.4 Valores do SOF já publicados

Nenhum. Todas as versões de `data/contratos.json` no histórico foram verificadas em 2026-12-02 e todas têm 0 registros com campo `sof`. O cruzamento v1, com defeito, nunca chegou a gravar dados.

---

## 5. Protocolo de validação do cruzamento PNCP × SOF

### 5.1 Congelamento

A revisão vale para a versão 3 do cruzamento, identificada em `validacao/amostras.json` pelo commit e pelo SHA-256 de `pagamentos.py`, `collect.py` e `politica_sof.json`. O hash continua verificável depois de uma reescrita do histórico, que muda os identificadores dos commits. Qualquer mudança nas regras de classificação invalida a aprovação das classes afetadas, que precisam de um novo sorteio, com nova semente.

### 5.2 Amostra representativa (R)

- **População:** contratos elegíveis da base, isto é, com CNPJ do fornecedor e número de processo com pelo menos 10 dígitos. Em 2026-12-02 eram 19.629 elegíveis, de 20.330 contratos, em 11 órgãos.
- **Tamanho:** 300.
- **Estratificação por órgão:** alocação proporcional, com no mínimo 10 por órgão, ou todos os contratos de órgãos menores que isso. Cada contrato recebe o peso N_h / n_h, para estimativas da população.
- **Sorteio determinístico:** ordenação por SHA-256 de `semente|id`. A semente é pública e é registrada aqui antes da execução, de modo que qualquer pessoa pode refazer o sorteio.
- **Uso:** estimar precisão, cobertura e taxas da população.

### 5.3 Amostra de casos difíceis (D)

100 contratos fora da amostra R, escolhidos por serem difíceis:

| Estrato | Cota | Definição |
| --- | --- | --- |
| `multiplos_registros` | 30 | Mais de um registro no SOF para a chave |
| `antigo` | 20 | Assinado antes de 2024. A base não tem contratos anteriores a 2023 |
| `aditamento` | 20 | Termo aditivo no PNCP, ou aditamento/reajuste registrado no SOF. Só 25 contratos elegíveis tinham termos coletados em 2026-12-02 |
| `divergencia_valor` | 20 | Mesmo número com valor diferente, ou candidato único com valor diferente |
| `outras_ambiguidades` | 10 | Classes `ambiguo`, `conflito`, `inconclusivo` ou `provavel` |

- **Uso:** só análise de erros. **Nunca entra nas estimativas de R**, e as métricas das duas amostras são calculadas e relatadas separadamente.
- **Cotas não preenchidas:** ficam registradas em `amostras.json` (`faltaram`), sem preenchimento artificial.

### 5.4 Revisão manual

Planilhas: `validacao/revisao_representativa.csv` e `validacao/revisao_dificil.csv`.

**Revisão cega:** as planilhas listam os candidatos do SOF, mas não indicam qual deles o algoritmo escolheu. Essa informação fica em `resultado_algoritmo.json`, que o revisor não deve abrir antes de terminar.

Para cada contrato, conferir o contrato no PNCP (termo de contrato, publicações e, se necessário, o processo SEI) e preencher as colunas:

| Coluna | Como preencher |
| --- | --- |
| `codigo_sof_correto` | O `cod` do candidato que de fato é este contrato; `nenhum` se nenhum candidato listado é; ou `indeterminado` se os documentos não permitem decidir |
| `evidencia_url`, `evidencia_descricao` | Documento usado e o que ele mostra (número, valor, objeto) |
| `revisor`, `data_revisao` | Quem revisou e quando |
| `observacao` | Qualquer dado pessoal em texto livre (P5, P6), divergências e explicações |

Ao rodar de novo, o script recusa sobrescrever planilhas que já tenham vereditos.

### 5.5 Métricas (`coletor/validacao_metricas.py`)

Calculadas separadamente para R e D:

- **Precisão por classe** = corretos / (corretos + errados).
- **Atribuição errada**, com limite superior unilateral de 95% (Clopper-Pearson exato).
- **Cobertura:** proporção de contratos com registro escolhido; em R também ponderada pelos pesos.
- **Taxas de situação:** `ambiguo`, `nao_encontrado`, `conflito` e `inconclusivo`.
- **Divergência financeira:** entre as atribuições corretas, quantas têm valor principal fora da tolerância.
- **Correspondências perdidas:** o algoritmo não escolheu registro, mas o revisor identificou um.
- **D:** contagem por estrato.

### 5.6 Critérios de aprovação

Uma classe (`forte`, `forte_ressalva` ou `provavel`) só pode entrar em `politica_sof.json` se cumprir:

- **A1 (amostra R):**
  - o limite superior de 95% da atribuição errada na classe é de no máximo 2%. Com 0 erros, isso exige pelo menos 149 casos decididos; com 1 erro, cerca de 236;
  - no máximo 10% dos casos da classe ficaram `indeterminado`;
  - nenhum caso pendente.
- **A2 (amostra D):** nenhuma atribuição errada na classe. Cada erro encontrado em D leva a uma correção da regra, que invalida a versão (5.1).
- **A3 (geral):** os itens de privacidade P1 a P3 estão fechados antes de qualquer valor ir ao ar.

Se uma classe tiver menos casos em R do que o A1 exige (provável para `forte_ressalva` e `provavel`), ela segue sem exibição até uma **amostra de extensão** só daquela classe, sorteada com outra semente e relatada à parte.

O script informa se os critérios foram cumpridos, mas **não altera a política**. A aprovação é um commit humano que cita a entrada correspondente na seção 6.

### 5.7 Como rodar

1. Registrar a semente na seção 6.
2. No GitHub, abra **Actions → Montar amostras de validação (PNCP × SOF) → Run workflow** e informe a semente. O workflow usa os segredos do SOF, passa pela barreira de privacidade e grava os arquivos em `validacao/`.
3. Revisar as planilhas, conforme 5.4.
4. Rodar `python coletor/validacao_metricas.py` e registrar o resultado na seção 6.

---

## 6. Execuções e decisões

| Data | Evento | Evidência |
| --- | --- | --- |
| 2026-12-02 | Primeira auditoria externa recebida; correções em `[commit anterior à limpeza]` | seção 2 |
| 2026-12-02 | Segunda auditoria externa: limpeza do histórico autorizada **somente na preparação** (force push depende da aprovação do escopo); pausa das coletas com código antigo; barreira independente; revisão do cruzamento; amostras de 300 + 100; este ledger; bloqueio das etapas 3 e 4 | — |
| 2026-12-02 | Coleta agendada pausada; barreira de privacidade adicionada | `[commit anterior à limpeza]` |
| 2026-12-02 | Execução da etapa 3 com código antigo cancelada antes de gravar | [46895180176](https://github.com/Fernandosr85/fiscaliza-sp/actions/runs/46895180176) |
| 2026-12-02 | Cruzamento v3 e política de exibição vazia | `[commit anterior à limpeza]` |
| 2026-12-02 | Varredura do histórico e reescrita de teste (seções 4.3 e 4.5). **Nada foi enviado ao GitHub**; o escopo foi apresentado ao responsável para aprovação | — |
| 2026-12-02 | Semente das amostras R e D registrada antes do sorteio: `fiscaliza-sp-validacao-v3-1` | — |
| 2026-12-02 | Amostras sorteadas: R com 300/300 contratos, todos consultados; D com 100/100, todas as cotas preenchidas após examinar 1.586 contratos; 1.886 consultas ao SOF, 0 erros. Situações em R: `forte` 121, `provavel` 96, `inconclusivo` 35, `nao_encontrado` 32, `conflito` 13, `forte_ressalva` 3, `ambiguo` 0. Proporção ponderada de `forte` na população: 39,5% | [execução do sorteio](https://github.com/Fernandosr85/fiscaliza-sp/actions/runs/46905677095), `validacao/amostras.json` |
| 2026-12-02 | **Consequência para A1:** com 121 casos `forte` em R, nem uma revisão sem erros aprova a classe (limite superior de 95% ≈ 2,4% > 2%). Pela seção 5.6, `forte` precisará de uma amostra de extensão com pelo menos 28 casos adicionais sem erro, ou cerca de 115 se houver um erro. `forte_ressalva` (3) e `provavel` (96) seguem a mesma regra. Observação: 32% de R ficou em `provavel`, isto é, o SOF muitas vezes não traz o número do contrato | — |
| — | Revisão manual das planilhas: *pendente* | — |

---

## 7. Limitações conhecidas

- **Revisor único.** Sem segundo revisor, não há medida de concordância. Recomendado: revisão dupla de 30 contratos de R, com kappa de Cohen.
- **Cegueira parcial.** O status do algoritmo também aparece em `data/contratos.json`; a cegueira depende de o revisor não consultá-lo.
- **Verdade de referência imperfeita.** Contratos sem documento anexado podem ficar `indeterminado`. Eles são contados à parte e limitados pelo critério A1.
- **Falsos "não encontrado".** Não são medidos com precisão: o revisor vê apenas os candidatos devolvidos pela chave, não o SOF inteiro.
- **Momento da consulta.** O SOF muda com o tempo; a data da consulta fica em `amostras.json`.
- **Alcance das estimativas.** Valem para contratos elegíveis dos 11 órgãos monitorados, não para outros órgãos nem para fornecedores pessoas físicas.
- **Órgão por palavras.** A compatibilidade de órgão é heurística (palavras em comum) e é testada pela hipótese H5.
- **Pouco material para aditamentos.** Só 25 contratos elegíveis tinham termos coletados; o estrato depende também dos aditamentos registrados no SOF.
- **Alcance da barreira.** Ela detecta CPF; não detecta nomes, e-mails, telefones nem endereços (P5, P6).
- **Cópias de terceiros.** Clones e cópias feitos por terceiros enquanto os dados antigos estiveram públicos não podem ser apagados pela reescrita do histórico.
