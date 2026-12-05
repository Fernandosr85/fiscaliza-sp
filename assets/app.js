/* Fiscaliza SP: static client. Reads data/contratos.json (built by coletor/collect.py).
   Everything is rendered with textContent; links are restricted to an allowlist. */
'use strict';
(() => {
  const REPO = 'https://github.com/Fernandosr85/fiscaliza-sp';
  const PAGE = 20;
  const app = document.getElementById('app');

  // ------------------------------------------------------------------ helpers
  const DIAC = /[̀-ͯ]/g;
  const fold = s => String(s ?? '').normalize('NFD').replace(DIAC, '').toLowerCase();
  const norm = s => fold(s).replace(/[^a-z0-9]+/g, ' ').trim();
  const pad = s => ' ' + s + ' ';
  const digits = s => String(s ?? '').replace(/\D/g, '');
  const brl = v => typeof v === 'number' ? v.toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' }) : 'Não informado';
  const brlShort = v => {
    if (typeof v !== 'number') return '—';
    const a = Math.abs(v), f = (x, d) => x.toLocaleString('pt-BR', { maximumFractionDigits: d });
    if (a >= 1e9) return 'R$ ' + f(v / 1e9, 2) + ' bi';
    if (a >= 1e6) return 'R$ ' + f(v / 1e6, 1) + ' mi';
    if (a >= 1e4) return 'R$ ' + f(v / 1e3, 0) + ' mil';
    return brl(v);
  };
  const dateBR = s => /^\d{4}-\d{2}-\d{2}/.test(s || '') ? s.slice(0, 10).split('-').reverse().join('/') : 'Não informado';
  const fmtCNPJ = c => { c = digits(c); return c.length === 14 ? c.replace(/^(\d{2})(\d{3})(\d{3})(\d{4})(\d{2})$/, '$1.$2.$3/$4-$5') : c; };
  const todaySP = (() => {
    const p = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Sao_Paulo', year: 'numeric', month: '2-digit', day: '2-digit' })
      .formatToParts(new Date()).reduce((a, b) => (a[b.type] = b.value, a), {});
    return `${p.year}-${p.month}-${p.day}`;
  })();
  const siteBase = () => location.href.split('#')[0];
  const contractHash = id => '#/contrato/' + encodeURIComponent(id);

  const ALLOWED = /^(https:\/\/(pncp\.gov\.br|wa\.me|github\.com|compras\.prefeitura\.sp\.gov\.br|fernandosr85\.github\.io)\/|#\/|data\/)/;
  function h(tag, props, ...kids) {
    const el = document.createElement(tag);
    if (props) for (const [k, v] of Object.entries(props)) {
      if (v == null || v === false) continue;
      if (k === 'class') el.className = v;
      else if (k === 'text') el.textContent = v;
      else if (k === 'href') { if (ALLOWED.test(v)) el.href = v; }
      else if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
      else el.setAttribute(k, v === true ? '' : v);
    }
    for (const k of kids.flat()) if (k != null && k !== false) el.append(k instanceof Node ? k : String(k));
    return el;
  }
  const ext = (href, text, cls) => h('a', { href, target: '_blank', rel: 'noopener', class: cls }, text);
  function toast(msg) {
    const t = h('div', { class: 'toast', role: 'status', text: msg });
    document.body.append(t);
    setTimeout(() => t.remove(), 2600);
  }
  async function copy(text) {
    try { await navigator.clipboard.writeText(text); toast('Copiado'); }
    catch { window.prompt('Copie:', text); }
  }
  const store = {
    get(k, d) { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } },
    set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* private mode */ } },
  };

  // Readable text for ALL-CAPS official descriptions (the official text is always shown on the contract page).
  const KEEP = new Set(['SP', 'SPE', 'UBS', 'SMS', 'SMSUB', 'SMPED', 'ARP', 'PMSP', 'CEI', 'EMEI', 'EMEF', 'CNPJ', 'LED', 'SUS',
    'AMA', 'CAPS', 'UPA', 'TI', 'LTDA', 'EPP', 'CEU', 'PNCP', 'SVMA', 'SPTRANS', 'COHAB', 'PRODAM', 'HSPM', 'CET', 'GCM', 'SAMU', 'II', 'III', 'IV']);
  function readable(s) {
    s = String(s || '');
    const letters = s.replace(/[^A-Za-zÀ-ÿ]/g, '');
    if (!letters || letters.replace(/[^A-ZÀ-Þ]/g, '').length / letters.length < 0.7) return s;
    let out = s.toLowerCase().replace(/[a-zà-ÿ]+/g, w => KEEP.has(w.toUpperCase()) ? w.toUpperCase() : w);
    out = out.replace(/\bsão paulo\b/g, 'São Paulo').replace(/\bmunicípio\b/g, 'Município');
    return out.charAt(0).toUpperCase() + out.slice(1);
  }
  const shorten = (s, n) => s.length <= n ? s : s.slice(0, s.lastIndexOf(' ', n - 1) > n * 0.6 ? s.lastIndexOf(' ', n - 1) : n - 1) + '…';

  function highlight(str, terms) {
    const frag = document.createDocumentFragment();
    terms = [...new Set(terms.filter(t => t && t.length >= 3))];
    if (!terms.length) { frag.append(str); return frag; }
    let f = ''; const map = [];
    for (let i = 0; i < str.length; i++) for (const ch of fold(str[i])) { f += ch; map.push(i); }
    const ranges = [];
    for (const t of terms) {
      let from = 0, k;
      while ((k = f.indexOf(t, from)) >= 0) {
        const before = f[k - 1];
        if (!before || !/[a-z0-9]/.test(before)) ranges.push([map[k], map[k + t.length - 1] + 1]);
        from = k + t.length;
      }
    }
    ranges.sort((a, b) => a[0] - b[0]);
    let pos = 0;
    for (const [a, b] of ranges) {
      if (a < pos) continue;
      frag.append(str.slice(pos, a), h('mark', { text: str.slice(a, b) }));
      pos = b;
    }
    frag.append(str.slice(pos));
    return frag;
  }

  // ------------------------------------------------------------------ vocabulary (search by purpose)
  // [what citizens type, what contracts usually say]
  const GROUPS = [
    [['asfalto', 'asfaltico', 'asfaltica', 'recapeamento', 'recape', 'pavimentacao', 'pavimento', 'fresagem'],
      ['asfalto', 'asfaltico', 'asfaltica', 'recapeamento', 'pavimentacao', 'pavimento', 'fresagem', 'tapa buraco', 'tapa buracos', 'malha viaria', 'conservacao viaria', 'manutencao viaria', 'cbuq']],
    [['buraco', 'buracos', 'tapa buraco', 'tapa buracos', 'buracos nas ruas'],
      ['tapa buraco', 'tapa buracos', 'conservacao viaria', 'manutencao viaria', 'pavimentacao', 'recapeamento', 'malha viaria']],
    [['enchente', 'enchentes', 'alagamento', 'alagamentos', 'inundacao', 'inundacoes', 'drenagem', 'chuva', 'chuvas'],
      ['drenagem', 'microdrenagem', 'macrodrenagem', 'galeria pluvial', 'galerias pluviais', 'aguas pluviais', 'desassoreamento', 'piscinao', 'reservatorio de retencao', 'corrego', 'corregos', 'canalizacao', 'boca de lobo', 'bocas de lobo', 'bueiro', 'bueiros', 'alagamento', 'alagamentos', 'enchente', 'enchentes']],
    [['limpeza urbana', 'limpeza publica', 'lixo', 'varricao', 'coleta de lixo'],
      ['limpeza urbana', 'limpeza publica', 'varricao', 'coleta de lixo', 'coleta de residuos', 'residuos solidos', 'residuos', 'lixo', 'aterro']],
    [['merenda', 'merenda escolar', 'alimentacao escolar'],
      ['merenda', 'alimentacao escolar', 'generos alimenticios', 'refeicoes', 'refeicao']],
    [['saude', 'hospital', 'ubs', 'posto de saude', 'remedio', 'remedios', 'medicamento', 'medicamentos'],
      ['saude', 'hospital', 'hospitalar', 'ubs', 'medicamento', 'medicamentos', 'assistencia medica', 'ambulatorial', 'unidade basica']],
    [['iluminacao', 'iluminacao publica', 'luz', 'poste', 'postes', 'lampada', 'lampadas'],
      ['iluminacao', 'iluminacao publica', 'luminaria', 'luminarias', 'led', 'ilume', 'poste', 'postes']],
    [['emergencia', 'emergencial', 'emergenciais', 'contratos emergenciais', 'contratacao emergencial'],
      ['emergencial', 'emergencia', 'emergenciais', 'carater emergencial']],
    [['sem licitacao', 'compra sem licitacao', 'contratacao direta', 'dispensa', 'inexigibilidade'],
      ['dispensa', 'inexigibilidade', 'inexigivel', 'contratacao direta']],
    [['consultoria', 'consultorias', 'assessoria'], ['consultoria', 'assessoria', 'consultor']],
    [['aluguel', 'locacao', 'locacao de imoveis', 'imovel', 'imoveis'],
      ['locacao de imovel', 'locacao de imoveis', 'aluguel', 'imovel', 'imoveis']],
    [['propaganda', 'publicidade', 'gastos com propaganda', 'comunicacao'],
      ['publicidade', 'propaganda', 'comunicacao institucional', 'campanha publicitaria', 'midia', 'agencia de publicidade']],
    [['escola', 'escolas', 'educacao', 'creche', 'creches'],
      ['escola', 'escolas', 'educacao', 'ensino', 'creche', 'creches', 'cei', 'emei', 'emef', 'unidade educacional']],
    [['transporte', 'onibus', 'van', 'vans', 'veiculo', 'veiculos', 'frota'],
      ['transporte', 'onibus', 'van', 'vans', 'veiculo', 'veiculos', 'frota', 'micro onibus']],
    [['obra', 'obras', 'reforma', 'reformas', 'construcao'], ['obra', 'obras', 'reforma', 'construcao', 'engenharia', 'edificacao']],
    [['seguranca', 'vigilancia', 'camera', 'cameras'], ['vigilancia', 'seguranca patrimonial', 'monitoramento', 'videomonitoramento', 'cameras']],
    [['praca', 'pracas', 'parque', 'parques', 'arvore', 'arvores', 'poda', 'area verde'],
      ['praca', 'pracas', 'parque', 'parques', 'poda', 'arvore', 'arvores', 'manejo arboreo', 'area verde', 'paisagismo', 'jardinagem', 'zeladoria']],
  ];
  const SUGGESTIONS = [
    ['Recapeamento asfáltico', 'asfalto'], ['Drenagem e enchentes', 'enchentes'], ['Merenda escolar', 'merenda escolar'],
    ['Limpeza urbana', 'limpeza urbana'], ['Iluminação pública', 'iluminação pública'], ['Contratos emergenciais', 'emergencial'],
    ['Sem licitação', 'sem licitação'], ['Consultorias', 'consultoria'], ['Locação de imóveis', 'locação de imóveis'], ['Publicidade', 'publicidade'], ['Saúde', 'saúde'],
  ];
  const MODES = [['all', 'Tudo'], ['numero', 'Número do contrato'], ['fornecedor', 'CNPJ ou empresa'],
    ['objeto', 'Objeto, motivo ou finalidade'], ['local', 'Órgão, subprefeitura ou local']];
  const PLACEHOLDER = {
    all: 'Ex.: recapeamento, 00038/2025, nome da empresa ou CNPJ', numero: 'Ex.: 00038/2025 ou número do processo',
    fornecedor: 'Ex.: 57.543.001/0001-08 ou nome da empresa', objeto: 'Ex.: enchentes, merenda escolar, asfalto',
    local: 'Ex.: Subprefeitura da Sé, Saúde, Pinheiros',
  };
  const FIELDS = { all: ['num', 'sup', 'obj', 'plc'], numero: ['num'], fornecedor: ['sup'], objeto: ['obj'], local: ['plc', 'obj'] };

  // ------------------------------------------------------------------ data
  let DB = null;
  // The body that bought, from the purchasing unit named in the PNCP record (coletor/unidades.json). The
  // publication's own CNPJ stays in r.orgao_cnpj: several subprefeituras publish under another body's CNPJ.
  const orgOf = r => r.orgao_atribuido || r.orgao_cnpj;
  const orgName = r => (DB.orgaos && DB.orgaos[orgOf(r)]) || r.orgao || r.orgao_cnpj;
  function endOf(r) { let e = r.fim || ''; for (const t of r.termos || []) if (t.fim && t.fim > e) e = t.fim; return e; }
  function state(r) {
    const e = endOf(r);
    if (!r.inicio || !e) return 'unknown';
    if (todaySP < r.inicio) return 'future';
    if (todaySP > e) return 'ended';
    return 'active';
  }
  const STATE = {
    active: ['Vigente', 'Dentro do prazo publicado (não confirma rescisões ou suspensões)'],
    ended: ['Prazo encerrado', 'Data final publicada já passou'],
    future: ['A iniciar', 'Início de vigência no futuro'],
    unknown: ['Datas incompletas', 'O registro não informa início e fim da vigência'],
  };
  // A value that cannot be a contract value: above the city's whole annual budget, or the process number
  // typed into the value field (seen in PNCP: R$ 6 trillion for a lecture whose process is 6025.2025/0017855-2).
  function implausible(r) {
    const v = r._v;
    if (typeof v !== 'number' || v < 1e10) return false;
    return v >= 1e11 || digits(r.processo).startsWith(String(Math.trunc(v)).slice(0, 10));
  }
  const isNote = r => /empenho/i.test(r.tipo || '');
  // Followed companies: remember which contracts were seen and when, to flag new and changed ones.
  const changedAt = r => [r.atualizacao_global, r.atualizacao, r.detalhes_em].filter(Boolean).sort().pop() || '';
  function markSeen(w, rows) {
    w.ids = rows.map(r => r.id);
    w.visto_em = rows.map(changedAt).sort().pop() || '';
    delete w.visto;
    return w;
  }
  // Value that enters every sum of the site (search totals, panel): the same rule everywhere.
  const summable = r => (typeof r._v === 'number' && r._v > 0 && !r._x ? r._v : 0);
  const yearOf = (r, kind) => (kind === 'ass' ? (r.assinatura || r.publicacao || '') : (r.publicacao || '')).slice(0, 4);
  function currentValue(r) {
    let v = r.valor_global;
    for (const t of r.termos || []) if (typeof t.valor_global === 'number') v = t.valor_global;
    return v;
  }
  // PNCP's valorInicial is often one period/installment while valorGlobal is the whole term, so the
  // baseline for "growth" is the original valorGlobal, and growth only exists when an amendment says so.
  const baseValue = r => typeof r.valor_global === 'number' ? r.valor_global : r.valor_inicial;
  const amendedValue = r => { let v = null; for (const t of r.termos || []) if (typeof t.valor_global === 'number') v = t.valor_global; return v; };
  function growth(r) {
    const b = baseValue(r), a = amendedValue(r);
    return typeof b === 'number' && b > 0 && typeof a === 'number' ? (a - b) / b : null;
  }
  // Defence in depth: the collector already removes CPFs; never display one even if a source slips.
  const CPF_LABELLED = /C\.?\s?P\.?\s?F[\s:nº°o.\-\/]*[\d*][\d.\-\/* ]{5,18}[\d*]/gi;
  const CPF_FORMATTED = /\b\d{3}\.\d{3}\.\d{3}-\d{2}\b/g;
  const CPF_BARE = /(^|[^\d.\/])(\d{11})(?!\d)/g;
  const cpfValid = d => { if (d.length !== 11 || /^(\d)\1+$/.test(d)) return false; const n = [...d].map(Number);
    return [9, 10].every(k => n[k] === (n.slice(0, k).reduce((a, x, i) => a + x * (k + 1 - i), 0) * 10) % 11 % 10); };
  const scrubCpf = v => String(v ?? '').replace(CPF_LABELLED, 'CPF [omitido]').replace(CPF_FORMATTED, '[CPF omitido]')
    .replace(CPF_BARE, (m, pre, d) => pre + (cpfValid(d) ? '[nº omitido]' : d));
  const scrubName = v => scrubCpf(String(v ?? '').replace(/\s*\b\d{11}\b/g, '')).trim();
  // Payments are shown only for match classes approved in VALIDACAO.md (listed by the collector in
  // DB.pagamentos_exibidos, from coletor/politica_sof.json) and only when the record carries the amounts.
  // A record in quarantine (its attribution changed after being shown) never shows amounts.
  const sofOk = r => !!(r.sof && r.sof.v === 4 && !r.sof.quarentena && (DB.pagamentos_exibidos || []).includes(r.sof.status) && typeof r.sof.pago === 'number');
  const pctPaid = r => sofOk(r) && typeof r._v === 'number' && r._v > 0 ? r.sof.pago / r._v : null;
  function sofState(r) {
    const s = r.sof;
    if (!s || s.v !== 4) return ['Em consulta', 'cruzamento com o SOF em andamento'];
    if (s.quarentena) return ['Em reconferência', `a correspondência com o SOF mudou depois de ser exibida (${s.quarentena.motivo || 'alteração'}, em ${dateBR(s.quarentena.desde)}); os valores ficam ocultos até nova conferência em documento oficial`];
    if (DB.pagamentos_suspensos && (DB.pagamentos_exibidos || []).length === 0 && ['forte', 'forte_ressalva', 'provavel'].includes(s.status)) return ['Em validação', 'a exibição de valores do SOF está suspensa até nova aprovação do cruzamento'];
    const T = {
      nao_encontrado: ['Não localizado', `sem registro no SOF para este processo e empresa (consulta em ${dateBR(s.em)})`],
      forte: ['Em validação', 'há um registro no SOF com o mesmo número de contrato; os valores serão exibidos depois que este tipo de correspondência for aprovado na validação por amostragem'],
      forte_ressalva: ['Em validação', 'há um registro no SOF com o mesmo número de contrato, mas com valor diferente; valores não exibidos até a validação por amostragem'],
      provavel: ['Em validação', 'há um registro no SOF com o mesmo valor, mas sem número de contrato para confirmar a identidade; valores não exibidos até a validação'],
      conflito: ['Não atribuído', 'o registro do SOF para este processo e empresa tem outro número de contrato; nenhum valor é atribuído'],
      ambiguo: ['Em validação', `${s.registros} registros no SOF poderiam corresponder a este contrato; nenhum valor é atribuído`],
      inconclusivo: ['Em validação', 'o registro do SOF não tem número nem valor que confirmem a correspondência'],
      empenho: ['Não se aplica', 'este registro do PNCP é uma nota de empenho, não um contrato; o SOF informa pagamentos por contrato, então nenhum valor é atribuído'],
    };
    return T[s.status] || ['Em consulta', ''];
  }
  const fmtPct = x => (x * 100).toLocaleString('pt-BR', { maximumFractionDigits: x < 0.1 ? 1 : 0 }) + '%';
  function prepare(data) {
    for (const r of data.registros) {
      if (r.objeto) r.objeto = scrubCpf(r.objeto);
      if (r.info) r.info = scrubCpf(r.info);
      if (r.fornecedor) r.fornecedor = scrubName(r.fornecedor);
      for (const t of r.termos || []) { if (t.objeto) t.objeto = scrubCpf(t.objeto); if (t.fornecedor) t.fornecedor = scrubName(t.fornecedor); }
      const termos = r.termos || [];
      r._i = {
        num: pad(norm([r.numero, r.id, r.processo, digits(r.processo), r.compra].join(' '))),
        sup: pad(norm([r.fornecedor, ...termos.map(t => t.fornecedor)].join(' '))),
        cnpj: r.cnpj || '',
        cnpjs: [r.cnpj, ...termos.map(t => t.cnpj)].filter(Boolean),
        obj: pad(norm([r.objeto, r.info, r.categoria, r.modalidade, r.amparo, ...termos.map(t => t.objeto)].join(' '))),
        plc: pad(norm([r.orgao, data.orgaos?.[r.orgao_cnpj], data.orgaos?.[r.orgao_atribuido], r.unidade, r.municipio].join(' '))),
      };
      r._v = currentValue(r);
      r._s = state(r);
      // A publication confirmed as a copy of the same obligation (coletor/publicacoes_repetidas.json) stays in
      // the base and in the counts, but only the reference publication's value is summed.
      const rep = r.repeticao;
      r._x = implausible(r) ? 'implausivel' : rep?.situacao === 'confirmada' && rep.canonico && rep.canonico !== r.id ? 'publicacao_repetida' : '';
    }
    // A commitment note with the same process and supplier as a contract of the base is usually that
    // contract's own commitment: counted, but its value is not summed twice.
    const contractKeys = new Set();
    for (const r of data.registros) if (!isNote(r) && r.cnpj && digits(r.processo)) contractKeys.add(digits(r.processo) + '|' + r.cnpj);
    for (const r of data.registros) {
      if (!r._x && isNote(r) && r.cnpj && contractKeys.has(digits(r.processo) + '|' + r.cnpj)) r._x = 'empenho_do_contrato';
    }
    return data;
  }

  // ------------------------------------------------------------------ search
  const STOP = new Set(['de', 'da', 'do', 'das', 'dos', 'em', 'no', 'na', 'nos', 'nas', 'para', 'por', 'com', 'e', 'a', 'o', 'as', 'os', 'ao', 'um', 'uma']);
  function parseQuery(raw) {
    const q = norm(raw);
    const tokens = q ? q.split(' ').filter(t => t.length > 1 || /\d/.test(t)) : [];
    const hit = GROUPS.filter(([trig]) => trig.some(t => pad(q).includes(pad(t))));
    const groups = hit.map(([, terms]) => terms);
    // Words that triggered a group are answered by the group; every other word stays mandatory
    // ("asfalto pinheiros" = any paving term AND "pinheiros").
    const covered = new Set(hit.flatMap(([trig]) => trig.filter(t => pad(q).includes(pad(t))).flatMap(t => t.split(' '))));
    const rest = tokens.filter(t => !covered.has(t) && !STOP.has(t));
    return { raw, q, qd: digits(raw), tokens, groups, rest, expanded: [...new Set(groups.flat())] };
  }
  function score(r, P, mode) {
    const I = r._i;
    let s = 0, why = null;
    if (P.qd.length >= 8 && (mode === 'all' || mode === 'fornecedor')) {
      if (I.cnpjs.includes(P.qd)) s = 100;
      else if (P.qd.length < 14 && I.cnpjs.some(c => c.startsWith(P.qd))) s = 50;
    }
    if (P.qd.length === 14 && (mode === 'all' || mode === 'local') && (r.orgao_cnpj === P.qd || r.orgao_atribuido === P.qd)) s = Math.max(s, 60);
    if ((mode === 'all' || mode === 'numero') && P.q && I.num.includes(pad(P.q))) s = Math.max(s, 90);
    const hay = FIELDS[mode].map(k => I[k]).join(' ');
    if (P.q && hay.includes(pad(P.q))) s = Math.max(s, 40 + (I.obj.includes(pad(P.q)) ? 5 : 0));
    if (P.tokens.length && P.tokens.every(t => hay.includes(pad(t)) || (t.length >= 4 && hay.includes(' ' + t)))) s = Math.max(s, 20 + P.tokens.length);
    if (P.groups.length && (mode === 'all' || mode === 'objeto' || mode === 'local')) {
      const has = t => hay.includes(pad(t)) || (t.length >= 4 && hay.includes(' ' + t));
      const perGroup = P.groups.map(g => g.filter(t => I.obj.includes(pad(t))));
      if (perGroup.every(h => h.length) && P.rest.every(has)) {
        const hits = [...new Set(perGroup.flat())];
        if (!s) why = hits;
        s = Math.max(s, 8 + Math.min(hits.length, 6));
      }
    }
    return [s, why];
  }
  function runSearch(p) {
    let P = parseQuery(p.q || '');
    const mode = FIELDS[p.m] ? p.m : 'all';
    const scan = Q => {
      const found = [];
      for (const r of DB.registros) {
        if (p.o && orgOf(r) !== p.o) continue;
        if (p.v && r._s !== p.v) continue;
        if (p.a && yearOf(r, p.d) !== p.a) continue;
        if (!Q.q && !Q.qd) { found.push({ r, s: 1 }); continue; }
        const [s, why] = score(r, Q, mode);
        if (s) found.push({ r, s, why });
      }
      return found;
    };
    let out = scan(P);
    if (!out.length && P.groups.length && P.rest.length) {
      // Nothing has every word: show the subject alone, and say which words were dropped.
      const relaxed = Object.assign({}, P, { rest: [], tokens: [] });
      out = scan(relaxed);
      P = Object.assign({}, P, { dropped: P.rest });
    }
    const byDate = (a, b) => (b.r.publicacao || '').localeCompare(a.r.publicacao || '');
    const sorters = {
      rel: (a, b) => b.s - a.s || byDate(a, b),
      rec: byDate,
      maior: (a, b) => (b.r._x === 'implausivel' ? -2 : b.r._v ?? -1) - (a.r._x === 'implausivel' ? -2 : a.r._v ?? -1),
      menor: (a, b) => (a.r._v ?? Infinity) - (b.r._v ?? Infinity),
      fim: (a, b) => (endOf(a.r) || '9999').localeCompare(endOf(b.r) || '9999'),
    };
    out.sort(sorters[p.s] || sorters.rel);
    return { P, items: out };
  }

  // ------------------------------------------------------------------ views
  function badge(r) {
    const [label, title] = STATE[r._s];
    return h('span', { class: 'badge st-' + r._s, title, text: label });
  }
  function resultCard(item, P) {
    const r = item.r;
    const terms = [P.q, ...P.tokens, ...(item.why || []), ...(P.groups.length ? P.expanded : [])];
    const title = readable(r.objeto || 'Objeto não informado');
    const link = h('a', { href: contractHash(r.id) }, highlight(title, terms));
    const addVal = (growth(r) ?? 0) > 0.005;
    return h('article', { class: 'result' },
      h('div', { class: 'head' },
        h('div', null, badge(r), r.termos?.length ? h('span', { class: 'tag', text: r.termos.length + (r.termos.length > 1 ? ' termos' : ' termo') }) : null,
          r.modalidade ? h('span', { class: 'tag', text: r.modalidade }) : null),
        h('div', { class: 'value' }, h('strong', { text: brlShort(r._v) }),
          h('small', { text: r._x === 'implausivel' ? 'valor impossível no PNCP' : r._x === 'publicacao_repetida' ? 'publicação repetida: valor contado na de referência' : addVal ? 'valor atualizado' : 'valor global' }))),
      h('h3', { class: 'clamp' }, link),
      h('p', { class: 'meta' }, h('b', { text: r.fornecedor || 'Fornecedor não informado' }), r.cnpj ? ' · CNPJ ' + fmtCNPJ(r.cnpj) : ''),
      h('p', { class: 'meta', text: [orgName(r), r.unidade].filter(Boolean).join(' · ') }),
      h('p', { class: 'meta', text: `Contrato ${r.numero || '—'} · vigência ${dateBR(r.inicio)} a ${dateBR(endOf(r))} · publicado em ${dateBR(r.publicacao)}` }),
      sofOk(r) ? h('p', { class: 'meta' }, 'Pago até agora (SOF): ', h('b', { text: brl(r.sof.pago) }), pctPaid(r) !== null ? ` · ${fmtPct(pctPaid(r))} do valor contratado` : '') : null,
      item.why ? h('p', { class: 'meta' }, 'Encontrado por termo relacionado: ', h('b', { text: item.why.slice(0, 4).join(', ') })) : null,
      h('div', { class: 'row-links' }, h('a', { href: contractHash(r.id), text: 'Ver contrato completo' }), ext(r.url, 'Fonte oficial (PNCP) ↗')));
  }

  // ------------------------------------------------------------------ coverage of the collection
  // Pending publication windows per body (from meta.json), merged into continuous periods.
  function coverage(meta) {
    const by = {};
    for (const w of (meta && meta.janelas_pendentes) || []) {
      if (w && w.cnpj && w.inicio && w.fim) (by[w.cnpj] = by[w.cnpj] || []).push([w.inicio, w.fim]);
    }
    const next = d => { const t = new Date(d + 'T12:00:00Z'); t.setUTCDate(t.getUTCDate() + 1); return t.toISOString().slice(0, 10); };
    for (const c of Object.keys(by)) {
      const spans = by[c].sort((a, b) => a[0].localeCompare(b[0]));
      const merged = [];
      for (const [a, b] of spans) {
        const last = merged[merged.length - 1];
        if (last && a <= next(last[1])) { if (b > last[1]) last[1] = b; } else merged.push([a, b]);
      }
      by[c] = merged;
    }
    return { pending: by, known: !!meta };
  }
  const monthBR = d => { const [y, m] = d.split('-'); return ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez'][+m - 1] + '/' + y; };
  function pendingText(spans) {
    const parts = spans.slice(0, 3).map(([a, b]) => monthBR(a) === monthBR(b) ? monthBR(a) : `${monthBR(a)} a ${monthBR(b)}`);
    return parts.join(', ') + (spans.length > 3 ? ` e mais ${spans.length - 3} período${spans.length > 4 ? 's' : ''}` : '');
  }
  // 'completa' | 'incompleta' (some periods not consulted) | 'nao_coletado' (nothing collected yet) | 'sem_contratos'
  function orgStatus(cnpj, n) {
    const spans = DB.cobertura?.pending?.[cnpj];
    if (spans && spans.length) return { st: n ? 'incompleta' : 'nao_coletado', spans };
    return { st: n ? 'completa' : 'sem_contratos', spans: [] };
  }
  const STATUS_LABEL = { completa: 'completa', incompleta: 'coleta incompleta', nao_coletado: 'ainda não coletado', sem_contratos: 'nenhum contrato neste CNPJ' };
  // Records per monitored body: attributed by the purchasing unit (default) or by the publication's CNPJ,
  // which is what the collection consults and what the coverage status describes.
  function orgCounts(byPublication = false) {
    const counts = {};
    for (const c of Object.keys(DB.orgaos || {})) counts[c] = 0;
    for (const r of DB.registros) { const c = byPublication ? r.orgao_cnpj : orgOf(r); counts[c] = (counts[c] || 0) + 1; }
    return counts;
  }
  function incompleteOrgs() {
    const counts = orgCounts(true);
    return Object.keys(counts).filter(c => ['incompleta', 'nao_coletado'].includes(orgStatus(c, counts[c]).st));
  }
  // Notice for a single body whose collection is not complete.
  function orgCoverageNotice(cnpj) {
    if (!cnpj) return null;
    const n = DB.registros.filter(r => r.orgao_cnpj === cnpj).length;
    const { st, spans } = orgStatus(cnpj, n);
    if (st !== 'incompleta' && st !== 'nao_coletado') return null;
    return h('div', { class: 'notice', role: 'note' }, h('b', { text: st === 'nao_coletado' ? 'Órgão ainda não coletado. ' : 'Coleta incompleta. ' }),
      `Períodos ainda não consultados no PNCP para ${DB.orgaos?.[cnpj] || cnpj}: ${pendingText(spans)}. `,
      'A falta de contratos nesses períodos não significa que eles não existam. ', h('a', { href: '#/painel?ver=cobertura', text: 'Ver a cobertura de todos os órgãos' }), '.');
  }

  function coverageNotice() {
    if (DB.modo === 'amostra') {
      return h('div', { class: 'notice' }, h('b', { text: 'Base inicial de demonstração. ' }),
        `${DB.total} contratos reais do PNCP, consultados em ${dateBR(DB.periodo?.fim)}. A coleta automática diária substitui esta amostra pela base completa dos órgãos municipais monitorados.`);
    }
    const when = DB.gerado_em ? new Date(DB.gerado_em).toLocaleString('pt-BR', { timeZone: 'America/Sao_Paulo', dateStyle: 'short', timeStyle: 'short' }) : '';
    const missing = incompleteOrgs();
    if (missing.length) {
      return h('div', { class: 'notice' }, h('b', { text: 'Carga em andamento. ' }),
        `A base tem ${DB.total.toLocaleString('pt-BR')} contratos (atualizada em ${when}), mas ${missing.length} dos ${Object.keys(DB.orgaos || {}).length} órgãos ainda têm períodos não consultados no PNCP. Para esses órgãos, a falta de um contrato não significa que ele não exista. `,
        h('a', { href: '#/painel?ver=cobertura', text: 'Ver quais órgãos e períodos' }), '.');
    }
    const outage = (DB.avisos || []).some(a => /PNCP/.test(a));
    if (outage) {
      return h('div', { class: 'notice' }, h('b', { text: 'Atualização incompleta. ' }),
        `Na última tentativa (${when}), o PNCP não respondeu a todas as consultas. A base tem ${DB.total.toLocaleString('pt-BR')} contratos e as publicações mais recentes podem ainda não aparecer; a próxima coleta tenta de novo.`);
    }
    return h('div', { class: 'notice info' },
      `Base atualizada em ${when}: ${DB.total.toLocaleString('pt-BR')} contratos e notas de empenho dos ${Object.keys(DB.orgaos || {}).length} órgãos municipais acompanhados, consultados no PNCP desde ${dateBR(DB.periodo?.inicio)}. `,
      'Contratos que a Prefeitura não publicou no PNCP não aparecem aqui, e o PNCP quase não tem contratos dela anteriores a 2023. ', h('a', { href: '#/painel?ver=cobertura', text: 'Entenda a cobertura' }));
  }

  // The panel reads the same parameters as the search; its year defaults to the signature date, so the
  // kind of date always travels explicitly (d=pub or d=ass).
  function panelHash(p) {
    const q = new URLSearchParams();
    if (p.q) q.set('q', p.q);
    if (p.m && p.m !== 'all') q.set('m', p.m);
    if (p.v) q.set('v', p.v);
    if (p.o) q.set('o', p.o);
    if (p.a) { q.set('a', p.a); q.set('d', p.d === 'ass' ? 'ass' : 'pub'); }
    return '#/painel' + (q.toString() ? '?' + q : '');
  }
  function readParams() {
    const qs = location.hash.split('?')[1] || '';
    const u = new URLSearchParams(qs);
    return { q: u.get('q') || '', m: u.get('m') || 'all', v: u.get('v') || '', o: u.get('o') || '', a: u.get('a') || '',
      d: u.get('d') === 'ass' ? 'ass' : '', s: u.get('s') || '' };
  }
  function writeParams(p) {
    const u = new URLSearchParams();
    for (const [k, v] of Object.entries(p)) if (v && !(k === 'm' && v === 'all')) u.set(k, v);
    const s = u.toString();
    history.replaceState(null, '', s ? '#/busca?' + s : '#/');
  }

  function searchView() {
    const p = readParams();
    let limit = PAGE, last = null;

    const input = h('input', { type: 'search', id: 'q', name: 'q', value: p.q, autocomplete: 'off', enterkeyhint: 'search',
      'aria-label': 'Termo de pesquisa', placeholder: PLACEHOLDER[p.m] || PLACEHOLDER.all });
    const modes = h('fieldset', { class: 'modes' }, h('legend', { text: 'Pesquisar por' }),
      MODES.map(([v, label]) => h('label', null,
        h('input', { type: 'radio', name: 'm', value: v, checked: v === (FIELDS[p.m] ? p.m : 'all') }), h('span', { text: label }))));
    const sel = (name, label, options, value) => h('label', null, label,
      h('select', { name }, options.map(([v, t]) => { const o = h('option', { value: v, text: t }); if (v === value) o.selected = true; return o; })));
    const allCounts = orgCounts(), pubCounts = orgCounts(true);
    const orgOpts = [['', 'Todos os órgãos'], ...Object.keys(allCounts).map(c => {
      const st = orgStatus(c, pubCounts[c]).st;
      return [c, `${(DB.orgaos?.[c] || c)} (${allCounts[c]}${st === 'incompleta' || st === 'nao_coletado' ? ', ' + STATUS_LABEL[st] : ''})`];
    }).sort((a, b) => a[1].localeCompare(b[1], 'pt-BR'))];
    const years = [...new Set(DB.registros.flatMap(r => [yearOf(r, ''), yearOf(r, 'ass')]).filter(y => /^\d{4}$/.test(y)))].sort().reverse();
    const filters = h('details', { class: 'filters', open: !!(p.v || p.o || p.a || p.s) },
      h('summary', { text: 'Filtros e ordenação' }),
      h('div', { class: 'fgrid' },
        sel('v', 'Vigência', [['', 'Todas'], ['active', 'Vigentes'], ['ended', 'Prazo encerrado'], ['future', 'A iniciar'], ['unknown', 'Datas incompletas']], p.v),
        sel('o', 'Órgão', orgOpts, p.o),
        sel('a', 'Ano', [['', 'Todos'], ...years.map(y => [y, y])], p.a),
        sel('d', 'O ano se refere à', [['', 'publicação no PNCP'], ['ass', 'assinatura do contrato']], p.d),
        sel('s', 'Ordenar', [['', 'Relevância'], ['rec', 'Mais recentes'], ['maior', 'Maior valor'], ['menor', 'Menor valor'], ['fim', 'Vencem primeiro']], p.s)));
    const form = h('form', { class: 'search', role: 'search' }, modes,
      h('div', { class: 'qrow' }, input, h('button', { class: 'btn primary', type: 'submit', text: 'Pesquisar contratos' })),
      h('p', { class: 'hint', id: 'mode-hint' }), filters);

    const stats = h('div', { class: 'stats', 'aria-live': 'polite' });
    const expanded = h('p', { class: 'expanded' });
    const droppedBox = h('div');
    const list = h('div', { id: 'results' });
    const more = h('button', { class: 'btn', id: 'more', type: 'button', text: 'Ver mais resultados', hidden: true });
    const heading = h('h2', { text: 'Contratos' });
    const csvBtn = h('button', { class: 'btn small', type: 'button', text: 'Baixar resultados (CSV)' });
    const shareBtn = h('button', { class: 'btn small', type: 'button', text: 'Copiar link desta pesquisa' });
    const panelBtn = h('a', { class: 'btn small', href: '#/painel', text: 'Analisar no painel' });
    const watchBox = h('div');

    const hero = h('section', { class: 'hero' },
      h('h1', { text: 'Pesquise os contratos da Prefeitura de São Paulo' }),
      h('p', { class: 'lead', text: 'Por número, empresa, CNPJ, finalidade ou órgão. Você não precisa conhecer os termos técnicos: buscamos também as palavras usadas nos contratos.' }),
      form,
      h('div', { class: 'suggest' }, h('h2', { text: 'Pesquisas sugeridas' }),
        h('div', { class: 'chips' }, SUGGESTIONS.map(([label, q]) => h('button', { type: 'button', text: label, onclick: () => {
          form.elements.m.value = 'objeto'; input.value = q; limit = PAGE; update(true);
        } })))));

    app.replaceChildren(hero, panoramaStrip(), coverageNotice(), watchBox, stats,
      h('div', { class: 'toolbar' }, heading, h('div', { class: 'actions' }, panelBtn, shareBtn, csvBtn)), droppedBox, expanded, list, more);

    function params() {
      const f = form.elements;
      return { q: input.value.trim(), m: f.m.value, v: f.v.value, o: f.o.value, a: f.a.value, d: f.d.value, s: f.s.value };
    }
    function renderWatch() {
      const watch = store.get('fsp.watch', []);
      watchBox.replaceChildren();
      if (!watch.length) return;
      const chips = watch.map(w => {
        const mine = DB.registros.filter(r => r._i.cnpjs.includes(w.cnpj));
        const n = mine.length;
        let novos, mudados = 0;
        if (Array.isArray(w.ids)) {  // contracts seen, by id: new ones and ones changed since the last look
          const seen = new Set(w.ids);
          novos = mine.filter(r => !seen.has(r.id)).length;
          mudados = mine.filter(r => seen.has(r.id) && changedAt(r) > (w.visto_em || '')).length;
        } else {
          novos = Math.max(0, n - (w.visto || 0));  // lists saved before ids were kept
        }
        return h('button', { type: 'button', class: 'btn small', onclick: () => {
          form.elements.m.value = 'fornecedor'; input.value = fmtCNPJ(w.cnpj); update(true);
          markSeen(w, mine); store.set('fsp.watch', watch); renderWatch();
        } }, `${shorten(w.nome || fmtCNPJ(w.cnpj), 40)} · ${n}`,
          novos ? h('span', { class: 'badge st-future', text: `+${novos} novo${novos > 1 ? 's' : ''}` }) : null,
          mudados ? h('span', { class: 'badge st-future', text: `${mudados} alterado${mudados > 1 ? 's' : ''}` }) : null);
      });
      watchBox.append(h('div', { class: 'notice info' }, h('b', { text: 'Empresas que você acompanha neste navegador: ' }), h('div', { class: 'chips' }, chips)));
    }
    function render() {
      const p = params();
      const { P, items } = runSearch(p);
      last = items;
      input.placeholder = PLACEHOLDER[p.m] || PLACEHOLDER.all;
      document.getElementById('mode-hint').textContent = p.m === 'local'
        ? 'Endereços, ruas e bairros só são encontrados quando aparecem no texto do contrato. A base não tem geolocalização.'
        : p.m === 'objeto' || p.m === 'all' ? 'A busca por finalidade inclui termos relacionados (ex.: “enchentes” também procura drenagem e galerias pluviais).' : '';
      const active = items.filter(x => x.r._s === 'active').length;
      const valued = items.filter(x => typeof x.r._v === 'number');
      const total = items.reduce((a, x) => a + summable(x.r), 0);
      const odd = items.filter(x => x.r._x === 'implausivel').length;
      // A copy is never summed. When its reference publication is outside these results, say where its value is.
      const shown = new Set(items.map(x => x.r.id));
      const copyRows = items.filter(x => x.r._x === 'publicacao_repetida');
      const copies = copyRows.filter(x => shown.has(x.r.repeticao.canonico)).length;
      const isolated = copyRows.filter(x => !shown.has(x.r.repeticao.canonico)).map(x => x.r);
      stats.replaceChildren(
        h('div', { class: 'stat' }, h('small', { text: 'Contratos encontrados' }), h('strong', { text: items.length.toLocaleString('pt-BR') })),
        h('div', { class: 'stat' }, h('small', { text: 'Vigentes pelo prazo publicado' }), h('strong', { text: active.toLocaleString('pt-BR') })),
        h('div', { class: 'stat' }, h('small', { text: 'Soma dos valores contratados' }), h('strong', { text: valued.length ? brlShort(total) : '—' }),
          h('em', { text: (() => { const paid = items.filter(x => sofOk(x.r)); return paid.length
            ? `pago até agora: ${brlShort(paid.reduce((a, x) => a + x.r.sof.pago, 0))}, em ${paid.length.toLocaleString('pt-BR')} de ${items.length.toLocaleString('pt-BR')} contrato${items.length > 1 ? 's' : ''} já cruzado${items.length > 1 ? 's' : ''} com o SOF`
            : `${valued.length} de ${items.length} com valor · não é valor pago${odd ? ` · ${odd} com valor impossível no PNCP, fora da soma` : ''}${copies ? ` · ${copies} ${copies > 1 ? 'publicações repetidas' : 'publicação repetida'} do mesmo contrato, somada${copies > 1 ? 's' : ''} uma vez` : ''}${isolated.length ? ` · ${isolated.length} publicação repetida com valor contado na de referência, fora deste resultado` : ''}`; })() })));
      heading.textContent = p.q ? `Resultados para “${shorten(p.q, 40)}”` : (p.v || p.o || p.a ? 'Contratos filtrados' : 'Publicados mais recentemente');
      expanded.replaceChildren();
      droppedBox.replaceChildren();
      panelBtn.href = panelHash(p);
      const orgNote = orgCoverageNotice(p.o);
      if (orgNote) droppedBox.append(orgNote);
      if (isolated.length) {
        droppedBox.append(h('div', { class: 'notice', role: 'note' }, h('b', { text: 'Publicação repetida. ' }),
          ...isolated.slice(0, 3).flatMap((r, i) => [i ? ' ' : '', 'O valor de ', h('a', { href: contractHash(r.id), text: r.numero || r.id }),
            ' está contado na publicação de referência do mesmo contrato, ', h('a', { href: contractHash(r.repeticao.canonico), text: r.repeticao.canonico }), ', que não está neste resultado.']),
          isolated.length > 3 ? ` E mais ${isolated.length - 3}.` : '', ' Por isso ele não entra na soma acima.'));
      }
      if (P.dropped && items.length) {
        droppedBox.append(h('div', { class: 'notice', role: 'note' }, 'Nenhum contrato traz também ', h('b', { text: '“' + P.dropped.join(' ') + '”' }),
          '. Mostramos os contratos do assunto pesquisado sem essa palavra. A base não tem localização: bairros e regiões só aparecem quando estão escritos no contrato.'));
      }
      if (P.groups.length && p.m !== 'numero' && p.m !== 'fornecedor') {
        expanded.append('Também procuramos por: ', h('b', { text: P.expanded.slice(0, 12).join(', ') }));
      }
      list.replaceChildren();
      if (!items.length) {
        list.append(h('div', { class: 'empty' }, h('p', { text: 'Nenhum contrato encontrado nesta base.' }),
          h('p', { text: 'Isso não prova que o contrato não existe: ele pode não ter sido publicado no PNCP ou pertencer a um órgão ainda não monitorado. Tente outro modo de busca ou consulte diretamente o ' }, ext('https://pncp.gov.br/app/contratos', 'PNCP'), '.')));
      }
      for (const item of items.slice(0, limit)) list.append(resultCard(item, P));
      more.hidden = limit >= items.length;
    }
    let timer;
    function update(now) {
      clearTimeout(timer);
      const go = () => { limit = PAGE; writeParams(params()); render(); };
      if (now) go(); else timer = setTimeout(go, 200);
    }
    form.addEventListener('submit', e => { e.preventDefault(); update(true); input.blur(); list.scrollIntoView({ behavior: 'smooth', block: 'start' }); });
    input.addEventListener('input', () => update(false));
    form.addEventListener('change', e => { if (e.target !== input) update(true); });
    more.addEventListener('click', () => { limit += PAGE; render(); });
    shareBtn.addEventListener('click', () => copy(location.href));
    csvBtn.addEventListener('click', () => downloadCSV(last.map(x => x.r)));
    renderWatch();
    render();
  }

  function downloadCSV(records) {
    const keys = ['id', 'numero', 'processo', 'orgao', 'unidade', 'fornecedor', 'cnpj', 'objeto', 'modalidade', 'valor_inicial', 'valor_global', 'valor_atual', 'valor_empenhado_sof', 'valor_liquidado_sof', 'valor_pago_sof', 'inicio', 'fim', 'situacao', 'publicacao', 'url'];
    const sofKey = { valor_empenhado_sof: 'empenhado', valor_liquidado_sof: 'liquidado', valor_pago_sof: 'pago' };
    const esc = v => '"' + String(v ?? '').replace(/^[=+\-@\t\r]/, "'$&").replace(/"/g, '""') + '"';
    const rows = records.map(r => keys.map(k => esc(sofKey[k] ? (sofOk(r) ? r.sof[sofKey[k]] : '') : k === 'valor_atual' ? r._v : k === 'situacao' ? STATE[r._s][0] : k === 'orgao' ? orgName(r) : k === 'fim' ? endOf(r) : r[k])).join(';'));
    const blob = new Blob(['﻿' + [keys.join(';'), ...rows].join('\r\n')], { type: 'text/csv;charset=utf-8' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = 'fiscaliza-sp-resultados.csv';
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  }

  // ------------------------------------------------------------------ contract page
  const fact = (label, value, extra) => h('div', null, h('small', { text: label }), h('strong', { text: value || 'Não informado' }), extra || null);
  function publicSupplier(x) {
    const kind = String(x.tipoPessoa || '').toUpperCase(), ni = digits(x.niFornecedor), name = String(x.nomeRazaoSocialFornecedor || '').trim();
    if (kind === 'PJ' || (!kind && ni.length === 14)) return [scrubName(name), ni.length === 14 ? ni : ''];
    if (kind === 'PE') return [scrubName(name), ''];
    return name || ni ? ['Pessoa física (identificação omitida)', ''] : ['', ''];
  }
  const day = s => /^\d{4}-\d{2}-\d{2}/.test(s || '') ? s.slice(0, 10) : '';
  function liveTermo(t) {
    const [fornecedor, cnpj] = publicSupplier(t);
    return { numero: t.numeroTermoContrato, tipo: t.tipoTermoContratoNome || 'Termo', objeto: scrubCpf(t.objetoTermoContrato || t.informativoObservacao),
      assinatura: day(t.dataAssinatura), fim: day(t.dataVigenciaFim), valor_global: typeof t.valorGlobal === 'number' ? t.valorGlobal : undefined,
      valor_acrescido: typeof t.valorAcrescido === 'number' ? t.valorAcrescido : undefined, prazo_dias: t.prazoAditadoDias || undefined, fornecedor, cnpj };
  }
  function liveArquivo(a) {
    const url = String(a.url || a.uri || '');
    return url.startsWith('https://pncp.gov.br/') ? { titulo: scrubCpf(a.titulo) || 'Documento', tipo: a.tipoDocumentoNome, data: day(a.dataPublicacaoPncp), url } : null;
  }
  async function fetchLive(r, kind) {
    const m = /^(\d{14})-2-(\d+)\/(\d{4})$/.exec(r.id);
    if (!m) throw new Error('id');
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), 12000);
    try {
      const res = await fetch(`https://pncp.gov.br/api/pncp/v1/orgaos/${m[1]}/contratos/${m[3]}/${Number(m[2])}/${kind}`, { signal: ctl.signal });
      if (res.status === 204 || res.status === 404) return [];
      if (!res.ok) throw new Error('HTTP ' + res.status);
      const j = await res.json();
      return Array.isArray(j) ? j : (j.data || []);
    } finally { clearTimeout(timer); }
  }
  function termosList(termos) {
    if (!termos.length) return h('p', { class: 'meta', text: 'Nenhum termo aditivo ou apostilamento publicado no PNCP para este contrato.' });
    return h('ul', { class: 'list' }, termos.map(t => h('li', null,
      h('div', { class: 'top-line' }, h('span', { text: `${t.tipo || 'Termo'} ${t.numero || ''}`.trim() }),
        h('span', { text: typeof t.valor_global === 'number' ? brl(t.valor_global) : '' })),
      t.objeto ? h('p', { text: readable(t.objeto) }) : null,
      h('small', { text: [t.assinatura && 'Assinado em ' + dateBR(t.assinatura), t.fim && 'vigência até ' + dateBR(t.fim),
        typeof t.valor_acrescido === 'number' && t.valor_acrescido ? 'acréscimo de ' + brl(t.valor_acrescido) : '',
        t.prazo_dias ? `prazo aditado: ${t.prazo_dias} dias` : '', t.fornecedor ? `fornecedor: ${t.fornecedor}` : ''].filter(Boolean).join(' · ') }))));
  }
  function arquivosList(arquivos, r) {
    if (!arquivos.length) return h('p', { class: 'meta' }, 'Nenhum documento anexado no PNCP. ', ext(r.url, 'Conferir na página oficial ↗'));
    return h('ul', { class: 'list' }, arquivos.map(a => h('li', null,
      h('div', { class: 'top-line' }, ext(a.url, (a.titulo || 'Documento') + ' ↗'), h('small', { text: a.tipo || '' })),
      a.data ? h('small', { text: 'Publicado em ' + dateBR(a.data) }) : null)));
  }

  // Confirmed repeated publications of the same obligation: shown only for 'confirmada' groups.
  function linkedPublications(r) {
    const rep = r.repeticao;
    if (rep?.situacao !== 'confirmada' || !rep.canonico) return null;
    const others = DB.registros.filter(x => x !== r && x.repeticao?.grupo === rep.grupo);
    const isRef = rep.canonico === r.id;
    return h('div', { class: 'notice info', role: 'note' }, h('b', { text: 'Publicações vinculadas. ' }),
      'Este instrumento tem mais de uma publicação no PNCP, e a conferência documental mostrou que elas são a mesma obrigação contratual. Os registros originais foram mantidos, mas o valor entra uma única vez nos totais do Fiscaliza SP',
      isRef ? ', por esta publicação. ' : '. Esta publicação não entra nas somas; a de referência é ',
      ...(isRef ? ['Outra publicação: '] : []),
      ...others.flatMap((x, i) => [i ? ', ' : '', h('a', { href: contractHash(x.id), text: x.id })]), '. ',
      h('a', { href: REPO + '/blob/main/VALIDACAO.md', target: '_blank', rel: 'noopener', text: 'Registro da conferência' }), '.');
  }

  function contractView(id, fromSearch) {
    const r = DB.registros.find(x => x.id === id);
    if (!r) {
      app.replaceChildren(h('a', { class: 'back', href: '#/', text: '← Voltar à busca' }),
        h('div', { class: 'empty' }, h('p', { text: 'Contrato não encontrado nesta base.' }),
          /^\d{14}-2-\d+\/\d{4}$/.test(id) ? ext(`https://pncp.gov.br/app/contratos/${id.slice(0, 14)}/${id.slice(-4)}/${Number(id.split('-2-')[1].split('/')[0])}`, 'Procurar no PNCP ↗') : null));
      return;
    }
    const title = readable(r.objeto || 'Objeto não informado');
    document.title = shorten(title, 70) + ' · Fiscaliza SP';
    const atual = r._v, original = baseValue(r);
    const pct = growth(r);
    const hasAmendValue = amendedValue(r) !== null;
    const end = endOf(r);
    let progress = null;
    if (r.inicio && end) {
      const a = Date.parse(r.inicio), b = Date.parse(end), n = Date.parse(todaySP);
      const frac = Math.min(1, Math.max(0, (n - a) / Math.max(1, b - a)));
      const fill = h('i');
      fill.style.width = (frac * 100).toFixed(1) + '%';
      progress = h('div', { class: 'timeline' },
        h('div', { class: 'meta', text: r._s === 'active' ? `${Math.round(frac * 100)}% do prazo de vigência já decorrido` : STATE[r._s][1] }),
        h('div', { class: 'bar', role: 'img', 'aria-label': `${Math.round(frac * 100)}% do prazo decorrido` }, fill),
        h('div', { class: 'ends' }, h('span', { text: 'Início ' + dateBR(r.inicio) }), h('span', { text: 'Fim ' + dateBR(end) })));
    }
    const url = siteBase() + contractHash(r.id);
    const shareText = `Contrato da Prefeitura de São Paulo: ${shorten(title, 110)} · ${brl(atual)} · ${r.fornecedor || ''}`;
    const watch = store.get('fsp.watch', []);
    const watching = r.cnpj && watch.some(w => w.cnpj === r.cnpj);
    const watchBtn = r.cnpj ? h('button', { class: 'btn small', type: 'button', text: watching ? 'Deixar de acompanhar a empresa' : 'Acompanhar esta empresa', onclick: () => {
      const list = store.get('fsp.watch', []);
      const i = list.findIndex(w => w.cnpj === r.cnpj);
      if (i >= 0) list.splice(i, 1);
      else list.push(markSeen({ cnpj: r.cnpj, nome: r.fornecedor }, DB.registros.filter(x => x._i.cnpjs.includes(r.cnpj))));
      store.set('fsp.watch', list);
      watchBtn.textContent = i >= 0 ? 'Acompanhar esta empresa' : 'Deixar de acompanhar a empresa';
      toast(i >= 0 ? 'Empresa removida' : 'Empresa adicionada. Contratos novos ou alterados aparecem destacados na busca.');
    } }) : null;
    const sameSupplier = r.cnpj ? DB.registros.filter(x => x._i.cnpjs.includes(r.cnpj)).length : 0;

    const termosBox = h('div');
    const arquivosBox = h('div');
    const detailNote = h('p', { class: 'source-note' });
    if (r.detalhes_em) {
      termosBox.append(termosList(r.termos || []));
      arquivosBox.append(arquivosList(r.arquivos || [], r));
      detailNote.textContent = `Aditivos e documentos coletados do PNCP em ${dateBR(r.detalhes_em)}.`;
    } else {
      termosBox.append(h('p', { class: 'meta', text: 'Consultando o PNCP…' }));
      arquivosBox.append(h('p', { class: 'meta', text: 'Consultando o PNCP…' }));
      Promise.allSettled([fetchLive(r, 'termos'), fetchLive(r, 'arquivos')]).then(([t, a]) => {
        const fail = box => box.replaceChildren(h('p', { class: 'meta' }, 'Não foi possível consultar agora. ', ext(r.url, 'Ver na página oficial do PNCP ↗')));
        if (t.status === 'fulfilled') termosBox.replaceChildren(termosList(t.value.map(liveTermo).sort((x, y) => (x.assinatura || '').localeCompare(y.assinatura || '')))); else fail(termosBox);
        if (a.status === 'fulfilled') arquivosBox.replaceChildren(arquivosList(a.value.map(liveArquivo).filter(Boolean), r)); else fail(arquivosBox);
        if (t.status === 'fulfilled' || a.status === 'fulfilled') detailNote.textContent = 'Aditivos e documentos consultados agora, diretamente na API do PNCP.';
      });
    }

    const doc = h('article', { class: 'doc' },
      h('div', null, badge(r), r.tipo ? h('span', { class: 'tag', text: r.tipo }) : null, r.categoria ? h('span', { class: 'tag', text: r.categoria }) : null),
      h('h1', { tabindex: '-1', text: shorten(title, 220) }),
      h('p', { class: 'sub', text: `Contrato nº ${r.numero || '—'} · ${orgName(r)}${r.unidade ? ' · ' + r.unidade : ''}` }),
      r._x === 'implausivel' ? h('div', { class: 'notice', role: 'note', text: 'Valor impossível no PNCP: provavelmente o órgão digitou outro número (por exemplo, o do processo) no campo de valor. Este contrato fica fora de todas as somas do site; confira o valor no documento oficial.' }) : null,
      linkedPublications(r),
      h('div', { class: 'kpis' },
        h('div', { class: 'kpi' }, h('small', { text: 'Valor global original' }), h('strong', { text: brlShort(original) }), h('em', { text: brl(original) })),
        h('div', { class: 'kpi' }, h('small', { text: 'Valor atualizado' }), h('strong', { text: brlShort(atual) }),
          h('em', { text: hasAmendValue ? 'conforme último termo publicado' : 'sem termo que altere o valor' })),
        h('div', { class: 'kpi' }, h('small', { text: 'Variação por termos aditivos' }),
          h('strong', { text: pct === null ? '—' : (pct > 0 ? '+' : '') + (pct * 100).toLocaleString('pt-BR', { maximumFractionDigits: 1 }) + '%' }),
          h('em', { text: pct === null ? (r.detalhes_em ? 'nenhum termo com valor publicado' : 'aditivos ainda não verificados') : 'em relação ao valor global original; veja o tipo de cada termo abaixo' })),
        sofOk(r)
          ? h('div', { class: 'kpi' }, h('small', { text: 'Valor pago (SOF)' }), h('strong', { text: brlShort(r.sof.pago) }),
              h('em', { text: pctPaid(r) !== null ? `${fmtPct(pctPaid(r))} do valor contratado` : brl(r.sof.pago) }))
          : h('div', { class: 'kpi' }, h('small', { text: 'Valor pago' }), h('strong', { text: sofState(r)[0] }), h('em', { text: sofState(r)[1] }))),
      progress,
      sofOk(r) ? (() => {
        const base = Math.max(r._v || 0, r.sof.empenhado || 0, r.sof.pago || 0) || 1;
        const seg = (v, cls) => { const i = h('i', { class: cls }); i.style.width = (100 * Math.min(1, (v || 0) / base)).toFixed(1) + '%'; return i; };
        return h('section', { class: 'section' }, h('h2', { text: 'Execução financeira' }),
          h('div', { class: 'paybars', role: 'img', 'aria-label': `Empenhado ${brl(r.sof.empenhado)}, liquidado ${brl(r.sof.liquidado)}, pago ${brl(r.sof.pago)}, contratado ${brl(r._v)}` },
            h('div', null, h('span', { text: 'Contratado' }), h('div', { class: 'bar' }, seg(r._v, 'b-contr')), h('b', { text: brlShort(r._v) })),
            h('div', null, h('span', { text: 'Empenhado' }), h('div', { class: 'bar' }, seg(r.sof.empenhado, 'b-emp')), h('b', { text: brlShort(r.sof.empenhado) })),
            h('div', null, h('span', { text: 'Liquidado' }), h('div', { class: 'bar' }, seg(r.sof.liquidado, 'b-liq')), h('b', { text: brlShort(r.sof.liquidado) })),
            h('div', null, h('span', { text: 'Pago' }), h('div', { class: 'bar' }, seg(r.sof.pago, 'b-pago')), h('b', { text: brlShort(r.sof.pago) }))),
          r.sof.status === 'forte_ressalva' ? h('div', { class: 'notice' }, 'O registro do SOF tem o mesmo número de contrato, mas o valor principal difere do PNCP (', brl(r.sof.principal), ' no SOF). Pode haver reajuste, aditamento ou registro desatualizado em uma das fontes.') : null,
          h('p', { class: 'meta', text: 'Empenhado: valor reservado no orçamento. Liquidado: serviço ou entrega atestado pela Prefeitura. Pago: valor efetivamente transferido à empresa.' }),
          h('div', { class: 'facts' },
            fact('Nº do contrato no SOF', r.sof.numero || String(r.sof.codigo || '')),
            fact('Aditamentos registrados no SOF', brl(r.sof.aditamentos)),
            fact('Reajustes registrados no SOF', brl(r.sof.reajustes)),
            fact('Empenhos anulados', brl(r.sof.anulado)),
            fact('Registros no SOF', String(r.sof.registros || 1), r.sof.registros > 1 ? h('small', { text: 'só o registro correspondente a este contrato é usado; os demais não são somados' }) : null),
            fact('Consultado em', dateBR(r.sof.em))),
          h('p', { class: 'source-note', text: 'Fonte: Sistema de Orçamento e Finanças (SOF) da Prefeitura de São Paulo, via API-SOF. O registro é localizado pelo processo e pelo CNPJ da empresa e só é exibido quando traz o mesmo número de contrato, de um órgão compatível. Valor igual, sozinho, não basta. Atualizado semanalmente para contratos em andamento.' }));
      })() : null,
      h('section', { class: 'section' }, h('h2', { text: 'Dados do contrato' }),
        h('div', { class: 'facts' },
          fact('Empresa contratada', r.fornecedor, r.cnpj ? h('a', { href: '#/busca?m=fornecedor&q=' + r.cnpj, text: `CNPJ ${fmtCNPJ(r.cnpj)} · ${sameSupplier} contrato${sameSupplier > 1 ? 's' : ''} nesta base` }) : null),
          fact('Órgão contratante', orgName(r), h('small', { text: orgOf(r) !== r.orgao_cnpj
            ? `Publicado no PNCP com o CNPJ ${fmtCNPJ(r.orgao_cnpj)} (${DB.orgaos?.[r.orgao_cnpj] || r.orgao}); atribuído a este órgão pela unidade compradora informada no PNCP.`
            : 'CNPJ ' + fmtCNPJ(r.orgao_cnpj) })),
          fact('Unidade', r.unidade),
          fact('Modalidade da contratação', r.modalidade, r.amparo ? h('small', { text: r.amparo }) : null),
          fact('Processo administrativo', r.processo),
          fact('Número do contrato', r.numero),
          fact('Assinatura', dateBR(r.assinatura)),
          fact('Vigência', `${dateBR(r.inicio)} a ${dateBR(end)}`, end !== r.fim && r.fim ? h('small', { text: `original: até ${dateBR(r.fim)}` }) : null),
          fact('Publicação no PNCP', dateBR(r.publicacao)),
          fact('Parcelas', r.parcelas ? `${r.parcelas} × ${brl(r.valor_parcela)}` : ''),
          typeof r.valor_inicial === 'number' && r.valor_inicial !== r.valor_global
            ? fact('Valor inicial informado', brl(r.valor_inicial), h('small', { text: 'campo do PNCP que pode corresponder a uma parcela ou período, não ao total' })) : null,
          fact('Identificador PNCP', r.id),
          fact('Licitação / compra de origem', r.compra, r.compra_url ? ext(r.compra_url, 'Abrir edital e resultado ↗') : null))),
      h('section', { class: 'section' }, h('h2', { text: 'Objeto (texto oficial)' }), h('p', { class: 'objeto', text: r.objeto || 'Não informado' }),
        r.info ? h('p', { class: 'meta', text: 'Informação complementar: ' + r.info }) : null),
      h('section', { class: 'section' }, h('h2', { text: 'Aditamentos e apostilamentos' }), termosBox),
      h('section', { class: 'section' }, h('h2', { text: 'Documentos oficiais' }), arquivosBox, detailNote),
      h('section', { class: 'section' }, h('h2', { text: 'Ainda não disponível nesta base' }),
        h('p', { class: 'meta', text: 'Estas informações não estão disponíveis de forma estruturada nas fontes usadas. Elas fazem parte das próximas etapas do projeto e podem constar nos documentos acima ou no processo administrativo.' }),
        h('div', { class: 'unavailable' }, [...(sofOk(r) ? [['Notas fiscais e pagamentos individuais', 'detalhe por nota de liquidação']] : [['Valor pago e empenhos', 'ainda não localizado no SOF']]), ['Justificativa da contratação', 'consta no processo/edital'],
          ['Locais exatos de execução', 'sem geolocalização no PNCP'], ['Fiscal do contrato', 'publicado em atos próprios'],
          ['Ordens de serviço e medições', 'documentos internos da execução'], ['Histórico de intervenções no mesmo local', 'módulo de investigação']]
          .map(([a, b]) => h('div', null, h('b', { text: a }), b)))),
      h('div', { class: 'share' },
        navigator.share ? h('button', { class: 'btn', type: 'button', text: 'Compartilhar', onclick: () => navigator.share({ title: 'Fiscaliza SP', text: shareText, url }).catch(() => {}) }) : null,
        ext('https://wa.me/?text=' + encodeURIComponent(shareText + '\n' + url), 'Enviar pelo WhatsApp', 'btn'),
        h('button', { class: 'btn', type: 'button', text: 'Copiar link permanente', onclick: () => copy(url) }),
        watchBtn,
        ext(r.url, 'Fonte oficial no PNCP ↗', 'btn')),
      h('p', { class: 'source-note', text: 'Todas as informações desta página vêm de registros oficiais: o PNCP (contrato, termos e documentos) e o SOF da Prefeitura (execução financeira). O Fiscaliza SP não altera valores nem faz acusações; apenas organiza dados públicos.' }));

    app.replaceChildren(h('a', { class: 'back', href: '#/', text: '← Voltar à busca', onclick: e => { if (fromSearch) { e.preventDefault(); history.back(); } } }), doc);
    doc.querySelector('h1').focus({ preventScroll: true });
  }


  // ------------------------------------------------------------------ monitor (novidades)
  const addDays = (iso, n) => { const d = new Date(iso + 'T12:00:00Z'); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10); };
  const pctAdd = growth;
  function miniRow(r, side, note) {
    return h('li', null,
      h('div', { class: 'top-line' }, h('a', { href: contractHash(r.id), text: shorten(readable(r.objeto || 'Objeto não informado'), 150) }),
        h('span', { class: 'value-inline', text: side })),
      h('small', { text: [r.fornecedor || 'Fornecedor não informado', orgName(r), note].filter(Boolean).join(' · ') }));
  }
  function pagedList(rows, render, empty, step = 10) {
    const box = h('div');
    let n = step;
    const draw = () => {
      box.replaceChildren();
      if (!rows.length) { box.append(h('p', { class: 'meta', text: empty })); return; }
      box.append(h('ul', { class: 'list' }, rows.slice(0, n).map(render)));
      if (n < rows.length) box.append(h('button', { class: 'btn small', type: 'button', text: `Mostrar mais (${rows.length - n})`, onclick: () => { n += step * 2; draw(); } }));
    };
    draw();
    return box;
  }
  function monitorView() {
    document.title = 'Novidades · Fiscaliza SP';
    const u = new URLSearchParams(location.hash.split('?')[1] || '');
    const days = ['7', '30', '90'].includes(u.get('d')) ? Number(u.get('d')) : 30;
    const org = u.get('o') || '';
    const since = addDays(todaySP, -days), horizon = addDays(todaySP, 90);
    const pool = DB.registros.filter(r => !org || orgOf(r) === org);

    const novos = pool.filter(r => (r.publicacao || '') >= since).sort((a, b) => (b.publicacao || '').localeCompare(a.publicacao || '') || (b._v ?? 0) - (a._v ?? 0));
    const termos = [];
    for (const r of pool) for (const t of r.termos || []) {
      const d = t.publicacao || t.assinatura || '';
      if (d >= since) termos.push({ r, t, d });
    }
    termos.sort((a, b) => b.d.localeCompare(a.d));
    const vencendo = pool.filter(r => r._s === 'active' && endOf(r) <= horizon).sort((a, b) => endOf(a).localeCompare(endOf(b)));
    const acima = pool.filter(r => (pctAdd(r) ?? 0) > 0.005).sort((a, b) => pctAdd(b) - pctAdd(a));
    const kinds = r => { const k = new Set(); for (const t of r.termos || []) for (const a of t.altera || []) k.add(a); return [...k]; };
    const detailed = pool.filter(r => r.detalhes_em).length;
    const sum = rows => rows.reduce((a, r) => a + (typeof r._v === 'number' ? r._v : 0), 0);

    const counts = {};
    for (const r of DB.registros) counts[orgOf(r)] = (counts[orgOf(r)] || 0) + 1;
    const orgSel = h('select', { 'aria-label': 'Órgão' }, [['', 'Todos os órgãos'], ...Object.keys(counts).map(c => [c, DB.orgaos?.[c] || c]).sort((a, b) => a[1].localeCompare(b[1], 'pt-BR'))]
      .map(([v, t]) => { const o = h('option', { value: v, text: t }); if (v === org) o.selected = true; return o; }));
    const periodSel = h('select', { 'aria-label': 'Período' }, [['7', 'Últimos 7 dias'], ['30', 'Últimos 30 dias'], ['90', 'Últimos 90 dias']]
      .map(([v, t]) => { const o = h('option', { value: v, text: t }); if (Number(v) === days) o.selected = true; return o; }));
    const go = () => { const q = new URLSearchParams(); if (periodSel.value !== '30') q.set('d', periodSel.value); if (orgSel.value) q.set('o', orgSel.value); location.hash = '#/novidades' + (q.toString() ? '?' + q : ''); };
    periodSel.addEventListener('change', go); orgSel.addEventListener('change', go);

    const feedLink = org ? `data/rss/${org}.xml` : 'data/novos.xml';
    const section = (title, intro, body) => h('section', { class: 'section' }, h('h2', { text: title }), intro ? h('p', { class: 'meta', text: intro }) : null, body);

    app.replaceChildren(h('article', { class: 'doc' },
      h('h1', { tabindex: '-1', text: 'Novidades e alertas' }),
      h('p', { class: 'sub', text: 'O que foi publicado, alterado ou está para vencer nos contratos da Prefeitura. Atualizado a cada coleta no PNCP.' }),
      h('div', { class: 'fgrid monitor-filters' }, h('label', null, 'Período', periodSel), h('label', null, 'Órgão', orgSel)),
      h('div', { class: 'kpis' },
        h('div', { class: 'kpi' }, h('small', { text: 'Contratos publicados' }), h('strong', { text: novos.length.toLocaleString('pt-BR') }), h('em', { text: brlShort(sum(novos)) + ' contratados' })),
        h('div', { class: 'kpi' }, h('small', { text: 'Termos aditivos e apostilamentos' }), h('strong', { text: termos.length.toLocaleString('pt-BR') }), h('em', { text: `aditivos coletados em ${detailed.toLocaleString('pt-BR')} de ${pool.length.toLocaleString('pt-BR')} contratos` })),
        h('div', { class: 'kpi' }, h('small', { text: 'Vencem em até 90 dias' }), h('strong', { text: vencendo.length.toLocaleString('pt-BR') }), h('em', { text: 'podem ser prorrogados ou recontratados' })),
        h('div', { class: 'kpi' }, h('small', { text: 'Contratos com valor alterado por termo' }), h('strong', { text: acima.length.toLocaleString('pt-BR') }), h('em', { text: 'entre os contratos já verificados' }))),
      h('div', { class: 'share' },
        h('a', { class: 'btn small', href: feedLink, text: org ? 'RSS deste órgão' : 'RSS de novos contratos' }),
        h('a', { class: 'btn small', href: 'data/aditivos.xml', text: 'RSS de termos aditivos' }),
        h('a', { class: 'btn small', href: '#/sobre', text: 'Como receber alertas' })),
      section(`Contratos publicados nos últimos ${days} dias`, null,
        pagedList(novos, r => miniRow(r, brlShort(r._v), 'publicado em ' + dateBR(r.publicacao)), 'Nenhum contrato publicado no período.')),
      section(`Termos aditivos e apostilamentos nos últimos ${days} dias`,
        detailed < pool.length ? `A coleta de aditivos ainda está em andamento (${Math.round(100 * detailed / Math.max(1, pool.length))}% dos contratos verificados). A lista cresce a cada atualização.` : null,
        pagedList(termos, ({ r, t, d }) => miniRow(r, typeof t.valor_global === 'number' ? brlShort(t.valor_global) : (t.tipo || 'Termo'),
          `${t.tipo || 'Termo'} ${t.numero || ''} em ${dateBR(d)}${t.objeto ? ': ' + shorten(readable(t.objeto), 90) : ''}`), 'Nenhum termo publicado no período entre os contratos já verificados.')),
      section('Contratos que vencem nos próximos 90 dias', 'Contratos vigentes com fim de prazo próximo. Fique atento a prorrogações, novas licitações ou contratações emergenciais para o mesmo serviço.',
        pagedList(vencendo, r => miniRow(r, 'vence ' + dateBR(endOf(r)), brlShort(r._v)), 'Nenhum contrato vence nos próximos 90 dias.')),
      section('Maiores aumentos de valor registrados em termos aditivos',
        `Compara o valor global do último termo publicado com o valor global original do contrato, entre os ${detailed.toLocaleString('pt-BR')} contratos com aditivos já verificados. Aumentos podem resultar de prorrogação de prazo, reajuste, reequilíbrio econômico-financeiro ou acréscimo de quantidades; o tipo declarado em cada termo aparece ao lado. Esta lista é descritiva e não indica irregularidade.`,
        pagedList(acima, r => miniRow(r, '+' + (pctAdd(r) * 100).toLocaleString('pt-BR', { maximumFractionDigits: 0 }) + '%',
          `${brlShort(baseValue(r))} → ${brlShort(r._v)}${kinds(r).length ? ' · termo altera: ' + kinds(r).join(', ') : ''}`), 'Nenhum contrato verificado teve o valor alterado por termo aditivo.'))));
    app.querySelector('h1').focus({ preventScroll: true });
  }

  // ------------------------------------------------------------------ panel (descriptive overview)
  const isSub = name => /subprefeitura|prefeitura regional/i.test(name || '') && !/secretaria/i.test(name || '');
  const fmtInt = n => n.toLocaleString('pt-BR');
  const pctOf = (v, total) => total > 0 ? (100 * v / total).toLocaleString('pt-BR', { maximumFractionDigits: 1 }) + '%' : '—';

  function panelStats(rows, kind = 'ass') {
    const s = { kind, n: 0, total: 0, orgs: new Map(), sups: new Map(), years: new Map(), cats: new Map(), kinds: new Map(),
      pf: { n: 0, v: 0 }, flagged: [], top: [], repeated: 0, copyRows: [] };
    const add = (map, key, v, extra) => {
      const e = map.get(key) || Object.assign({ n: 0, v: 0 }, extra);
      e.n += 1; e.v += v; map.set(key, e);
    };
    for (const r of rows) {
      // Counted like any record, but its value stays out of every sum and ranking.
      if (r._x === 'implausivel') { s.flagged.push(r); s.n += 1; add(s.kinds, isNote(r) ? 'Nota de empenho' : 'Contrato', 0); continue; }
      if (r._x === 'empenho_do_contrato') s.repeated += 1;
      if (r._x === 'publicacao_repetida') s.copyRows.push(r);
      const v = summable(r);
      s.n += 1; s.total += v;
      add(s.orgs, orgOf(r), v, { name: orgName(r) });
      add(s.years, yearOf(r, s.kind) || '?', v);
      add(s.cats, r.categoria || 'Não informada', v);
      add(s.kinds, isNote(r) ? 'Nota de empenho' : 'Contrato', v);
      if (r.cnpj && r.cnpj.length === 14) add(s.sups, r.cnpj, v, { name: r.fornecedor || fmtCNPJ(r.cnpj) });
      else { s.pf.n += 1; s.pf.v += v; }
      if (v) s.top.push(r);
    }
    s.top.sort((a, b) => b._v - a._v);
    s.top = s.top.slice(0, 10);
    return s;
  }

  // One floating tooltip for every chart mark; filled with textContent only.
  let tipEl = null;
  function tip(target, lines) {
    const show = ev => {
      if (!tipEl) { tipEl = h('div', { class: 'tip', role: 'tooltip' }); document.body.append(tipEl); }
      tipEl.replaceChildren(h('strong', { text: lines[0] }), ...lines.slice(1).map(t => h('span', { text: t })));
      tipEl.hidden = false;
      const box = target.getBoundingClientRect();
      const x = ev && ev.clientX != null ? ev.clientX : box.left + box.width / 2;
      const y = ev && ev.clientY != null ? ev.clientY : box.top;
      const w = tipEl.offsetWidth, hgt = tipEl.offsetHeight;
      tipEl.style.left = Math.max(8, Math.min(window.innerWidth - w - 8, x - w / 2)) + 'px';
      tipEl.style.top = Math.max(8, y - hgt - 12) + 'px';
    };
    const hide = () => { if (tipEl) tipEl.hidden = true; };
    target.addEventListener('pointermove', show);
    target.addEventListener('pointerleave', hide);
    target.addEventListener('focus', () => show(null));
    target.addEventListener('blur', hide);
    return target;
  }

  // Ranked horizontal bars (one hue): name, bar on a shared baseline, one number at the bar's end.
  function rankBars(items, opts = {}) {
    const step = opts.step || 10;
    const max = Math.max(...items.map(i => i.value), 0) || 1;
    const box = h('div', { class: 'rank' });
    let shown = step;
    const draw = () => {
      box.replaceChildren(h('ol', { class: 'rank-list' }, items.slice(0, shown).map((it, i) => {
        const fill = h('i', { class: 'rank-fill' });
        fill.style.width = Math.max(0.4, 100 * it.value / max).toFixed(2) + '%';
        const name = it.href ? h('a', { href: it.href, text: it.label }) : h('span', { text: it.label });
        return tip(h('li', { class: 'rank-row', tabindex: '0', 'aria-label': `${i + 1}. ${it.label}: ${it.text}${it.note ? '; ' + it.note : ''}` },
          h('span', { class: 'rank-pos', text: String(i + 1) }),
          h('span', { class: 'rank-name' }, name, it.sub ? h('small', { text: it.sub }) : null),
          h('span', { class: 'rank-track' }, fill),
          h('b', { class: 'rank-val', text: it.text })), [it.text, it.label, ...(it.tipLines || [])]);
      })));
      if (shown < items.length) box.append(h('button', { class: 'btn small', type: 'button', text: `Ver todos (${items.length})`, onclick: () => { shown = items.length; draw(); } }));
      else if (items.length > step) box.append(h('button', { class: 'btn small', type: 'button', text: 'Mostrar menos', onclick: () => { shown = step; draw(); } }));
    };
    if (!items.length) box.append(h('p', { class: 'meta', text: opts.empty || 'Nada a mostrar com estes filtros.' }));
    else draw();
    return box;
  }

  // Columns for a short time series: value on the cap, year under the column.
  function yearColumns(entries) {
    const max = Math.max(...entries.map(e => e.v), 0) || 1;
    return h('div', { class: 'cols', role: 'list' }, entries.map(e => {
      const bar = h('i', { class: 'col-fill' });
      bar.style.height = Math.max(0.5, 100 * e.v / max).toFixed(2) + '%';
      return tip(h('div', { class: 'col', role: 'listitem', tabindex: '0', 'aria-label': `${e.year}: ${brl(e.v)} em ${fmtInt(e.n)} contratos` },
        h('b', { class: 'col-val', text: brlShort(e.v) }),
        h('span', { class: 'col-track' }, bar),
        h('span', { class: 'col-label', text: e.year })), [brl(e.v), `${e.year} · ${fmtInt(e.n)} contratos`]);
    }));
  }

  function panelView() {
    const u = new URLSearchParams(location.hash.split('?')[1] || '');
    // Same parameters as the search (q, m, v, o, a), so any search can be analysed here; the year refers to
    // the signature date unless d=pub says publication.
    const kind = u.get('d') === 'pub' ? '' : 'ass';
    const years = [...new Set(DB.registros.flatMap(r => [yearOf(r, ''), yearOf(r, 'ass')]).filter(y => /^\d{4}$/.test(y)))].sort().reverse();
    const year = years.includes(u.get('a')) ? u.get('a') : '';
    const counts = orgCounts(), pubCounts = orgCounts(true);
    const org = u.get('o') in counts ? u.get('o') : '';
    const sp = { q: u.get('q') || '', m: FIELDS[u.get('m')] ? u.get('m') : 'all', v: u.get('v') || '', o: org, a: year, d: kind, s: '' };
    const topic = !!(sp.q || sp.v);
    const found = runSearch(sp);
    const rows = found.items.map(x => x.r);
    document.title = (topic ? `Painel: ${shorten(sp.q || 'pesquisa', 40)}` : 'Painel') + ' · Fiscaliza SP';
    // Links to the search keep the panel's filters (same topic, year and body).
    const keep = (extra = {}) => {
      const q = new URLSearchParams();
      if (sp.q && !('q' in extra)) q.set('q', sp.q);
      if (sp.m !== 'all' && !('m' in extra)) q.set('m', sp.m);
      if (sp.v) q.set('v', sp.v);
      for (const [k, v] of Object.entries(extra)) q.set(k, v);
      if (year) { q.set('a', year); if (kind === 'ass') q.set('d', 'ass'); }
      if (org && !q.has('o')) q.set('o', org);
      return '#/busca?' + q;
    };
    const s = panelStats(rows, kind);

    const option = (v, t, cur) => { const o = h('option', { value: v, text: t }); if (v === cur) o.selected = true; return o; };
    const yearSel = h('select', { 'aria-label': 'Ano' }, [option('', 'Todos os anos', year), ...years.map(y => option(y, y, year))]);
    const kindSel = h('select', { 'aria-label': 'O ano se refere à' }, [option('ass', 'assinatura do contrato', kind || 'pub'), option('pub', 'publicação no PNCP', kind || 'pub')]);
    const orgSel = h('select', { 'aria-label': 'Órgão' }, [option('', 'Todos os órgãos', org),
      ...Object.keys(counts).map(c => {
        const st = orgStatus(c, pubCounts[c]).st;
        return [c, (DB.orgaos?.[c] || c) + (st === 'incompleta' || st === 'nao_coletado' ? ` (${STATUS_LABEL[st]})` : '')];
      }).sort((a, b) => a[1].localeCompare(b[1], 'pt-BR')).map(([c, n]) => option(c, n, org))]);
    const go = () => {
      const q = new URLSearchParams();
      if (sp.q) q.set('q', sp.q);
      if (sp.m !== 'all') q.set('m', sp.m);
      if (sp.v) q.set('v', sp.v);
      if (orgSel.value) q.set('o', orgSel.value);
      if (yearSel.value) { q.set('a', yearSel.value); q.set('d', kindSel.value); }
      location.hash = '#/painel' + (q.toString() ? '?' + q : '');
    };
    yearSel.addEventListener('change', go); kindSel.addEventListener('change', go); orgSel.addEventListener('change', go);
    const STATE = { active: 'vigentes', expiring: 'a vencer', future: 'a iniciar', ended: 'encerrados' };
    const topicBox = topic ? h('div', { class: 'notice info' }, h('b', { text: 'Painel de uma pesquisa: ' }),
      [sp.q ? `“${sp.q}”` : null, sp.m !== 'all' ? `modo ${sp.m}` : null, sp.v ? `situação: ${STATE[sp.v] || sp.v}` : null].filter(Boolean).join(' · ') + '. ',
      h('a', { href: keep(), text: 'Ver a lista destes contratos' }), ' · ', h('a', { href: '#/painel', text: 'Voltar ao painel geral' }),
      found.P.dropped ? h('span', null, h('br'), `Nenhum contrato traz também “${found.P.dropped.join(' ')}”; o painel mostra o assunto sem essa palavra.`) : null) : null;

    const section = (title, intro, ...body) => h('section', { class: 'section' }, h('h2', { text: title }), intro ? h('p', { class: 'meta', text: intro }) : null, ...body);
    const orgItems = [...s.orgs.entries()].sort((a, b) => b[1].v - a[1].v).map(([c, e]) => ({
      label: e.name, value: e.v, text: brlShort(e.v), href: keep({ o: c }),
      tipLines: [`${fmtInt(e.n)} contratos · ${pctOf(e.v, s.total)} do total`] }));
    const subItems = [...s.orgs.entries()].filter(([, e]) => isSub(e.name)).sort((a, b) => b[1].v - a[1].v).map(([c, e]) => ({
      label: e.name.replace(/^Subprefeitura\s+/i, ''), value: e.v, text: brlShort(e.v), href: keep({ o: c }),
      tipLines: [`${fmtInt(e.n)} contratos`] }));
    const supEntries = [...s.sups.entries()];
    const supItems = by => supEntries.slice().sort((a, b) => by === 'n' ? b[1].n - a[1].n || b[1].v - a[1].v : b[1].v - a[1].v)
      .map(([c, e]) => ({ label: e.name, sub: 'CNPJ ' + fmtCNPJ(c), value: by === 'n' ? e.n : e.v,
        text: by === 'n' ? `${fmtInt(e.n)} contrato${e.n > 1 ? 's' : ''}` : brlShort(e.v), href: keep({ m: 'fornecedor', q: c }),
        tipLines: [by === 'n' ? `${brl(e.v)} contratados` : `${fmtInt(e.n)} contrato${e.n > 1 ? 's' : ''}`, `${pctOf(e.v, s.total)} do valor total`] }));
    const supBox = h('div');
    const toggle = h('div', { class: 'seg-toggle', role: 'group', 'aria-label': 'Ordenar empresas' });
    const setSup = by => {
      toggle.querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.by === by)));
      supBox.replaceChildren(rankBars(supItems(by), { empty: 'Nenhuma empresa com estes filtros.' }));
    };
    [['v', 'Por valor contratado'], ['n', 'Por número de contratos']].forEach(([by, t]) => {
      const b = h('button', { type: 'button', class: 'btn small', text: t, 'aria-pressed': 'false', onclick: () => setSup(by) });
      b.dataset.by = by;
      toggle.append(b);
    });
    setSup('v');
    const catItems = [...s.cats.entries()].sort((a, b) => b[1].v - a[1].v).map(([c, e]) => ({
      label: c, value: e.v, text: brlShort(e.v),
      tipLines: [`${fmtInt(e.n)} contratos · média ${brlShort(e.v / e.n)}`, `${pctOf(e.v, s.total)} do total`] }));
    const yearEntries = [...s.years.entries()].filter(([y]) => /^\d{4}$/.test(y)).sort((a, b) => a[0].localeCompare(b[0]))
      .map(([y, e]) => ({ year: y, ...e }));
    const kinds = Object.fromEntries(s.kinds);
    const tile = (label, value, note) => h('div', { class: 'kpi' }, h('small', { text: label }), h('strong', { text: value }), note ? h('em', { text: note }) : null);

    const covRows = Object.keys(counts).map(c => ({ c, n: counts[c], np: pubCounts[c] || 0, name: DB.orgaos?.[c] || c, ...orgStatus(c, pubCounts[c] || 0) }));
    const detailed = DB.registros.filter(r => r.detalhes_em).length;
    const oldest = DB.registros.reduce((m, r) => (r.publicacao && (!m || r.publicacao < m) ? r.publicacao : m), '');
    const covOrder = { nao_coletado: 0, incompleta: 1, sem_contratos: 2, completa: 3 };
    covRows.sort((a, b) => covOrder[a.st] - covOrder[b.st] || a.name.localeCompare(b.name, 'pt-BR'));
    const pendingN = covRows.filter(r => r.st === 'incompleta' || r.st === 'nao_coletado').length;
    const coverageSection = h('section', { class: 'section', id: 'cobertura' },
      h('h2', { text: 'Cobertura da base' }),
      h('p', { class: 'meta', text: DB.cobertura?.known
        ? `${fmtInt(covRows.length)} órgãos acompanhados. ${pendingN
          ? `${fmtInt(pendingN)} ainda têm períodos não consultados no PNCP: para eles, a falta de contratos não significa que não existam.`
          : `Foram consultadas todas as publicações no PNCP desde ${dateBR(DB.periodo?.inicio)} com os CNPJs acompanhados; a mais antiga encontrada é de ${dateBR(oldest)}. Isso não quer dizer que todos os contratos da Prefeitura estejam no PNCP: os firmados pela lei antiga (Lei 8.666/1993), usada até o fim de 2023, não precisavam ser publicados nele.`}`
        : 'Não foi possível ler o resumo da última coleta; a situação de cada órgão não está disponível agora.' }),
      h('p', { class: 'meta', text: 'O CNPJ da publicação nem sempre é o do órgão que contratou: várias subprefeituras publicam no CNPJ de outro órgão. Por isso a tabela mostra duas contagens: o que foi publicado com o CNPJ de cada órgão e o que é atribuído a ele pela unidade compradora informada no PNCP. Buscas, rankings e filtros usam a segunda. “Nenhum contrato neste CNPJ” quer dizer que a consulta foi feita e não encontrou contratos publicados com esse CNPJ.' }),
      h('p', { class: 'meta', text: `Detalhes (aditivos e documentos) já coletados para ${fmtInt(detailed)} de ${fmtInt(DB.registros.length)} registros; nos demais, o site mostra os dados principais da publicação e o link para o PNCP.` }),
      h('div', { class: 'table-wrap' }, h('table', { class: 'cov' },
        h('thead', null, h('tr', null, h('th', { text: 'Órgão' }), h('th', { class: 'num', text: 'Publicados neste CNPJ' }), h('th', { class: 'num', text: 'Atribuídos pela unidade compradora' }), h('th', { text: 'Situação da consulta' }))),
        h('tbody', null, covRows.map(r => h('tr', { class: 'cov-' + r.st },
          h('td', null, h('a', { href: '#/busca?o=' + r.c, text: r.name })),
          h('td', { class: 'num', text: fmtInt(r.np) }),
          h('td', { class: 'num', text: fmtInt(r.n) }),
          h('td', null, h('span', { class: 'cov-badge', text: STATUS_LABEL[r.st] }),
            r.spans.length ? h('small', { text: ' períodos pendentes: ' + pendingText(r.spans) }) : null)))))));

    app.replaceChildren(h('article', { class: 'doc panel' },
      h('h1', { tabindex: '-1', text: topic ? 'Painel da pesquisa' : 'Painel dos contratos' }),
      h('p', { class: 'sub', text: 'Quanto a Prefeitura contratou, por meio de quais órgãos e com quais empresas, segundo o que foi publicado no PNCP. São valores contratados, não valores pagos.' }),
      topicBox,
      org ? orgCoverageNotice(org) : null,
      h('div', { class: 'fgrid monitor-filters' }, h('label', null, 'Ano', yearSel), h('label', null, 'O ano se refere à', kindSel), h('label', null, 'Órgão', orgSel)),
      h('div', { class: 'kpis' },
        tile('Valor contratado', brlShort(s.total), 'valor global atualizado pelos aditivos coletados'),
        tile('Contratos', fmtInt(s.n), `${fmtInt(kinds['Contrato']?.n || 0)} contratos e ${fmtInt(kinds['Nota de empenho']?.n || 0)} notas de empenho`),
        tile('Órgãos com contratos', fmtInt(s.orgs.size), `de ${fmtInt(Object.keys(DB.orgaos || {}).length)} acompanhados${pendingN ? `; ${fmtInt(pendingN)} com coleta incompleta` : ''}`),
        tile('Empresas contratadas', fmtInt(s.sups.size), 'CNPJs distintos')),
      yearEntries.length > 1 && !year ? section(kind === 'ass' ? 'Valor contratado por ano de assinatura' : 'Valor contratado por ano de publicação no PNCP',
        yearEntries[yearEntries.length - 1].year === todaySP.slice(0, 4) ? `${todaySP.slice(0, 4)} ainda está em andamento.` : null, yearColumns(yearEntries)) : null,
      !org ? section('Órgãos que mais contrataram', 'Soma do valor contratado por órgão. Toque em um órgão para ver os contratos dele.', rankBars(orgItems)) : null,
      !org && subItems.length ? section('Subprefeituras', `Valor contratado por subprefeitura (${subItems.length} com contratos na base), pela unidade compradora informada no PNCP, mesmo quando o contrato foi publicado com o CNPJ de outro órgão. Contratos da Secretaria das Subprefeituras aparecem no órgão dela.`, rankBars(subItems, { step: 32 })) : null,
      section('Empresas que mais contrataram com a Prefeitura', 'Somente empresas (CNPJ). Uma empresa com muitos contratos ou valores altos não indica irregularidade: grandes serviços contínuos, como limpeza, saúde e tecnologia, concentram valor.', toggle, supBox),
      section('Valor por categoria do objeto', 'Categoria declarada pelo órgão no PNCP. Passe o mouse ou toque para ver a quantidade e o valor médio.', rankBars(catItems)),
      section('Maiores contratos', 'Os 10 maiores valores contratados com estes filtros. Confira sempre o documento oficial: valores digitados errado no PNCP acontecem.',
        s.top.length ? h('ul', { class: 'list' }, s.top.map(r => miniRow(r, brlShort(r._v), `assinado em ${dateBR(r.assinatura)}`))) : h('p', { class: 'meta', text: 'Nenhum contrato com estes filtros.' })),
      !topic ? coverageSection : null,
      h('div', { class: 'panel-notes' },
        s.pf.n ? h('p', null, h('b', { text: 'Pessoas físicas: ' }), `${fmtInt(s.pf.n)} contratos, somando ${brlShort(s.pf.v)}, foram firmados com pessoas físicas. Eles entram nos totais, mas nome e CPF não são publicados neste site, por respeito à LGPD.`) : null,
        s.copyRows.length ? (() => {
          const ids = new Set(rows.map(r => r.id));
          const outside = s.copyRows.filter(r => !ids.has(r.repeticao.canonico)).length;
          const n = s.copyRows.length;
          return h('p', null, h('b', { text: 'Publicações repetidas: ' }), `${fmtInt(n)} ${n > 1 ? 'registros são cópias' : 'registro é cópia'} de um contrato publicado mais de uma vez no PNCP, conferido em documento. ${n > 1 ? 'Eles entram' : 'Ele entra'} na contagem, mas o valor é somado uma vez só, pela publicação de referência`
            + (outside ? ` (em ${fmtInt(outside)} caso${outside > 1 ? 's' : ''}, a referência está fora destes filtros e o valor fica com ela)` : '') + '. Casos sem prova documental continuam somados.');
        })() : null,
        s.repeated ? h('p', null, h('b', { text: 'Notas de empenho de contratos: ' }), `${fmtInt(s.repeated)} nota${s.repeated > 1 ? 's' : ''} de empenho ${s.repeated > 1 ? 'têm' : 'tem'} o mesmo processo e o mesmo fornecedor de um contrato da base. Elas entram na contagem, mas o valor não é somado de novo.`) : null,
        s.flagged.length ? h('p', null, h('b', { text: 'Fora das somas: ' }), `${s.flagged.length === 1 ? '1 contrato tem' : fmtInt(s.flagged.length) + ' contratos têm'} valor impossível no PNCP (por exemplo, o número do processo digitado no campo de valor). `,
          ...s.flagged.slice(0, 5).flatMap((r, i) => [i ? ', ' : '', h('a', { href: contractHash(r.id), text: `${r.numero || r.id} (${brlShort(r._v)})` })]), '.') : null,
        h('p', null, h('b', { text: 'Como ler: ' }), 'este painel é descritivo e não aponta irregularidades. Mostra o valor contratado registrado no PNCP, que pode mudar com aditivos, rescisões ou correções do órgão. Contratos não publicados no PNCP não aparecem. Cada contrato conta para o órgão da unidade compradora informada no PNCP, mesmo quando foi publicado com o CNPJ de outro órgão. Os valores efetivamente pagos (SOF) entram quando a validação terminar. ', h('a', { href: '#/sobre', text: 'Saiba mais sobre a cobertura' }), '.'))));
    app.querySelector('h1').focus({ preventScroll: true });
    if (u.get('ver') === 'cobertura') setTimeout(() => document.getElementById('cobertura')?.scrollIntoView({ block: 'start' }), 0);
  }

  // Compact overview for the home page.
  function panoramaStrip() {
    const s = panelStats(DB.registros);
    const subs = [...s.orgs.values()].filter(e => isSub(e.name)).length;
    const item = (value, label) => h('div', null, h('strong', { text: value }), h('span', { text: label }));
    return h('section', { class: 'panorama', 'aria-label': 'Panorama da base' },
      item(brlShort(s.total), 'em contratos publicados'),
      item(fmtInt(s.n), 'contratos e notas de empenho'),
      item(fmtInt(s.orgs.size), subs ? `órgãos, ${subs} subprefeituras` : 'órgãos'),
      item(fmtInt(s.sups.size), 'empresas contratadas'),
      h('a', { class: 'btn', href: '#/painel', text: 'Ver o painel completo' }));
  }

  // ------------------------------------------------------------------ about & data pages
  function aboutView() {
    document.title = 'Sobre · Fiscaliza SP';
    const li = (...k) => h('li', null, ...k);
    app.replaceChildren(h('article', { class: 'prose' },
      h('h1', { text: 'Sobre o Fiscaliza SP' }),
      h('p', { text: 'O Fiscaliza SP é um buscador independente dos contratos da Prefeitura de São Paulo. A finalidade é dar publicidade aos contratos e facilitar a fiscalização pela sociedade, independentemente de quem esteja governando.' }),
      h('div', { class: 'principles' },
        [['Apartidário', 'Sem vínculo com partidos, candidatos ou governos. O mesmo critério vale para qualquer gestão.'],
          ['Independente', 'Projeto cidadão, sem financiamento público ou privado e sem anúncios.'],
          ['Verificável', 'Cada contrato tem link para a fonte oficial. Código e dados são abertos.'],
          ['Baseado em documentos', 'Mostra apenas o que foi publicado oficialmente. Não faz acusações nem inferências automáticas.']]
          .map(([a, b]) => h('div', null, h('b', { text: a }), b))),
      h('h2', { text: 'De onde vêm os dados' }),
      h('p', null, 'Contratos, aditivos e documentos vêm do ', ext('https://pncp.gov.br', 'Portal Nacional de Contratações Públicas (PNCP)'), ', onde os órgãos públicos são obrigados a publicar seus contratos pela Lei 14.133/2021. Um coletor consulta a API oficial, reúne os contratos dos órgãos municipais de São Paulo, busca aditivos e documentos e publica a base atualizada neste site.'),
      h('p', { text: 'Secretarias, subprefeituras, fundos, autarquias e fundações municipais têm CNPJs próprios. A lista de órgãos acompanhados reúne todos os CNPJs do Executivo municipal encontrados no PNCP; as empresas municipais ficam de fora até se saber onde publicam os contratos.' }),
      h('p', null, 'O CNPJ que aparece na publicação nem sempre é o do órgão que contratou: várias subprefeituras publicam no PNCP com o CNPJ de outro órgão. Por isso cada contrato é atribuído ao órgão da unidade compradora informada no próprio PNCP, segundo uma tabela pública e revisada à mão (', ext(REPO + '/blob/main/coletor/unidades.json', 'coletor/unidades.json'), '), sem correspondência aproximada. O CNPJ original continua na página de cada contrato e nos dados abertos.'),
      h('h2', { text: 'Como ler as informações' }),
      h('ul', null,
        li(h('b', { text: 'Valor contratado não é valor pago. ' }), 'O PNCP registra o valor do contrato. Empenhos, liquidações e pagamentos vêm do Sistema de Orçamento e Finanças (SOF) da Prefeitura. Quando o contrato não é localizado ou a correspondência não é inequívoca, o site informa isso em vez de estimar.'),
        li(h('b', { text: 'Vigência ' }), 'é calculada pelas datas publicadas, incluindo prorrogações por termo aditivo. Rescisões e suspensões só aparecem se publicadas.'),
        li(h('b', { text: 'Ausência não é prova. ' }), 'Se um contrato não aparece, ele pode não ter sido publicado no PNCP, ser anterior à obrigação de publicação ou pertencer a um órgão ainda não monitorado.'),
        li(h('b', { text: 'Busca por finalidade ' }), 'usa um vocabulário público de termos relacionados (por exemplo, “enchentes” também procura drenagem e galerias pluviais). Ela não interpreta a justificativa jurídica do contrato.'),
        li(h('b', { text: 'Privacidade: ' }), 'fornecedores pessoas físicas não têm nome nem CPF republicados, e números de CPF são removidos de todos os textos (inclusive de nomes de MEI e de descrições de objeto). Encontrou um dado pessoal? Peça a remoção pelo GitHub.'),
        li(h('b', { text: 'Pagamentos: ' }), 'o registro do SOF só é atribuído a um contrato quando traz o mesmo número de contrato, de um órgão compatível. Valor igual, sozinho, não basta; número diferente impede a atribuição. Além disso, um tipo de correspondência só passa a ter valores exibidos depois de aprovado numa conferência manual por amostragem, registrada no ledger de validação do repositório. Até lá, o site mostra “Em validação”.')),
      h('h2', { text: 'Etapas do projeto' }),
      h('ol', { class: 'roadmap' },
        h('li', { class: 'now' }, h('b', { text: 'Buscador. ' }), 'Pesquisa pública de contratos, empresas e finalidades. (Em funcionamento.)'),
        h('li', { class: 'now' }, h('b', { text: 'Monitor e painel. ' }), 'Novos contratos, aditamentos, contratos a vencer e maiores aumentos de valor por termo aditivo, na página ', h('a', { href: '#/novidades', text: 'Novidades' }), ', e um retrato da base no ', h('a', { href: '#/painel', text: 'Painel' }), '. (Em funcionamento.)'),
        li(h('b', { text: 'Investigação. ' }), 'Cruzamento de contratos, pagamentos, obras, garantias e serviços recorrentes no mesmo local. (Em validação: o cruzamento de cada contrato com empenhos, liquidações e pagamentos do SOF. Nenhum indicador investigativo será publicado antes que a validação de privacidade e de identidade contratual seja concluída.)'),
        li(h('b', { text: 'Inteligência artificial. ' }), 'Assistente que responde perguntas citando apenas documentos oficiais, sempre separando fato publicado de inferência.')),
      h('h2', { text: 'Como receber alertas' }),
      h('ul', null,
        li(h('b', { text: 'RSS: ' }), 'assine ', h('a', { href: 'data/novos.xml', text: 'novos contratos' }), ', ', h('a', { href: 'data/aditivos.xml', text: 'termos aditivos' }), ' ou o feed de um órgão específico (na página Novidades) em qualquer leitor de RSS, como Feedly ou Inoreader. Alguns serviços gratuitos enviam um feed RSS por e-mail.'),
        li(h('b', { text: 'Empresas: ' }), 'na página de um contrato, use “Acompanhar esta empresa”. Novos contratos dela aparecem destacados na busca deste navegador.'),
        li(h('b', { text: 'Telegram: ' }), 'quando o canal oficial do projeto estiver ativo, o link aparecerá aqui.')),
      h('h2', { text: 'Correções e contribuições' }),
      h('p', null, 'Encontrou um erro ou quer ajudar? O projeto é de código aberto: ', ext(REPO, 'github.com/Fernandosr85/fiscaliza-sp'), '. Correções são registradas publicamente.')));
    app.querySelector('h1').setAttribute('tabindex', '-1');
    app.querySelector('h1').focus({ preventScroll: true });
  }

  function dataView() {
    document.title = 'Dados abertos · Fiscaliza SP';
    const counts = orgCounts(), pubCounts = orgCounts(true);
    const orgs = Object.entries(DB.orgaos || {}).sort((a, b) => (counts[b[0]] || 0) - (counts[a[0]] || 0));
    app.replaceChildren(h('article', { class: 'prose' },
      h('h1', { text: 'Dados abertos' }),
      h('p', { text: 'Toda a base deste site pode ser baixada e reutilizada. Os arquivos são regenerados a cada coleta.' }),
      h('ul', null,
        h('li', null, h('a', { href: 'data/contratos.csv', text: 'contratos.csv' }), ': planilha (separador ponto e vírgula, UTF-8), abre no Excel e no LibreOffice.'),
        h('li', null, h('a', { href: 'data/contratos.json', text: 'contratos.json' }), ': base completa, com aditivos e documentos.'),
        h('li', null, h('a', { href: 'data/novos.xml', text: 'novos.xml' }), ': feed RSS dos 50 contratos publicados mais recentemente (use em um leitor de RSS para receber novidades).'),
        h('li', null, h('a', { href: 'data/aditivos.xml', text: 'aditivos.xml' }), ': feed RSS dos termos aditivos e apostilamentos mais recentes.'),
        h('li', null, h('a', { href: 'data/meta.json', text: 'meta.json' }), ': resumo da última coleta, pendências e avisos.')),
      h('p', null, 'Órgão de cada contrato: ', h('code', { text: 'orgao_cnpj' }), ' é o CNPJ que consta na publicação do PNCP; ', h('code', { text: 'orgao_atribuido' }),
        ' é o órgão da unidade compradora, segundo a tabela revisada ', ext(REPO + '/blob/main/coletor/unidades.json', 'coletor/unidades.json'),
        '. Os dois diferem quando uma subprefeitura publica com o CNPJ de outro órgão. ', h('code', { text: 'atribuicao' }), ' diz qual regra foi usada (“unidade”, ou “cnpj” quando a unidade ainda não está na tabela).'),
      h('p', { text: `Base gerada em ${DB.gerado_em ? new Date(DB.gerado_em).toLocaleString('pt-BR', { timeZone: 'America/Sao_Paulo' }) : '—'} · ${DB.total.toLocaleString('pt-BR')} contratos · modo: ${DB.modo === 'amostra' ? 'amostra inicial' : 'coleta completa'}.` }),
      h('h2', { text: `Órgãos monitorados (${orgs.length})` }),
      h('ul', null, orgs.map(([c, n]) => h('li', null, `${n} · CNPJ ${fmtCNPJ(c)} · `, h('b', { text: `${counts[c] || 0} contratos` }), pubCounts[c] !== counts[c] ? ` (${pubCounts[c] || 0} publicados com este CNPJ)` : '', ' · ', h('a', { href: `data/rss/${c}.xml`, text: 'RSS' })))),
      h('p', { class: 'meta' }, 'Falta algum órgão? A lista fica em ', ext(REPO + '/blob/main/coletor/orgaos.json', 'coletor/orgaos.json'), ' e aceita sugestões.')));
    app.querySelector('h1').setAttribute('tabindex', '-1');
    app.querySelector('h1').focus({ preventScroll: true });
  }

  // ------------------------------------------------------------------ router
  let lastRoute = '';
  function route() {
    const hash = location.hash || '#/';
    const path = hash.split('?')[0];
    document.querySelectorAll('[data-nav]').forEach(a => a.removeAttribute('aria-current'));
    const nav = n => document.querySelector(`[data-nav="${n}"]`)?.setAttribute('aria-current', 'page');
    if (path.startsWith('#/contrato/')) {
      nav('busca');
      let id = path.slice('#/contrato/'.length);
      try { id = decodeURIComponent(id); } catch { /* keep raw */ }
      contractView(id, lastRoute === 'search');
      window.scrollTo(0, 0);
    } else if (path === '#/painel') { nav('painel'); panelView(); window.scrollTo(0, 0); }
    else if (path === '#/novidades') { nav('novidades'); monitorView(); window.scrollTo(0, 0); }
    else if (path === '#/sobre') { nav('sobre'); aboutView(); window.scrollTo(0, 0); }
    else if (path === '#/dados') { nav('dados'); dataView(); window.scrollTo(0, 0); }
    else {
      nav('busca');
      document.title = 'Fiscaliza SP · Contratos da Prefeitura de São Paulo';
      searchView();
    }
    lastRoute = path.startsWith('#/contrato') ? 'contract' : path === '#/sobre' ? 'about' : path === '#/dados' ? 'data' : path === '#/novidades' ? 'monitor' : path === '#/painel' ? 'panel' : 'search';
  }

  async function boot() {
    try {
      const [res, meta] = await Promise.all([
        fetch('data/contratos.json', { cache: 'no-cache' }),
        fetch('data/meta.json', { cache: 'no-cache' }).then(r => (r.ok ? r.json() : null)).catch(() => null)]);
      if (!res.ok) throw new Error('HTTP ' + res.status);
      DB = prepare(await res.json());
      DB.cobertura = coverage(meta);
    } catch (err) {
      app.replaceChildren(h('div', { class: 'empty boot' },
        h('p', { text: 'Não foi possível carregar a base de contratos.' }),
        h('p', { text: location.protocol === 'file:' ? 'Abrindo o arquivo diretamente do computador o navegador bloqueia a leitura dos dados. Rode “python -m http.server” na pasta do projeto e acesse http://localhost:8000.' : 'Tente recarregar a página em instantes.' })));
      return;
    }
    window.addEventListener('hashchange', route);
    route();
  }
  boot();
})();
