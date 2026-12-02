# Fiscaliza SP

**Buscador independente e apartidário dos contratos da Prefeitura de São Paulo.**

🔎 **Site:** https://fernandosr85.github.io/fiscaliza-sp/

O cidadão pesquisa por número do contrato, CNPJ ou nome da empresa, finalidade ("enchentes", "asfalto", "merenda") ou órgão, sem precisar conhecer a estrutura administrativa da Prefeitura. Cada contrato tem uma página própria, com link permanente para compartilhar no WhatsApp e nas redes sociais, e com link para o documento oficial.

> O projeto é apartidário, independente, verificável e fundamentado em documentos públicos. A finalidade é dar publicidade aos contratos e facilitar a fiscalização pela sociedade, independentemente de quem esteja governando.

## O que já funciona

| Funcionalidade | Situação |
| --- | --- |
| Busca por número do contrato ou processo | ✅ |
| Busca por CNPJ (completo ou raiz) e nome da empresa | ✅ |
| Busca por objeto, motivo ou finalidade, com termos relacionados | ✅ |
| Busca por órgão, subprefeitura ou local (quando citado no texto) | ✅ |
| Filtros: vigência, órgão e ano; ordenação por valor, data e vencimento | ✅ |
| Página individual do contrato com link permanente | ✅ |
| Valor inicial, valor atualizado e variação por aditivos | ✅ |
| Termos aditivos, documentos oficiais e licitação de origem | ✅ |
| Compartilhar pelo WhatsApp e copiar link | ✅ |
| Acompanhar empresas (no próprio navegador) | ✅ |
| Exportação CSV dos resultados e da base completa | ✅ |
| Página **Novidades**: novos contratos, termos aditivos, contratos a vencer e aditivos acima de 25% | ✅ |
| RSS geral, de termos aditivos e por órgão | ✅ |
| Alertas automáticos em canal do Telegram (opcional) | ✅ |
| Coleta automática diária no PNCP (GitHub Actions) | ✅ |
| Descoberta automática de novos órgãos municipais | ✅ |
| Valores empenhados, liquidados e pagos de cada contrato (SOF da Prefeitura) | ✅ |
| Fiscal do contrato, ordens de serviço, notas fiscais | ⏳ próxima etapa |
| Busca semântica com embeddings / assistente com RAG | ⏳ próxima etapa |

## Como funciona

```
PNCP (API oficial) ──► coletor/collect.py ──► data/*.json, *.csv, *.xml ──► site estático (GitHub Pages)
         ▲                 (GitHub Actions, duas vezes por dia: 10:17 e 18:17)
```

