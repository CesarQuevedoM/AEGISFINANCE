Markdown


# AegisFinance — Motor B2B de Conciliación Bancaria y Auditoría Financiera

Aplicación de escritorio para Windows (100% local) diseñada para automatizar la conciliación entre extractos bancarios y registros contables, detectar discrepancias y generar reportes ejecutivos en PDF y JSON.

## Características principales
- **Procesamiento 100% local:** Los datos financieros y bancarios se procesan directamente en el equipo del cliente sin subir información sensible a servidores externos.
- **Ingesta flexible:** Soporta archivos CSV y Excel (`.xlsx`) para extractos bancarios y libros contables.
- **Salidas automatizadas:** Genera resumen estructurado (`reconciliation_summary.json`) e informe ejecutivo en PDF (`aegisfinance_report.pdf`).
- **Distribución profesional para Windows:** Empaquetado con PyInstaller (`onedir`) e instalador nativo con Inno Setup.

## Estructura del proyecto
- `aegis/` — Código fuente principal, GUI, pruebas (`tests/test_smoke.py`), requisitos y script de Inno Setup (`installer_aegis.iss`).
- `demo_inputs/` — Archivos de prueba incluidos (`bank_sample.csv` y `ledger_sample.xlsx`).
- `run.bat` — Lanzador rápido en entorno de desarrollo.
- `.gitignore` — Exclusión de binarios, entornos virtuales, compilaciones (`build/`, `dist/`) y logs.

## Requisitos y ejecución local
Requiere **Python 3.10+**.

```powershell
# 1. Instalar dependencias
pip install -r aegis/requirements.txt

# 2. Ejecutar la aplicación
python aegis/run_app.py
Pruebas
PowerShell


python -m pytest -q
Compilación y distribución (DEMO / FULL)
El empaquetado de escritorio genera instaladores independientes para Windows mediante PyInstaller e Inno Setup (aegis/installer_aegis.iss), soportando compilación dual (DEMO con límite de filas y marca de agua / FULL sin restricciones).

Uso interno y distribución comercial B2B — Todos los derechos reservados.


---

### Un detalle importante al guardarlo
Si haces clic en el botón verde **Add a README** ahí mismo en GitHub y guardas el cambio (*Commit changes*)[cite: 25], **antes de seguir trabajando en VS Code** corre este comando en tu terminal (`PS D:\AegisFinance>`):

```powershell
git pull origin main
