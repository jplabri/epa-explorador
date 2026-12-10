"""Interfaz web del Explorador EPA."""
from io import BytesIO
from itertools import product
from pathlib import Path

import pandas as pd
import streamlit as st
from openpyxl.styles import Font, PatternFill

from epa import COUNTS, RATES, VAR, Explorer, read_dataset

AUTHOR = 'Jesús Platero'
DATA = Path(__file__).parent / 'datos'
DEFAULT_NATIONALITIES = ['Total población', 'Total extranjeros', 'UE', 'No UE']


def dimensions(explorer):
    rows = st.multiselect('Variables en filas', list(VAR), ['Sexo'])
    column_options = [name for name in VAR if name not in rows]
    columns = st.multiselect(
        'Variables en columnas', column_options,
        ['Nacionalidad'] if 'Nacionalidad' in column_options else [],
    )
    for axis, names in [('Filas', rows), ('Columnas', columns)]:
        for name in names:
            with st.expander(f'{axis} · {name}'):
                categories = list(explorer.categories(name))
                defaults = {
                    'Nacionalidad': DEFAULT_NATIONALITIES,
                    'Situación laboral': ['Ocupados', 'Parados', 'Inactivos'],
                }.get(name, categories)
                selected = st.multiselect(
                    'Categorías', categories,
                    [name for name in defaults if name in categories], key=f'{axis}:{name}:{categories}',
                )
                total, others = st.columns(2)
                explorer.DIMS.append({
                    'name': name, 'axis': axis, 'selected': set(selected),
                    'include_total': total.checkbox('Incluir total', key=f'{axis}:{name}:total'),
                    'include_otros': others.checkbox('Agrupar resto como Otros', key=f'{axis}:{name}:otros'),
                })


def combinations(explorer, dims):
    groups = []
    for dim in dims:
        labels = [label for label in explorer.categories(dim['name']) if label in dim['selected']]
        if dim['include_total']:
            labels.insert(0, '(Total)')
        if dim['include_otros']:
            labels.append('(Otros)')
        if not labels:
            raise ValueError(f'Selecciona categorías para {dim["name"]}.')
        groups.append(labels)
    return list(product(*groups))


def run_query(explorer, kind, measures, show_reference, only_changes):
    explorer.validate(kind, measures)
    rows = [dim for dim in explorer.DIMS if dim['axis'] == 'Filas']
    columns = [dim for dim in explorer.DIMS if dim['axis'] == 'Columnas']
    row_groups = combinations(explorer, rows)
    column_groups = combinations(explorer, columns)
    if len(row_groups) * len(column_groups) * len(explorer.territory) > 3000:
        raise ValueError('Reduce el número de categorías para generar la tabla.')
    has_aoi = any(dim['name'] == 'Situación laboral' for dim in explorer.DIMS)
    results = []

    for territory in explorer.territory:
        for label, periods in explorer.make_periods():
            def compute(block):
                return explorer.compute_block(
                    territory, label, block, kind, measures, rows, columns,
                    row_groups, column_groups, has_aoi,
                )

            table, ids, samples = compute(periods)
            results.append((f'{territory} · {label}', table, ids, samples, True))
            if not explorer.comparar:
                continue
            reference, reference_label = explorer.bloques_referencia(periods, label)
            if not reference:
                explorer.warnings.append(f'{territory} · {label} {reference_label}')
                continue
            previous, _, previous_samples = compute(reference)
            results.append((f'{territory} · Referencia · {reference_label}', previous, ids,
                            previous_samples, show_reference))
            values = [column for column in table if column not in ids]
            merged = table.merge(previous, on=ids, suffixes=('', '_ref'), how='outer')
            changes = []
            for column in values:
                change = merged[column] - merged[f'{column}_ref']
                merged[f'Δ {column}'] = change
                merged[f'Δ% {column}'] = 100 * change / merged[f'{column}_ref'].where(
                    merged[f'{column}_ref'].ne(0)
                )
                changes.extend([f'Δ {column}', f'Δ% {column}'])
            keep = ids + ([] if only_changes else values) + changes
            results.append((f'{territory} · {label} frente a {reference_label}',
                            merged[keep], ids, {}, True))
    return results


def display_table(explorer, table, ids, samples):
    formatted = table.copy()
    for column in table.columns.difference(ids, sort=False):
        counts = samples.get(column)
        sizes = counts.to_dict() if counts is not None else {}
        keys = table[ids].itertuples(index=False, name=None)
        formatted[column] = [
            explorer.fmt(value, sizes.get(key if len(key) != 1 else key[0]))
            for value, key in zip(table[column], keys)
        ]
    st.dataframe(formatted, hide_index=True)