- **Fonte:** [Portal Nacional de Contratações Públicas](https://pncp.gov.br), onde os órgãos publicam seus contratos por exigência da Lei 14.133/2021. Sem chave de API.
- **Órgãos:** a lista fica em [`coletor/orgaos.json`](coletor/orgaos.json). Secretarias e fundos municipais têm CNPJs próprios, então o coletor também varre diariamente as publicações nacionais e adiciona automaticamente qualquer órgão do **Executivo municipal de São Paulo** (esfera municipal, poder Executivo, IBGE 3550308) que ainda não esteja na lista.
- **Atualização incremental:** duas vezes por dia, o coletor reconsulta os últimos 45 dias de publicações, mescla com a base existente pelo identificador PNCP e busca aditivos, documentos e a modalidade da licitação de contratos novos ou alterados (até 1.500 por execução; o restante fica para as execuções seguintes).
- **Resistente a instabilidade:** cada execução para após 200 minutos, salva o que coletou e registra as janelas pendentes; se o PNCP estiver fora do ar, a base é mantida e o site avisa que a atualização ficou incompleta.
- **Na primeira execução** (base ainda de amostra), o coletor faz a carga completa desde 2021.
- **Site:** HTML, CSS e JavaScript puros, sem dependências, sem rastreadores e sem custos.

## Publicar (uma vez só)

1. Envie este repositório para o GitHub (já feito, se você está lendo isto lá).
2. Em **Settings → Pages → Build and deployment → Source**, escolha **GitHub Actions**.
3. Em **Actions → Coletar dados e publicar site → Run workflow**, rode manualmente uma vez. A primeira coleta completa pode levar de 30 a 90 minutos.
4. O site fica em `https://<seu-usuário>.github.io/fiscaliza-sp/`. Depois disso, ele se atualiza sozinho duas vezes por dia.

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

## Pagamentos (SOF da Prefeitura)

Cada contrato com número de processo e CNPJ é procurado na [API-SOF v4](https://apilib.prefeitura.sp.gov.br/store/) (`GET /contratos`) pela chave **ano do contrato + número do processo só com dígitos + CNPJ da empresa**. A chave foi validada com contratos reais de seis órgãos diferentes (6 de 6 localizados, com valor principal idêntico ao do PNCP). O site mostra os valores empenhados, liquidados e pagos; quando o SOF tem mais de um registro para a mesma chave, os valores são somados. Contratos em andamento são reconsultados semanalmente; contratos não localizados são tentados de novo após 30 dias. Fornecedores pessoas físicas não são consultados.

Para ativar: cadastre-se no portal de APIs da Prefeitura, inscreva a aplicação na API **SOF v4**, gere as chaves de produção e crie os segredos `SOF_CONSUMER_KEY` e `SOF_CONSUMER_SECRET` no repositório. O workflow manual **Testar API SOF (pagamentos)** confere o acesso e grava o resultado em `diagnostico/sof.json`.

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
| [`data/contratos.json`](data/contratos.json) | Base completa, com aditivos e documentos |
| [`data/contratos.csv`](data/contratos.csv) | Planilha (separador `;`, UTF-8 com BOM) |
| [`data/novos.xml`](data/novos.xml) | RSS dos 50 contratos publicados mais recentemente |
| [`data/aditivos.xml`](data/aditivos.xml) | RSS dos 50 termos aditivos e apostilamentos mais recentes |
| `data/rss/<CNPJ>.xml` | RSS de cada órgão |
| [`data/meta.json`](data/meta.json) | Resumo da última coleta, pendências e avisos |

## Limitações (leia antes de divulgar conclusões)

- **Valor contratado não é valor pago.** O valor pago vem do SOF, não do PNCP. Contratos ainda não cruzados aparecem como "Em consulta"; os não localizados no SOF, como "Não localizado", sem estimativa.
- **Ausência não é prova.** Contratos não publicados no PNCP, anteriores à obrigação de publicação ou de órgãos não monitorados não aparecem.
- **Aumento de valor** só é calculado a partir de termos aditivos publicados, comparando com o valor global original. O campo "valor inicial" do PNCP muitas vezes corresponde a uma parcela ou período, não ao total, e por isso não é usado para medir aumentos.
- **Vigência** é calculada pelas datas publicadas (incluindo prorrogações por termo aditivo). Rescisões e suspensões só aparecem se publicadas.
- **Busca por local** usa o texto do contrato e o nome do órgão/unidade. Não há geolocalização.
- **Busca por finalidade** usa um vocabulário público de termos relacionados (em `assets/app.js`, `GROUPS`). Não interpreta a justificativa jurídica.
- **Privacidade:** fornecedores pessoas físicas nunca têm nome ou CPF republicados. Textos livres do PNCP são exibidos como publicados pelo órgão.
- A página do contrato tenta consultar aditivos e documentos diretamente no PNCP quando eles ainda não foram coletados. Se o navegador bloquear a consulta, aparece o link para a página oficial.

## Próximas etapas

1. **Buscador:** pesquisa pública de contratos, empresas e finalidades. *(em funcionamento)*
2. **Monitor:** novos contratos, aditamentos, contratos a vencer e aumentos acima de 25%, com RSS e Telegram. *(em funcionamento)*
3. **Investigação:** cruzamento de contratos, pagamentos, obras, garantias e serviços recorrentes no mesmo local. *(iniciada: pagamentos por contrato via SOF)*
4. **Inteligência artificial:** assistente que responde perguntas citando apenas documentos oficiais, sempre separando fato publicado de inferência.

## Contribuir

Correções de dados, sugestões de órgãos e de termos para a busca por finalidade são bem-vindas via [issues](https://github.com/Fernandosr85/fiscaliza-sp/issues).

## Licença

Código sob licença MIT. Os dados são informações públicas publicadas pelos órgãos no PNCP; cite a fonte ao reutilizar.
