"""Cálculo y tabulación de microdatos EPA, adaptados de V20.11."""
import json
import re
import unicodedata
from collections import OrderedDict
from io import BytesIO, TextIOWrapper

import numpy as np
import pandas as pd

DICT = {
    2021: 'dr_EPA_2021.json',
    2022: 'dr_EPA_2021.json',
    2023: 'dr_EPA_2021.json',
    2024: 'dr_EPA_2021.json',
    2025: 'dr_EPA_2021.json',
    2026: 'dr_EPA_2026.json'
}
FIELDS=['NIVEL','FACTOREL','CCAA','AOI','NAC1','EXREGNA1','SEXO1','EDAD1','NFORMA','ACT1','OCUP1','SITU','DUCON1','DUCON2','PARCO1','PARCO2','ANORE1','RELPP1','TRAREM','EXTNPG','SIDI1','SIDI2','SIDI3']
O={'03','04'};P={'05','06'};I={'07','08','09'}
A = O | P
ALL = A | I
UE = {'115', '125', '128'}
SAL = {'07', '08'}

NAT=OrderedDict([('Total población','ALL'),('Total extranjeros','EXT'),('Española','ESP'),('Doble nacionalidad','DOB'),('UE','UE'),('No UE','NOUE')])
AGE=OrderedDict([('16–29 años',{'16','20','25'}),('30–44 años',{'30','35','40'}),('45–54 años',{'45','50'}),('55 y más años',{'55','60','65'})])
AGE_INE=OrderedDict([
    ('Total (16 y más años)',{'16','20','25','30','35','40','45','50','55','60','65'}),
    ('Menores de 25 años',{'16','20'}),
    ('25 y más años',{'25','30','35','40','45','50','55','60','65'}),
    ('De 16 a 19 años',{'16'}),('De 20 a 24 años',{'20'}),
    ('De 25 a 54 años',{'25','30','35','40','45','50'}),
    ('De 55 y más años',{'55','60','65'})
])
FORM=OrderedDict([('Primaria o inferior',{'AN','P1','P2'}),('Secundaria primera etapa',{'S1'}),('Secundaria segunda etapa',{'SG','SP'}),('Educación superior',{'SU'})])
OCC4=OrderedDict([('No manuales cualificados',{'1','2','3'}),('No manuales menos cualificados',{'4','5'}),('Manuales cualificados',{'6','7','8'}),('Manuales menos cualificados',{'9'})])
OCC2=OrderedDict([('Ocupaciones 1–3',{'1','2','3'}),('Ocupaciones 4–9',set('456789'))])
AOI_AGR=OrderedDict([('Población de 16 y más años',ALL),('Activos',A),('Ocupados',O),('Parados',P),('Inactivos',I),('Activos potenciales',{'07','08'})])
SIDI=OrderedDict([('Total inactivos',{'00','01','02','03','04','05','06','07'}),('Estudiante',{'01'}),('Jubilado',{'02'}),('Labores del hogar',{'03'}),('Incapacitado permanente',{'04'}),('Percibiendo una pensión distinta de la de jubilación',{'05'}),('Otra',{'00','06','07'})])
VAR=OrderedDict([('Nacionalidad','NAC'),('Sexo','SEXO1'),('Edad','EDAD1'),('Situación laboral','AOI'),('Formación','NFORMA'),('Actividad económica','ACT'),('Ocupación','OCUP1'),('Situación profesional','SITU'),('Tipo de contrato','DUCON1'),('Permanente / discontinuo','DUCON2'),('Jornada','PARCO1'),('Motivo jornada parcial','PARCO2'),('Años de residencia','ANORE1'),('Relación en el hogar','RELPP1'),('Trabajo remunerado','TRAREM'),('Situación principal de inactividad','SIDI1'),('Comunidad autónoma','CCAA')])
EMP={'ACT','OCUP1','SITU','DUCON1','DUCON2','PARCO1','PARCO2'}
COUNTS=['Población de 16 y más años','Activos','Ocupados','Parados','Inactivos','Asalariados','Ocupados a tiempo parcial','Asalariados temporales','Asalariados con horas extra no pagadas','Parcialidad involuntaria','Parcialidad por cuidados y razones familiares']
RATES=['Tasa de actividad (%)','Tasa de empleo (%)','Tasa de paro (%)','Tasa de parcialidad (%)','Tasa de temporalidad (%)','Asalariados con horas extra no pagadas (%)','Parcialidad involuntaria (%)','Parcialidad por cuidados y razones familiares (%)']

