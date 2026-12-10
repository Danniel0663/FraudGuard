# Verificación de FraudGuard

## Particiones

| Partición | Transacciones | Fraudes | Uso |
|---|---:|---:|---|
| Entrenamiento | 170.882 | 360 | Ajustar los dos modelos y derivar prototipos agregados |
| Validación | 56.963 | 57 | Elegir modelo y umbral |
| Prueba | 56.962 | 75 | Evaluar una vez fijada la configuración |

El tiempo relativo organiza el corte y queda fuera de la entrada del modelo. Los modelos usan los 28 componentes PCA y el monto. El manifiesto registra los resultados de ambos modelos y los hashes SHA-256 de sus artefactos. FastAPI comprueba el hash del modelo seleccionado al arrancar.

## Pruebas automáticas

GitHub Actions construye la misma imagen de servicio, inicia PostgreSQL y ejecuta las dos suites:

- **pytest** verifica orden temporal, elección del umbral, integridad del artefacto, validación de entradas y rutas HTTP. También comprueba reintentos concurrentes con el mismo ID, conflictos e historial de revisiones.
- **Playwright con Chromium** comprueba el resumen, ambos prototipos, el cierre de una alerta, su aparición en el filtro correspondiente y la navegación en una pantalla móvil.

El entrenamiento se ejecuta sobre el archivo público original. Las pruebas continuas usan los artefactos versionados y una base de datos desechable. La captura del README proviene del tablero servido por Docker.
