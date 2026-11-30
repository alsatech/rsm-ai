from io import BytesIO
from xml.sax.saxutils import escape

from django.db import models

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .models import MovimientoInventario, Producto

_STYLES = getSampleStyleSheet()
_TITULO = _STYLES['Title']
_SECCION = ParagraphStyle('seccion', parent=_STYLES['Heading2'], spaceBefore=14, spaceAfter=6)
_CELDA = ParagraphStyle('celda', parent=_STYLES['BodyText'], fontSize=8, leading=10)
_ALMACEN = ParagraphStyle('almacen', parent=_STYLES['Heading3'], spaceBefore=8, spaceAfter=4, keepWithNext=1)
_VACIO = ParagraphStyle('vacio', parent=_STYLES['BodyText'], textColor=colors.grey)

_ENCABEZADO_ESTILO = TableStyle([
    ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1f6b3e')),
    ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
    ('FONTSIZE', (0, 0), (-1, 0), 8),
    ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
    ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#cccccc')),
    ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f4f4f4')]),
])


def _p(texto):
    # Paragraph interpreta markup: se escapa para que un '<' o '&' capturado no rompa el PDF.
    return Paragraph(escape(str(texto)) if texto not in (None, '') else '—', _CELDA)


def _estado_stock(producto):
    if producto.stock_actual <= 0:
        return 'Crítico'
    if producto.stock_minimo and producto.stock_minimo > 0 and producto.stock_actual <= producto.stock_minimo:
        return 'Bajo'
    return 'Normal'


def _link_evidencia(archivo, request):
    if not archivo:
        return _p('—')
    url = request.build_absolute_uri(archivo.url)
    return Paragraph(f'<a href="{url}" color="#1f6b3e">Ver foto</a>', _CELDA)


def _destino_salida(movimiento):
    """Vehículo (combustibles) o proyecto de referencia — lo que el documento de Yajaira
    llama 'destino o lugar donde será utilizado el artículo'. uso_descripcion es el motivo,
    no el destino, así que van en columnas separadas."""
    if movimiento.vehiculo_codigo:
        etiqueta = 'Generador' if movimiento.generador_id else 'Vehículo'
        return f'{etiqueta}: {movimiento.vehiculo_codigo}'
    if movimiento.retirado_por_id:
        return f'Retiró: {movimiento.retirado_por.nombre}'
    if movimiento.proyecto_referencia:
        return movimiento.proyecto_referencia
    return '—'


def _tabla(encabezados, filas, col_widths, titulo=None):
    """Con `titulo`, agrega una primera fila con ese texto que se repite en cada hoja."""
    data = [encabezados] + filas
    if titulo:
        data.insert(0, [Paragraph(titulo, _ALMACEN)] + [''] * (len(encabezados) - 1))
    tabla = Table(data, colWidths=col_widths, repeatRows=2 if titulo else 1)
    if titulo:
        tabla.setStyle(TableStyle([
            ('SPAN', (0, 0), (-1, 0)),
            ('BACKGROUND', (0, 1), (-1, 1), colors.HexColor('#1f6b3e')),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#cccccc')),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('ROWBACKGROUNDS', (0, 2), (-1, -1), [colors.white, colors.HexColor('#f4f4f4')]),
        ]))
    else:
        tabla.setStyle(_ENCABEZADO_ESTILO)
    return tabla


def _agrupar_por_almacen(productos):
    """[(nombre del almacén, [productos ordenados por código]), …] en orden alfabético."""
    grupos = {}
    for producto in sorted(productos, key=lambda p: (p.ubicacion.get_nombre_display(), p.codigo)):
        grupos.setdefault(producto.ubicacion.get_nombre_display(), []).append(producto)
    return list(grupos.items())