UMBRAL_FIABILIDAD=50


def sector_categories():
    return OrderedDict([('Agricultura', {'0'}), ('Industria', {'1', '2', '3'}), ('Construcción', {'4'}), ('Servicios', {'5', '6', '7', '8', '9'})])
def clase_principal_inactividad(d):
    respuestas = d[['SIDI1', 'SIDI2', 'SIDI3']].fillna('')
    joven = pd.to_numeric(d.EDAD1, errors='coerce').lt(40)
    resultado = pd.Series('00', index=d.index, dtype='object')
    for grupo, orden in [(joven, ['04', '01', '05', '03', '06', '07', '02']), (~joven, ['02', '04', '01', '05', '03', '06', '07'])]:
        pendientes = grupo.copy()
        for codigo in orden:
            m = pendientes & respuestas.eq(codigo).any(axis=1)
            resultado.loc[m] = codigo
            pendientes &= ~m
    return resultado
def etiqueta_bloque(ps):
    ps = sorted(ps)
    if not ps:
        return '(vacío)'
    years = {p[:4] for p in ps}
    if len(years) == 1:
        y = list(years)[0]
        trims = sorted((int(p[-1]) for p in ps))
        if trims == [1, 2, 3, 4]:
            return f'Año {y}'
        if len(trims) == 1:
            return f'{y}T{trims[0]}'
        return f'Media {y}T{trims[0]}..T{trims[-1]}'
    return 'Bloque ' + ', '.join(ps)
def norm(s):
    return ''.join((c for c in unicodedata.normalize('NFKD', str(s).lower()) if not unicodedata.combining(c)))
def reason_codes(codes):
    dic = {k: norm(v) for k, v in codes(2025, 'PARCO2').items()}
    invol = {k for k, v in dic.items() if 'no haber podido encontrar' in v and 'jornada completa' in v}
    cuidados = {k for k, v in dic.items() if 'responsabilidades' in v and 'cuidado' in v}
    familia = {k for k, v in dic.items() if 'otras razones familiares' in v}
    if not invol or not cuidados or (not familia):
        raise ValueError('No se identifican las tres categorías de PARCO2: ' + str(dic))
    return (invol, cuidados | familia)

def read_dataset(files):
    dictionaries = {}

    def codes(year, variable):
        name = DICT[year]
        if name not in dictionaries:
            if name not in files:
                raise ValueError(f'Falta el diccionario {name}.')
            dictionaries[name] = json.loads(files[name].decode('utf-8-sig'))
        dictionary = dictionaries[name]
        entry = next(item for item in dictionary['layout'] if item['name'] == variable)
        return dictionary['codelists'].get(entry.get('codelist_ref'), {})

    parts = []
    for name in sorted(files):
        match = re.fullmatch(r'md_EPA_(20(?:21|22|23|24|25|26)T[1-4])\.txt', name)
        if not match:
            continue
        period = match.group(1)
        year = int(period[:4])
        codes(year, 'NIVEL')
        layout = {item['name']: item for item in dictionaries[DICT[year]]['layout']}
        fields = FIELDS + (['ACT09'] if year == 2026 else [])
        missing = sorted(set(fields) - layout.keys())
        if missing:
            raise ValueError(f'{name}: faltan {", ".join(missing)} en el diccionario.')
        spans = {}
        for field in fields:
            start = int(layout[field]['position']) - 1
            spans[field] = slice(start, start + int(layout[field]['length']))
        records = {field: [] for field in fields}
        with TextIOWrapper(BytesIO(files[name]), encoding='latin-1') as stream:
            for line in stream:
                if line[spans['NIVEL']].strip() == '1':
                    for field, span in spans.items():
                        records[field].append(line[span].strip())
        data = pd.DataFrame(records, dtype=str)
        if data.empty:
            raise ValueError(f'{name}: no se han encontrado registros de personas.')
        data['PESO'] = pd.to_numeric(data.FACTOREL, errors='raise') / 100
        data['TRIMESTRE'] = period
        data['ANIO'] = year
        data['ACT_CNAE09'] = data.ACT09 if year == 2026 else data.ACT1
        data['ACT_CNAE25'] = data.ACT1 if year == 2026 else ''
        parts.append(data)
    if not parts:
        raise ValueError('Añade algún fichero md_EPA_AAAATn.txt con el nombre original.')

    base = pd.concat(parts, ignore_index=True)
    latest = 2026 if 2026 in base.ANIO.values else 2025
    labels = {field: codes(latest, field) for field in FIELDS if field != 'FACTOREL'}
    # Conserva el diccionario histórico cuando está disponible. Con solo 2026
    # se pueden cargar los trimestres y su diccionario sin archivos de 2021–2025.
    historical = (lambda year, field: codes(2025, field)) if DICT[2025] in files else codes
    original = OrderedDict(
        (label, {code}) for code, label in historical(latest, 'AOI').items() if code in ALL
    )
    involuntary, family = reason_codes(lambda year, field: historical(latest, field))
    return base, labels, original, involuntary, family