def excel(results, cnae):
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine='openpyxl') as writer:
        for index, (_, table, ids, _, _) in enumerate(results, 1):
            sheet = f'Tabla_{index}'
            table.to_excel(writer, sheet_name=sheet, index=False)
            worksheet = writer.sheets[sheet]
            worksheet.freeze_panes = worksheet.cell(2, len(ids) + 1)
            for cell in worksheet[1]:
                cell.font = Font(bold=True, color='FFFFFF')
                cell.fill = PatternFill('solid', fgColor='334155')
            for cells in worksheet.columns:
                first = cells[0]
                worksheet.column_dimensions[first.column_letter].width = min(
                    55, max(14, max(len(str(cell.value or '')) for cell in cells[:150]) + 2)
                )
            for row in worksheet.iter_rows(min_row=2, min_col=len(ids) + 1):
                for cell in row:
                    cell.number_format = '#,##0.00'
        pd.DataFrame([
            ('Desarrollo', AUTHOR),
            ('Fuente', 'INE · Microdatos EPA'),
            ('CNAE', f'20{cnae}'),
            ('Factor', 'FACTOREL / 100'),
            ('Efectivos', 'Miles de personas. Media de los trimestres del bloque.'),
            ('Tasas', 'Cocientes de sumas ponderadas.'),
            ('Nacionalidad', 'Total extranjeros NAC1=3. UE y No UE según EXREGNA1.'),
            ('CNAE-2009', '2021–2025 ACT1. 2026 ACT09.'),
            ('CNAE-2025', '2026 ACT1.'),
            ('Inactividad principal', 'Derivada de SIDI1–3, con prioridad según edad.'),
            ('Variaciones', 'Δ es la diferencia absoluta. Δ% es el cambio porcentual.'),
        ] + [(f'Tabla_{index}', result[0]) for index, result in enumerate(results, 1)],
            columns=['Concepto', 'Detalle']).to_excel(writer, sheet_name='Metodología', index=False)
    return buffer.getvalue()


def chart(results):
    selected = st.selectbox('Tabla para el gráfico', range(len(results)),
                            format_func=lambda index: results[index][0])
    _, table, ids, _, _ = results[selected]
    if 'Indicador' in ids:
        indicator = st.selectbox('Indicador', table['Indicador'].unique())
        table = table.loc[table['Indicador'].eq(indicator)]
    labels = [key for key in ids if key != 'Indicador']
    values = [column for column in table if column not in ids]
    value = st.selectbox('Serie', values)
    data = table[[*labels, value]].copy()
    data['Categoría'] = (
        data[labels].astype(str).agg(' · '.join, axis=1) if labels else 'Total'
    )
    data = data.dropna(subset=[value])
    if data.empty:
        st.info('No hay valores calculados para esta serie.')
        return
    st.bar_chart(data, x='Categoría', y=value)


