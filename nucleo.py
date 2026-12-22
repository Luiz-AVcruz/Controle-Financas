"""Contabilidade de despesas pessoais, sem dependências externas.

Dinheiro oficial: centavos inteiros. JSON é intercâmbio; SQLite é a autoridade.
Nenhum dado sintético é inserido na base de uso.
"""
import calendar
import contextlib
import datetime as dt
import fcntl
import gzip
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import sqlite3
import tarfile
import tempfile
import uuid
from decimal import Decimal, ROUND_HALF_UP

VERSAO = 1
SCHEMA = '''
PRAGMA foreign_keys=ON;
CREATE TABLE registros (
 id TEXT PRIMARY KEY, tipo TEXT NOT NULL, versao INTEGER NOT NULL CHECK(versao>0),
 conteudo TEXT NOT NULL CHECK(json_valid(conteudo))
);
CREATE TABLE auditoria (
 sequencia INTEGER PRIMARY KEY, instante TEXT NOT NULL, lote TEXT NOT NULL,
 registro TEXT NOT NULL, anterior TEXT, posterior TEXT NOT NULL, motivo TEXT NOT NULL
);
CREATE TABLE lotes (id TEXT PRIMARY KEY, hash TEXT NOT NULL, instante TEXT NOT NULL);
CREATE TRIGGER auditoria_sem_update BEFORE UPDATE ON auditoria BEGIN SELECT RAISE(ABORT,'auditoria imutavel'); END;
CREATE TRIGGER auditoria_sem_delete BEFORE DELETE ON auditoria BEGIN SELECT RAISE(ABORT,'auditoria imutavel'); END;
PRAGMA user_version=1;
'''
CAMPOS = {
 'fonte': ({'natureza','data'}, {'texto','arquivo','sha256','armazenado','nome'}),
 'compromisso': ({'descricao','inicio','periodicidade_meses','fases','origens'}, {'fim','data_servico','pessoal_centavos','contexto','origens_contexto','categoria_id','origens_classificacao','detalhe'}),
 'compra': ({'descricao','data','valor_centavos','moeda','cronograma','origens'}, {'pessoal_centavos','contexto','origens_contexto','categoria_id','origens_classificacao','renovacao_automatica','mensalidade_no_orcamento','detalhe'}),
 'cobranca': ({'descricao','data','meio','valor_centavos','moeda','origens','evidencia'}, {'vencimento','compra','parcela','compromisso','ocorrencia','previsao','aulas','sessao_servico','ocorrencia_mes','valor_original','pessoal_centavos','contexto','origens_contexto','categoria_id','origens_classificacao'}),
 'ajuste': ({'descricao','data','meio','valor_centavos','moeda','origens','evidencia','natureza'}, {'vencimento','cobranca','compra','pessoal_centavos','contexto','origens_contexto','categoria_id','origens_classificacao'}),
 'pagamento': ({'descricao','data','valor_centavos','moeda','origens','fatura'}, set()),
 'fatura': ({'descricao','vencimento','total_centavos','componentes','origens'}, {'linhas_pendentes'}),
 'aulas': ({'professor','data','saldo_aulas','precisao','origens','contexto'}, {'total_aulas','realizadas','valor_aula_centavos','valor_pacote_centavos','pagamento_centavos','pagamento_mes','pagamento_data','extras_anteriores_centavos','frequencia_semanal','mensalidade_centavos','retoma_pagamento_mes','meses_sem_mensalidade','planos_cobranca','categoria_id','origens_classificacao'}),
 'posicao': ({'descricao','data','ativos','origens','observacao'}, {'fatura','fatura_informada_centavos','fatura_documental_centavos'}),
 'liquidacao_acerto': ({'acerto','data','valor_centavos','moeda','origens'}, set()),
 'acerto': ({'descricao','pessoa','valor_centavos','moeda','sentido','situacao','origens'}, {'cobranca','compra','data','data_prevista'}),
 'renda': ({'descricao','data','valor_centavos','moeda','origens'}, set()),
 'aporte': ({'descricao','data','valor_centavos','moeda','origens'}, set()),
 'meta_destinacao': ({'descricao','mes','natureza','valor_centavos','moeda','origens'}, {'categoria_id'}),
 'pessoa_acerto': ({'nome','ativa','origens'}, set()),
 'pendencia': ({'descricao','resolvida'}, {'registro','classe'}),
 'cobertura': ({'mes','completa','observacao'}, set()),
 'categoria': ({'nome','ativa','origens'}, {'pai_id'}),
 'previsao': ({'descricao','mes','valor_centavos','pessoal_centavos','moeda','origens','referencia','precisao'}, {'data','contexto','origens_contexto','categoria_id','origens_classificacao'}),
}

CAMPOS_CATEGORIA = {'compra','compromisso','cobranca','ajuste','aulas','previsao','servico','sessao_servico'}