class Explorer:
    def __init__(self, dataset):
        self.BASE, self.C, self.AOI_ORIG, self.INV_CODES, self.FAM_CODES = dataset
        self.PERIODOS = sorted(self.BASE.TRIMESTRE.unique())
        self.ARAGON = next(code for code, label in self.C['CCAA'].items() if 'arag' in label.lower())
        self.DIMS = []
        self.warnings = []

    def effective_cnae(self):
        if self.cnae != 'AUTO':
            return self.cnae
        ps = list(self.period)
        if self.comparar:
            for label, block in self.make_periods() if ps else []:
                ref, _ = self.bloques_referencia(block, label)
                ps.extend(ref or [])
        return '25' if ps and all((p.startswith('2026') for p in ps)) else '09'

    def control_cnae(self):
        d = self.BASE.loc[self.BASE.AOI.isin(O)]
        for (p, cc, sex), g in d.groupby(['TRIMESTRE', 'CCAA', 'SEXO1']):
            cols = ['ACT_CNAE09'] + (['ACT_CNAE25'] if p.startswith('2026') else [])
            for col in cols:
                if not g[col].isin(list('0123456789')).all():
                    raise ValueError(f'{p} {cc} {sex}: códigos inválidos en {col}')
                total = g.groupby(col).PESO.sum().sum()
                if not np.isclose(total, g.PESO.sum(), rtol=0, atol=0.001):
                    raise ValueError(f'{p} {cc} {sex}: no se conserva el total en {col}')

    def categories(self, name):
        v = VAR[name]
        if v == 'SIDI1':
            return SIDI.copy()
        if v == 'NAC':
            return OrderedDict(((x, x) for x in NAT))
        if v == 'SEXO1':
            return OrderedDict([('Ambos sexos', {'1', '6'}), ('Hombres', {'1'}), ('Mujeres', {'6'})])
        if v == 'AOI':
            if self.aoi_mode == 'Solo originales':
                return self.AOI_ORIG.copy()
            if self.aoi_mode == 'Solo agrupadas':
                return AOI_AGR.copy()
            return OrderedDict([*AOI_AGR.items(), *self.AOI_ORIG.items()])
        if v == 'EDAD1':
            if self.age_mode == 'Grandes grupos':
                return AGE
            if self.age_mode == 'Grupos INE':
                return AGE_INE
            if self.age_mode == 'Jóvenes':
                return OrderedDict([('16–19 años', {'16'}), ('20–24 años', {'20'}), ('25–29 años', {'25'}), ('16–29 años', {'16', '20', '25'})])
            return OrderedDict(((label, {code}) for code, label in self.C['EDAD1'].items() if code.isdigit() and int(code) >= 16))
        if v == 'NFORMA' and self.form_mode == 'Agrupada':
            return FORM
        if v == 'OCUP1':
            if self.occ_mode == 'Cuatro clases':
                return OCC4
            if self.occ_mode == 'Dos grupos':
                return OCC2
        if v == 'ACT':
            if self.sector_mode == 'Cuatro sectores':
                return sector_categories()
            return OrderedDict([('0 · Agricultura, ganadería, silvicultura y pesca', {'0'}), ('1 · Industria alimentaria, textil, cuero, madera y papel', {'1'}), ('2 · Extractivas, refino, química, farmacia, caucho, energía, agua, residuos y metalurgia', {'2'}), ('3 · Maquinaria, equipo eléctrico, material de transporte y reparación industrial', {'3'}), ('4 · Construcción', {'4'}), ('5 · Comercio y hostelería', {'5'}), ('6 · Transporte, almacenamiento, información y comunicaciones', {'6'}), ('7 · Finanzas, inmobiliarias, servicios profesionales y administrativos', {'7'}), ('8 · Administración pública, educación y sanidad', {'8'}), ('9 · Otros servicios', {'9'})])
        if v == 'CCAA':
            return OrderedDict(((label, {code}) for code, label in self.C['CCAA'].items()))
        return OrderedDict(((label, {code}) for code, label in self.C.get(v, {}).items() if str(label).strip()))

    def mask(self, d, name, cat):
        v = VAR[name]
        if cat == '(Total)':
            return d.AOI.isin(I) if v == 'SIDI1' else pd.Series(True, index=d.index)
        if cat == '(Otros)':
            item = next((x for x in self.DIMS if x['name'] == name), None)
            if item is None:
                return pd.Series(True, index=d.index)
            cats = [c for c in self.categories(name) if c in item['selected']]
            m = pd.Series(False, index=d.index)
            for c in cats:
                m = m | self.mask(d, name, c)
            return d.AOI.isin(I) & ~m if v == 'SIDI1' else ~m
        if v == 'SIDI1':
            return d.AOI.isin(I) & d.CLASE_INACTIVIDAD.isin(self.categories(name)[cat])
        if v == 'NAC':
            if cat == 'Total población':
                return pd.Series(True, index=d.index)
            if cat == 'Total extranjeros':
                return d.NAC1.eq('3')
            if cat == 'Española':
                return d.NAC1.eq('1')
            if cat == 'Doble nacionalidad':
                return d.NAC1.eq('2')
            if cat == 'UE':
                return d.NAC1.eq('3') & d.EXREGNA1.isin(UE)
            return d.NAC1.eq('3') & ~d.EXREGNA1.isin(UE)
        if v == 'ACT':
            return d['ACT_CNAE25' if self.effective_cnae() == '25' else 'ACT_CNAE09'].isin(self.categories(name)[cat])
        return d[v].isin(self.categories(name)[cat])

    def make_periods(self):
        ps = sorted(self.period)
        if self.mode == 'T':
            return [(p, [p]) for p in ps]
        if self.mode == 'M':
            return [(ps[0] if len(ps) == 1 else 'Media ' + ', '.join(ps), ps)]
        if self.mode == 'B':
            return [(etiqueta_bloque(ps), ps)]
        out = []
        for y in sorted({p[:4] for p in ps}):
            sub = [p for p in ps if p[:4] == y]
            title = 'Media anual ' + y if len(sub) == 4 else sub[0] if len(sub) == 1 else 'Media ' + ', '.join(sub)
            out.append((title, sub))
        return out

    def counts(self, d):
        s = lambda m: float(d.loc[m, 'PESO'].sum())
        occ = d.AOI.isin(O)
        asal = occ & d.SITU.isin(SAL)
        h = pd.to_numeric(d.EXTNPG.str[:2], errors='coerce')
        m = pd.to_numeric(d.EXTNPG.str[2:], errors='coerce')
        ext = d.EXTNPG.str.fullmatch('\\d{4}', na=False) & h.between(0, 98) & m.between(0, 59) & ((h > 0) | (m > 0))
        return dict(zip(['p16', 'act', 'occ', 'unemp', 'inactive', 'asal', 'part', 'temp', 'extnp', 'invol', 'family'], [s(d.AOI.isin(ALL)), s(d.AOI.isin(A)), s(occ), s(d.AOI.isin(P)), s(d.AOI.isin(I)), s(asal), s(occ & d.PARCO1.eq('6')), s(asal & d.DUCON1.eq('6')), s(asal & ext), s(occ & d.PARCO1.eq('6') & d.PARCO2.isin(self.INV_CODES)), s(occ & d.PARCO1.eq('6') & d.PARCO2.isin(self.FAM_CODES))]))

    def metrics(self, d, number, kind, measures, aoi=False):
        n = len(d)
        if kind == 'GEN' and aoi:
            return {'Personas (miles)': float(d.PESO.sum()) / number / 1000, '__n__': n}
        if kind == 'EM':
            d = d[d.EDAD1.isin({'16', '20', '25'})]
            yes = d.RELPP1.isin({'1', '2', '6', '8'}) | d.RELPP1.isin({'4', '5', '7', '9'}) & d.TRAREM.eq('1')
            den = d.PESO.sum()
            num = d.loc[yes, 'PESO'].sum()
            return {'Jóvenes (miles)': den / number / 1000, 'Emancipados (miles)': num / number / 1000, 'Tasa de emancipación (%)': 100 * num / den if den else np.nan, '__n__': n}
        if kind == 'SC':
            d = d[d.AOI.isin(O) & d.NFORMA.eq('SU')]
            den = d.PESO.sum()
            num = d.loc[d.OCUP1.isin(set('456789')), 'PESO'].sum()
            return {'Ocupados con estudios superiores (miles)': den / number / 1000, 'Sobrecualificados (miles)': num / number / 1000, 'Tasa de sobrecualificación (%)': 100 * num / den if den else np.nan, '__n__': n}
        q = self.counts(d)
        rat = lambda a, b: 100 * q[a] / q[b] if q[b] else np.nan
        values = dict(zip(COUNTS, [q[k] / number / 1000 for k in ['p16', 'act', 'occ', 'unemp', 'inactive', 'asal', 'part', 'temp', 'extnp', 'invol', 'family']]))
        values.update(zip(RATES, [rat('act', 'p16'), rat('occ', 'p16'), rat('unemp', 'act'), rat('part', 'occ'), rat('temp', 'asal'), rat('extnp', 'asal'), rat('invol', 'part'), rat('family', 'part')]))
        out = {m: values[m] for m in measures}
        out['__n__'] = n
        return out

    def validate(self, kind, measures):
        if not self.period or not self.territory:
            raise ValueError('Selecciona periodos y territorio.')
        names = {x['name'] for x in self.DIMS}
        used = {VAR[x] for x in names}
        has_aoi = 'AOI' in used
        if self.mode == 'B':
            if not self.comparar or self.ref_mode != 'MANUAL' or (not self.ref_periods):
                raise ValueError('Modo "Dos bloques": activa la comparativa en MANUAL y elige los periodos de referencia.')
        if 'ACT' in used:
            ps = set(self.period)
            if self.comparar:
                for label, block in self.make_periods():
                    ref, _ = self.bloques_referencia(block, label)
                    ps.update(ref or [])
            if self.effective_cnae() == '25' and any((not p.startswith('2026') for p in ps)):
                raise ValueError('CNAE-2025 solo disponible en 2026, incluida la referencia.')
            col = 'ACT_CNAE25' if self.effective_cnae() == '25' else 'ACT_CNAE09'
            d = self.BASE.loc[self.BASE.TRIMESTRE.isin(ps) & self.BASE.AOI.isin(O)]
            bad = ~d[col].isin(list('0123456789'))
            if bad.any():
                raise ValueError(f'{col}: {bad.sum()} ocupados sin código válido')
            item = next((x for x in self.DIMS if x['name'] == 'Actividad económica'))
            cats = self.categories(item['name'])
            if item['selected'] != set(cats) and (not item.get('include_otros')):
                self.warnings.append('Categorías de actividad excluidas: ' + ', '.join(k for k in cats if k not in item['selected']))
        if 'SIDI1' in used and (has_aoi or kind != 'GEN'):
            raise ValueError('Situación principal de inactividad: úsala en Explorador, sin cruzarla con AOI.')
        if kind == 'EM' and (used & EMP or has_aoi):
            raise ValueError('Emancipación: elimina desgloses laborales.')
        if kind == 'SC' and (used & EMP or used & {'AOI', 'NFORMA'}):
            raise ValueError('Sobrecualificación: elimina desgloses laborales y de formación.')
        if kind == 'GEN':
            if has_aoi or 'SIDI1' in used:
                return
            if not measures:
                raise ValueError('Selecciona al menos un indicador.')
            if any((m in measures for m in RATES[:3])) and used & EMP:
                raise ValueError('Las tasas de actividad, empleo y paro no admiten desgloses que restrinjan a ocupados.')
            if RATES[3] in measures and used & {'PARCO1', 'PARCO2'}:
                raise ValueError('La tasa de parcialidad no admite desgloses de jornada.')
            if RATES[4] in measures and used & {'DUCON1', 'DUCON2'}:
                raise ValueError('La tasa de temporalidad no admite desgloses de contrato.')
            if any((m in measures for m in RATES[-2:])) and used & {'PARCO1', 'PARCO2'}:
                raise ValueError('Las tasas de motivos de parcialidad no admiten desgloses por jornada o motivo.')

    def fmt(self, x, n=None):
        if pd.isna(x):
            return '—'
        s = f'{x:,.2f}'.replace(',', 'X').replace('.', ',').replace('X', '.')
        if self.aviso_fiabilidad and n is not None and (n < UMBRAL_FIABILIDAD):
            s += '*'
        return s

    def compute_block(self, loc, label, ps, kind, measures, rowdims, coldims, rowcomb, colcomb, has_aoi):
        locdata = self.BASE if loc == 'España' else self.BASE.loc[self.BASE.CCAA.eq(self.ARAGON)]
        d = locdata.loc[locdata.TRIMESTRE.isin(ps)]
        if any((x['name'] == 'Situación principal de inactividad' for x in rowdims + coldims)):
            d = d.copy()
            d['CLASE_INACTIVIDAD'] = clase_principal_inactividad(d)
        records = []
        has_sidi = any((x['name'] == 'Situación principal de inactividad' for x in rowdims + coldims))
        for rr in rowcomb:
            dr = d
            for dim, cat in zip(rowdims, rr):
                dr = dr.loc[self.mask(dr, dim['name'], cat)]
            for cc in colcomb:
                dc = dr
                for dim, cat in zip(coldims, cc):
                    dc = dc.loc[self.mask(dc, dim['name'], cat)]
                labels = {dim['name']: cat for dim, cat in zip(rowdims, rr)}
                col = ' · '.join(cc) if cc else 'Valor'
                values = self.metrics(dc, len(ps), kind, measures, has_aoi or has_sidi)
                n = values.pop('__n__', None)
                for metric, value in values.items():
                    records.append({**labels, 'Indicador': metric, 'Columna': col, 'Valor': value, '__n__': n})
        raw = pd.DataFrame(records)
        ids = [x['name'] for x in rowdims] + ['Indicador']
        column_order = [' · '.join(cc) if cc else 'Valor' for cc in colcomb]
        row_order = raw[ids].drop_duplicates()
        table = raw.pivot_table(index=ids, columns='Columna', values='Valor', aggfunc='first').reset_index()
        table.columns.name = None
        table = row_order.merge(table, on=ids, how='left', sort=False)
        table = table.reindex(columns=ids + column_order)
        n_map = {c: raw[raw['Columna'] == c].set_index(ids)['__n__'] for c in column_order}
        if (has_aoi or has_sidi) and kind == 'GEN':
            table = table.drop(columns='Indicador')
            ids = [x for x in ids if x != 'Indicador']
            n_map = {c: None for c in column_order}
        return (table, ids, n_map)

    def bloques_referencia(self, ps, label):
        """Devuelve (lista de periodos de referencia, etiqueta) para el bloque actual."""
        if self.mode == 'B':
            ref = sorted(self.ref_periods)
            if not ref:
                return (None, '(sin periodos de referencia)')
            return (ref, etiqueta_bloque(ref))
        years = {p[:4] for p in ps}
        if len(years) == 1 and len(ps) == 4 and all((p[:4] == list(years)[0] for p in ps)):
            year = list(years)[0]
            ref_year = f'{int(year) - 1}'
            ref = [f'{ref_year}T{t}' for t in '1234']
            ref = [p for p in ref if p in self.PERIODOS]
            if ref:
                return (ref, f'Media anual {ref_year}')
            return (None, f'(sin datos de {ref_year}; se omite la comparación)')
        if self.ref_mode == 'MANUAL':
            ref = sorted(self.ref_periods)
            if not ref:
                return (None, '(sin periodos de referencia)')
            return (ref, etiqueta_bloque(ref))
        ref = []
        for p in ps:
            y, t = (int(p[:4]), int(p[-1]))
            if self.ref_mode == 'AUTO_T4':
                r = f'{y - 1}T{t}'
            else:
                r = f'{y - 1}T4' if t == 1 else f'{y}T{t - 1}'
            if r in self.PERIODOS:
                ref.append(r)
        if not ref:
            return (None, f'(sin periodo comparable para {label})')
        return (ref, etiqueta_bloque(ref))
