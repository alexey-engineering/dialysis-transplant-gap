# Acceso a la lista de trasplante de riñón por centro de diálisis

**¿Cuánto cambia el acceso a la lista de espera para un trasplante de riñón según el centro donde te dializas?**

Unas 3,8 veces: 28 % de pacientes en lista en el percentil 90 de los centros, frente a 7 % en el percentil 10, ya descontado el azar (IC 95 % de la razón: 3,6 a 4,1). La etiqueta oficial apenas lo refleja: Medicare clasifica «como se esperaba» al 93 % de los centros.

El análisis cubre 7251 centros de Estados Unidos con datos públicos de Medicare de 2025. El resultado se entrega como [dashboard de Excel](reports/dashboard.xlsx) y como [JSON](reports/results.json).

![Hoja Resumen: 93 % de centros con la misma etiqueta, histograma de pacientes en lista y comparación por estrellas](docs/dashboard.png)

<sub>Recreación de la hoja Resumen a partir de los mismos resultados. El Excel usa gráficos nativos y puede variar en detalles tipográficos.</sub>

## Resultados

| Pregunta | Resultado | Lectura |
|---|---|---|
| ¿Qué distingue la etiqueta oficial? | «Como se esperaba» abarca centros con 0,6 % a 51 % de pacientes en lista | Los intervalos oficiales son 1,9 veces tan anchos como el azar simple y casi ningún centro se sale de ellos |
| ¿Esas diferencias son ruido? | No del todo: dentro de esa etiqueta, la entrada de pacientes nuevos va de 0,50 a 1,40 entre el quinto inferior y el superior | Lo confirma un segundo indicador, con otro periodo y otra cohorte |
| ¿Es un problema de geografía? | El 65 % de la variación real ocurre entre centros del mismo condado; el 29 %, entre estados | Comparar solo estados oculta la mayor parte. Con el supuesto más estricto, el 65 % baja a 40 % |
| ¿Bastan las estrellas? | 93 de 1611 centros con 4 o 5 estrellas tienen menos de la mitad del promedio nacional | Más estrellas se asocian con más acceso, pero no lo garantizan |
| ¿Qué rasgos se asocian? | Con fines de lucro: razón de momios 0,80 (IC 95 %: 0,71 a 0,90). Diálisis peritoneal: 1,30 (1,25 a 1,34) | Comparando centros del mismo estado, sin interpretación causal |

**Uso previsto:** orientar preguntas de pacientes, redes renales y equipos de calidad. El porcentaje del centro, comparado con sus vecinos, informa más que su etiqueta.

## Lo que estos datos no permiten afirmar

- **No prueban que el centro sea la causa.** CMS ajusta el porcentaje en lista solo por edad. Comorbilidad, seguro, distancia al hospital de trasplante y preferencias del paciente pueden explicar parte de la brecha.
- **«Descontado el azar» no significa «calidad».** Solo quita la variación esperable por tener pocos pacientes.
- **No se sabe cuántos meses aportó cada paciente**, porque CMS no lo publica en esta tabla. Si cada uno aporta la mitad de información, la brecha baja de 3,8 a 2,9 veces. El número de centros que se distinguen del promedio sí es inestable, así que no se presenta como resultado.
- **Los dos indicadores no son independientes por completo.** Usan periodos y cohortes distintos, pero algunos pacientes pueden aparecer en ambos.
- **Las estrellas ya incluyen la lista de espera**, con 2/7 de la puntuación. Parte de su relación con el acceso es por diseño. En 2781 centros, además, la calificación se basa en datos de 2024.
- **Estar en lista no es recibir un trasplante**, y quien recibe un riñón sale de la diálisis y deja de contar.

## Datos

