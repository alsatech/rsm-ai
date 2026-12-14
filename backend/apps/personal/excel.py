from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

COLUMNAS = [
    ('Nombre', 'nombre'), ('Puesto', 'puesto'), ('Área', 'area'), ('Estatus', 'estatus'),
    ('Ingreso IMSS', 'fecha_ingreso_imss'), ('Entrada a laborar', 'fecha_ingreso'), ('Fecha de baja', 'fecha_baja'),
    ('Fecha nac.', 'fecha_nacimiento'), ('Edad', 'edad'), ('CURP', 'curp'), ('RFC', 'rfc'), ('NSS', 'nss'),
    ('INE', 'ine'), ('Teléfono', 'telefono'), ('Banco', 'banco'), ('Cuenta', 'cuenta_bancaria'),
    ('Estado civil', 'estado_civil'), ('Domicilio', 'domicilio'), ('Sueldo semanal', 'sueldo_semanal'),
    ('Infonavit', 'credito_infonavit'), ('Talla camisa', 'talla_camisa'), ('Talla pantalón', 'talla_pantalon'),
    ('Zapatos', 'numero_zapatos'), ('Saldo préstamos', 'saldo_prestamos'),
]


def generar_excel_plantilla(empleados):
    wb = Workbook()
    ws = wb.active
    ws.title = 'Plantilla'
    ws.append([c[0] for c in COLUMNAS])
    for cell in ws[1]:
        cell.font = Font(bold=True, color='FFFFFF')
        cell.fill = PatternFill('solid', fgColor='1F6B3E')
    for e in empleados:
        saldo = sum((p.saldo for p in e.prestamos.all() if p.estatus == 'activo'), 0)
        fila = []
        for _, campo in COLUMNAS:
            if campo == 'domicilio':
                v = ', '.join(x for x in (e.calle, e.colonia, e.cp, e.ciudad) if x)
            elif campo == 'saldo_prestamos':
                v = float(saldo)
            elif campo == 'estatus':
                v = e.get_estatus_display()
            else:
                v = getattr(e, campo)
            if hasattr(v, 'quantize'):
                v = float(v)
            fila.append(v)
        ws.append(fila)
    for i, (titulo, _) in enumerate(COLUMNAS, 1):
        ws.column_dimensions[get_column_letter(i)].width = max(14, len(titulo) + 2)
    ws.column_dimensions['A'].width = 34
    ws.freeze_panes = 'B2'
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def generar_excel_raya(raya):
    wb = Workbook()
    ws = wb.active
    ws.title = 'Raya'
    ws.append([f'Raya semanal {raya.fecha_inicio:%d/%m/%Y} al {raya.fecha_fin:%d/%m/%Y} — {raya.get_estatus_display()}'])
    ws['A1'].font = Font(bold=True, size=13)
    ws.append(['Empleado', 'Sueldo base', 'Extras', 'Bonos', 'Deducciones', 'Descuento préstamo', 'Neto a pagar', 'Notas'])
    for cell in ws[2]:
        cell.font = Font(bold=True, color='FFFFFF')
        cell.fill = PatternFill('solid', fgColor='1F6B3E')
    for l in raya.lineas.select_related('empleado'):
        ws.append([l.empleado.nombre, float(l.sueldo_base), float(l.extras), float(l.bonos), float(l.deducciones),
                   float(l.descuento_prestamo), float(l.neto), l.notas])
    n = ws.max_row
    ws.append(['TOTAL'] + [f'=SUM({get_column_letter(c)}3:{get_column_letter(c)}{n})' for c in range(2, 8)])
    for cell in ws[ws.max_row]:
        cell.font = Font(bold=True)
    for c in range(2, 8):
        for row in ws.iter_rows(min_row=3, max_row=ws.max_row, min_col=c, max_col=c):
            row[0].number_format = '"$"#,##0.00'
    ws.column_dimensions['A'].width = 34
    for c in 'BCDEFG':
        ws.column_dimensions[c].width = 18
    ws.column_dimensions['H'].width = 30
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