def main():
    st.set_page_config(page_title='Explorador EPA', layout='wide')
    st.title('Explorador EPA')
    st.caption(f'España y Aragón · Microdatos del INE · Desarrollado por {AUTHOR} · Equipo asesor del Consejo Económico y Social de Aragón (CESA)')

    with st.sidebar:
        st.header('Datos')
        uploads = st.file_uploader(
            'Diccionarios JSON y microdatos TXT', type=['json', 'txt'],
            accept_multiple_files=True,
            help='Usa los nombres originales de los ficheros EPA.',
        )
        load = st.button('Cargar datos')
    local_files = sorted(p for p in DATA.glob('*') if p.suffix in {'.txt', '.json'})
    if load or ('epa_dataset' not in st.session_state and local_files):
        try:
            files = {path.name: path.read_bytes() for path in local_files}
            files.update({upload.name: upload.getvalue() for upload in uploads})
            with st.spinner('Leyendo microdatos EPA…'):
                dataset = read_dataset(files)
                Explorer(dataset).control_cnae()
            st.session_state.epa_dataset = dataset
            st.session_state.pop('epa_results', None)
        except (ValueError, KeyError, TypeError, StopIteration, OSError) as exc:
            st.error(f'No se pudieron cargar los datos. {exc or "Revisa los diccionarios EPA."}')
    if 'epa_dataset' not in st.session_state:
        st.info('Carga al menos un trimestre y su diccionario de diseño para empezar.')
        return

    explorer = Explorer(st.session_state.epa_dataset)
    with st.sidebar:
        st.header('Consulta')
        explorer.territory = st.multiselect('Territorio', ['España', 'Aragón'], ['Aragón'])
        explorer.period = st.multiselect('Trimestres', explorer.PERIODOS, explorer.PERIODOS[-1:])
        mode = st.selectbox('Presentación', ['Cada trimestre', 'Media por año', 'Media de seleccionados', 'Dos bloques'])
        explorer.mode = {'Cada trimestre': 'T', 'Media por año': 'Y', 'Media de seleccionados': 'M',
                         'Dos bloques': 'B'}[mode]
        explorer.comparar = explorer.mode == 'B' or st.checkbox('Comparar con referencia')
        explorer.ref_mode = 'MANUAL' if explorer.mode == 'B' else 'AUTO_T4'
        explorer.ref_periods = []
        show_reference = only_changes = False
        if explorer.comparar:
            if explorer.mode != 'B':
                names = {'Mismo trimestre del año anterior': 'AUTO_T4',
                         'Trimestre anterior': 'AUTO_T1', 'Selección manual': 'MANUAL'}
                explorer.ref_mode = names[st.selectbox('Referencia', list(names))]
            if explorer.ref_mode == 'MANUAL':
                explorer.ref_periods = st.multiselect('Trimestres de referencia', explorer.PERIODOS)
            show_reference = st.checkbox('Mostrar tabla de referencia')
            only_changes = st.checkbox('Mostrar solo las variaciones')
        analysis = st.radio('Análisis', ['Explorador', 'Emancipación INJUVE', 'Sobrecualificación'])
        kind = {'Explorador': 'GEN', 'Emancipación INJUVE': 'EM', 'Sobrecualificación': 'SC'}[analysis]
        explorer.aviso_fiabilidad = st.checkbox('Marcar muestra inferior a 50 con *', value=True)

    with st.container():
        with st.expander('Agrupaciones y clasificación'):
            cnae_options = {'Automática': 'AUTO', 'CNAE-2009 comparable': '09', 'CNAE-2025 (solo 2026)': '25'}
            explorer.cnae = cnae_options[st.selectbox('CNAE', list(cnae_options))]
            explorer.sector_mode = st.selectbox('Actividad', ['Ramas CNAE', 'Cuatro sectores'])
            explorer.age_mode = st.selectbox('Edad', ['Grandes grupos', 'Quinquenales', 'Jóvenes', 'Grupos INE'])
            explorer.form_mode = st.selectbox('Formación', ['Agrupada', 'Detallada'])
            explorer.occ_mode = st.selectbox('Ocupación', ['Original', 'Cuatro clases', 'Dos grupos'])
            explorer.aoi_mode = st.selectbox('Situación laboral', ['Originales y agrupadas', 'Solo originales', 'Solo agrupadas'])
        dimensions(explorer)

    measures = []
    used = {VAR[dim['name']] for dim in explorer.DIMS}
    if kind == 'GEN' and not used.intersection({'AOI', 'SIDI1'}):
        options = [*COUNTS, *RATES]
        if 'DUCON2' in used:
            options.remove('Asalariados temporales')
        if used.intersection({'DUCON1', 'DUCON2'}):
            options.remove('Tasa de temporalidad (%)')
        if 'DUCON2' in used:
            st.caption('Permanente / discontinuo se aplica a los asalariados indefinidos.')
        defaults = ['Asalariados', 'Asalariados temporales', 'Tasa de temporalidad (%)']
        measures = st.multiselect('Indicadores', options, [name for name in defaults if name in options])
    if st.button('Generar tablas', type='primary'):
        st.session_state.pop('epa_results', None)
        try:
            with st.spinner('Calculando tablas…'):
                results = run_query(explorer, kind, measures, show_reference, only_changes)
                st.session_state.epa_results = (
                    results, explorer.effective_cnae(), explorer.aviso_fiabilidad, explorer.warnings,
                )
        except ValueError as exc:
            st.error(str(exc))
    if 'epa_results' not in st.session_state:
        return

    results, cnae, explorer.aviso_fiabilidad, warnings = st.session_state.epa_results
    visible = [result for result in results if result[-1]]
    for warning in warnings:
        st.warning(warning)
    tables, charts, download = st.tabs(['Resultados', 'Gráficos', 'Exportar'])
    with tables:
        st.caption(f'INE · EPA · CNAE-20{cnae} · Efectivos en miles y tasas en porcentaje. — indica un valor sin cálculo.')
        for title, table, ids, samples, _ in visible:
            st.subheader(title)
            display_table(explorer, table, ids, samples)
    with charts:
        chart(visible)
    with download:
        st.download_button('Descargar Excel', excel(results, cnae), 'EPA_Resultados.xlsx',
                           'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')


if __name__ == '__main__':
    main()
