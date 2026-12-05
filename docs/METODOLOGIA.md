# Metodologia

Como o Fiscaliza SP obtém, organiza e apresenta os dados. O registro de validação, correções e incidentes fica em [`VALIDACAO.md`](../VALIDACAO.md).

## Fonte e coleta

- **Fonte:** [Portal Nacional de Contratações Públicas](https://pncp.gov.br), API pública de consultas, sem chave.
- **Órgãos:** os CNPJs em [`coletor/orgaos.json`](../coletor/orgaos.json). Secretarias, fundos, subprefeituras, autarquias e fundações têm CNPJs próprios. A lista foi completada em 04/12/2026 a partir de um levantamento das compras publicadas no PNCP por órgãos do Executivo municipal (esfera municipal, poder Executivo, município IBGE 3550308), registrado em [`diagnostico/orgaos_descoberta.json`](../diagnostico/orgaos_descoberta.json). O coletor também pode descobrir órgãos novos nas publicações nacionais recentes.
- **Atualização incremental:** cada coleta reconsulta as publicações recentes (45 dias por padrão), mescla com a base pelo identificador PNCP e busca aditivos, documentos e a modalidade da licitação dos contratos novos ou alterados. Órgãos sem contratos na base recebem a carga completa desde 2021.
- **Fila de detalhes:** aditivos, documentos e modalidade são buscados registro a registro, numa fila em ordem fixa: primeiro os ids de [`coletor/detalhes_prioritarios.json`](../coletor/detalhes_prioritarios.json), depois os contratos vigentes pelo prazo publicado, depois os publicados no ano corrente, no anterior e no retrasado, e por fim os demais; dentro de cada grupo, do maior valor contratado para o menor (valores impossíveis contam como zero). Uma execução interrompida recomeça pelo próximo da fila. Cada execução registra no `meta.json` (`detalhes_execucao`) quantos registros processou, por minuto, as falhas por tipo (504, tempo esgotado etc.), os arquivos e aditivos encontrados e quantos registros vieram alterados.
- **Limite de requisições:** quando o PNCP responde 429, todas as consultas da execução param juntas por um tempo crescente, em vez de repetir logo; e a busca de detalhes termina sozinha se quase todos os registros recentes falharem. O que não foi feito fica na fila para a próxima execução.
- **Resistência a instabilidade:** cada execução para no limite de tempo, salva o que coletou e registra as janelas de publicação pendentes, que são repetidas na execução seguinte. Janelas que falham são divididas ao meio antes de desistir.

## Órgão de cada contrato

- **CNPJ da publicação × órgão que contratou:** o CNPJ que consta na publicação do PNCP nem sempre é o do órgão que contratou. Em dezembro de 2026, nenhum dos 477 registros publicados com o CNPJ da Subprefeitura Butantã era da Butantã: a unidade compradora informada no próprio PNCP era outra subprefeitura (M'Boi Mirim, Guaianases, Sapopemba, Mooca etc.) ou a Secretaria das Subprefeituras.
- **Regra:** cada registro é atribuído ao órgão da **unidade compradora** (`unidadeOrgao.nomeUnidade` no PNCP), segundo uma tabela explícita e revisada à mão, [`coletor/unidades.json`](../coletor/unidades.json). Só vale a correspondência exata do nome normalizado (maiúsculas, sem acentos, espaços e separadores padronizados); não há correspondência aproximada. As Diretorias Regionais de Educação ficam com a Secretaria de Educação e as Coordenadorias Regionais de Saúde com o Fundo Municipal de Saúde, mesmo quando o nome cita uma região que também é subprefeitura.
- **Campos:** `orgao_cnpj` (CNPJ da publicação, nunca alterado), `unidade` (unidade compradora, como publicada), `orgao_atribuido` (órgão resultante) e `atribuicao`: `unidade` (regra da tabela aplicada), `cnpj` (unidade ainda fora da tabela: vale o CNPJ da publicação, e a unidade aparece em `unidades_sem_regra` no `meta.json` para revisão) ou `ambigua` (unidade que não se liga a um único órgão: vale o CNPJ da publicação).
- **Onde vale:** busca, filtros, painel, rankings, Novidades e RSS por órgão usam `orgao_atribuido`. A situação da coleta (cobertura) continua sendo a do CNPJ consultado. A página do contrato mostra o CNPJ da publicação quando ele é de outro órgão.
- **O que não muda:** identificadores, valores, CNPJs originais e o cruzamento com o SOF, que continua lendo `orgao` e `unidade` da publicação.

## Busca

- **Palavras obrigatórias:** quando a pesquisa aciona termos relacionados ("asfalto" também procura recapeamento, pavimentação etc.), as outras palavras continuam obrigatórias: "asfalto Pinheiros" só traz contratos com algum termo de pavimentação **e** "Pinheiros". Se nenhum contrato tiver todas as palavras, o site mostra os contratos do assunto sem as palavras que faltaram e avisa quais foram deixadas de lado.
- **Ano:** o filtro de ano pode se referir à publicação no PNCP ou à assinatura do contrato. Os links do painel abrem a busca com o mesmo ano (por assinatura) e o mesmo órgão.
- **Somas:** a soma dos resultados segue as mesmas regras do painel (abaixo).

## Cobertura

- **O que foi consultado:** todas as publicações no PNCP desde 01/01/2021 dos CNPJs acompanhados. A mais antiga encontrada é de fevereiro de 2023: contratos firmados pela Lei 8.666/1993, usada até o fim de 2023, não precisavam ser publicados no PNCP. Consultar o período inteiro não quer dizer que todos os contratos da Prefeitura estejam no PNCP.
- **Duas contagens por órgão:** a tabela "Cobertura da base" do painel mostra quantos registros foram publicados com o CNPJ de cada órgão e quantos são atribuídos a ele pela unidade compradora (seção anterior). Um órgão pode ter zero na primeira e contratos na segunda.
- **Detalhes:** a mesma seção informa para quantos registros os detalhes (aditivos e documentos) já foram coletados.
- Cada coleta registra em [`data/meta.json`](../data/meta.json) as janelas de publicação que o PNCP não respondeu (`janelas_pendentes`). O site junta essas janelas por órgão e mostra a situação de cada um no painel ("Cobertura da base"): **completa**, **coleta incompleta** (há períodos não consultados), **ainda não coletado** (nada foi carregado) ou **nenhum contrato neste CNPJ** (a consulta foi feita e não encontrou contratos publicados com esse CNPJ).
- Enquanto houver órgão com períodos pendentes, a página inicial avisa que a carga está em andamento, e a busca ou o painel filtrados por um desses órgãos dizem quais períodos faltam. A falta de contratos nesses períodos não significa que eles não existam.

## Painel

- **Valor contratado:** valor global do contrato no PNCP, atualizado pelo último termo aditivo coletado. Não é valor pago.
- **Ano:** ano de assinatura (ou de publicação, quando a assinatura falta).
- **Órgãos e subprefeituras:** soma por órgão atribuído pela unidade compradora (seção "Órgão de cada contrato"), mesmo quando o contrato foi publicado com o CNPJ de outro órgão. Contratos da Secretaria das Subprefeituras aparecem no órgão dela. É uma visão por contratante, não pelo local onde o serviço é prestado.
- **Empresas:** soma por CNPJ do fornecedor. Pessoas físicas entram nos totais sem identificação.
- **Valores impossíveis:** valores acima de R$ 100 bilhões, ou acima de R$ 10 bilhões cujos dígitos repetem o número do processo, são tratados como erro de digitação no PNCP: ficam fora de todas as somas do site (painel e busca), aparecem listados à parte e a página do contrato exibe um aviso.
- **Notas de empenho de contratos:** uma nota de empenho com o mesmo processo e o mesmo fornecedor de um contrato da base costuma ser o empenho desse contrato. Ela é contada, mas o valor não é somado de novo. Em dezembro de 2026 eram 7 notas nessa situação.
- **Publicações repetidas:** o PNCP às vezes tem o mesmo contrato com dois identificadores. Os casos conferidos ficam em [`coletor/publicacoes_repetidas.json`](../coletor/publicacoes_repetidas.json), com a situação de cada grupo: **confirmada** (há prova documental de que é a mesma obrigação, como o mesmo documento anexado às duas publicações), **inconclusiva** ou **descartada**. Nenhum registro é apagado. Só nos grupos confirmados o valor entra uma vez, pela publicação de referência, escolhida pela consistência dos dados e não por ser a mais recente; as outras continuam na base e na contagem. Grupos inconclusivos continuam somados. A busca de candidatos compara órgão, número, CNPJ do fornecedor, valor e data de assinatura, e nunca usa contratos com pessoa física, porque o fornecedor anonimizado faria contratos diferentes parecerem iguais. Em dezembro de 2026: 2 grupos confirmados (R$ 1,66 mi fora da soma), 4 inconclusivos e 1 descartado.
  - **Em recortes (busca, filtros, painel):** a cópia nunca é somada, nem quando aparece sozinha; assim os totais de recortes diferentes continuam coerentes entre si. Quando a publicação de referência está fora do resultado, o site avisa que o valor da cópia está contado nela e dá o link. O ano e o órgão do valor são os da publicação de referência.
  - **Proteção contra mudanças na fonte:** cada grupo guarda os campos que sustentaram a decisão (órgão, número, processo, CNPJ do fornecedor, compra, tipo, valores, assinatura e vigência) como estavam na conferência. Se o PNCP mudar algum deles, o grupo passa a `em_revisao`, deixa de ter efeito nas somas e aparece no `meta.json` até nova conferência. Arquivos ou termos novos não reabrem o grupo.
  - **Dados abertos:** o CSV traz `repeticao_grupo`, `repeticao_situacao`, `repeticao_canonico` e `repeticao_soma` (`nao` só nas cópias de grupos confirmados).
- **Painel de uma pesquisa:** o botão "Analisar no painel" da busca abre o painel só com os contratos daquela pesquisa (mesmas palavras, situação, órgão e ano), com as mesmas regras de soma.
- O painel é descritivo. Nenhum ranking indica irregularidade.

## Cruzamento com o SOF (pagamentos)

Cada contrato com número de processo e CNPJ é procurado na [API-SOF v4](https://apilib.prefeitura.sp.gov.br/store/) (`GET /contratos`) pela chave **ano do contrato + número do processo só com dígitos + CNPJ da empresa**. Essa chave encontra **candidatos**, não uma identidade garantida: um mesmo processo pode gerar vários contratos com a mesma empresa (lotes, recadastramentos). A identidade é decidida pelo **número do contrato**, lido por inteiro (sequencial e ano, em qualquer ordem); o valor só serve como evidência adicional e **nunca supera um número contraditório**. Registros com empenho totalmente anulado são descartados antes da comparação, e valores de registros diferentes **nunca são somados**.

| Situação (`sof.status`) | Regra | Registro escolhido? |
| --- | --- | --- |
| `forte` | exatamente um candidato com o mesmo número de contrato, órgão compatível e mesmo valor principal (tolerância de 0,5% ou R$ 1) | sim |
| `forte_ressalva` | exatamente um candidato com o mesmo número e órgão compatível, mas valor principal diferente | sim |
| `provavel` | o SOF não traz número para comparar; um único candidato com mesmo valor e órgão compatível | sim |
| `ambiguo` | mais de um candidato atende à regra | não |
| `conflito` | o número do contrato no SOF contradiz o do PNCP (mesmo que o valor coincida) | não |
| `inconclusivo` | sem número nem valor que confirmem a correspondência | não |
| `nao_encontrado` | nenhum registro para a chave | não |
| `empenho` | o registro do PNCP é uma nota de empenho (número como `2024NE085952`), não um contrato; nenhum valor do SOF é atribuído | não |

**Classificar não é exibir.** Os valores (empenhado, liquidado, pago) só são publicados, no site e nos dados abertos, para as situações listadas em [`coletor/politica_sof.json`](../coletor/politica_sof.json). A lista começa **vazia**: uma situação só entra nela depois de aprovada na conferência manual por amostragem descrita em [`VALIDACAO.md`](../VALIDACAO.md). Para as demais, o site mostra "Em validação", "Não atribuído" ou "Não localizado", e os dados abertos trazem só a situação e as relações de cada candidato (número, órgão, valor: igual ou diferente), sem valores.

Contratos com registro escolhido são reconsultados semanalmente enquanto estão em andamento; os demais casos, a cada 30 dias. Fornecedores pessoas físicas não são consultados. O `meta.json` publica a contagem por situação e as classes exibidas.

## Limitações (leia antes de divulgar conclusões)

- **Valor contratado não é valor pago.** O valor pago vem do SOF, não do PNCP, e só é exibido para tipos de correspondência aprovados na validação (ver Pagamentos). Contratos ainda não cruzados aparecem como "Em consulta"; os demais, como "Em validação", "Não atribuído" ou "Não localizado", sem estimativa.
- **Ausência não é prova.** Contratos não publicados no PNCP, anteriores à obrigação de publicação ou de órgãos não monitorados não aparecem.
- **Aumento de valor** só é calculado a partir de termos aditivos publicados, comparando com o valor global original. O campo "valor inicial" do PNCP não é usado para medir aumentos, porque em muitos registros municipais ele não equivale ao valor global. A lista de maiores aumentos é descritiva: aumentos podem vir de prorrogação, reajuste, reequilíbrio ou acréscimo, e o site não faz enquadramento jurídico (por exemplo, no limite do art. 125 da Lei 14.133).
- **Contratos antigos:** a coleta incremental olha as publicações recentes; por isso, contratos vigentes têm registro, termos e documentos relidos a cada 30 dias.
- **Vigência** é calculada pelas datas publicadas (incluindo prorrogações por termo aditivo). Rescisões e suspensões só aparecem se publicadas.
- **Busca por local** usa o texto do contrato e o nome do órgão/unidade. Não há geolocalização.
- **Busca por finalidade** usa um vocabulário público de termos relacionados (em `assets/app.js`, `GROUPS`). Não interpreta a justificativa jurídica.
- **Privacidade:** fornecedores pessoas físicas nunca têm nome ou CPF republicados. Textos livres do PNCP são exibidos como publicados pelo órgão.
- A página do contrato tenta consultar aditivos e documentos diretamente no PNCP quando eles ainda não foram coletados. Se o navegador bloquear a consulta, aparece o link para a página oficial.
