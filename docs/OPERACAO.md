# Operação

Guia para quem mantém o Fiscaliza SP ou quer publicar uma cópia.

## Arquitetura

```
PNCP (API oficial) ──► coletor/collect.py ──► data/*.json, *.csv, *.xml ──► site estático (GitHub Pages)
         ▲                 (GitHub Actions)
```

- **Fonte:** [Portal Nacional de Contratações Públicas](https://pncp.gov.br), onde os órgãos publicam seus contratos por exigência da Lei 14.133/2021. Sem chave de API.
- **Órgãos:** a lista fica em [`coletor/orgaos.json`](../coletor/orgaos.json). Quando `--descobrir-dias` é maior que zero, o coletor também varre as publicações nacionais recentes e adiciona órgãos do **Executivo municipal de São Paulo** (esfera municipal, poder Executivo, IBGE 3550308) que ainda não estejam na lista.
- **Atualização incremental:** o coletor reconsulta os últimos 45 dias de publicações, mescla com a base existente pelo identificador PNCP e busca aditivos, documentos e a modalidade da licitação de contratos novos ou alterados (até 1.500 por execução; o restante fica para as execuções seguintes). Órgãos sem contratos na base recebem a carga completa desde 2021.
- **Resistente a instabilidade:** cada execução para após 200 minutos, salva o que coletou e registra as janelas pendentes, repetidas na execução seguinte; se o PNCP estiver fora do ar, a base é mantida e o site avisa que a atualização ficou incompleta.
- **Na primeira execução** (base ainda de amostra), o coletor faz a carga completa desde 2021.
- **Site:** HTML, CSS e JavaScript puros, sem dependências, sem rastreadores e sem custos.

> **Situação atual:** o agendamento automático da coleta está pausado desde 02/12/2026 (ver [`VALIDACAO.md`](../VALIDACAO.md)). Rode a coleta manualmente em **Actions → Coletar dados e publicar site → Run workflow**.

## Coleta manual

O workflow `Coletar dados e publicar site` aceita, ao rodar manualmente:

| Entrada | Padrão | Para quê |
| --- | --- | --- |
| `inicio` | vazio | data inicial (AAAA-MM-DD) para recoletar um período; vazio = atualização incremental |
| `max_detalhes` | 1500 | quantos contratos têm aditivos e documentos buscados nesta execução |
| `descobrir_dias` | 2 | dias de publicações nacionais varridos em busca de órgãos novos (0 = não descobrir) |
| `janela_dias` | 90 | tamanho das janelas de publicação consultadas; janelas maiores fazem menos consultas |
| `timeout` | 30 | tempo máximo de cada requisição ao PNCP, em segundos |
| `paralelo` | 1 | órgãos consultados ao mesmo tempo; ajuda quando o PNCP responde devagar |

Um envio de código durante a coleta não a cancela: a publicação seguinte espera a coleta terminar.

## Outros workflows

| Workflow | O que faz |
| --- | --- |
| `Descobrir órgãos municipais no PNCP (diagnóstico)` | lista os CNPJs do Executivo municipal que publicam compras no PNCP e conta os contratos de cada um; grava só `diagnostico/orgaos_descoberta.json` |
| `Montar amostras de validação (PNCP × SOF)`, `Ler documentos da amostra (revisão documental)`, `Arquivo de provas da validação`, `Testar API SOF (pagamentos)` | apoio à validação do cruzamento com o SOF (ver [`VALIDACAO.md`](../VALIDACAO.md)) |
| `Testar fontes da etapa 3 (GeoSampa e Obras Abertas)`, `Preparar indicador por subprefeitura (etapa 3)` | preparação da etapa 3, bloqueada até o fechamento dos itens críticos |

## Publicar uma cópia

1. Envie este repositório para o GitHub (já feito, se você está lendo isto lá).
2. Em **Settings → Pages → Build and deployment → Source**, escolha **GitHub Actions**.
3. Em **Actions → Coletar dados e publicar site → Run workflow**, rode manualmente uma vez. A primeira coleta completa pode levar de 30 a 90 minutos.
4. O site fica em `https://<seu-usuário>.github.io/fiscaliza-sp/`. Para atualizações automáticas, restaure o agendamento comentado em `.github/workflows/site.yml`.

Se o push dos dados falhar por permissão, vá em **Settings → Actions → General → Workflow permissions** e marque **Read and write permissions**.

## Rodar no computador

```bash
python coletor/collect.py --amostra              # base de demonstração (4 contratos reais)
python coletor/collect.py --inicio 2026-11-01    # coleta real de um período
python coletor/collect.py                        # atualização incremental (últimos 45 dias)
python -m http.server 8000                       # abra http://localhost:8000
python -m unittest discover -s coletor -v        # testes
```

Python 3.10+, apenas biblioteca padrão. Abrir o `index.html` direto do disco não funciona porque o navegador bloqueia a leitura dos dados; use o servidor local.

## Chaves do SOF

Cadastre-se no portal de APIs da Prefeitura, inscreva a aplicação na API **SOF v4**, gere as chaves de produção e crie os segredos `SOF_CONSUMER_KEY` e `SOF_CONSUMER_SECRET` no repositório. Sem as chaves, o passo do SOF é ignorado.

## Alertas no Telegram (opcional)

A cada coleta, o workflow pode publicar num canal do Telegram os contratos e termos aditivos novos (até 15 mensagens por execução; o restante vira um resumo com link para a página Novidades).

1. No Telegram, fale com **@BotFather**, envie `/newbot` e guarde o token.
2. Crie um canal (por exemplo, "Fiscaliza SP") e adicione o robô como **administrador** com permissão para publicar.
3. Descubra o identificador do canal: para canal público, use `@nome_do_canal`.
4. No GitHub: **Settings → Secrets and variables → Actions → New repository secret**, crie `TELEGRAM_BOT_TOKEN` (o token) e `TELEGRAM_CHAT_ID` (o identificador do canal).

Sem esses segredos, o passo é ignorado. Para ver as mensagens sem enviar: `python coletor/notify.py --antes antigo.json --depois data/contratos.json --simular`.

## Dados abertos

| Arquivo | Conteúdo |
| --- | --- |
| [`data/contratos.json`](../data/contratos.json) | Base completa, com aditivos e documentos |
| [`data/contratos.csv`](../data/contratos.csv) | Planilha (separador `;`, UTF-8 com BOM) |
| [`data/novos.xml`](../data/novos.xml) | RSS dos 50 contratos publicados mais recentemente |
| [`data/aditivos.xml`](../data/aditivos.xml) | RSS dos 50 termos aditivos e apostilamentos mais recentes |
| `data/rss/<CNPJ>.xml` | RSS de cada órgão (pelo órgão atribuído; todo órgão acompanhado tem um feed, mesmo vazio) |
| [`data/meta.json`](../data/meta.json) | Resumo da última coleta, pendências e avisos |

## Privacidade (detalhes técnicos)

- Fornecedores pessoas físicas: nome e CPF nunca são republicados.
- Números de CPF são removidos de **todos** os textos publicados (nomes de MEI do tipo "NOME 12345678900", descrições de objeto, termos aditivos, títulos de documentos), no coletor e novamente no navegador. Nomes de empresas e CNPJs são mantidos.
- **Barreira de publicação independente:** [`coletor/privacy_gate.py`](../coletor/privacy_gate.py) não reutiliza o código do coletor. Ela varre todos os arquivos que seriam publicados (dados, diagnósticos, resumo da validação, documentação e o site montado) e interrompe o commit e a publicação se encontrar: CPF em qualquer formato (inclusive inválido, incompleto ou parcialmente mascarado), RG e outros documentos pessoais, e-mail de provedor pessoal, celular, dados bancários ou PIX, ou endereço introduzido por "residente e domiciliado". Telefone fixo gera só alerta. O relatório nunca mostra o dado encontrado, só o formato (dígitos como `#`, letras como `x`).
- Pedidos do SP 156 só são usados de forma agregada; endereços individuais não são publicados.
- **Validação:** planilhas de revisão (que contêm candidatos do SOF com valores), respostas do algoritmo e vereditos não ficam no repositório público; o repositório guarda só o protocolo, as sementes, os hashes de compromisso e, nas rodadas novas, um pacote cifrado. Detalhes em [`VALIDACAO.md`](../VALIDACAO.md).
- Pedidos de remoção ou correção: [issues](https://github.com/Fernandosr85/fiscaliza-sp/issues).

## Unidades compradoras sem regra

O `meta.json` lista em `unidades_sem_regra` as unidades compradoras que ainda não estão em [`coletor/unidades.json`](../coletor/unidades.json); os registros delas ficam com o CNPJ da publicação (`atribuicao: cnpj`). Para incluir uma unidade: confira no PNCP a que órgão ela pertence, acrescente a entrada com o nome normalizado (veja `coletor/atribuicao.normalize_unit`) e o CNPJ de um órgão de `coletor/orgaos.json`, e rode os testes. Unidades que não se ligam a um único órgão recebem `"orgao": null`. Nunca use correspondência aproximada.

## Coleta de detalhes

Os detalhes (aditivos, documentos, modalidade) seguem a fila descrita em [`METODOLOGIA.md`](METODOLOGIA.md). Para colocar registros na frente, liste os ids em `coletor/detalhes_prioritarios.json`. Numa execução manual, `max_detalhes` limita quantos registros entram na fila e `paralelo` vale também para os detalhes (cada linha de execução tem seu próprio cliente e todas respeitam o mesmo limite de tempo). **Limite de requisições do PNCP:** em 05/12/2026, com 8 linhas de execução, o PNCP respondeu 429 (muitas requisições) a quase tudo; com 4, em 04/12, houve um único 429 em 5.771 requisições. Desde então, um 429 faz todas as linhas pararem juntas por 30 s (o dobro a cada 429 seguido, até 5 min, ou o tempo pedido pelo PNCP), e a etapa de detalhes termina sozinha quando 40 dos últimos 50 registros falham (`parada` em `detalhes_execucao`, com `pausas_429` e `segundos_em_pausa`). Use no máximo 4 linhas de execução.

Para trabalhar só a fila, dispare a coleta manual com `somente_detalhes = sim`: a execução não consulta publicações novas nem o SOF, usa até 240 minutos nos detalhes e mantém o período, as janelas pendentes e a data da base ("Base atualizada em"), porque a cobertura de publicações não muda. O resultado de cada execução fica em `meta.json`, chave `detalhes_execucao` (com `modo: somente_detalhes` nesse caso): `processados`, `com_sucesso`, `falhas`, `interrompidos`, `nao_processados`, `por_minuto`, `requisicoes`, `erros_por_tipo` (tentativas que falharam, incluindo as repetidas, e `falha_final` quando as três tentativas falharam), `com_arquivos`, `arquivos`, `com_termos`, `termos`, `registro_alterado` e `por_prioridade`.
