
from datetime import datetime
from pathlib import Path
import shutil


def main():
    base = Path(__file__).resolve().parent
    settings = base / 'config' / 'settings.py'
    texto = settings.read_text(encoding='utf-8-sig')
    linea = 'from .runtime import *'
    if linea not in texto:
        copia = settings.with_name('settings.py.respaldo-paso18-' + datetime.now().strftime('%Y%m%d-%H%M%S'))
        shutil.copy2(settings, copia)
        with settings.open('a', encoding='utf-8') as archivo:
            archivo.write('\n# Paso 18: correo y recuperación; conserva MySQL local.\n' + linea + '\n')
        print('Configuración complementaria activada. Respaldo:', copia.name)
    else:
        print('El complemento ya estaba activo; no se duplicó.')
    print('No se modificaron la base de datos, usuarios ni contraseñas.')


if __name__ == '__main__':
    main()
