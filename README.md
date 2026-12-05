# Fiscaliza SP

**Os contratos da Prefeitura de São Paulo, em um lugar só, com link para o documento oficial.**

[**Abrir o site**](https://fernandosr85.github.io/fiscaliza-sp/) · [Painel](https://fernandosr85.github.io/fiscaliza-sp/#/painel) · [Novidades](https://fernandosr85.github.io/fiscaliza-sp/#/novidades) · [Dados abertos](https://fernandosr85.github.io/fiscaliza-sp/#/dados)

![Fiscaliza SP](assets/og.png)

O Fiscaliza SP reúne os contratos e as notas de empenho que os órgãos do Executivo municipal de São Paulo publicam no [Portal Nacional de Contratações Públicas (PNCP)](https://pncp.gov.br). Qualquer pessoa pesquisa por número, empresa, CNPJ, finalidade ("enchentes", "merenda", "asfalto") ou órgão, sem conhecer a estrutura da Prefeitura, e chega ao documento oficial em um clique.

> **Apartidário, independente e verificável.** Sem vínculo com a Prefeitura, partidos ou candidatos, sem anúncios e sem rastreadores. Tudo o que o site mostra vem de documento público e tem link para a fonte.

## O que o site oferece

| | |
| --- | --- |
| **Busca** | Por número do contrato ou processo, CNPJ ou nome da empresa, objeto ou finalidade (com termos relacionados) e órgão ou subprefeitura. Filtros por vigência, órgão e ano; ordenação por valor, data e vencimento. |
| **Painel** | Retrato da base ou de qualquer pesquisa ("Analisar no painel"): valor contratado por ano, órgãos e subprefeituras que mais contrataram, empresas com mais valor ou mais contratos, valor por categoria e os maiores contratos. Mostra também a cobertura: quais órgãos e períodos já foram consultados no PNCP. |
| **Página do contrato** | Valor inicial e atualizado, termos aditivos, documentos oficiais, licitação de origem e link permanente para compartilhar. |
| **Novidades e alertas** | Contratos publicados, termos aditivos, contratos a vencer e maiores aumentos de valor por termo. RSS geral, de aditivos e por órgão. |
| **Dados abertos** | Base completa em JSON e CSV, feeds RSS e resumo de cada coleta. |

## Cobertura

- **Fonte:** PNCP, onde a Lei 14.133/2021 obriga os órgãos a publicar suas contratações. Contratos fora do PNCP não aparecem.
- **Órgãos:** todos os CNPJs do Executivo municipal encontrados no PNCP: administração direta, as 32 subprefeituras, fundos, autarquias e fundações. A lista está em [`coletor/orgaos.json`](coletor/orgaos.json) e o levantamento que a originou, em [`diagnostico/orgaos_descoberta.json`](diagnostico/orgaos_descoberta.json). As empresas municipais (CET, Cohab, Prodam, SPObras e SP Parcerias) ficam de fora até se saber onde publicam os contratos.
- **Período:** todas as publicações no PNCP desde 2021 foram consultadas; a mais antiga encontrada é de 2023, porque contratos firmados pela lei antiga (8.666/1993) não precisavam ir para o PNCP.
- **Órgão de cada contrato:** atribuído pela unidade compradora informada no PNCP, porque várias subprefeituras publicam com o CNPJ de outro órgão. A tabela revisada está em [`coletor/unidades.json`](coletor/unidades.json); o CNPJ original da publicação é mantido nos dados e na página do contrato.
- **Atualização:** coleta no PNCP pelo GitHub Actions. A coleta automática está pausada desde 02/12/2026, durante a revisão de privacidade; enquanto isso, as atualizações são disparadas manualmente.

## Valores pagos: em validação

O valor contratado vem do PNCP. Empenhos, liquidações e pagamentos vêm do Sistema de Orçamento e Finanças (SOF) da Prefeitura, e ligar cada contrato ao registro certo do SOF exige prova de identidade contratual. **Nenhum valor pago é exibido até que o cruzamento passe pela validação manual por amostragem** descrita em [`VALIDACAO.md`](VALIDACAO.md). Até lá, o site mostra "Em validação".

Situação em dezembro de 2026: a amostra de extensão da classe `forte` foi aprovada (308 decisões, nenhum erro); as amostras representativa e de casos difíceis estão em revisão. As regras do cruzamento estão em [`docs/METODOLOGIA.md`](docs/METODOLOGIA.md).

## Privacidade

- Fornecedores pessoas físicas não têm nome nem CPF publicados. Os contratos com pessoas físicas entram nos totais, sem identificação.
- Números de CPF são removidos de todos os textos, no coletor e de novo no navegador.
- Uma **barreira de publicação independente** ([`coletor/privacy_gate.py`](coletor/privacy_gate.py)) varre tudo o que seria publicado e interrompe o commit e a publicação se encontrar CPF, RG, e-mail pessoal, celular, dados bancários ou endereço residencial.
- Pedidos de remoção ou correção: [issues](https://github.com/Fernandosr85/fiscaliza-sp/issues).

## Como ler os números

- **Valor contratado não é valor pago.** O painel e as listas mostram o valor global registrado no PNCP, atualizado pelos termos aditivos coletados.
- **Volume não é irregularidade.** Rankings de órgãos e empresas são descritivos: serviços contínuos de saúde, limpeza e tecnologia concentram valor.
- **Valores impossíveis ficam fora das somas.** Quando o órgão digita, por exemplo, o número do processo no campo de valor, o painel exclui o contrato dos totais e o lista à parte.
- **Ausência não é prova.** Um contrato pode faltar porque não foi publicado no PNCP ou é anterior à obrigação de publicação.

Mais limitações e detalhes em [`docs/METODOLOGIA.md`](docs/METODOLOGIA.md).

## Etapas

1. **Buscador:** contratos, empresas e finalidades. *Em funcionamento.*
2. **Monitor e painel:** novidades, aditivos, vencimentos e retrato da base. *Em funcionamento.*
3. **Investigação:** cruzamento com pagamentos, obras e serviços recorrentes. *Bloqueada até o fechamento dos itens críticos de privacidade e identidade contratual em [`VALIDACAO.md`](VALIDACAO.md).*
4. **Inteligência artificial:** assistente que responde citando apenas documentos oficiais. *Bloqueada pela mesma condição.*

## Para quem mantém ou reutiliza

- Operação, coleta, testes e publicação: [`docs/OPERACAO.md`](docs/OPERACAO.md)
- Metodologia, regras do cruzamento com o SOF e limitações: [`docs/METODOLOGIA.md`](docs/METODOLOGIA.md)
- Registro de validação, correções e incidentes: [`VALIDACAO.md`](VALIDACAO.md)

O site é HTML, CSS e JavaScript puros, sem dependências; o coletor usa só a biblioteca padrão do Python.

## Contribuir

Correções de dados, sugestões de órgãos e de termos para a busca por finalidade são bem-vindas pelas [issues](https://github.com/Fernandosr85/fiscaliza-sp/issues).

## Licença

Código sob licença [MIT](LICENSE). Os dados são informações públicas publicadas pelos órgãos no PNCP; cite a fonte ao reutilizar.
