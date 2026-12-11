# FraudGuard

FraudGuard evalúa el riesgo de fraude en transacciones de tarjeta con características anonimizadas y registra las alertas en una cola de revisión. El proyecto incluye entrenamiento reproducible, una API FastAPI, un panel web y un historial persistente en PostgreSQL.

[![FraudGuard CI](https://github.com/Danniel0663/FraudGuard/actions/workflows/ci.yml/badge.svg)](https://github.com/Danniel0663/FraudGuard/actions/workflows/ci.yml)

**[Abrir demo pública](https://danniel0663.github.io/FraudGuard/)** · Sin registro

Puedes ejecutar los prototipos, ingresar variables anonimizadas manualmente y cerrar alertas con una nota. La demo usa el modelo entrenado que se distribuye en el repositorio y guarda las decisiones en este navegador. Para entrenar los modelos, probar la API y guardar el historial en PostgreSQL, ejecuta el entorno local.

![Tablero FraudGuard con resultados de prueba y cola de revisión](docs/dashboard.png)

[Evaluación de un prototipo con resultado para revisión](docs/evaluar.png)

## Ejecutar y probar

Requisitos: Git, Python 3 y Docker con Compose v2.

```bash
git clone https://github.com/Danniel0663/FraudGuard.git
cd FraudGuard
python scripts/configure.py
docker compose up -d --build --wait --wait-timeout 180
```

1. Abre el [panel local](http://127.0.0.1:8084/) y pulsa **Evaluar transacción**.
2. Ejecuta el **Prototipo habitual** y el **Prototipo de la clase positiva**. Los valores son medianas de cada clase calculadas en el conjunto de entrenamiento.
3. Entra en **Revisiones**, abre la alerta, selecciona el resultado y registra una nota. Usa el filtro de estado para encontrar el caso cerrado.
4. Consulta [Swagger](http://127.0.0.1:8084/api/docs) para probar la entrada manual y los demás endpoints. [Estado de la API](http://127.0.0.1:8084/api/ready).

`docker compose down` detiene los servicios y conserva las evaluaciones en el volumen de PostgreSQL. El puerto local se puede cambiar con `FG_PORT` en `.env`.

## Resultados

El benchmark ULB/Worldline contiene 284.807 transacciones de dos días de septiembre de 2013, con 492 fraudes etiquetados. Se dividió en orden temporal y se mantuvieron juntos los registros con el mismo tiempo relativo. XGBoost superó a la regresión logística en precisión promedio de validación (0,781 frente a 0,772). El umbral de 0,793 se fijó en validación maximizando F2 con una precisión mínima de 60 %. Fuentes: [OpenML 1597](https://www.openml.org/search?type=data&id=1597) y [ULB/Worldline](https://www.kaggle.com/datasets/mlg-ulb/creditcardfraud).

| Métrica en prueba temporal | XGBoost |
|---|---:|
| Transacciones / fraudes etiquetados | 56.962 / 75 |
| Precisión promedio (AP) | 0,798 |
| ROC AUC | 0,977 |
| Precisión de alertas | 88,9 % |
| Sensibilidad | 74,7 % |
| Fraudes detectados / no detectados | 56 / 19 |
| Alertas sobre legítimas | 7 |

La puntuación es un indicador de riesgo sin calibración de probabilidad evaluada. Estos resultados pertenecen al benchmark histórico. La alerta propone una revisión humana dentro de la demostración. La instancia local expone la API en loopback y el historial conserva la decisión, la versión del modelo y la nota, sin guardar las características originales.

## Reproducir el entrenamiento

El arranque usa los modelos y las métricas de `release/`. Para reproducirlos, estos comandos de PowerShell descargan y verifican el archivo original en `data/` y ejecutan el entrenamiento en Docker. El conjunto original se mantiene fuera del repositorio.

```powershell
New-Item -ItemType Directory -Force data | Out-Null
docker build --target runtime -t fraudguard-trainer:local .
$data = (Resolve-Path data).Path
$release = (Resolve-Path release).Path
docker run --rm --mount "type=bind,src=$data,dst=/app/data" fraudguard-trainer:local python -m fraudguard.dataset
docker run --rm --mount "type=bind,src=$data,dst=/app/data,readonly" --mount "type=bind,src=$release,dst=/app/release" fraudguard-trainer:local python -m fraudguard.training
```

- `fraudguard/` contiene la preparación con Pandas, los modelos Scikit-learn y XGBoost, FastAPI, el esquema SQL y el panel web.
- `release/benchmark.json` conserva el origen, las particiones, la especificación de selección y los resultados de ambos modelos.
- [Pruebas y metodología](docs/VERIFICATION.md) explica las comprobaciones de la versión.

Autor: **Danniel** · [Danniel0663](https://github.com/Danniel0663)