def canon(x): return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(',',':'))
def hashfile(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def hoje(): return dt.datetime.now(dt.timezone.utc).isoformat()

def sincronizar(p):
    with open(p,'rb') as f: os.fsync(f.fileno())

def sincronizar_pasta(p):
    fd=os.open(p,os.O_RDONLY|os.O_DIRECTORY)
    try: os.fsync(fd)
    finally: os.close(fd)
def exigir(ok, msg):
    if not ok: raise ValueError(msg)
def inteiro(v): return type(v) is int
def data(v):
    exigir(isinstance(v,str), 'Data deve ser texto ISO')
    parsed = dt.date.fromisoformat(v)
    exigir(parsed.isoformat()==v, 'Data deve ser YYYY-MM-DD')
    return parsed

def mesval(v):
    exigir(isinstance(v,str) and len(v)==7, 'Mês deve ser YYYY-MM')
    data(v+'-01'); return v

def somames(d, n):
    k=d.year*12+d.month-1+n; y,m=divmod(k,12); m+=1
    return dt.date(y,m,min(d.day,calendar.monthrange(y,m)[1]))

def quantia(x, signed=False):
    exigir(isinstance(x,dict), 'Valor deve pertencer a um objeto')
    exigir(isinstance(x.get('moeda'),str) and len(x['moeda'])==3 and x['moeda'].isalpha() and x['moeda'].isupper(), 'Moeda deve ter três letras maiúsculas')
    v=x.get('valor_centavos')
    exigir(v is None or (inteiro(v) and (signed or v>=0)), 'Centavos devem ser inteiros (ou null para valor desconhecido)')

def referente(x): return x.get('vencimento',x['data'])[:7]

def chave_pessoa(nome):
    return nome.strip().casefold()

def validar(registros):
    """Valida o estado inteiro, inclusive referências e unicidade econômica."""
    from aulas import CAMPOS_AULAS, validar_aulas
    from servicos import CAMPOS_SERVICOS, validar_servicos
    campos={**CAMPOS,**CAMPOS_AULAS,**CAMPOS_SERVICOS}
    ocorrencias=set(); parcelas=set(); cobertura=set(); arquivos=set(); previsoes_cobradas=set(); ocorrencias_aulas=set()
    def ref(id_, tipo):
        exigir(isinstance(id_,str) and id_ in registros and registros[id_]['tipo']==tipo, f'Referência inválida: {id_} ({tipo})')
        return registros[id_]['dados']
    def validar_origens(origens, campo, id_):
        exigir(isinstance(origens,list) and bool(origens), f'{campo} exige ao menos uma fonte: {id_}')
        for o in origens:
            exigir(isinstance(o,dict) and set(o)=={'fonte','localizador'} and isinstance(o['fonte'],str)
                   and isinstance(o['localizador'],str) and bool(o['localizador'].strip()), 'Origem exige fonte e localizador')
            ref(o['fonte'],'fonte')
    nomes_pessoas=set()
    metas_investimento=set()
    categorias_das_metas=set()
    for id_, r in registros.items():
        exigir(isinstance(id_,str) and bool(id_.strip()), 'ID vazio')
        exigir(set(r)=={'tipo','dados','versao'}, f'Envelope inválido: {id_}')
        t,x=r['tipo'],r['dados']; exigir(t in campos and isinstance(x,dict), f'Tipo inválido: {id_}')
        req,opt=campos[t]
        if t not in ('fonte','pendencia','cobertura','categoria','pessoa_acerto'): opt=opt|{'anulado'}
        if 'anulado' in x: exigir(type(x['anulado']) is bool, 'anulado deve ser booleano')
        exigir(req<=x.keys() and x.keys()<=req|opt, f'Campos inválidos em {id_}: obrigatórios {sorted(req)}, permitidos {sorted(req|opt)}')
        for k in ('data','inicio','vencimento'):
            if k in x: data(x[k])
        if 'descricao' in x: exigir(isinstance(x['descricao'],str) and bool(x['descricao'].strip()), 'Descrição vazia')
        if 'detalhe' in x: exigir(isinstance(x['detalhe'],str) and bool(x['detalhe'].strip()), 'Detalhe deve ser texto não vazio')
        for campo_origem in ('origens','origens_contexto','origens_classificacao'):
            if campo_origem in x:
                validar_origens(x[campo_origem],campo_origem,id_)
        if t in CAMPOS_CATEGORIA and 'categoria_id' in x:
            categoria_id=x['categoria_id']
            exigir(categoria_id is None or (isinstance(categoria_id,str) and bool(categoria_id.strip())), 'categoria_id deve ser texto não vazio ou null')
            if categoria_id is not None:
                ref(categoria_id,'categoria')
                exigir('origens_classificacao' in x, 'Categoria atribuída exige origem da classificação')
        if t=='categoria':
            exigir(isinstance(x['nome'],str) and bool(x['nome'].strip()), 'Nome de categoria vazio')
            exigir(type(x['ativa']) is bool, 'ativa deve ser booleano')
            if 'pai_id' in x:
                exigir(isinstance(x['pai_id'],str) and bool(x['pai_id'].strip()), 'pai_id deve ser texto não vazio')
                ref(x['pai_id'],'categoria')
        if t in ('renda','aporte','meta_destinacao'):
            exigir(x['moeda']=='BRL' and inteiro(x['valor_centavos']) and x['valor_centavos']>0,
                   'Informe um valor positivo em centavos de real')
        if t in ('renda','aporte'):
            exigir(data(x['data'])<=dt.date.today(), 'A data efetiva não pode estar no futuro')
        if t=='meta_destinacao':
            mes=mesval(x['mes'])
            exigir(x['natureza'] in ('investimento','prioridade'), 'Natureza da meta inválida')
            categoria=x.get('categoria_id')
            if categoria is not None:
                ref(categoria,'categoria')
            if x['natureza']=='investimento':
                exigir(categoria is None and x['descricao']=='Investimentos', 'Use Investimentos sem vínculo com categoria de gasto')
                if not x.get('anulado'):
                    exigir(mes not in metas_investimento, 'Já existe uma meta de investimento nesse mês')
                    metas_investimento.add(mes)
            elif categoria is not None and not x.get('anulado'):
                chave=(mes,categoria)
                exigir(chave not in categorias_das_metas, 'Essa categoria já tem uma meta nesse mês')
                categorias_das_metas.add(chave)
        if t=='previsao':
            mesval(x['mes']); quantia({'moeda':x['moeda'],'valor_centavos':x['valor_centavos']})
            pessoal=x['pessoal_centavos']; valor=x['valor_centavos']
            exigir(pessoal is None or (inteiro(pessoal) and pessoal>=0), 'pessoal_centavos da previsão deve ser centavos inteiros não negativos ou null')
            if pessoal is not None:
                exigir(valor is not None and pessoal<=valor, 'Responsabilidade pessoal da previsão excede seu valor integral')
                exigir(x['moeda']=='BRL', 'Responsabilidade pessoal da previsão deve estar registrada em reais')
                exigir(isinstance(x.get('contexto'),str) and bool(x['contexto'].strip()), 'Responsabilidade conhecida exige contexto')
                exigir('origens_contexto' in x, 'Responsabilidade conhecida exige origem do contexto')
            exigir(x['referencia'] in ('financeira','servico'), 'Referência da previsão inválida')
            exigir(x['precisao'] in ('informada','estimada'), 'Precisão da previsão inválida')
            if 'data' in x: exigir(x['data'][:7]==x['mes'], 'Data da previsão deve pertencer ao mês informado')
            if 'contexto' in x: exigir(isinstance(x['contexto'],str) and bool(x['contexto'].strip()), 'Contexto deve ser texto não vazio')
        if t=='fonte':
            exigir(x['natureza'] in ('documento','declaracao'), 'Natureza de fonte inválida')
            if x['natureza']=='declaracao': exigir(isinstance(x.get('texto'),str) and bool(x['texto'].strip()), 'Declaração sem texto')
            else:
                exigir(isinstance(x.get('sha256'),str) and re.fullmatch('[0-9a-f]{64}',x['sha256']) and x.get('armazenado')=='fontes/'+x['sha256'], 'Documento sem hash/caminho canônico')
                exigir(x['sha256'] not in arquivos, 'Documento já cadastrado; vincule a fonte existente')
                arquivos.add(x['sha256'])
        if t in ('cobranca','ajuste','compra','pagamento','acerto','liquidacao_acerto'):
            quantia(x,t=='ajuste')
        if t in ('cobranca','ajuste','compra','compromisso'):
            pessoal=x.get('pessoal_centavos')
            exigir(pessoal is None or inteiro(pessoal), 'pessoal_centavos deve ser centavos inteiros ou null')
            valor=x.get('valor_centavos')
            if pessoal is not None:
                if t=='compromisso':
                    exigir(pessoal>=0, 'Despesa pessoal não pode ser negativa')
                    exigir(all(f['moeda']=='BRL' for f in x.get('fases',[])), 'Responsabilidade pessoal exige valores de compromisso em reais')
                else:
                    exigir(valor is not None, 'Responsabilidade pessoal conhecida exige valor integral conhecido')
                    exigir(abs(pessoal)<=abs(valor), 'Responsabilidade pessoal não pode exceder o valor integral')
                    if t!='ajuste': exigir(pessoal>=0, 'Despesa pessoal não pode ser negativa')
                    else: exigir((pessoal==0 or (pessoal<0)==(valor<0)), 'Sinal pessoal deve acompanhar o ajuste integral')
                    exigir(x.get('moeda')=='BRL', 'Responsabilidade pessoal deve estar registrada em reais')
                exigir(isinstance(x.get('contexto'),str) and bool(x['contexto'].strip()), 'Responsabilidade conhecida exige contexto')
                exigir('origens_contexto' in x, 'Responsabilidade conhecida exige origem do contexto')
            if 'contexto' in x: exigir(isinstance(x['contexto'],str) and bool(x['contexto'].strip()), 'Contexto deve ser texto não vazio')
        if 'valor_original' in x:
            exigir(isinstance(x['valor_original'],dict) and set(x['valor_original'])=={'moeda','valor_centavos'}, 'valor_original exige moeda e valor_centavos')
            quantia(x['valor_original'])
        if t in ('cobranca','ajuste'):
            exigir(x['meio'] in ('cartao','direto'), 'Meio inválido')
            exigir(x['evidencia'] in ('documentada','informada','pendente'), 'Evidência inválida')
            if x['meio']=='cartao': exigir('vencimento' in x,'Cartão exige vencimento da fatura')
            else: exigir('vencimento' not in x, 'Cobrança direta usa data, sem vencimento de fatura')
            if x['evidencia']=='documentada':
                exigir(any(ref(o['fonte'],'fonte')['natureza']=='documento' for o in x['origens']), 'Evidência documentada exige documento')
        if t=='compromisso':
            exigir(inteiro(x['periodicidade_meses']) and x['periodicidade_meses']>0, 'Periodicidade inválida')
            if 'data_servico' in x: data(x['data_servico'])
            exigir(isinstance(x['fases'],list) and bool(x['fases']), 'Compromisso sem fases')
            anterior=None
            for f in x['fases']:
                exigir({'desde','valor_centavos','moeda'}<=set(f) and set(f)<={'desde','valor_centavos','moeda','pessoal_centavos'}, 'Fase inválida')
                data(f['desde']); quantia(f)
                pessoal_fase=f.get('pessoal_centavos')
                exigir(pessoal_fase is None or (inteiro(pessoal_fase) and f['moeda']=='BRL' and f['valor_centavos'] is not None and 0<=pessoal_fase<=f['valor_centavos']), 'Responsabilidade pessoal da fase inválida')
                exigir(f['desde']>=x['inicio'] and (anterior is None or f['desde']>anterior), 'Fases fora de ordem')
                anterior=f['desde']
            exigir(x['fases'][0]['desde']==x['inicio'], 'Primeira fase deve começar no início')
            if any(f.get('pessoal_centavos') is not None for f in x['fases']):
                exigir(isinstance(x.get('contexto'),str) and bool(x['contexto'].strip()) and 'origens_contexto' in x,
                       'Fases com responsabilidade pessoal exigem contexto e origem no compromisso')
            if x.get('pessoal_centavos') is not None:
                for f in x['fases']:
                    if f['valor_centavos'] is not None and f.get('pessoal_centavos') is None:
                        exigir(x['pessoal_centavos']<=f['valor_centavos'], 'Responsabilidade do compromisso excede o valor de uma fase')
            if x.get('fim'):
                data(x['fim']); exigir(x['fim']>x['inicio'], 'Fim deve ser posterior ao início (exclusivo)')
        if t=='compra':
            if 'renovacao_automatica' in x: exigir(type(x['renovacao_automatica']) is bool, 'renovacao_automatica deve ser booleano')
            if 'mensalidade_no_orcamento' in x: exigir(type(x['mensalidade_no_orcamento']) is bool, 'mensalidade_no_orcamento deve ser booleano')
            exigir(isinstance(x['cronograma'],list), 'Cronograma inválido')
            for c in x['cronograma']:
                exigir(isinstance(c,dict) and {'data','valor_centavos'}<=set(c)
                       and set(c)<={'data','valor_centavos','pessoal_centavos','origens_cancelamento'}, 'Parcela exige data e valor_centavos')
                if 'origens_cancelamento' in c:
                    validar_origens(c['origens_cancelamento'],'origens_cancelamento',id_)
                data(c['data']); quantia(dict(c,moeda=x['moeda']))
                pessoal_parcela=c.get('pessoal_centavos')
                exigir(pessoal_parcela is None or (inteiro(pessoal_parcela) and x['moeda']=='BRL' and c['valor_centavos'] is not None and 0<=pessoal_parcela<=c['valor_centavos']), 'Responsabilidade pessoal da parcela inválida')
            exigir([c['data'] for c in x['cronograma']]==sorted(c['data'] for c in x['cronograma']), 'Parcelas fora de ordem')
            if x['valor_centavos'] is not None and x['cronograma'] and all(c['valor_centavos'] is not None for c in x['cronograma']):
                exigir(sum(c['valor_centavos'] for c in x['cronograma'])==x['valor_centavos'], 'Parcelas não fecham o valor da compra')
            if x.get('pessoal_centavos') is not None and x['cronograma']:
                conhecidos=sum(c['pessoal_centavos'] for c in x['cronograma'] if c.get('pessoal_centavos') is not None)
                exigir(conhecidos<=x['pessoal_centavos'], 'Parcelas pessoais conhecidas excedem a responsabilidade total da compra')
                if all(c['valor_centavos'] is not None for c in x['cronograma']):
                    maximo=conhecidos+sum(c['valor_centavos'] for c in x['cronograma'] if c.get('pessoal_centavos') is None)
                    exigir(maximo>=x['pessoal_centavos'], 'Cronograma não comporta a responsabilidade pessoal declarada')
            if x.get('pessoal_centavos') is not None and x['cronograma'] and all(c.get('pessoal_centavos') is not None for c in x['cronograma']):
                exigir(sum(c['pessoal_centavos'] for c in x['cronograma'])==x['pessoal_centavos'], 'Responsabilidade pessoal das parcelas não fecha a compra')
            if any(c.get('pessoal_centavos') is not None for c in x['cronograma']):
                exigir(isinstance(x.get('contexto'),str) and bool(x['contexto'].strip()) and 'origens_contexto' in x,
                       'Parcelas com responsabilidade pessoal exigem contexto e origem na compra')
        if t=='cobranca':
            exigir(sum(campo in x for campo in ('compra','compromisso','previsao','aulas','sessao_servico'))<=1, 'Cobrança deve vincular não mais de um registro de origem')
            if 'aulas' in x:
                ref(x['aulas'],'aulas'); mesval(x.get('ocorrencia_mes'))
            else: exigir('ocorrencia_mes' not in x,'Mês de ocorrência sem registro de aulas')
        if t=='cobranca' and not x.get('anulado'):
            if 'compra' in x:
                c=ref(x['compra'],'compra'); n=x.get('parcela')
                exigir(inteiro(n) and 1<=n<=len(c['cronograma']), 'Parcela inválida')
                chave=(x['compra'],n); exigir(x.get('anulado') or chave not in parcelas,'Parcela já cobrada')
                if not x.get('anulado'): parcelas.add(chave)
            else: exigir('parcela' not in x,'Parcela sem compra')
            if 'compromisso' in x:
                c=ref(x['compromisso'],'compromisso'); data(x.get('ocorrencia'))
                d=data(c['inicio']); target=data(x['ocorrencia']); n=(target.year-d.year)*12+target.month-d.month
                exigir(n>=0 and n%c['periodicidade_meses']==0 and somames(d,n)==target and (not c.get('fim') or x['ocorrencia']<c['fim']), 'Ocorrência fora do compromisso')
                chave=(x['compromisso'],x['ocorrencia']); exigir(x.get('anulado') or chave not in ocorrencias,'Ocorrência já cobrada')
                if not x.get('anulado'): ocorrencias.add(chave)
            else: exigir('ocorrencia' not in x,'Ocorrência sem compromisso')
            if 'previsao' in x:
                ref(x['previsao'],'previsao')
                exigir(x.get('anulado') or x['previsao'] not in previsoes_cobradas, 'Previsão já substituída por cobrança')
                if not x.get('anulado'): previsoes_cobradas.add(x['previsao'])
            if 'aulas' in x:
                chave=(x['aulas'],x['ocorrencia_mes'])
                exigir(chave not in ocorrencias_aulas,'Mensalidade de aulas já cobrada nesse mês')
                ocorrencias_aulas.add(chave)
        if t=='ajuste':
            exigir(not ('cobranca' in x and 'compra' in x), 'Ajuste deve apontar para a compra ou para uma cobrança')
            exigir('compra' not in x or x['natureza']=='estorno', 'Vínculo direto à compra é exclusivo de estorno')
            c=ref(x['compra'],'compra') if 'compra' in x else ref(x['cobranca'],'cobranca') if 'cobranca' in x else None
            exigir(x.get('anulado') or c is None or x['moeda']==c['moeda'],'Moedas diferentes no ajuste')
            exigir(x['natureza'] in ('estorno','desconto','juros','outro'), 'Natureza de ajuste inválida')
            if x['valor_centavos'] is not None:
                exigir(x['valor_centavos']<=0 if x['natureza'] in ('estorno','desconto') else x['valor_centavos']>=0 if x['natureza']=='juros' else True,'Sinal incorreto no ajuste')
        if t=='aulas':
            exigir(isinstance(x['professor'],str) and bool(x['professor'].strip()), 'Professor obrigatório')
            exigir(x['precisao'] in ('estimado','confirmado'), 'Precisão do saldo inválida')
            exigir(isinstance(x['contexto'],str) and bool(x['contexto'].strip()), 'Contexto obrigatório para aulas')
            for campo in ('saldo_aulas','total_aulas','realizadas','valor_aula_centavos','valor_pacote_centavos','pagamento_centavos','extras_anteriores_centavos','frequencia_semanal','mensalidade_centavos'):
                if campo in x: exigir(inteiro(x[campo]) and x[campo]>=0, 'Quantidade/valor de aulas inválido: '+campo)
            if 'total_aulas' in x and 'realizadas' in x:
                exigir(x['total_aulas']-x['realizadas']==x['saldo_aulas'], 'Saldo de aulas não fecha com total e realizadas')
            if all(c in x for c in ('pagamento_centavos','valor_pacote_centavos','extras_anteriores_centavos')):
                exigir(x['pagamento_centavos']==x['valor_pacote_centavos']+x['extras_anteriores_centavos'], 'Pagamento não fecha com pacote e extras anteriores')
            for campo in ('pagamento_mes','retoma_pagamento_mes'):
                if campo in x: mesval(x[campo])
            if 'pagamento_data' in x: data(x['pagamento_data'])
            if 'meses_sem_mensalidade' in x:
                exigir(isinstance(x['meses_sem_mensalidade'],list), 'Meses sem mensalidade devem ser lista')
                for m in x['meses_sem_mensalidade']: mesval(m)
                exigir(len(x['meses_sem_mensalidade'])==len(set(x['meses_sem_mensalidade'])), 'Mês duplicado')
            if 'retoma_pagamento_mes' in x: exigir('mensalidade_centavos' in x, 'Retomada exige mensalidade')
        if t=='pendencia' and 'classe' in x:
            exigir(x['classe'] in ('conciliacao','planejamento'),'Classe de pendência inválida')
        if t=='posicao':
            exigir(isinstance(x['ativos'],list) and bool(x['ativos']), 'Posição exige lista de ativos')
            nomes=set()
            for ativo in x['ativos']:
                exigir(isinstance(ativo,dict) and set(ativo)=={'nome','valor_centavos'}, 'Ativo exige nome e valor_centavos')
                exigir(isinstance(ativo['nome'],str) and bool(ativo['nome'].strip()), 'Ativo sem nome')
                chave=ativo['nome'].strip().casefold(); exigir(chave not in nomes, 'Ativo duplicado'); nomes.add(chave)
                exigir(inteiro(ativo['valor_centavos']) and ativo['valor_centavos']>=0, 'Saldo de ativo exige centavos inteiros não negativos')
            for campo in ('fatura_informada_centavos','fatura_documental_centavos'):
                if campo in x: exigir(inteiro(x[campo]) and x[campo]>=0, 'Valor de referência da fatura inválido')
            if 'fatura_documental_centavos' in x: exigir('fatura' in x, 'Valor documental exige fatura vinculada')
            exigir(isinstance(x['observacao'],str) and bool(x['observacao'].strip()), 'Posição exige contexto e limites')
        if t=='pessoa_acerto':
            exigir(isinstance(x['nome'],str) and bool(x['nome'].strip()), 'Informe o nome da pessoa')
            exigir(type(x['ativa']) is bool, 'Pessoa salva exige situação ativa ou inativa')
            chave=chave_pessoa(x['nome'])
            exigir(chave not in nomes_pessoas, 'Já existe uma pessoa salva com esse nome')
            nomes_pessoas.add(chave)
        if t=='acerto':
            if 'data_prevista' in x: data(x['data_prevista'])
            exigir(x['moeda']=='BRL' and inteiro(x['valor_centavos']) and x['valor_centavos']>0, 'Acerto exige valor positivo conhecido em reais')
            exigir(isinstance(x['pessoa'],str) and bool(x['pessoa'].strip()), 'Acerto exige pessoa')
            exigir(x['sentido'] in ('a_receber','a_pagar') and x['situacao'] in ('pendente','acertado'), 'Sentido/situação de acerto inválidos')
            exigir(not ('cobranca' in x and 'compra' in x), 'Acerto deve vincular compra OU cobrança')
            if 'cobranca' in x: ref(x['cobranca'],'cobranca')
            if 'compra' in x: ref(x['compra'],'compra')
        if t=='liquidacao_acerto':
            ref(x['acerto'],'acerto')
            exigir(x['moeda']=='BRL' and inteiro(x['valor_centavos']) and x['valor_centavos']>0, 'Liquidação exige valor positivo em reais')
        if t=='pagamento': ref(x['fatura'],'fatura')
        if t=='fatura':
            exigir(inteiro(x['total_centavos']), 'Total de fatura deve ser centavos inteiros')
            exigir(isinstance(x['componentes'],list) , 'Fatura sem composição')
            if 'linhas_pendentes' in x: exigir(inteiro(x['linhas_pendentes']) and x['linhas_pendentes']>=0,'Quantidade de linhas pendentes inválida')
            vistos=set()
            for c in x['componentes']:
                exigir(isinstance(c,dict) and set(c) in ({'registro'},{'descricao','valor_centavos','natureza'}), 'Componente de fatura inválido')
                if 'registro' in c:
                    rid=c['registro']; exigir(rid not in vistos,'Componente duplicado'); vistos.add(rid)
                    exigir(rid in registros and registros[rid]['tipo'] in ('cobranca','ajuste'), 'Componente deve ser cobrança ou ajuste')
                    v=registros[rid]['dados']; exigir(x.get('anulado') or (v['moeda']=='BRL' and inteiro(v['valor_centavos']) and v['meio']=='cartao' and v['vencimento']==x['vencimento']),'Componente incompatível com fatura')
                else:
                    exigir(isinstance(c['descricao'],str) and bool(c['descricao'].strip()) and inteiro(c['valor_centavos']), 'Componente externo exige descrição e centavos')
                    exigir(c['natureza'] in ('saldo_anterior','pagamento_anterior','credito_anterior'), 'Despesa nova exige cobrança/ajuste, não componente externo')
                    exigir(c['valor_centavos']>=0 if c['natureza']=='saldo_anterior' else c['valor_centavos']<=0, 'Sinal incompatível com componente externo')
        if t=='pendencia':
            exigir(type(x['resolvida']) is bool, 'resolvida deve ser booleano')
            if 'registro' in x: exigir(x['registro'] in registros,'Registro da pendência inexistente')
        if t=='cobertura':
            mesval(x['mes']); exigir(type(x['completa']) is bool and isinstance(x['observacao'],str) and bool(x['observacao'].strip()),'Cobertura exige booleano e justificativa')
            exigir(x['mes'] not in cobertura,'Cobertura duplicada'); cobertura.add(x['mes'])

    categorias={id_:r['dados'] for id_,r in registros.items() if r['tipo']=='categoria'}
    for mes,categoria in categorias_das_metas:
        pai=categorias[categoria].get('pai_id')
        exigir((mes,pai) not in categorias_das_metas, 'Metas de categoria e subcategoria não podem se sobrepor no mesmo mês')
    nomes_categorias=set()
    for id_,x in categorias.items():
        pai=x.get('pai_id')
        chave=(pai,x['nome'].strip().casefold())
        exigir(chave not in nomes_categorias, 'Nome de categoria duplicado entre irmãs')
        nomes_categorias.add(chave)
        vistos={id_}; atual=pai; niveis=1
        while atual is not None:
            exigir(atual not in vistos, 'Ciclo na hierarquia de categorias')
            vistos.add(atual); niveis+=1
            exigir(niveis<=2, 'Categorias aceitam no máximo dois níveis')
            atual=categorias[atual].get('pai_id')

    for id_,r in registros.items():
        x=r['dados']
        for campo in ('compra','compromisso','cobranca','previsao','aulas','fatura','acerto'):
            if campo in x: ref(x[campo],campo)
        if x.get('anulado'): continue
        for campo in ('compra','compromisso','cobranca','previsao','aulas','fatura','acerto'):
            if campo in x: exigir(not registros[x[campo]]['dados'].get('anulado'), f'{id_}: referência ativa a registro anulado')
        if r['tipo']=='fatura':
            for c in x['componentes']:
                if 'registro' in c: exigir(not registros[c['registro']]['dados'].get('anulado'), 'Fatura referencia lançamento anulado')

    movimentos={}
    for r in registros.values():
        if r['tipo']=='liquidacao_acerto':
            x=r['dados']; movimentos.setdefault(x['acerto'],[]).append(x)
    for aid, itens in movimentos.items():
        a=ref(aid,'acerto'); pago=sum(x['valor_centavos'] for x in itens if not x.get('anulado'))
        exigir(pago<=a['valor_centavos'], 'Liquidações ultrapassam valor original do acerto')
        exigir(a['situacao']==('acertado' if pago==a['valor_centavos'] else 'pendente'), 'Situação do acerto diverge das liquidações')

    validar_aulas(registros)
    validar_servicos(registros)

    professores=set()
    for r in registros.values():
        if r['tipo']=='aulas' and not r['dados'].get('anulado'):
            chave=r['dados']['professor'].strip().casefold()
            exigir(chave not in professores,'Saldo de aulas ativo duplicado para o professor; corrigir registro existente')
            professores.add(chave)

    # Um acerto vinculado não é outra despesa. A alocação não pode ultrapassar
    # a parte conhecida de terceiros, mesmo quando o acerto já foi liquidado.
    alocados={}; pessoas=set()
    compras_com_acerto={r['dados']['compra'] for r in registros.values()
        if r['tipo']=='acerto' and not r['dados'].get('anulado') and 'compra' in r['dados']}
    alocados_compra={}; pessoas_compra=set()
    for id_,r in registros.items():
        x=r['dados']
        if r['tipo']!='acerto' or x.get('anulado'): continue
        if 'compra' in x:
            compra=ref(x['compra'],'compra')
            exigir(compra['moeda']=='BRL' and compra.get('pessoal_centavos') is not None and compra['valor_centavos'] is not None, 'Acerto vinculado exige parte pessoal conhecida da compra')
            exigir(x['sentido']=='a_receber', 'Acerto de compra própria só pode ser a receber')
            chave=(x['compra'],chave_pessoa(x['pessoa']))
            exigir(chave not in pessoas_compra,'Pessoa duplicada nos acertos da mesma compra'); pessoas_compra.add(chave)
            alocados_compra[x['compra']]=alocados_compra.get(x['compra'],0)+x['valor_centavos']
            exigir(alocados_compra[x['compra']]<=compra['valor_centavos']-compra['pessoal_centavos'], 'Acertos ultrapassam a parte de terceiros da compra')
        if 'cobranca' in x:
            c=ref(x['cobranca'],'cobranca')
            exigir(c['moeda']=='BRL' and c.get('pessoal_centavos') is not None and c['valor_centavos'] is not None, 'Acerto vinculado exige parte pessoal conhecida da cobrança')
            exigir(x['sentido']=='a_receber', 'Acerto de cobrança própria só pode ser a receber')
            compra_da_cobranca=c.get('compra')
            exigir(compra_da_cobranca not in compras_com_acerto, 'Acertos da compra inteira não coexistem com acertos de suas cobranças')
            chave=(x['cobranca'],chave_pessoa(x['pessoa']))
            exigir(chave not in pessoas,'Pessoa duplicada nos acertos da mesma cobrança'); pessoas.add(chave)
            alocados[x['cobranca']]=alocados.get(x['cobranca'],0)+x['valor_centavos']
            exigir(alocados[x['cobranca']]<=c['valor_centavos']-c['pessoal_centavos'], 'Acertos ultrapassam a parte de terceiros da cobrança')

class Base:
    def __init__(self, raiz, backups):
        self.raiz=Path(raiz).resolve(); self.backups=Path(backups).resolve()
        self.db=self.raiz/'dados/financas.sqlite'
        exigir(not self.backups.is_relative_to(self.raiz),'Backup deve ficar fora da base')

    @contextlib.contextmanager
    def trava(self):
        exigir(self.raiz.is_dir(),'Pasta raiz não existe')
        with open(self.raiz/'.operacao.lock','a') as f:
            os.chmod(f.name,0o600); fcntl.flock(f,fcntl.LOCK_EX)
            yield

    def conectar(self):
        exigir(self.db.is_file(),'Base não iniciada; execute iniciar')
        c=sqlite3.connect(f'{self.db.as_uri()}?mode=ro',uri=True)
        exigir(c.execute('PRAGMA user_version').fetchone()[0]==VERSAO,'Versão da base não suportada')
        c.row_factory=sqlite3.Row
        return c

    def exportar(self):
        with contextlib.closing(self.conectar()) as c:
            c.execute('BEGIN')  # All exported tables belong to the same read snapshot.
            return {'versao_esquema':VERSAO,'registros':{r['id']:{'tipo':r['tipo'],'versao':r['versao'],'dados':json.loads(r['conteudo'])} for r in c.execute('SELECT * FROM registros ORDER BY id')}, 'auditoria':[dict(r) for r in c.execute('SELECT * FROM auditoria ORDER BY sequencia')], 'lotes':[dict(r) for r in c.execute('SELECT * FROM lotes ORDER BY instante,id')]}

    def iniciar(self):
        with self.trava():
            exigir(not self.db.exists() and not self.db.is_symlink(),'Base já existe')
            backup=self._backup()
            (self.raiz/'dados').mkdir(mode=0o700,exist_ok=True)
            (self.raiz/'fontes').mkdir(mode=0o700,exist_ok=True)
            try:
                with contextlib.closing(sqlite3.connect(self.db)) as c:
                    c.executescript(SCHEMA)
                os.chmod(self.db,0o600)
            except BaseException:
                self.db.unlink(missing_ok=True); raise
            return {'iniciada':True,'backup_anterior':str(backup),'aviso':'Sem gastos registrados; levantamento incompleto.'}

    def _montar(self,batch,pasta):
        exigir(set(batch)=={'id','registros'}, 'Lote exige somente id e registros')
        exigir(isinstance(batch['id'],str) and bool(batch['id'].strip()) and isinstance(batch['registros'],list),'Lote inválido')
        atual=self.exportar()['registros']; novo=json.loads(canon(atual)); entradas=[]; ids=set()
        for item in batch['registros']:
            exigir(set(item) <= {'id','tipo','dados','versao_esperada','motivo'} and {'id','tipo','dados'} <= set(item), 'Envelope de entrada inválido')
            id_=item['id']; exigir(isinstance(id_,str) and id_ not in ids, 'ID repetido no lote'); ids.add(id_)
            old=atual.get(id_); exigir(old is None or (inteiro(item.get('versao_esperada')) and item['versao_esperada']==old['versao'] and isinstance(item.get('motivo'),str) and bool(item['motivo'].strip())), 'Correção exige versão atual e motivo')
            x=json.loads(canon(item['dados'])); arquivo=None
            exigir(isinstance(x,dict),'Dados do registro devem ser um objeto')
            if item['tipo']=='fonte' and x.get('natureza')=='documento' and 'arquivo' in x:
                arquivo=(Path(pasta)/x.pop('arquivo')).resolve(); exigir(arquivo.is_file(),'Documento inexistente')
                sha=hashfile(arquivo)
                exigir(x.get('sha256',sha)==sha,'Documento mudou desde a revisão')
                x.update(sha256=sha,armazenado='fontes/'+sha,nome=arquivo.name)
            novo[id_]={'tipo':item['tipo'],'dados':x,'versao':1 if old is None else old['versao']+1}
            if old:
                exigir(old['tipo']==item['tipo'],'Não é permitido trocar o tipo do registro')
                if item['tipo']=='fonte': exigir(old['dados']==x,'Fonte é imutável; crie outra e vincule')
                if item['tipo']=='meta_destinacao':
                    exigir(old['dados']['natureza']==x.get('natureza'), 'A natureza da meta não pode mudar')
            entradas.append((id_,old,novo[id_],item.get('motivo','Cadastro inicial'),arquivo))
        validar(novo)
        for id_,old,atualizado,_,_ in entradas:
            x=atualizado['dados']
            if atualizado['tipo'] not in CAMPOS_CATEGORIA|{'meta_destinacao'} or x.get('categoria_id') is None: continue
            anterior=old['dados'].get('categoria_id') if old else None
            mudou_mes=atualizado['tipo']=='meta_destinacao' and old and old['dados']['mes']!=x['mes']
            if anterior!=x['categoria_id'] or mudou_mes:
                categoria=x['categoria_id']
                while categoria is not None:
                    dados_categoria=novo[categoria]['dados']
                    exigir(dados_categoria['ativa'], 'Não é permitido atribuir categoria inativa ou descendente de inativa')
                    categoria=dados_categoria.get('pai_id')
        for r in novo.values():
            if r['tipo']=='fonte' and r['dados']['natureza']=='documento':
                x=r['dados']; dest=self.raiz/x['armazenado']
                if dest.exists(): exigir(hashfile(dest)==x['sha256'],'Documento armazenado foi alterado')
                else: exigir(any(e[4] and e[2]['dados'].get('sha256')==x['sha256'] for e in entradas),'Documento não está armazenado')
        return novo,entradas

    def preparar(self,batch,pasta=Path('.'),revisao=None):
        with self.trava():
            self._conferir_revisao(revisao)
            novo,entradas=self._montar(batch,pasta)
            return {'valido':True,'lote':batch['id'],'alteracoes':[{'id':e[0],'versao':e[2]['versao']} for e in entradas], 'avisos':self._avisos(novo)}

    def _conferir_revisao(self,revisao):
        if revisao is not None:
            with contextlib.closing(self.conectar()) as c:
                atual=c.execute('SELECT coalesce(max(sequencia), 0) FROM auditoria').fetchone()[0]
            exigir(atual==revisao,'A base mudou. Revise a importação novamente.')

    def aplicar(self,batch,pasta=Path('.'),revisao=None):
        with self.trava():
            digest=hashlib.sha256(canon(batch).encode()).hexdigest()
            with contextlib.closing(self.conectar()) as c:
                prev=c.execute('SELECT hash FROM lotes WHERE id=?',(batch['id'],)).fetchone()
            if prev:
                exigir(prev[0]==digest,'ID de lote já usado com conteúdo diferente')
                return {'reaplicado':False,'motivo':'Lote já aplicado; nenhuma alteração'}
            self._conferir_revisao(revisao)
            novo,entradas=self._montar(batch,pasta)
            backup=self._backup(); copiados=[]
            try:
                for _,_,r,_,arquivo in entradas:
                    if arquivo:
                        x=r['dados']; dest=self.raiz/x['armazenado']
                        if dest.exists():
                            exigir(hashfile(dest)==x['sha256'],'Documento mudou durante a operação')
                            sincronizar(dest)
                            continue
                        with tempfile.NamedTemporaryFile(dir=dest.parent) as temporario:
                            shutil.copyfile(arquivo,temporario.name)
                            exigir(hashfile(temporario.name)==x['sha256'],'Documento mudou durante a operação')
                            os.fsync(temporario.fileno())
                            # Publica o arquivo completo antes de remover o nome temporário.
                            os.link(temporario.name,dest)
                            copiados.append(dest)
                sincronizar_pasta(self.raiz/'fontes')
                with contextlib.closing(sqlite3.connect(self.db)) as c, c:
                    c.execute('PRAGMA synchronous=FULL'); c.execute('BEGIN IMMEDIATE')
                    for id_,old,r,motivo,_ in entradas:
                        c.execute('INSERT INTO registros VALUES (?,?,?,?) ON CONFLICT(id) DO UPDATE SET tipo=excluded.tipo, versao=excluded.versao, conteudo=excluded.conteudo',(id_,r['tipo'],r['versao'],canon(r['dados'])))
                        c.execute('INSERT INTO auditoria(instante,lote,registro,anterior,posterior,motivo) VALUES (?,?,?,?,?,?)',(hoje(),batch['id'],id_,canon(old) if old else None,canon(r),motivo))
                    c.execute('INSERT INTO lotes VALUES (?,?,?)',(batch['id'],digest,hoje()))
            except BaseException:
                for p in copiados: p.unlink(missing_ok=True)
                raise
            return {'aplicado':True,'backup_anterior':str(backup),'alteracoes':len(entradas),'avisos':self._avisos(novo)}

    def _avisos(self,rs):
        avisos=[]; usados={}
        for id_,r in rs.items():
            x=r['dados']; t=r['tipo']
            if x.get('anulado'): continue
            if t=='cobranca':
                esperado=None
                if 'compra' in x:
                    esperado=dict(rs[x['compra']]['dados']['cronograma'][x['parcela']-1],moeda=rs[x['compra']]['dados']['moeda'])
                    if 'origens_cancelamento' in esperado:
                        avisos.append(f'{id_}: parcela cobrada após confirmação de cancelamento; conferir fonte')
                if 'compromisso' in x:
                    c=rs[x['compromisso']]['dados']
                    fase=[f for f in c['fases'] if f['desde']<=x['ocorrencia']][-1]
                    esperado=dict(fase,data=x['ocorrencia'])
                if esperado:
                    if x['moeda']!=esperado['moeda'] or x['valor_centavos']!=esperado['valor_centavos']:
                        avisos.append(f'{id_}: valor/moeda diverge do cronograma; conferir fonte')
                    efetiva=x.get('vencimento',x['data'])
                    if efetiva!=esperado['data']: avisos.append(f'{id_}: data diverge do cronograma ({efetiva} / {esperado["data"]})')
            if t=='pendencia' and not x['resolvida'] and x.get('classe')!='planejamento':
                avisos.append(f'{id_}: {x["descricao"]}')
            if t in ('cobranca','ajuste') and (x['moeda']!='BRL' or x['valor_centavos'] is None or x['evidencia']=='pendente'): avisos.append(f'{id_}: valor em reais ou evidência pendente; excluído do total conhecido')
            if t=='ajuste' and x['natureza']=='estorno' and 'cobranca' not in x and 'compra' not in x:
                avisos.append(f'{id_}: estorno sem cobrança vinculada; não tratado como receita ou valor a receber')
            if t=='compra' and not x['cronograma']: avisos.append(f'{id_}: compra sem cronograma; projeção incompleta')
            if t=='fatura':
                total=sum(rs[c['registro']]['dados']['valor_centavos'] if 'registro' in c else c['valor_centavos'] for c in x['componentes'])
                if x.get('linhas_pendentes'):
                    avisos.append(f'{id_}: {x["linhas_pendentes"]} linha(s) do OFX a conciliar')
                if total!=x['total_centavos']: avisos.append(f'{id_}: fatura diverge {x["total_centavos"]-total} centavos')
                for co in x['componentes']:
                    if 'registro' in co and not id_.startswith('fatura-ofx-'):
                        rid=co['registro']
                        if rid in usados: avisos.append(f'{rid}: componente usado em duas faturas')
                        usados[rid]=id_
                fontes={o['fonte'] for o in x['origens']}
                for rid,rr in rs.items():
                    d=rr['dados']
                    if rr['tipo'] in ('cobranca','ajuste') and not d.get('anulado') and d['meio']=='cartao' and d['vencimento']==x['vencimento'] and fontes & {o['fonte'] for o in d['origens']} and rid not in {co.get('registro') for co in x['componentes']}:
                        avisos.append(f'{id_}: lançamento {rid} da mesma fonte fora da composição')
        # Similarity is a warning, not an instruction to merge legitimate purchases.
        similares={}
        for id_,r in rs.items():
            if r['tipo']=='cobranca' and not r['dados'].get('anulado'):
                x=r['dados']; k=(x['descricao'].casefold(),x['data'],x['valor_centavos'],x['moeda'])
                if k in similares: avisos.append(f'Possível duplicação: {similares[k]} / {id_}; conferir fontes')
                similares[k]=id_
        return avisos

    @staticmethod
    def _premissas(rs):
        return [r['dados']['descricao'] for r in rs.values()
            if r['tipo']=='pendencia' and not r['dados']['resolvida']
            and r['dados'].get('classe')=='planejamento']

    def verificar(self):
        return self._snapshot_verificado()[0]

    def _snapshot_verificado(self):
        try:
            with contextlib.closing(self.conectar()) as c:
                exigir(c.execute('PRAGMA integrity_check').fetchone()[0]=='ok','Falha de integridade SQLite')
            exported=self.exportar(); rs=exported['registros']; validar(rs)
            # Reconstruct all versions independently from the append-only log.
            reconstruido={}
            for e in exported['auditoria']:
                exigir((canon(reconstruido.get(e['registro'])) if e['registro'] in reconstruido else None)==e['anterior'],'Cadeia de auditoria divergente')
                reconstruido[e['registro']]=json.loads(e['posterior'])
            exigir(reconstruido==rs,'Auditoria não reproduz registros')
            for r in rs.values():
                if r['tipo']=='fonte' and r['dados']['natureza']=='documento':
                    x=r['dados']; exigir(hashfile(self.raiz/x['armazenado'])==x['sha256'],'Fonte ausente ou alterada')
            avisos=self._avisos(rs)
            return {'ok':not avisos,'integridade':True,'registros':len(rs),'avisos':avisos,'premissas':self._premissas(rs), 'cobertura':'Cobertura declarada não comprova que todos os gastos foram fornecidos.'},exported
        except (ValueError,OSError,sqlite3.Error) as e:
            return {'ok':False,'integridade':False,'avisos':[str(e)]},None

    def mes(self,mes):
        with self.trava():
            proof=self.verificar()
            exigir(proof['integridade'], 'Relatório bloqueado: integridade inválida: '+str(proof['avisos']))
            return self._mes(mes)

    def _mes(self,mes,*,rs=None,avisos_base=None):
        mesval(mes)
        if rs is None:
            rs=self.exportar()['registros']; validar(rs)
        from analise import compra_mensal, pessoal_parcela
        cobrancas=[]; ajustes=[]; previsoes=[]; recorrentes=[]; indefinidos=[]; parcelas_futuras=[]
        def enriquecer(linha, x):
            linha['valor_integral_centavos']=x.get('valor_centavos')
            linha['pessoal_centavos']=x.get('pessoal_centavos')
            linha['terceiros_centavos']=(x['valor_centavos']-x['pessoal_centavos']
                if x.get('valor_centavos') is not None and x.get('pessoal_centavos') is not None else None)
            return linha
        for id_,r in rs.items():
            t,x=r['tipo'],r['dados']
            if x.get('anulado'): continue
            if t in ('cobranca','ajuste') and referente(x)==mes:
                linha=enriquecer(dict(x,id=id_,tipo=t),x)
                if x.get('moeda')!='BRL' or x.get('valor_centavos') is None or x.get('pessoal_centavos') is None or x['evidencia']=='pendente':
                    indefinidos.append(linha)
                else: (cobrancas if t=='cobranca' else ajustes).append(linha)
        fim=somames(data(mes+'-01'),4)
        reconhecidas={(r['dados'].get('compromisso'),r['dados'].get('ocorrencia')) for r in rs.values() if r['tipo']=='cobranca' and not r['dados'].get('anulado')}
        parcelas={(r['dados'].get('compra'),r['dados'].get('parcela')) for r in rs.values() if r['tipo']=='cobranca' and not r['dados'].get('anulado')}
        aulas_cobradas={(r['dados']['aulas'],r['dados']['ocorrencia_mes']) for r in rs.values()
            if r['tipo']=='cobranca' and not r['dados'].get('anulado') and 'aulas' in r['dados']}
        previsoes_substituidas={r['dados']['previsao'] for r in rs.values()
            if r['tipo']=='cobranca' and not r['dados'].get('anulado') and 'previsao' in r['dados']}
        cobrancas_futuras=[]
        for id_,r in rs.items():
            x=r['dados']
            if x.get('anulado'): continue
            if r['tipo'] in ('cobranca','ajuste') and referente(x)>mes:
                cobrancas_futuras.append(enriquecer(dict(x,id=id_,tipo=r['tipo']),x))
            if r['tipo']=='compra':
                for n,c in enumerate(x['cronograma'],1):
                    if mes<=c['data'][:7] and (id_,n) not in parcelas and 'origens_cancelamento' not in c:
                        pessoal=pessoal_parcela(x,c)
                        linha={'data':c['data'],'valor_centavos':c['valor_centavos'],'valor_integral_centavos':c['valor_centavos'],
                               'pessoal_centavos':pessoal,'terceiros_centavos':c['valor_centavos']-pessoal if c['valor_centavos'] is not None and pessoal is not None else None,
                               'origem':id_,'parcela':n,'moeda':x['moeda']}
                        parcelas_futuras.append(linha)
                        if data(c['data'])<fim: previsoes.append(linha)
                pagamentos_mes=[c for n,c in enumerate(x['cronograma'],1) if c['data'][:7]==mes
                                and ('origens_cancelamento' not in c or (id_,n) in parcelas)]
                if compra_mensal(x) and pagamentos_mes:
                    pessoais=[pessoal_parcela(x,c) for c in pagamentos_mes]
                    integral=(sum(c['valor_centavos'] for c in pagamentos_mes)
                        if all(type(c['valor_centavos']) is int for c in pagamentos_mes) else None)
                    pessoal=(sum(pessoais) if all(type(p) is int for p in pessoais) else None)
                    recorrentes.append({'id':id_,'descricao':x['descricao'],
                        'equivalente_mensal_centavos':pessoal,
                        'equivalente_mensal_integral_centavos':integral,
                        'terceiros_mensal_centavos':integral-pessoal if integral is not None and pessoal is not None else None,
                        'fase':{'desde':pagamentos_mes[0]['data'],'valor_centavos':integral,'pessoal_centavos':pessoal,'moeda':x['moeda']}})
                    if pessoal is None:
                        indefinidos.append({'id':id_,'tipo':'compra','descricao':x['descricao'],
                            'valor_centavos':integral,'moeda':x['moeda'],'pessoal_centavos':None,
                            'contexto':x.get('contexto'),'origens_contexto':x.get('origens_contexto',[])})
            if r['tipo']=='compromisso':
                inicio=data(x['inicio']); ref=fim-dt.timedelta(days=1)
                n=max(0,((data(mes+'-01').year-inicio.year)*12+data(mes+'-01').month-inicio.month)//x['periodicidade_meses'])
                d=somames(inicio,n*x['periodicidade_meses'])
                while d<=ref:
                    if (not x.get('fim') or d.isoformat()<x['fim']) and d.isoformat()[:7]>=mes:
                        f=[f for f in x['fases'] if f['desde']<=d.isoformat()][-1]
                        p=f.get('pessoal_centavos')
                        if p is None and x.get('pessoal_centavos')==0: p=0
                        if p is None and x.get('pessoal_centavos') is not None: p=x['pessoal_centavos']
                        if (id_,d.isoformat()) not in reconhecidas:
                            previsoes.append({'data':d.isoformat(),'origem':id_,'moeda':f['moeda'],'valor_centavos':f['valor_centavos'],
                                'valor_integral_centavos':f['valor_centavos'],'pessoal_centavos':p,
                                'terceiros_centavos':f['valor_centavos']-p if f.get('valor_centavos') is not None and p is not None else None})
                    n+=1; d=somames(inicio,n*x['periodicidade_meses'])
                referencia=somames(data(mes+'-01'),1)-dt.timedelta(days=1)
                if inicio<=referencia and (not x.get('fim') or x['fim']>referencia.isoformat()):
                    f=[f for f in x['fases'] if f['desde']<=referencia.isoformat()][-1]
                    integral=None if f['moeda']!='BRL' or f['valor_centavos'] is None else int((Decimal(f['valor_centavos'])/x['periodicidade_meses']).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
                    pf=f.get('pessoal_centavos')
                    if pf is None and x.get('pessoal_centavos')==0: pf=0
                    if pf is None and x.get('pessoal_centavos') is not None: pf=x['pessoal_centavos']
                    eq=None if integral is None or pf is None else int((Decimal(pf)/x['periodicidade_meses']).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
                    recorrentes.append({'id':id_,'descricao':x['descricao'],'equivalente_mensal_centavos':eq,
                        'equivalente_mensal_integral_centavos':integral,
                        'terceiros_mensal_centavos':integral-eq if integral is not None and eq is not None else None,'fase':f})
                    if eq is None:
                        indefinidos.append({'id':id_,'tipo':'compromisso','descricao':x['descricao'],
                            'valor_centavos':f['valor_centavos'],'moeda':f['moeda'],'pessoal_centavos':None,
                            'contexto':x.get('contexto'),'origens_contexto':x.get('origens_contexto',[])})
        integrals=[(r['tipo'],r['dados']) for r in rs.values() if r['tipo'] in ('cobranca','ajuste') and not r['dados'].get('anulado') and referente(r['dados'])==mes and r['dados'].get('moeda')=='BRL' and r['dados'].get('valor_centavos') is not None and r['dados']['evidencia']!='pendente']
        bruto=sum(x['valor_centavos'] for t,x in integrals if t=='cobranca')
        ajuste=sum(x['valor_centavos'] for t,x in integrals if t=='ajuste')
        bruto_p=sum(x['pessoal_centavos'] for x in cobrancas)
        ajuste_p=sum(x['pessoal_centavos'] for x in ajustes)
        terceros=sum(x['terceiros_centavos'] for x in cobrancas+ajustes)
        avisos=self._avisos(rs) if avisos_base is None else list(avisos_base)
        previsoes_avulsas_financeiras=[(id_,r['dados']) for id_,r in rs.items()
            if r['tipo']=='previsao' and not r['dados'].get('anulado')
            and r['dados']['mes']==mes and r['dados']['referencia']=='financeira'
            and id_ not in previsoes_substituidas]
        for id_,_ in previsoes_avulsas_financeiras:
            avisos.append(f'{id_}: previsão financeira avulsa sem cobrança; ainda não realizada.')
        if indefinidos: avisos.append(f'{len(indefinidos)} registro(s) com responsabilidade pessoal desconhecida; excluídos dos totais pessoais.')
        cobertura=next((r['dados'] for r in rs.values() if r['tipo']=='cobertura' and r['dados']['mes']==mes),None)
        total_pessoal=bruto_p+ajuste_p
        planos_aulas=[{'professor':r['dados']['professor'],'valor_centavos':r['dados']['mensalidade_centavos'],'dia_nao_informado':True} for id_,r in rs.items() if r['tipo']=='aulas' and not r['dados'].get('anulado') and 'retoma_pagamento_mes' in r['dados'] and r['dados']['retoma_pagamento_mes']<=mes and mes not in r['dados'].get('meses_sem_mensalidade',[]) and r['dados'].get('pagamento_mes')!=mes and (id_,mes) not in aulas_cobradas]
        from aulas import consultar_aulas
        from servicos import previsoes_servicos
        servicos_previstos=previsoes_servicos(rs,mes)
        calendario=consultar_aulas(rs,mes)
        configurados={r['dados']['aulas'] for r in rs.values() if r['tipo']=='agenda_aulas' and not r['dados'].get('anulado')}
        configurados.update(i for i,r in rs.items() if r['tipo']=='aulas' and r['dados'].get('planos_cobranca') and not r['dados'].get('anulado'))
        nomes_configurados={rs[i]['dados']['professor'] for i in configurados}
        planos_aulas=[p for p in planos_aulas if p['professor'] not in nomes_configurados]
        planos_aulas.extend(dict(p,professor=rs[p['aulas']]['dados']['professor'],dia_nao_informado=False) for p in calendario['previsoes'] if p['aulas'] in configurados and p['data'][:7]==mes)
        saldos_informados=[dict(r['dados'],id=id_) for id_,r in rs.items() if r['tipo']=='posicao' and not r['dados'].get('anulado') and 'fatura' in r['dados'] and rs[r['dados']['fatura']]['dados']['vencimento'][:7]==mes]
        return {'versao_relatorio':2,'mes':mes,
            'levantamento_completo_declarado':bool(cobertura and cobertura['completa'] and not avisos and not indefinidos and not any(p['data'][:7]==mes for p in previsoes) and not previsoes_avulsas_financeiras and not planos_aulas and not servicos_previstos),
            'planos_aulas_mes':planos_aulas,'servicos_previstos_mes':servicos_previstos,'premissas':self._premissas(rs),'cobertura':cobertura,'saldos_informados':sorted(saldos_informados,key=lambda x:(x['data'],x['id'])),
            'aviso':'Totais principais mostram somente a parte pessoal conhecida. Valores integrais e valores de terceiros são apresentados separadamente; desconhecidos não são atribuídos automaticamente.',
            'total_conhecido_centavos':total_pessoal,'gastos_brutos_centavos':bruto_p,'ajustes_centavos':ajuste_p,
            'documentado_liquido_centavos':sum(x['pessoal_centavos'] for x in cobrancas+ajustes if x['evidencia']=='documentada'),
            'informado_liquido_centavos':sum(x['pessoal_centavos'] for x in cobrancas+ajustes if x['evidencia']=='informada'),
            'gastos_brutos_integral_centavos':bruto,'tem_cobrancas_integrais_conhecidas':any(t=='cobranca' for t,_ in integrals),
            'ajustes_integral_centavos':ajuste,'total_integral_centavos':bruto+ajuste,
            'terceiros_centavos':terceros,'pessoal_indefinido':indefinidos,
            'cobrancas':cobrancas,'ajustes':ajustes,'fora_do_total':indefinidos,
            'cobrancas_futuras':cobrancas_futuras,'parcelas_futuras':parcelas_futuras,
            'recorrentes_referencia_fim_do_mes':recorrentes,'previsoes_mes_e_tres_seguintes':sorted(previsoes,key=lambda x:(x['data'],x['origem'])),'avisos':avisos}

    def aulas(self):
        """Saldos de serviços já pagos, não dinheiro disponível nem nova despesa."""
        with self.trava():
            exigir(self.verificar()['integridade'],'Aulas bloqueadas por falha de integridade')
            rs=self.exportar()['registros']; validar(rs)
            from aulas import consultar_aulas
            calendario=consultar_aulas(rs,dt.date.today().isoformat()[:7])
            derivados={p['id']:p for p in calendario['professores']}
            professores=[]
            for id_,r in rs.items():
                if r['tipo']!='aulas' or r['dados'].get('anulado'): continue
                x=dict(r['dados'],id=id_)
                if derivados[id_].get('agenda_id'):
                    x.update(saldo_inicial=x['saldo_aulas'],saldo_aulas=derivados[id_]['saldo_real'],saldo_real=derivados[id_]['saldo_real'],precisao=derivados[id_]['precisao'])
                professores.append(x)
            return {'aviso':'Saldo de serviços separado de dinheiro e despesas. Somente presenças confirmadas consomem créditos; previsões não alteram saldo. Pagamentos anteriores são contexto, não cobranças novas.',
                    'professores':professores}

    def posicao(self,id_):
        """Fotografia explícita de saldos; não soma snapshots nem acertos pendentes."""
        with self.trava():
            proof=self.verificar(); exigir(proof['integridade'],'Posição bloqueada por falha de integridade')
            rs=self.exportar()['registros']; validar(rs)
            exigir(id_ in rs and rs[id_]['tipo']=='posicao' and not rs[id_]['dados'].get('anulado'), 'Posição não encontrada/ativa')
            x=rs[id_]['dados']; total=sum(ativo['valor_centavos'] for ativo in x['ativos'])
            resultado=dict(x,id=id_,total_ativos_centavos=total)
            if 'fatura_informada_centavos' in x:
                resultado['ativos_menos_fatura_informada_centavos']=total-x['fatura_informada_centavos']
                if 'fatura_documental_centavos' in x:
                    resultado['diferenca_fatura_centavos']=x['fatura_informada_centavos']-x['fatura_documental_centavos']
            return dict(resultado,aviso='Saldos declarados nessa data, sem receitas/despesas novas. Subtração da fatura é aritmética; não comprova liquidez, nem inclui parcelas futuras ou acertos pendentes.')

    def acertos(self):
        """Saldos explicitamente declarados, sem afetar despesas ou gerar renda."""
        with self.trava():
            proof=self.verificar()
            exigir(proof['integridade'],'Acertos bloqueados por falha de integridade')
            return self._acertos()

    def renda(self,mes):
        from analise import consultar_renda
        mesval(mes)
        with self.trava():
            exigir(self.verificar()['integridade'], 'Renda bloqueada por falha de integridade')
            return consultar_renda(self.exportar()['registros'],mes)

    def destinacao(self,mes):
        from analise import analisar_mes, consultar_destinacao
        mesval(mes)
        with self.trava():
            exigir(self.verificar()['integridade'], 'Destinação bloqueada por falha de integridade')
            rs=self.exportar()['registros']
            return consultar_destinacao(rs,analisar_mes(rs,self._mes(mes)))

    def _acertos(self,*,rs=None):
        if rs is None:
            rs=self.exportar()['registros']; validar(rs)
        pessoas={}; registros=[]
        for id_,r in rs.items():
            if r['tipo']!='acerto' or r['dados'].get('anulado'): continue
            x=r['dados']
            chave=chave_pessoa(x['pessoa'])
            movimentos=[dict(rr['dados'],id=rid,versao=rr['versao']) for rid,rr in rs.items() if rr['tipo']=='liquidacao_acerto' and rr['dados']['acerto']==id_]
            pago=sum(m['valor_centavos'] for m in movimentos if not m.get('anulado')) if movimentos else (x['valor_centavos'] if x['situacao']=='acertado' else 0)
            restante=x['valor_centavos']-pago
            registros.append(dict(x,id=id_,versao=r['versao'],chave_pessoa=chave,valor_original_centavos=x['valor_centavos'],liquidado_centavos=pago,restante_centavos=restante,liquidacoes=movimentos,situacao_calculada='acertado' if restante==0 else 'parcial' if pago else 'pendente'))
            if restante==0: continue
            pessoa=pessoas.setdefault(chave,{'pessoa':x['pessoa'].strip(),'a_receber_centavos':0,'a_pagar_centavos':0})
            pessoa[x['sentido']+'_centavos']+=restante
        for x in pessoas.values(): x['saldo_a_receber_centavos']=x['a_receber_centavos']-x['a_pagar_centavos']
        salvas=[]
        for id_,r in rs.items():
            x=r['dados']
            if r['tipo']!='pessoa_acerto' or not x['ativa']: continue
            chave=chave_pessoa(x['nome'])
            saldo=pessoas.get(chave,{})
            salvas.append(dict(id=id_,versao=r['versao'],nome=x['nome'],chave=chave,
                a_receber_centavos=saldo.get('a_receber_centavos',0),a_pagar_centavos=saldo.get('a_pagar_centavos',0)))
        return {'aviso':'Somente acertos explicitamente informados. Não são renda, despesa adicional ou prova de pagamento. Data ausente significa data original não informada.',
                'pessoas':sorted(pessoas.values(),key=lambda x:x['pessoa'].casefold()),'registros':registros,
                'pessoas_salvas':sorted(salvas,key=lambda x:x['chave'])}
    def backup(self):
        with self.trava(): return {'arquivo':str(self._backup())}

    def _backup(self):
        """Snapshot consistente e verificado antes de qualquer mudança oficial."""
        self.backups.mkdir(parents=True,mode=0o700,exist_ok=True)
        arquivo=self.backups/(dt.datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex+'.tar.gz')
        with tempfile.TemporaryDirectory() as tmp:
            staging=Path(tmp)/'snapshot'; staging.mkdir()
            for p in self.raiz.rglob('*'):
                rel=p.relative_to(self.raiz)
                if rel.parts[0] in ('.agents', '.claude', '.codex', '.aws'):
                    continue
                if any(part in ('__pycache__','.git') for part in rel.parts) or p.name=='.operacao.lock' or p.name.startswith('financas.sqlite'): continue
                if p.is_file() or p.is_symlink():
                    dest=staging/rel
                    dest.parent.mkdir(parents=True,exist_ok=True)
                    shutil.copy2(p,dest,follow_symlinks=False)
            if self.db.exists():
                dest=staging/'dados/financas.sqlite'; dest.parent.mkdir(exist_ok=True)
                with contextlib.closing(self.conectar()) as src, contextlib.closing(sqlite3.connect(dest)) as dst: src.backup(dst)
            manifest={}
            for p in staging.rglob('*'):
                if p.is_symlink():
                    manifest[str(p.relative_to(staging))]={'link':os.readlink(p)}
                elif p.is_file():
                    manifest[str(p.relative_to(staging))]=hashfile(p)
            (staging/'MANIFESTO.json').write_text(canon(manifest))
            try:
                with tarfile.open(arquivo,'x:gz') as tar:
                    for p in sorted(staging.rglob('*')):
                        if p.is_symlink() or p.is_file(): tar.add(p,arcname=str(p.relative_to(staging)),recursive=False)
                os.chmod(arquivo,0o600)
                restaurar(arquivo,Path(tmp)/'prova')
                sincronizar(arquivo); sincronizar_pasta(self.backups)
            except BaseException:
                arquivo.unlink(missing_ok=True); raise
        return arquivo


def restaurar(arquivo,destino,exigir_base=False):
    arquivo=Path(arquivo); destino=Path(destino)
    exigir(not destino.exists(),'Restauração exige destino novo; não sobrescreve a base ativa')
    side=arquivo.with_suffix(arquivo.suffix+'.sha256')
    if side.exists():
        checksum=side.read_text().split()
        exigir(checksum and checksum[0]==hashfile(arquivo),'Checksum do arquivo divergente')
    with tempfile.TemporaryDirectory(dir=destino.parent) as tmp:
        stage=Path(tmp)/'restaurado'; stage.mkdir(mode=0o700)
        inventario={}; links=[]
        try:
            with gzip.open(arquivo,'rb') as stream, tarfile.open(fileobj=stream,mode='r|') as tar:
                for membro in tar:
                    p=Path(membro.name)
                    exigir(p.parts and p.as_posix()==membro.name and not p.is_absolute() and '..' not in p.parts
                           and membro.name not in inventario and (membro.isfile() or membro.issym()),
                           'Membro de backup inseguro')
                    target=stage/p
                    if membro.issym():
                        exigir(membro.name not in ('MANIFESTO.json','dados','fontes','dados/financas.sqlite')
                               and not Path(membro.linkname).is_absolute()
                               and (target.parent/membro.linkname).resolve().is_relative_to(stage),
                               'Backup recusa links simbólicos que apontam para fora da base')
                        links.append((target,membro.linkname,membro.mtime))
                        inventario[membro.name]={'link':membro.linkname}
                    else:
                        target.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
                        with tar.extractfile(membro) as src, open(target,'xb') as dst:
                            shutil.copyfileobj(src,dst)
                        os.chmod(target,0o600 | (membro.mode & 0o100))
                        os.utime(target,(membro.mtime,membro.mtime))
                        inventario[membro.name]=hashfile(target)
                while stream.read(1024*1024):
                    pass
        except (OSError, EOFError, tarfile.TarError) as exc:
            raise ValueError('Não foi possível extrair o arquivo de backup') from exc
        exigir('MANIFESTO.json' in inventario,'Backup sem manifesto de verificação')
        manifest=json.loads((stage/'MANIFESTO.json').read_text())
        inventario.pop('MANIFESTO.json')
        exigir(manifest==inventario,'Inventário ou hash do backup divergente')
        caminhos_link={target for target,_,_ in links}
        for target,link,mtime in links:
            exigir(caminhos_link.isdisjoint(target.parents),'Backup não pode conter arquivos dentro de um link')
            target.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
            target.symlink_to(link)
            os.utime(target,(mtime,mtime),follow_symlinks=False)
        for target,_,_ in links:
            try:
                dentro=target.resolve().is_relative_to(stage)
            except RuntimeError as exc:
                raise ValueError('Backup contém um ciclo de links simbólicos') from exc
            exigir(dentro,'Link do backup aponta para fora da base')
        db=stage/'dados/financas.sqlite'
        exigir(not exigir_base or db.is_file(),'O backup não contém uma base financeira.')
        if db.exists():
            (stage/'fontes').mkdir(mode=0o700,exist_ok=True)
        if db.exists():
            b=Base(stage,Path(tmp)/'backups'); proof=b.verificar()
            exigir(proof['integridade'],'Base restaurada inválida: '+str(proof))
        (stage/'MANIFESTO.json').unlink()
        # Reserve a new destination, then expose the verified directory atomically.
        destino.mkdir(mode=0o700)
        try:
            stage.replace(destino)
        except BaseException:
            with contextlib.suppress(OSError):
                destino.rmdir()
            raise
    return {'restaurado':str(destino),'hashes_conferidos':len(manifest),'base_presente':(destino/'dados/financas.sqlite').exists()}