def generar_pdf_reporte_diario(fecha, request):
    """Arma el PDF del corte diario: por comprar, entradas del día, salidas del día e
    inventario actualizado. Yajaira lo descarga y lo reenvía por correo manualmente a
    DG/GP/GDA — ver ReporteDiarioView."""
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=letter,
        topMargin=1.5 * cm, bottomMargin=1.5 * cm, leftMargin=1.5 * cm, rightMargin=1.5 * cm,
    )
    story = [
        Paragraph('Reserva Santa Margarita', _TITULO),
        Paragraph(f'Reporte diario de inventario — {fecha.strftime("%d/%m/%Y")}', _STYLES['Heading3']),
        Spacer(1, 0.3 * cm),
    ]

    # Por comprar — misma query que AlertasStockView.
    por_comprar = Producto.objects.filter(
        activo=True, stock_minimo__gt=0, stock_actual__lte=models.F('stock_minimo'),
    ).select_related('categoria', 'ubicacion')
    story.append(Paragraph('Por comprar', _SECCION))
    grupos_por_comprar = _agrupar_por_almacen(por_comprar)
    for almacen, lista in grupos_por_comprar:
        story.append(Paragraph(almacen, _ALMACEN))
        filas = [
            [_p(p.codigo), _p(p.descripcion), _p(p.stock_actual), _p(p.stock_minimo), _p(p.stock_minimo - p.stock_actual)]
            for p in lista
        ]
        story.append(_tabla(
            [_p('Código'), _p('Descripción'), _p('Stock actual'), _p('Stock mínimo'), _p('Faltante')],
            filas, [2.3 * cm, 6.5 * cm, 2.5 * cm, 2.5 * cm, 2.5 * cm],
        ))
    if not grupos_por_comprar:
        story.append(Paragraph('Sin productos por debajo del stock mínimo.', _VACIO))

    # Entradas / salidas del día.
    movimientos_dia = MovimientoInventario.objects.filter(fecha_movimiento=fecha).select_related(
        'producto', 'responsable', 'vehiculo', 'generador', 'retirado_por',
    ).order_by('producto__codigo')

    entradas = [m for m in movimientos_dia if m.tipo == MovimientoInventario.Tipo.ENTRADA]
    story.append(Paragraph('Entradas del día', _SECCION))
    if entradas:
        filas = [
            [
                _p(m.producto.codigo), _p(m.producto.descripcion), _p(m.cantidad),
                _p(m.responsable.get_full_name() or m.responsable.username),
                _p(m.uso_descripcion), _link_evidencia(m.foto_evidencia, request),
            ]
            for m in entradas
        ]
        story.append(_tabla(
            [_p('Código'), _p('Descripción'), _p('Cantidad'), _p('Responsable'), _p('Origen / proveedor'), _p('Evidencia')],
            filas, [2 * cm, 4.5 * cm, 1.8 * cm, 2.7 * cm, 3.3 * cm, 2 * cm],
        ))
    else:
        story.append(Paragraph('Sin entradas registradas este día.', _VACIO))

    salidas = [m for m in movimientos_dia if m.tipo == MovimientoInventario.Tipo.SALIDA]
    story.append(Paragraph('Salidas del día', _SECCION))
    if salidas:
        # Destino (vehículo o proyecto) va separado de uso_descripcion, que es el motivo —
        # ver _destino_salida.
        filas = [
            [
                _p(m.producto.codigo), _p(m.producto.descripcion), _p(m.cantidad),
                _p(m.responsable.get_full_name() or m.responsable.username),
                _p(m.uso_descripcion), _p(_destino_salida(m)), _link_evidencia(m.foto_evidencia, request),
            ]
            for m in salidas
        ]
        story.append(_tabla(
            [_p('Código'), _p('Descripción'), _p('Cantidad'), _p('Responsable'), _p('Motivo'), _p('Destino'), _p('Evidencia')],
            filas, [1.8 * cm, 3.8 * cm, 1.5 * cm, 2.3 * cm, 2.8 * cm, 2.8 * cm, 1.8 * cm],
        ))
    else:
        story.append(Paragraph('Sin salidas registradas este día.', _VACIO))

    # Inventario actualizado — snapshot completo, una tabla por almacén para identificarlo.
    productos = Producto.objects.filter(activo=True).select_related('categoria', 'ubicacion')
    story.append(PageBreak())
    story.append(Paragraph('Inventario actualizado por almacén', _SECCION))
    grupos = _agrupar_por_almacen(productos)
    for indice, (almacen, lista) in enumerate(grupos):
        # Cada almacén empieza en hoja nueva para poder imprimirlo y repartirlo por separado.
        if indice:
            story.append(PageBreak())
        filas = [
            [
                _p(p.codigo), _p(p.descripcion), _p(p.categoria.nombre),
                _p(p.get_unidad_medida_display()), _p(p.stock_actual), _p(p.stock_minimo), _p(_estado_stock(p)),
            ]
            for p in lista
        ]
        story.append(_tabla(
            [_p('Código'), _p('Descripción'), _p('Categoría'), _p('Unidad'), _p('Stock'), _p('Mínimo'), _p('Estado')],
            filas, [2 * cm, 5.4 * cm, 3 * cm, 1.8 * cm, 1.8 * cm, 1.8 * cm, 1.8 * cm],
            titulo=f'{almacen} — {len(lista)} producto(s)',
        ))
    if not grupos:
        story.append(Paragraph('Sin productos activos en el catálogo.', _VACIO))

    doc.build(story)
    return buffer.getvalue()