| | |
|---|---|
| **Fuente** | [Dialysis Facility – Listing by Facility](https://data.cms.gov/provider-data/dataset/23ew-n7w9), Centers for Medicare & Medicaid Services (CMS) |
| **Publicación** | 22 de octubre de 2026 |
| **Periodos** | Pacientes en lista: 2025. Entrada de pacientes nuevos: 2022 a 2024 |
| **Cobertura** | 7471 centros; 7251 con porcentaje en lista y 4463 con ambos indicadores |
| **Definiciones** | [Guía metodológica](https://dialysisdata.org/content/dfccmethodology) y [diccionario de datos](https://data.cms.gov/provider-data/sites/default/files/data_dictionaries/dialysis/DF_Data_Dictionary.pdf) de CMS |

| Indicador | Qué mide | Ajuste de CMS | Mínimo para publicarse |
|---|---|---|---|
| **PPPW** (en lista) | Pacientes menores de 75 años en lista de espera al cierre de cada mes | Edad | 11 pacientes |
| **FYSWR** (entrada) | Entradas a la lista o trasplantes de donante vivo en el primer año de diálisis, frente a lo esperado | Edad y comorbilidad | 11 pacientes y 2 eventos esperados |

La tabla contiene datos por centro, no por paciente. El repositorio incluye una instantánea de 150 KB con 22 de sus 146 columnas; nombres, direcciones y teléfonos quedan fuera. [`manifest.json`](data/snapshot/manifest.json) guarda su SHA-256 y el del archivo original.

## Método

```mermaid
flowchart LR
    A[CMS] -->|"--refresh"| B[Columnas permitidas]
    B --> C[Instantánea CSV + SHA-256]
    C --> D[(SQLite)]
    D --> E[SQL: comparaciones]
    E --> F[Modelos jerárquicos]
    F --> G[results.json]
    F --> H[dashboard.xlsx]
```

1. **Brecha sin azar.** Modelo beta-binomial: estima cómo se distribuye el porcentaje verdadero de los centros, separado del ruido de los centros pequeños.
2. **Niveles de variación.** Descomposición de la varianza entre centros, condados y estados, restando el error de muestreo.
3. **Contraste de la etiqueta.** Los centros «como se esperaba» se ordenan por PPPW y se comparan en FYSWR.
4. **Asociaciones ajustadas.** Regresión logística con efecto de estado y errores agrupados por condado.

Los intervalos de 1 a 3 remuestrean condados completos, porque los centros vecinos comparten hospitales y pacientes.

### Decisiones y alternativas

| Decisión | Alternativa descartada | Motivo |
|---|---|---|
| Estimar el ruido con el número de pacientes | Usar los intervalos de CMS | Tomados al pie de la letra, casi toda la variación sería ruido (Q/gl = 1,08), y eso contradice lo que muestra FYSWR |
| Percentiles 10 y 90 del modelo | Máximo y mínimo observados | Los extremos observados son sobre todo centros pequeños |
| Validar con un segundo indicador | Confiar solo en el modelo | FYSWR no interviene en el ajuste y puede contradecirlo |
| Comparar dentro del estado | Comparación nacional simple | Las reglas y la oferta de trasplante cambian por región |
| Publicar el análisis de sensibilidad | Elegir un solo supuesto | El peso del condado depende de un dato que CMS no publica |
| Fórmulas de Excel enlazadas a la hoja `Datos` | Valores pegados en cada hoja | Cada cifra del dashboard se puede rastrear |

### Verificación

- La regresión se contrastó con `glm` de R: las razones de momios coinciden en seis decimales.
- Las pruebas simulan centros con variación conocida y comprueban que los modelos la recuperan. También exigen que, si todos los centros son iguales, la señal sea casi nula.
- La prueba de extremo a extremo recalcula todo desde la instantánea y exige que coincida con `results.json`.
- Las pruebas revisan los valores dentro de cada gráfico nativo y que cada fórmula apunte a su dato.

### Trabajo previo

La relación entre estrellas y acceso ya se ha estudiado, por ejemplo en [Association of Public Reporting of Medicare Dialysis Facility Quality Ratings With Access to Kidney Transplantation](https://pmc.ncbi.nlm.nih.gov/articles/PMC8463939/). Este proyecto aporta la separación entre señal y ruido, el peso del condado y la comprobación de la etiqueta oficial con datos de 2025.

## Reproducir

Requiere Python 3.14.

```bash
python3.14 -m venv .venv
.venv/bin/pip install --require-hashes -r requirements-dev.txt
PYTHONPATH=src .venv/bin/python -m dialysis_transplant_gap
.venv/bin/pytest -q
```

El análisis tarda cerca de un minuto y no usa la red una vez instaladas las dependencias. Para actualizar a la tabla vigente de CMS (unos 7 MB), añade `--refresh`. Las cifras cambiarán, y con ellas `results.json`.

```
sql/         vistas y comparaciones entre centros
src/         descarga, carga, modelos y dashboard
data/        instantánea pública con su manifiesto
reports/     resultados y Excel
tests/       unidad, simulación y extremo a extremo
```

## Seguridad

- Descargas solo por HTTPS desde `data.cms.gov`, con certificados verificados, sin redirecciones y con límite de tamaño. La ruta que indica la API se valida antes de usarla.
- Cada valor se comprueba al cargarlo. Un texto o número inesperado detiene el proceso.
- El texto de la fuente nunca se convierte en fórmulas de Excel, y el libro no contiene macros ni vínculos externos.
- Dependencias fijadas por SHA-256. Las acciones de CI se fijan por *commit*.

## Licencia

Código bajo [MIT](LICENSE). Los datos son información pública de CMS. Proyecto independiente, sin relación con CMS; no es consejo clínico.