def _fmt(valor):
    """Cantidad sin ceros de relleno: 9.00 -> 9, 2.50 -> 2.5."""
    texto = f'{valor:f}'
    return texto.rstrip('0').rstrip('.') if '.' in texto else texto


def _existencias_al_cierre(productos, hasta):
    """{id de producto: existencia al cierre de `hasta`}: se parte de stock_actual y se revierte
    el efecto de los movimientos posteriores (los cancelados ya se revirtieron, se ignoran)."""
    posteriores = {}
    for mov in MovimientoInventario.objects.filter(
        producto__in=productos, fecha_movimiento__gt=hasta, rechazado=False,
    ).only('producto_id', 'stock_anterior', 'stock_resultante'):
        posteriores[mov.producto_id] = posteriores.get(mov.producto_id, 0) + (mov.stock_resultante - mov.stock_anterior)
    return {p.id: p.stock_actual - posteriores.get(p.id, 0) for p in productos}


def calcular_existencias(hasta, ubicacion_id=None):
    """Todos los productos activos (de una ubicación o de todas) con su existencia al cierre
    de `hasta`, tengan o no movimientos."""
    productos = Producto.objects.filter(activo=True).select_related('categoria', 'ubicacion').order_by('codigo')
    if ubicacion_id:
        productos = productos.filter(ubicacion_id=ubicacion_id)
    existencias = _existencias_al_cierre(productos, hasta)
    return [
        {
            'producto': p.id, 'codigo': p.codigo, 'descripcion': p.descripcion,
            'categoria': p.categoria.nombre, 'ubicacion': p.ubicacion.nombre,
            'ubicacion_display': p.ubicacion.get_nombre_display(),
            'unidad_medida': p.unidad_medida, 'unidad_display': p.get_unidad_medida_display(),
            'existencia': existencias[p.id], 'stock_minimo': p.stock_minimo,
        }
        for p in productos
    ]


SECCIONES_HISTORIAL = {
    'entrada': 'Entradas', 'salida': 'Salidas', 'ajuste': 'Ajustes', 'existencias': 'Existencias',
}


def _tabla_movimientos(tipo, movimientos, request):
    es_salida = tipo == MovimientoInventario.Tipo.SALIDA
    es_ajuste = tipo == MovimientoInventario.Tipo.AJUSTE
    encabezados = ['Fecha', 'Código', 'Descripción', 'Cantidad', 'Existencia', 'Responsable']
    if es_salida:
        encabezados += ['Motivo', 'Destino', 'Evidencia']
        anchos = [1.7, 1.6, 3.3, 1.5, 1.7, 2, 2.5, 2.6, 1.6]
    else:
        encabezados += ['Motivo' if es_ajuste else 'Origen / proveedor', 'Evidencia']
        anchos = [1.7, 1.8, 4.2, 1.6, 1.7, 2.4, 3.4, 1.7]

    filas = []
    for m in movimientos:
        if es_ajuste:
            diferencia = m.stock_resultante - m.stock_anterior
            cantidad = f'{"+" if diferencia > 0 else ""}{_fmt(diferencia)}'
        else:
            cantidad = _fmt(m.cantidad)
        fila = [
            _p(m.fecha_movimiento.strftime('%d/%m/%y')), _p(m.producto.codigo), _p(m.producto.descripcion),
            _p(f'{cantidad} (cancelado)' if m.rechazado else cantidad),
            # Un movimiento cancelado no dejó existencia: su stock se revirtió.
            _p(None if m.rechazado else _fmt(m.stock_resultante)),
            _p(m.responsable.get_full_name() or m.responsable.username),
            _p(m.uso_descripcion),
        ]
        if es_salida:
            fila.append(_p(_destino_salida(m)))
        fila.append(_link_evidencia(m.foto_evidencia, request))
        filas.append(fila)
    return _tabla([_p(t) for t in encabezados], filas, [a * cm for a in anchos])


def generar_pdf_historial(desde, hasta, secciones, ubicacion, request):
    """PDF del historial con las secciones elegidas (entradas, salidas, ajustes, existencias),
    para todas las ubicaciones o solo `ubicacion`. Las existencias son al cierre de `hasta`."""
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=letter,
        topMargin=1.5 * cm, bottomMargin=1.5 * cm, leftMargin=1.5 * cm, rightMargin=1.5 * cm,
    )
    periodo = (
        desde.strftime('%d/%m/%Y') if desde == hasta
        else f'{desde.strftime("%d/%m/%Y")} al {hasta.strftime("%d/%m/%Y")}'
    )
    nombre_ubicacion = ubicacion.get_nombre_display() if ubicacion else 'Todas las ubicaciones'
    story = [
        Paragraph('Reserva Santa Margarita', _TITULO),
        Paragraph(escape(f'Reporte de inventario — {nombre_ubicacion} — {periodo}'), _STYLES['Heading3']),
        Spacer(1, 0.3 * cm),
    ]

    movimientos = MovimientoInventario.objects.filter(
        fecha_movimiento__gte=desde, fecha_movimiento__lte=hasta,
    ).select_related('producto', 'responsable', 'retirado_por').order_by('fecha_movimiento', 'fecha_hora_registro')
    if ubicacion:
        movimientos = movimientos.filter(producto__ubicacion=ubicacion)

    for tipo, titulo in SECCIONES_HISTORIAL.items():
        if tipo == 'existencias' or tipo not in secciones:
            continue
        story.append(Paragraph(titulo, _SECCION))
        lista = [m for m in movimientos if m.tipo == tipo]
        if lista:
            story.append(_tabla_movimientos(tipo, lista, request))
        else:
            story.append(Paragraph(f'Sin {titulo.lower()} en este periodo.', _VACIO))

    if 'existencias' in secciones:
        # Si hay movimientos antes, las existencias empiezan en hoja nueva.
        if secciones - {'existencias'}:
            story.append(PageBreak())
        story.append(Paragraph(f'Existencias al cierre del {hasta.strftime("%d/%m/%Y")}', _SECCION))
        grupos = {}
        for fila in calcular_existencias(hasta, ubicacion.id if ubicacion else None):
            grupos.setdefault(fila['ubicacion_display'], []).append(fila)
        for indice, (almacen, lista) in enumerate(sorted(grupos.items())):
            # Cada almacén en su propia hoja para poder imprimirlo y repartirlo por separado.
            if indice:
                story.append(PageBreak())
            filas = [
                [
                    _p(f['codigo']), _p(f['descripcion']), _p(f['categoria']), _p(f['unidad_display']),
                    _p(_fmt(f['existencia'])),
                    _p(None if f['stock_minimo'] is None else _fmt(f['stock_minimo'])),
                ]
                for f in lista
            ]
            story.append(_tabla(
                [_p(t) for t in ('Código', 'Descripción', 'Categoría', 'Unidad', 'Existencia', 'Mínimo')],
                filas, [2.2 * cm, 6.8 * cm, 3.4 * cm, 2 * cm, 2 * cm, 2 * cm],
                titulo=escape(f'{almacen} — {len(lista)} producto(s)'),
            ))
        if not grupos:
            story.append(Paragraph('Sin productos activos en esta ubicación.', _VACIO))

    doc.build(story)
    return buffer.getvalue()


def calcular_lista_compras(desde, hasta):
    """Alacena: lo que hay que comprar para volver al stock (stock_minimo).

    La existencia es la que había al cierre de `hasta` (ver _existencias_al_cierre).
    `consumo` son las salidas del rango desde–hasta."""
    productos = Producto.objects.filter(
        activo=True, ubicacion__nombre='alacena', stock_minimo__gt=0,
    ).order_by('codigo')

    existencias = _existencias_al_cierre(productos, hasta)

    consumos = dict(
        MovimientoInventario.objects.filter(
            producto__in=productos, tipo=MovimientoInventario.Tipo.SALIDA, rechazado=False,
            fecha_movimiento__gte=desde, fecha_movimiento__lte=hasta,
        ).values_list('producto_id').annotate(total=models.Sum('cantidad')).values_list('producto_id', 'total')
    )

    filas = []
    for p in productos:
        existencia = existencias[p.id]
        comprar = p.stock_minimo - existencia
        if comprar > 0:
            filas.append({
                'producto': p.id, 'codigo': p.codigo, 'descripcion': p.descripcion, 'existencia': existencia,
                'stock': p.stock_minimo, 'comprar': comprar, 'consumo': consumos.get(p.id, 0),
            })
    return filas


def generar_pdf_lista_compras(desde, hasta, excluidos=frozenset()):
    """`excluidos`: ids de producto que no se van a comprar. Son los únicos que salen en rojo."""
    filas = calcular_lista_compras(desde, hasta)
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=letter,
        topMargin=1.5 * cm, bottomMargin=1.5 * cm, leftMargin=1.5 * cm, rightMargin=1.5 * cm,
    )
    periodo = (
        desde.strftime('%d/%m/%Y') if desde == hasta
        else f'{desde.strftime("%d/%m/%Y")} al {hasta.strftime("%d/%m/%Y")}'
    )
    story = [
        Paragraph('Reserva Santa Margarita', _TITULO),
        Paragraph(f'Lista de compras — Alacena — {periodo}', _STYLES['Heading3']),
        Paragraph(f'Existencias al cierre del {hasta.strftime("%d/%m/%Y")}.', _VACIO),
        Spacer(1, 0.3 * cm),
    ]
    if not filas:
        story.append(Paragraph('Todo está en stock, no hay nada por comprar.', _VACIO))
    else:
        data = [[Paragraph(f'<font color="white"><b>{t}</b></font>', _CELDA) for t in ('Código', 'Descripción', 'Existencia', 'Stock', 'Consumo', 'Comprar')]]
        data += [
            [
                _p(f['codigo']), _p(f['descripcion']), _p(_fmt(f['existencia'])), _p(_fmt(f['stock'])),
                _p(_fmt(f['consumo'])),
                Paragraph(
                    '<b>No comprar</b>' if f['producto'] in excluidos else f'<b>{_fmt(f["comprar"])}</b>', _CELDA,
                ),
            ]
            for f in filas
        ]
        tabla = Table(data, colWidths=[2.3 * cm, 7 * cm, 2.2 * cm, 2 * cm, 2.2 * cm, 2.2 * cm], repeatRows=1)
        estilo = TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#0f3347')),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#999999')),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('BACKGROUND', (5, 1), (5, -1), colors.HexColor('#ffff66')),
        ])
        for i, f in enumerate(filas, start=1):
            if f['producto'] in excluidos:
                estilo.add('BACKGROUND', (0, i), (-1, i), colors.HexColor('#ff4d4d'))
        tabla.setStyle(estilo)
        story.append(tabla)
        story.append(Spacer(1, 0.3 * cm))
        no_comprar = sum(1 for f in filas if f['producto'] in excluidos)
        resumen = f'{len(filas) - no_comprar} producto(s) por comprar. Comprar = Stock − Existencia.'
        if no_comprar:
            resumen += f' En rojo: {no_comprar} que no se comprarán.'
        story.append(Paragraph(resumen, _VACIO))
    doc.build(story)
    return buffer.getvalue()
